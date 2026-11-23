# T13 手动执行反馈契约与服务：用户主动报告是否执行、成交/退出、费用和偏差。
# 反馈来源固定 user_reported，不等于交易所回执或系统订单；缺失/未知不按零处理。
# 只有完整闭合且所有费用明确的样本才计算成本后净收益；部分成交保留剩余风险。
# 本模块不访问数据库、模型、RAG、私有账户或订单服务；SQL 实现在 persistence。
from __future__ import annotations

from datetime import datetime
from decimal import Decimal, localcontext
from typing import Literal, Protocol
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.research.strategies.contracts import StrategyDirection
from app.shared.agent_types import (
    AgentContractError,
    AgentModel,
    ArtifactRef,
    DecimalText,
    UtcDateTime,
    require_utc,
)
from app.trade_planning.contracts import CALCULATION_PRECISION, quantize_decimal

_SAFE_FIELD = r"^[a-z][a-z0-9_.]{0,63}$"


# 反馈领域错误只携带稳定码；不把财务正文或数据库异常写入公开消息。
class PlanningFeedbackError(AgentContractError):
    def __init__(self, message: str, *, code: str = "planning_feedback_invalid") -> None:
        super().__init__(message, code=code)


# 用户报告的偏差字段；只保存字段名和文本值，计划/实际值是否未知由 None 表达。
class FeedbackDeviation(AgentModel):
    field: str = Field(pattern=_SAFE_FIELD)
    planned_value: str | None = Field(default=None, max_length=120)
    actual_value: str | None = Field(default=None, max_length=120)

    @field_validator("planned_value", "actual_value")
    @classmethod
    def validate_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if "\x00" in value:
            raise ValueError("偏差文本不能包含 NUL 字符")
        return value.strip()


# 用户手动反馈输入；executed=None 表示未知，不能推断为未执行或零收益。
class ExecutionFeedback(AgentModel):
    request_id: UUID
    plan_ref: ArtifactRef
    expected_pool_generation: int = Field(ge=0)
    executed: bool | None = None
    entry_quantity: DecimalText | None = None
    entry_price: DecimalText | None = None
    entry_fee: DecimalText | None = None
    exit_quantity: DecimalText | None = None
    exit_price: DecimalText | None = None
    exit_fee: DecimalText | None = None
    funding_fee: DecimalText | None = None
    other_fee: DecimalText | None = None
    entry_at: UtcDateTime | None = None
    exit_at: UtcDateTime | None = None
    # 用户可提供稳定的成交参考，用于区分同参数的不同成交和归并同一成交的进度。
    trade_ref: str | None = Field(default=None, min_length=1, max_length=64)
    deviations: tuple[FeedbackDeviation, ...] = Field(default=(), max_length=16)
    source_type: Literal["user_reported"] = "user_reported"

    @field_validator("entry_at", "exit_at")
    @classmethod
    def validate_times(cls, value: datetime | None) -> datetime | None:
        return None if value is None else require_utc(value)

    @model_validator(mode="after")
    def validate_feedback(self) -> ExecutionFeedback:
        for name in ("entry_quantity", "entry_price", "exit_quantity", "exit_price"):
            value = getattr(self, name)
            if value is not None and value <= 0:
                raise ValueError(f"{name} 必须大于零")
        for name in ("entry_fee", "exit_fee", "funding_fee", "other_fee"):
            value = getattr(self, name)
            if value is not None and value < 0:
                raise ValueError(f"{name} 不能为负")
        fills = (
            self.entry_quantity,
            self.entry_price,
            self.exit_quantity,
            self.exit_price,
            self.entry_at,
            self.exit_at,
        )
        if self.executed is not True and any(value is not None for value in fills):
            raise ValueError("未确认执行或未知执行时不能报告成交字段")
        if (
            self.entry_quantity is not None
            and self.exit_quantity is not None
            and self.exit_quantity > self.entry_quantity
        ):
            raise ValueError("退出数量不能超过入场数量")
        if self.entry_at is not None and self.exit_at is not None:
            if self.exit_at < self.entry_at:
                raise ValueError("退出时间不能早于入场时间")
        fields = [item.field for item in self.deviations]
        if len(set(fields)) != len(fields):
            raise ValueError("同一偏差字段不能重复")
        return self

    # 部分成交指已确认执行、入场和退出数量均已知且退出少于入场；剩余风险不得视为已关闭。
    @property
    def is_partial(self) -> bool:
        return (
            self.executed is True
            and self.entry_quantity is not None
            and self.exit_quantity is not None
            and self.exit_quantity < self.entry_quantity
        )

    @property
    def remaining_quantity(self) -> Decimal | None:
        if not self.is_partial:
            return None
        assert self.entry_quantity is not None and self.exit_quantity is not None
        return self.entry_quantity - self.exit_quantity


# 纯函数计算成本后净收益；只有完整闭合样本且所有费用已知才返回 Decimal。
# 部分成交、缺少退出/费用、未知执行均返回 None，绝不把未知当零利润。
def calculate_net_profit(
    feedback: ExecutionFeedback,
    direction: StrategyDirection,
    *,
    contract_multiplier: Decimal = Decimal("1"),
) -> Decimal | None:
    if feedback.executed is not True or contract_multiplier <= 0:
        return None
    required = (
        feedback.entry_quantity,
        feedback.entry_price,
        feedback.entry_fee,
        feedback.exit_quantity,
        feedback.exit_price,
        feedback.exit_fee,
        feedback.funding_fee,
        feedback.other_fee,
        feedback.entry_at,
        feedback.exit_at,
    )
    if any(value is None for value in required):
        return None
    entry_quantity = feedback.entry_quantity
    exit_quantity = feedback.exit_quantity
    assert entry_quantity is not None and exit_quantity is not None
    if exit_quantity != entry_quantity:
        return None
    assert feedback.entry_price is not None and feedback.exit_price is not None
    assert feedback.entry_fee is not None and feedback.exit_fee is not None
    assert feedback.funding_fee is not None and feedback.other_fee is not None
    with localcontext() as context:
        context.prec = CALCULATION_PRECISION
        if direction is StrategyDirection.LONG:
            gross = (
                (feedback.exit_price - feedback.entry_price) * exit_quantity * contract_multiplier
            )
        else:
            gross = (
                (feedback.entry_price - feedback.exit_price) * exit_quantity * contract_multiplier
            )
        net = (
            gross
            - feedback.entry_fee
            - feedback.exit_fee
            - feedback.funding_fee
            - feedback.other_fee
        )
    return quantize_decimal(net, direction="down")


# 反馈回执固定来源 user_reported；net_profit 为 None 表示未知/不完整，不是零。
class PlanningFeedbackReceipt(AgentModel):
    request_id: UUID
    feedback_id: UUID
    plan_id: UUID
    plan_ref: ArtifactRef
    source_type: Literal["user_reported"] = "user_reported"
    executed: bool | None
    net_profit: DecimalText | None
    partial_fill: bool
    remaining_risk_retained: bool
    pool_generation: int = Field(ge=0)
    recorded_at: UtcDateTime

    @field_validator("recorded_at")
    @classmethod
    def validate_time(cls, value: datetime) -> datetime:
        return require_utc(value)


# 反馈仓储端口；写方法负责请求幂等、资金池代次、占用更新和不可变追加。
class ExecutionFeedbackRepository(Protocol):
    async def record_feedback(
        self,
        workspace_id: UUID,
        feedback: ExecutionFeedback,
    ) -> PlanningFeedbackReceipt: ...

    async def list_feedback(
        self,
        workspace_id: UUID,
        plan_id: UUID,
    ) -> tuple[ExecutionFeedback, ...]: ...


# 服务层只做委托；不把反馈自动发给模型、写入 RAG 或修改原计划。
class FeedbackService:
    def __init__(self, repository: ExecutionFeedbackRepository) -> None:
        self._repository = repository

    async def record(
        self,
        workspace_id: UUID,
        feedback: ExecutionFeedback,
    ) -> PlanningFeedbackReceipt:
        return await self._repository.record_feedback(workspace_id, feedback)

    async def list(
        self,
        workspace_id: UUID,
        plan_id: UUID,
    ) -> tuple[ExecutionFeedback, ...]:
        return await self._repository.list_feedback(workspace_id, plan_id)


__all__ = [
    "ExecutionFeedback",
    "ExecutionFeedbackRepository",
    "FeedbackDeviation",
    "FeedbackService",
    "PlanningFeedbackError",
    "PlanningFeedbackReceipt",
    "calculate_net_profit",
]
