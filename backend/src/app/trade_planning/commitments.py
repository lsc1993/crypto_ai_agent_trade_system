# T13 本地资金池占用处理契约：用户声明旧计划未执行且无挂单，或用承接实际仓位/挂单的
# 新完整资料替换占用。这里只处理本地规划占用，不撤单、不对账、不访问私有账户或交易所。
# 任何占用释放都必须有用户明确声明和完整依据，不能由计划到期、任务取消或时间推断。
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.shared.agent_types import (
    AgentContractError,
    AgentModel,
    ArtifactRef,
    UtcDateTime,
    VersionRef,
    require_utc,
)
from app.trade_planning.contracts import PlanCommitmentState


class CommitmentResolutionKind(StrEnum):
    UNEXECUTED_NO_ORDERS = "unexecuted_no_orders"
    CARRIED_BY_DECLARED_EXPOSURE = "carried_by_declared_exposure"
    CLOSED_AFTER_EXECUTION = "closed_after_execution"


class PlanningCommitmentError(AgentContractError):
    def __init__(self, message: str, *, code: str = "plan_commitment_invalid") -> None:
        super().__init__(message, code=code)


# 占用处理输入：unexecuted 必须同时确认未执行、无挂单和已核对交易所状态；
# carried 必须引用已覆盖实际仓位/挂单占用的最新完整资料版本。
class CommitmentResolution(AgentModel):
    request_id: UUID
    plan_ref: ArtifactRef
    expected_pool_generation: int = Field(ge=0)
    kind: CommitmentResolutionKind
    user_statement: str = Field(min_length=1, max_length=2000)
    reported_unexecuted: bool | None = None
    reported_fully_closed: bool | None = None
    reported_no_open_orders: bool | None = None
    checked_exchange_state: bool | None = None
    new_profile_ref: VersionRef | None = None
    execution_feedback_id: UUID | None = None
    # 明确澄清一条无入场/退出时间的旧未知反馈；closed 还需绑定真实完整成交，
    # carried 需由新资料覆盖其余风险。原始未知反馈保留在反馈/风险审计中。
    clarified_feedback_id: UUID | None = None
    clarified_feedback_ids: tuple[UUID, ...] = ()
    # 显式更正已知误报；只能用于 closed/carried，并在 join 审计中保留原反馈。
    corrected_feedback_ids: tuple[UUID, ...] = ()

    def effective_clarified_feedback_ids(self) -> tuple[UUID, ...]:
        # 单条字段保留兼容，复数形式用于一次澄清多条未知反馈；去重但不隐式排序。
        values = (
            (self.clarified_feedback_id,) if self.clarified_feedback_id else ()
        ) + self.clarified_feedback_ids
        seen: set[UUID] = set()
        result: list[UUID] = []
        for value in values:
            if value not in seen:
                seen.add(value)
                result.append(value)
        return tuple(result)

    def effective_corrected_feedback_ids(self) -> tuple[UUID, ...]:
        seen: set[UUID] = set()
        result: list[UUID] = []
        for value in self.corrected_feedback_ids:
            if value not in seen:
                seen.add(value)
                result.append(value)
        return tuple(result)

    @field_validator("user_statement")
    @classmethod
    def validate_statement(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("占用处理必须提供用户声明")
        if "\x00" in normalized:
            raise ValueError("用户声明不能包含 NUL 字符")
        return normalized

    @model_validator(mode="after")
    def validate_kind(self) -> CommitmentResolution:
        if self.kind is CommitmentResolutionKind.UNEXECUTED_NO_ORDERS:
            if not (
                self.reported_unexecuted is True
                and self.reported_no_open_orders is True
                and self.checked_exchange_state is True
            ):
                raise ValueError("未执行释放必须确认未执行、无挂单且已核对交易所状态")
            if (
                self.new_profile_ref is not None
                or self.execution_feedback_id is not None
                or self.reported_fully_closed is not None
                or self.effective_clarified_feedback_ids()
                or self.effective_corrected_feedback_ids()
            ):
                raise ValueError("未执行释放不能同时引用承接资料/执行反馈")
        elif self.kind is CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE:
            if self.new_profile_ref is None:
                raise ValueError("承接占用必须引用覆盖实际仓位/挂单的新资料")
            if any(
                value is not None
                for value in (
                    self.reported_unexecuted,
                    self.reported_fully_closed,
                    self.reported_no_open_orders,
                    self.checked_exchange_state,
                    self.execution_feedback_id,
                )
            ):
                raise ValueError("承接占用不能混用未执行/执行反馈声明")
            # clarified_feedback_id 只用于显式核对旧未知；不能与执行反馈混用。
        else:
            if not (
                self.reported_fully_closed is True
                and self.reported_no_open_orders is True
                and self.checked_exchange_state is True
            ):
                raise ValueError("已执行平仓必须确认完整平仓、无挂单且已核对交易所状态")
            if self.execution_feedback_id is None:
                raise ValueError("已执行平仓必须引用完整闭合的执行反馈")
            if self.reported_unexecuted is not None or self.new_profile_ref is not None:
                raise ValueError("已执行平仓不能混用未执行/承接资料")
            if self.execution_feedback_id in self.effective_clarified_feedback_ids():
                raise ValueError("被澄清的未知反馈不能是本次完整成交反馈")
            if self.execution_feedback_id in self.effective_corrected_feedback_ids():
                raise ValueError("被更正的反馈不能是本次完整成交反馈")
            if set(self.effective_clarified_feedback_ids()) & set(
                self.effective_corrected_feedback_ids()
            ):
                raise ValueError("同一反馈不能同时澄清和更正")
        return self


class CommitmentResolutionReceipt(AgentModel):
    request_id: UUID
    plan_id: UUID
    commitment_id: UUID
    kind: CommitmentResolutionKind
    state: PlanCommitmentState
    pool_generation: int = Field(ge=0)
    remaining_risk: bool = False
    recorded_at: UtcDateTime

    @field_validator("recorded_at")
    @classmethod
    def validate_time(cls, value: datetime) -> datetime:
        return require_utc(value)


# 历史读取视图保留用户声明以便审计，但仍不包含账户/凭证或交易所订单字段。
class CommitmentResolutionView(CommitmentResolutionReceipt):
    user_statement: str = Field(min_length=1, max_length=2000)


class CommitmentRepository(Protocol):
    async def resolve_commitment(
        self,
        workspace_id: UUID,
        resolution: CommitmentResolution,
    ) -> CommitmentResolutionReceipt: ...

    async def list_commitment_resolutions(
        self,
        workspace_id: UUID,
        plan_id: UUID,
    ) -> tuple[CommitmentResolutionView, ...]: ...


# 服务层只做委托；实际命中/释放与代次推进在 SQL 仓储同一事务完成。
class CommitmentService:
    def __init__(self, repository: CommitmentRepository) -> None:
        self._repository = repository

    async def resolve(
        self,
        workspace_id: UUID,
        resolution: CommitmentResolution,
    ) -> CommitmentResolutionReceipt:
        return await self._repository.resolve_commitment(workspace_id, resolution)

    async def list(
        self,
        workspace_id: UUID,
        plan_id: UUID,
    ) -> tuple[CommitmentResolutionView, ...]:
        return await self._repository.list_commitment_resolutions(workspace_id, plan_id)


__all__ = [
    "CommitmentRepository",
    "CommitmentResolution",
    "CommitmentResolutionKind",
    "CommitmentResolutionReceipt",
    "CommitmentResolutionView",
    "CommitmentService",
    "PlanningCommitmentError",
]
