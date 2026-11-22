# T13 SQL 测试共用夹具：写入合成 C3 版本、构造 T12 计划并生成 T07 审计前缀。
# 只使用 tests/trade_planning/planning_fixtures.py 的合成财务值；不连接真实账户或交易服务。
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.agent_runs.contracts import RunInput, RunSnapshot
from app.agent_runs.segments import ExecutionContext
from app.governance.audit import (
    HarnessAuditEvent,
    HarnessAuditEventKind,
    HarnessAuditRun,
    HarnessEvaluation,
    HarnessEvaluationDecision,
    HarnessEvaluationDetails,
    HarnessEventDetails,
    HarnessInitiatorKind,
    policy_sha256,
    request_sha256,
)
from app.governance.contracts import GovernanceRunKind, GovernanceRunRequest
from app.governance.interactive_planning import INTERACTIVE_PLANNING_POLICY
from app.infrastructure.persistence.agent_commit_coordinator import (
    SqlAlchemyAgentCommitCoordinator,
)
from app.infrastructure.persistence.agent_run_repository import SqlAlchemyAgentRunRepository
from app.infrastructure.persistence.models.planning_inputs import (
    PlanningCostRecord,
    PlanningPoolRecord,
    PlanningProfileRecord,
    PlanningRiskPolicyRecord,
    PlanningVenueRuleRecord,
)
from app.market.contracts import MarketTimeframe
from app.trade_planning.checklist import build_manual_checklist
from app.trade_planning.contracts import (
    ManualChecklist,
    ManualTradePlan,
    PlanningRequest,
    ValidationCheck,
)
from app.trade_planning.risk_checks import evaluate_planning_risk
from app.trade_planning.sizing import calculate_size
from tests.trade_planning.planning_fixtures import build_request

# SQL 测试使用进程启动时刻，避免固定夹具日期在之后过期；专门过期用例显式传入时间。
SQL_NOW = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=2)


def build_sql_request(**kwargs: Any) -> PlanningRequest:
    kwargs.setdefault("evaluated_at", SQL_NOW)
    kwargs.setdefault("declared_at", SQL_NOW)
    declared_at = kwargs["declared_at"]
    kwargs.setdefault("rules_observed_at", SQL_NOW)
    quote_overrides = dict(kwargs.get("quote_overrides") or {})
    quote_overrides.setdefault("observed_at", SQL_NOW)
    kwargs["quote_overrides"] = quote_overrides
    profile_overrides = dict(kwargs.get("profile_overrides") or {})
    # 风险日期必须跟随资料声明日，UTC 零点后的声明不能使用次日日期。
    profile_overrides.setdefault("daily_risk_as_of", declared_at.date())
    kwargs["profile_overrides"] = profile_overrides
    return build_request(**kwargs)


@dataclass(frozen=True)
class PlanFixture:
    request: Any
    plan: ManualTradePlan
    checklist: ManualChecklist
    checks: tuple[ValidationCheck, ...]


# 构造一份完整 T12 计划；checks 可整体替换以验证失败/未知情况。
def build_fixture(
    *,
    request: Any | None = None,
    plan_id: UUID | None = None,
    checks: tuple[ValidationCheck, ...] | None = None,
) -> PlanFixture:
    source = request or build_sql_request()
    size = calculate_size(source)
    selected_checks = checks or evaluate_planning_risk(source, size)
    checklist = build_manual_checklist(source, size, selected_checks)
    plan = ManualTradePlan.build(
        plan_id=plan_id or __import__("uuid").uuid4(),
        request=source,
        size=size,
        checklist=checklist,
        evaluated_at=source.evaluated_at,
    )
    return PlanFixture(
        request=source,
        plan=plan,
        checklist=checklist,
        checks=selected_checks,
    )


# 直接写入已冻结的 C3 版本；真实写入路径由 T03 测试覆盖，这里只准备 T13 读取前提。
async def seed_planning_rows(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    fixture: PlanFixture,
) -> None:
    request = fixture.request
    session.add(
        PlanningPoolRecord(
            id=request.refs.pool_id,
            workspace_id=workspace_id,
            generation=request.refs.pool_generation,
            created_at=SQL_NOW,
            updated_at=SQL_NOW,
        )
    )
    await session.flush()
    session.add(
        PlanningProfileRecord(
            id=request.profile.ref.version_id,
            workspace_id=workspace_id,
            pool_id=request.refs.pool_id,
            pool_generation=request.profile.pool_generation,
            document=request.profile.versioned_payload(),
            sha256=request.profile.ref.sha256,
            declared_at=request.profile.declared_at,
            expires_at=request.profile.expires_at,
            created_at=SQL_NOW,
        )
    )
    session.add(
        PlanningRiskPolicyRecord(
            id=request.policy.ref.version_id,
            workspace_id=workspace_id,
            pool_id=request.refs.pool_id,
            pool_generation=request.policy.pool_generation,
            document=request.policy.model_dump(mode="json", by_alias=False),
            sha256=request.policy.ref.sha256,
            declared_at=request.policy.declared_at,
            created_at=SQL_NOW,
        )
    )
    session.add(
        PlanningCostRecord(
            id=request.costs.ref.version_id,
            workspace_id=workspace_id,
            pool_id=request.refs.pool_id,
            pool_generation=request.refs.pool_generation,
            document=request.costs.model_dump(mode="json", by_alias=False),
            sha256=request.costs.ref.sha256,
            declared_at=request.costs.declared_at,
            expires_at=request.costs.expires_at,
            created_at=SQL_NOW,
        )
    )
    session.add(
        PlanningVenueRuleRecord(
            id=request.rules.ref.version_id,
            workspace_id=workspace_id,
            venue=request.rules.product.venue,
            symbol=request.rules.product.symbol,
            pool_generation=request.refs.pool_generation,
            document=request.rules.model_dump(mode="json", by_alias=False),
            sha256=request.rules.ref.sha256,
            observed_at=request.rules.observed_at,
            expires_at=request.rules.expires_at,
            created_at=SQL_NOW,
        )
    )
    await session.flush()


def run_input(fixture: PlanFixture) -> RunInput:
    request = fixture.request
    return RunInput(
        request_id=__import__("uuid").uuid4(),
        product=request.profile.product,
        timeframes=(MarketTimeframe.H1,),
        goal="合成手动规划目标",
        strategy=request.strategy_ref,
        parameters={"threshold": "1"},
        planning=request.refs,
    )


async def enqueue_and_claim(
    runs: SqlAlchemyAgentRunRepository,
    coordinator: SqlAlchemyAgentCommitCoordinator,
    workspace_id: UUID,
    fixture: PlanFixture,
    *,
    owner: UUID | None = None,
) -> tuple[RunSnapshot, ExecutionContext]:
    created = await runs.enqueue(workspace_id, run_input(fixture))
    context = await coordinator.claim(owner or __import__("uuid").uuid4())
    assert context is not None
    assert context.fence.run_id == created.run_id
    return created, context


# 写入四阶段审计前缀；等待/完成提交都要求先有 requested/policy/started。
async def write_audit_prefix(
    coordinator: SqlAlchemyAgentCommitCoordinator,
    context: ExecutionContext,
    fixture: PlanFixture,
    *,
    through: int = 3,
) -> None:
    now = datetime.now(UTC)
    request = GovernanceRunRequest(
        run_id=context.fence.segment_id,
        kind=GovernanceRunKind.INTERACTIVE_PLANNING,
        symbol=fixture.request.profile.product.symbol,
        requested_at=now,
    )
    run = HarnessAuditRun(
        run_id=request.run_id,
        run_kind=request.kind,
        policy_version=INTERACTIVE_PLANNING_POLICY.version,
        policy_sha256=policy_sha256(INTERACTIVE_PLANNING_POLICY),
        symbol=request.symbol,
        requested_at=request.requested_at,
        initiator_kind=HarnessInitiatorKind.MANUAL_API,
        request_sha256=request_sha256(request, INTERACTIVE_PLANNING_POLICY.version),
    )
    await coordinator.create_requested_run(
        context.fence,
        run,
        HarnessAuditEvent(
            run_id=run.run_id,
            sequence=0,
            kind=HarnessAuditEventKind.REQUESTED,
            occurred_at=now,
            duration_ms=0,
            error_code=None,
            details=HarnessEventDetails(workflow_kind=GovernanceRunKind.INTERACTIVE_PLANNING),
        ),
    )
    if through < 2:
        return
    await coordinator.append_policy_evaluation(
        context.fence,
        HarnessEvaluation(
            run_id=run.run_id,
            sequence=0,
            evaluator_name="policy_allowlist",
            evaluator_version="1",
            decision=HarnessEvaluationDecision.PASSED,
            reason_code=None,
            evaluated_at=now,
            details=HarnessEvaluationDetails(
                declared_capability_count=len(INTERACTIVE_PLANNING_POLICY.allowed_capabilities),
                allowed_capability_count=len(INTERACTIVE_PLANNING_POLICY.allowed_capabilities),
            ),
        ),
        HarnessAuditEvent(
            run_id=run.run_id,
            sequence=1,
            kind=HarnessAuditEventKind.POLICY_AUTHORIZED,
            occurred_at=now,
            duration_ms=0,
            error_code=None,
            details=HarnessEventDetails(
                allowed_capability_count=len(INTERACTIVE_PLANNING_POLICY.allowed_capabilities)
            ),
        ),
    )
    if through < 3:
        return
    await coordinator.append_started_event(
        context.fence,
        HarnessAuditEvent(
            run_id=run.run_id,
            sequence=2,
            kind=HarnessAuditEventKind.WORKFLOW_STARTED,
            occurred_at=now,
            duration_ms=0,
            error_code=None,
            details=HarnessEventDetails(workflow_kind=GovernanceRunKind.INTERACTIVE_PLANNING),
        ),
    )
