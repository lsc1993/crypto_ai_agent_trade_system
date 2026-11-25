# T14 规划工具测试：只返回引用/状态，不向模型复制数量/金额；阻断计划降级且不冒充成功。
# 规划服务为合成替身，不生成订单、TradeIntent 或真实资金资料。
from __future__ import annotations

import pytest

from app.agent.interactive.tools.contracts import ToolQuality
from app.agent.interactive.tools.planning_tool import (
    BUILD_MANUAL_TRADE_PLAN,
    PlanningToolHandler,
)
from app.agent_runs.contracts import RunSnapshot
from app.agent_runs.segments import ExecutionContext
from app.shared.agent_types import AgentContractError
from app.trade_planning.contracts import (
    ManualPlanView,
    ModelCheckProjection,
    ModelPlanProjection,
    OrderOperation,
    PlanningResult,
    PlanReadiness,
)
from app.trade_planning.inputs import PlanningRefs
from tests.agent.interactive import graph_fixtures
from tests.api import agent_fixtures


def _result(view: ManualPlanView, readiness: PlanReadiness | None = None) -> PlanningResult:
    readiness = readiness or PlanReadiness.READY_FOR_REVIEW
    projection = ModelPlanProjection(
        plan_id=view.plan.plan_id,
        plan_ref=view.plan_ref,
        strategy_ref=view.plan.strategy_ref,
        candidate_id=view.plan.candidate.candidate_id,
        product=view.plan.product,
        direction=view.plan.candidate.direction,
        order_operation=view.plan.order_operation,
        readiness=readiness,
        checks=tuple(
            ModelCheckProjection(
                name=check.name,
                required=check.required,
                status=check.status,
                reason_code=check.reason_code,
            )
            for check in view.checks
        ),
        expires_at=view.plan.expires_at,
    )
    return PlanningResult(
        plan=view.plan,
        plan_ref=view.plan_ref,
        checks=view.checks,
        checklist=view.checklist,
        readiness=readiness,
        model_projection=projection,
        adoption=None,
        commitment=None,
        server_now=view.server_now,
    )


class FakePlanning:
    def __init__(
        self,
        result: PlanningResult | None = None,
        error: Exception | None = None,
    ) -> None:
        self.result = result
        self.error = error

    async def build(
        self,
        context: ExecutionContext,
        candidate_id: str,
        refs: PlanningRefs,
        *,
        order_operation: OrderOperation = OrderOperation.LIMIT,
        expected_product: object | None = None,
    ) -> PlanningResult:
        _ = context, candidate_id, refs, order_operation, expected_product
        if self.error is not None:
            raise self.error
        assert self.result is not None
        return self.result


def _snapshot(view: ManualPlanView) -> RunSnapshot:
    base = agent_fixtures.snapshot()
    return base.model_copy(
        update={
            "input": base.input.model_copy(update={"planning": view.plan.refs}),
        }
    )


@pytest.mark.asyncio
async def test_planning_tool_returns_only_reference_and_safe_state() -> None:
    view = agent_fixtures.plan_view()
    handler = PlanningToolHandler(
        FakePlanning(_result(view)),
        clock=lambda: graph_fixtures.NOW,
    )
    assert handler.tool.name == BUILD_MANUAL_TRADE_PLAN

    result = await handler.handle(
        graph_fixtures.context(),
        _snapshot(view),
        {"candidate_id": str(view.plan.candidate.candidate_id)},
        sent_at=graph_fixtures.NOW,
    )

    assert result.status.value == "ok"
    assert result.quality is ToolQuality.VALID
    assert result.result_ref == view.plan_ref
    for value in (
        view.plan.quantity,
        view.plan.notional,
        view.plan.initial_margin,
        view.plan.stop_path_loss,
        view.plan.target_net_reward,
    ):
        assert str(value) not in result.safe_summary


@pytest.mark.asyncio
async def test_planning_tool_degrades_on_missing_inputs_blocked_state_and_service_error() -> None:
    view = agent_fixtures.plan_view()
    handler = PlanningToolHandler(
        FakePlanning(_result(view)),
        clock=lambda: graph_fixtures.NOW,
    )
    missing = await handler.handle(
        graph_fixtures.context(),
        agent_fixtures.snapshot(),
        {"candidate_id": str(view.plan.candidate.candidate_id)},
        sent_at=graph_fixtures.NOW,
    )
    assert missing.status.value == "degraded"
    assert missing.reason_code == "planning_inputs_unavailable"
    assert missing.result_ref is None

    blocked = PlanningToolHandler(
        FakePlanning(_result(view, PlanReadiness.NEEDS_INPUTS)),
        clock=lambda: graph_fixtures.NOW,
    )
    blocked_result = await blocked.handle(
        graph_fixtures.context(),
        _snapshot(view),
        {"candidate_id": str(view.plan.candidate.candidate_id)},
        sent_at=graph_fixtures.NOW,
    )
    assert blocked_result.status.value == "degraded"
    assert blocked_result.reason_code == "plan_needs_inputs"
    assert blocked_result.result_ref == view.plan_ref

    failed = PlanningToolHandler(
        FakePlanning(error=AgentContractError("拒绝", code="planning_inputs_unavailable")),
        clock=lambda: graph_fixtures.NOW,
    )
    failed_result = await failed.handle(
        graph_fixtures.context(),
        _snapshot(view),
        {"candidate_id": str(view.plan.candidate.candidate_id)},
        sent_at=graph_fixtures.NOW,
    )
    assert failed_result.status.value == "degraded"
    assert failed_result.reason_code == "planning_inputs_unavailable"
