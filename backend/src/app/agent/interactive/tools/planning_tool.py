# T14 规划工具：把模型选定的候选和订单操作交给确定性规划服务，生成不可变计划草案。
# 工具只返回计划引用、状态和阻断检查名称，不向模型复制数量、金额、保证金、费率或账户信息。
# 计划是否可实施由 T13 readiness/采纳与用户 AP-01 决定；本工具不生成 TradeIntent/订单。
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol, cast

from app.agent.interactive.tools.contracts import (
    TOOL_RESULT_SCHEMA,
    JsonObject,
    RegisteredTool,
    ToolCapability,
    ToolQuality,
    ToolResult,
    ToolResultStatus,
    ToolScope,
    validate_tool_schema,
)
from app.agent_runs.contracts import RunSnapshot
from app.agent_runs.segments import ExecutionContext
from app.shared.agent_types import AgentContractError, ArtifactRef, ProductKey, require_utc
from app.trade_planning.contracts import (
    CheckStatus,
    OrderOperation,
    PlanningResult,
    PlanReadiness,
)
from app.trade_planning.inputs import PlanningRefs

BUILD_MANUAL_TRADE_PLAN = "build_manual_trade_plan"
PLANNING_TOOL_VERSION = "manual_plan_v1"


# 规划服务只暴露构建方法；测试替身与生产 ManualPlanningService 都满足该窄端口。
class ManualPlanBuilder(Protocol):
    async def build(
        self,
        context: ExecutionContext,
        candidate_id: str,
        refs: PlanningRefs,
        *,
        order_operation: OrderOperation = OrderOperation.LIMIT,
        expected_product: ProductKey | None = None,
    ) -> PlanningResult: ...


_PLANNING_INPUT_SCHEMA: JsonObject = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "candidate_id": {
            "type": "string",
            "minLength": 1,
            "maxLength": 128,
            "description": "当前策略评估返回的候选标识；不能由模型编造价格。",
        },
        "order_operation": {
            "type": "string",
            "enum": ["limit", "market"],
            "description": "由用户在任务中明确选择的订单操作；默认限价。",
        },
    },
    "required": ["candidate_id"],
}


# 构造服务端登记的工具描述；目录指纹覆盖 Schema、能力、范围与结果上限。
def build_planning_tool() -> RegisteredTool:
    validate_tool_schema(_PLANNING_INPUT_SCHEMA)
    return RegisteredTool(
        name=BUILD_MANUAL_TRADE_PLAN,
        version=PLANNING_TOOL_VERSION,
        description=(
            "根据当前策略候选和本地规划资料生成仅限人工审核的手动计划草案。"
            "不执行订单、不访问账户；数量/资金/风险由确定性服务计算。"
        ),
        input_schema=_PLANNING_INPUT_SCHEMA,
        output_schema=TOOL_RESULT_SCHEMA,
        capabilities=(ToolCapability.MANUAL_PLAN_DRAFT,),
        scope=ToolScope(symbol_bound=True, timeframes_bound=True),
        timeout_seconds=30,
        max_result_bytes=8_192,
    )


# 规划工具处理器；输入已由 T09 网关校验，仍复核运行输入中的服务端 planning refs。
class PlanningToolHandler:
    tool: RegisteredTool

    def __init__(
        self,
        planning: ManualPlanBuilder,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.tool = build_planning_tool()
        self._planning = planning
        self._clock = clock or (lambda: datetime.now(UTC))

    def _now(self) -> datetime:
        return require_utc(self._clock())

    async def handle(
        self,
        context: ExecutionContext,
        snapshot: RunSnapshot,
        arguments: JsonObject,
        *,
        sent_at: datetime,
    ) -> ToolResult:
        _ = sent_at
        now = self._now()
        refs = snapshot.input.planning
        if refs is None:
            return _degraded(
                "任务未绑定规划资料，无法生成手动计划草案。",
                reason="planning_inputs_unavailable",
                now=now,
            )
        candidate_id = arguments.get("candidate_id")
        if not isinstance(candidate_id, str) or not candidate_id:
            return _degraded(
                "候选标识无效，未生成计划。",
                reason="planning_candidate_invalid",
                now=now,
            )
        raw_operation = arguments.get("order_operation", OrderOperation.LIMIT.value)
        try:
            operation = OrderOperation(cast(str, raw_operation))
        except (TypeError, ValueError):
            return _degraded(
                "订单操作不在支持范围，未生成计划。",
                reason="planning_order_operation_invalid",
                now=now,
            )
        try:
            result = await self._planning.build(
                context,
                candidate_id,
                refs,
                order_operation=operation,
                expected_product=snapshot.input.product,
            )
        except AgentContractError as error:
            return _degraded(
                "规划服务拒绝生成计划；未产生可实施结果。",
                reason=_safe_reason(error.code),
                now=now,
            )

        sized = result.plan.quantity > 0 and result.plan.notional > 0
        required_checks = tuple(check for check in result.checks if check.required)
        blocking = tuple(
            check.name for check in required_checks if check.status is not CheckStatus.PASS
        )
        ready_for_review = (
            sized and result.readiness is PlanReadiness.READY_FOR_REVIEW and not blocking
        )
        summary = _summary(
            plan_id=str(result.plan.plan_id),
            readiness=result.readiness.value,
            order_operation=result.plan.order_operation.value,
            blocking=blocking,
            ready=ready_for_review,
        )
        if not ready_for_review:
            reason = (
                "plan_blocked"
                if blocking
                else ("plan_not_sized" if not sized else f"plan_{result.readiness.value}")
            )
            return _degraded(
                summary,
                reason=reason,
                now=now,
                result_ref=result.plan_ref,
                expires_at=result.plan.expires_at,
            )
        return ToolResult(
            status=ToolResultStatus.OK,
            safe_summary=summary,
            quality=_quality(result.readiness),
            result_ref=result.plan_ref,
            observed_at=now,
            expires_at=result.plan.expires_at,
        )


# 只返回状态、引用和阻断检查名；不拼接任何金额/数量/价格/杠杆值。
def _summary(
    *,
    plan_id: str,
    readiness: str,
    order_operation: str,
    blocking: tuple[str, ...],
    ready: bool,
) -> str:
    state = "可供人工审核" if ready else "暂不可审核"
    blocking_text = ",".join(blocking[:8]) if blocking else "none"
    return (
        f"手动计划草案 {state}；planId={plan_id} readiness={readiness} "
        f"orderOperation={order_operation} blockingChecks={blocking_text}。"
        "未生成或发送任何交易所订单。"
    )


# 质量按 readiness 保守映射；阻断/待重验不标记 valid，避免模型误当作已实施。
def _quality(readiness: PlanReadiness) -> ToolQuality:
    if readiness is PlanReadiness.READY_FOR_REVIEW:
        return ToolQuality.VALID
    if readiness is PlanReadiness.NEEDS_INPUTS:
        return ToolQuality.MISSING
    if readiness is PlanReadiness.NEEDS_REVALIDATION:
        return ToolQuality.STALE
    return ToolQuality.PARTIAL


def _degraded(
    summary: str,
    *,
    reason: str,
    now: datetime,
    result_ref: ArtifactRef | None = None,
    expires_at: datetime | None = None,
) -> ToolResult:
    return ToolResult(
        status=ToolResultStatus.DEGRADED,
        safe_summary=summary,
        quality=ToolQuality.MISSING if result_ref is None else ToolQuality.PARTIAL,
        result_ref=result_ref,
        reason_code=reason,
        observed_at=require_utc(now),
        expires_at=expires_at,
    )


def _safe_reason(code: str) -> str:
    normalized = "".join(
        character if character.islower() or character.isdigit() or character == "_" else "_"
        for character in code
    )[:64]
    if not normalized or not normalized[0].isalpha():
        return "planning_rejected"
    return normalized


__all__ = [
    "BUILD_MANUAL_TRADE_PLAN",
    "PLANNING_TOOL_VERSION",
    "ManualPlanBuilder",
    "PlanningToolHandler",
    "build_planning_tool",
]
