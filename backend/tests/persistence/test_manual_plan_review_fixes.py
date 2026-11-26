# 复现并回归 T13 正式审查的版本绑定、审计失败、旧政策、迟到反馈和占用依据隔离问题。
# 只使用合成计划/资料和真实测试 PostgreSQL；不访问模型、私有账户或交易执行。
from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError

from app.agent_runs.contracts import RunStatus
from app.agent_runs.decisions import ControlAction
from app.agent_runs.interactions import (
    InteractionDecision,
    InteractionDraft,
    InteractionResponse,
    InteractionStatus,
)
from app.agent_runs.segments import (
    CompletionDecisionKind,
    ExecutionContext,
    PlanAdoptionProposal,
    SegmentOutcome,
    SegmentOutcomeKind,
)
from app.infrastructure.persistence.agent_commit_coordinator import (
    SqlAlchemyAgentCommitCoordinator,
)
from app.infrastructure.persistence.agent_interaction_repository import (
    SqlAlchemyAgentInteractionRepository,
)
from app.infrastructure.persistence.agent_run_repository import SqlAlchemyAgentRunRepository
from app.infrastructure.persistence.manual_plan_repository import (
    SqlAlchemyManualPlanRepository,
)
from app.infrastructure.persistence.models.agent_runs import AgentRunRecord
from app.infrastructure.persistence.models.manual_plans import (
    ManualPlanCheckRecord,
    ManualPlanCommitmentRecord,
    ManualPlanCommitmentResolutionRecord,
)
from app.infrastructure.persistence.planning_input_repository import (
    SqlAlchemyPlanningInputRepository,
)
from app.shared.agent_types import ArtifactRef, ProductKey
from app.trade_planning.checklist import build_manual_checklist
from app.trade_planning.commitments import (
    CommitmentResolution,
    CommitmentResolutionKind,
)
from app.trade_planning.contracts import PlanCommitmentState, PlanReadiness
from app.trade_planning.feedback import ExecutionFeedback
from app.trade_planning.input_service import PlanningInputService
from app.trade_planning.inputs import PlanningProfileDraft, PlanningRiskPolicyDraft
from app.trade_planning.ports import ManualPlanConflictError, ManualPlanStorageError
from app.trade_planning.sizing import calculate_size
from tests.conftest import MigratedDatabase
from tests.persistence.manual_plan_support import (
    SQL_NOW as NOW,
)
from tests.persistence.manual_plan_support import (
    PlanFixture,
    build_fixture,
    enqueue_and_claim,
    run_input,
    seed_planning_rows,
    write_audit_prefix,
)
from tests.persistence.manual_plan_support import (
    build_sql_request as build_request,
)


def _coordinator(database: MigratedDatabase) -> SqlAlchemyAgentCommitCoordinator:
    return SqlAlchemyAgentCommitCoordinator(
        database.session_factory,
        clock=lambda: datetime.now(UTC),
    )


def _plans(database: MigratedDatabase) -> SqlAlchemyManualPlanRepository:
    return SqlAlchemyManualPlanRepository(database.session_factory, clock=lambda: NOW)


async def _error_code(database: MigratedDatabase, run_id: UUID) -> str | None:
    async with database.session_factory() as session:
        return await session.scalar(
            select(AgentRunRecord.error_code).where(AgentRunRecord.id == run_id)
        )


async def _stage(
    database: MigratedDatabase,
    context: ExecutionContext,
    fixture: PlanFixture,
) -> ArtifactRef:
    return await _plans(database).stage(
        context.fence,
        fixture.plan,
        fixture.checklist,
        fixture.checks,
    )


async def _prepare_pending(
    database: MigratedDatabase,
    coordinator: SqlAlchemyAgentCommitCoordinator,
    run_id: UUID,
    context: ExecutionContext,
    fixture: PlanFixture,
    plan_ref: ArtifactRef,
) -> UUID:
    interactions = SqlAlchemyAgentInteractionRepository(database.session_factory)
    interaction = await interactions.prepare(
        context.fence,
        InteractionDraft(
            request_id=uuid4(),
            action=ControlAction.ADOPT_MANUAL_PLAN,
            material_hash=fixture.plan.material_hash,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            material_refs=(plan_ref,),
            safe_reason="plan_ready",
        ),
    )
    await write_audit_prefix(coordinator, context, fixture)
    decision = await coordinator.commit(
        context.fence,
        SegmentOutcome(
            kind=SegmentOutcomeKind.WAIT_APPROVAL,
            preparing_interaction_id=interaction.interaction_id,
        ),
    )
    assert decision.kind is CompletionDecisionKind.COMMITTED
    pending = await interactions.list_interactions(context.fence.workspace_id, run_id)
    assert pending[-1].status is InteractionStatus.PENDING
    return interaction.interaction_id


async def _approve(
    database: MigratedDatabase,
    workspace_id: UUID,
    run_id: UUID,
    interaction_id: UUID,
) -> None:
    interactions = SqlAlchemyAgentInteractionRepository(database.session_factory)
    pending = await interactions.list_interactions(workspace_id, run_id)
    item = next(item for item in pending if item.interaction_id == interaction_id)
    receipt = await interactions.respond(
        workspace_id,
        run_id,
        InteractionResponse(
            request_id=uuid4(),
            interaction_id=interaction_id,
            expected_state_version=item.state_version,
            reviewed_payload_hash=item.material_hash,
            decision=InteractionDecision.APPROVE,
        ),
    )
    assert receipt.receipt_state == "recorded"


def _proposal(
    fixture: PlanFixture,
    plan_ref: ArtifactRef,
    interaction_id: UUID,
) -> PlanAdoptionProposal:
    return PlanAdoptionProposal(
        plan_ref=plan_ref,
        interaction_id=interaction_id,
        material_hash=fixture.plan.material_hash,
        pool_id=fixture.plan.pool_id,
        pool_generation=fixture.plan.pool_generation,
    )


def _feedback(
    plan_ref: ArtifactRef,
    *,
    executed: bool | None = True,
    entry_quantity: Decimal | None = Decimal("1"),
    entry_price: Decimal | None = Decimal("100"),
    entry_fee: Decimal | None = Decimal("0.1"),
    exit_quantity: Decimal | None = Decimal("1"),
    exit_price: Decimal | None = Decimal("110"),
    exit_fee: Decimal | None = Decimal("0.1"),
    expected_generation: int = 1,
    entry_at: datetime | None = None,
    exit_at: datetime | None = None,
    trade_ref: str | None = None,
    omit_exit_at: bool | None = False,
) -> ExecutionFeedback:
    return ExecutionFeedback(
        request_id=uuid4(),
        plan_ref=plan_ref,
        expected_pool_generation=expected_generation,
        executed=executed,
        entry_quantity=entry_quantity,
        entry_price=entry_price,
        entry_fee=entry_fee,
        exit_quantity=exit_quantity,
        exit_price=exit_price,
        exit_fee=exit_fee,
        funding_fee=Decimal("0.05"),
        other_fee=Decimal("0.05"),
        trade_ref=trade_ref,
        entry_at=((NOW if entry_at is None else entry_at) if executed is True else None),
        exit_at=(
            None
            if omit_exit_at
            else (
                (NOW + timedelta(hours=1) if exit_at is None else exit_at)
                if executed is True
                else None
            )
        ),
        deviations=(),
    )


async def _adopt_plan(
    database: MigratedDatabase,
    workspace: UUID,
    fixture: PlanFixture,
    *,
    seed: bool = True,
) -> tuple[UUID, ArtifactRef, PlanFixture]:
    factory = database.session_factory
    if seed:
        async with factory() as session, session.begin():
            await seed_planning_rows(session, workspace_id=workspace, fixture=fixture)
    runs = SqlAlchemyAgentRunRepository(factory)
    coordinator = _coordinator(database)
    created, context = await enqueue_and_claim(runs, coordinator, workspace, fixture)
    plan_ref = await _stage(database, context, fixture)
    interaction_id = await _prepare_pending(
        database, coordinator, created.run_id, context, fixture, plan_ref
    )
    await _approve(database, workspace, created.run_id, interaction_id)
    resumed = await coordinator.claim(uuid4())
    assert resumed is not None and resumed.fence.run_id == created.run_id
    await write_audit_prefix(coordinator, resumed, fixture)
    decision = await coordinator.commit(
        resumed.fence,
        SegmentOutcome(
            kind=SegmentOutcomeKind.COMPLETED,
            artifact_refs=(plan_ref,),
            plan_proposal=_proposal(fixture, plan_ref, interaction_id),
        ),
    )
    assert decision.kind is CompletionDecisionKind.COMMITTED
    return created.run_id, plan_ref, fixture


@pytest.mark.asyncio
async def test_approval_binds_exact_plan_version_not_only_semantic_hash(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    fixture = build_fixture()
    async with factory() as session, session.begin():
        await seed_planning_rows(session, workspace_id=workspace, fixture=fixture)
    runs = SqlAlchemyAgentRunRepository(factory)
    coordinator = _coordinator(migrated_database)
    created, context = await enqueue_and_claim(runs, coordinator, workspace, fixture)
    approved_ref = await _stage(migrated_database, context, fixture)
    interaction_id = await _prepare_pending(
        migrated_database, coordinator, created.run_id, context, fixture, approved_ref
    )
    await _approve(migrated_database, workspace, created.run_id, interaction_id)
    resumed = await coordinator.claim(uuid4())
    assert resumed is not None
    await write_audit_prefix(coordinator, resumed, fixture)

    modified_checks = tuple(
        check.model_copy(update={"expires_at": check.expires_at + timedelta(seconds=30)})
        if check.name == "quote_current" and check.expires_at is not None
        else check
        for check in fixture.checks
    )
    modified_checklist = build_manual_checklist(
        fixture.request, calculate_size(fixture.request), modified_checks
    )
    unreviewed_ref = await _stage(
        migrated_database,
        resumed,
        PlanFixture(
            request=fixture.request,
            plan=fixture.plan,
            checklist=modified_checklist,
            checks=modified_checks,
        ),
    )
    assert unreviewed_ref != approved_ref

    decision = await coordinator.commit(
        resumed.fence,
        SegmentOutcome(
            kind=SegmentOutcomeKind.COMPLETED,
            artifact_refs=(unreviewed_ref,),
            plan_proposal=_proposal(fixture, unreviewed_ref, interaction_id),
        ),
    )

    assert decision.kind is CompletionDecisionKind.COMMITTED
    saved = await runs.get(workspace, created.run_id)
    assert saved is not None and saved.status is RunStatus.DEGRADED
    assert await _error_code(migrated_database, created.run_id) == "plan_version_not_approved"
    view = await _plans(migrated_database).read(workspace, fixture.plan.plan_id)
    assert view is not None and view.adoption is None and view.commitment is None


@pytest.mark.asyncio
async def test_missing_terminal_audit_prefix_does_not_commit_adoption(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    fixture = build_fixture()
    async with factory() as session, session.begin():
        await seed_planning_rows(session, workspace_id=workspace, fixture=fixture)
    runs = SqlAlchemyAgentRunRepository(factory)
    coordinator = _coordinator(migrated_database)
    created, context = await enqueue_and_claim(runs, coordinator, workspace, fixture)
    plan_ref = await _stage(migrated_database, context, fixture)
    interaction_id = await _prepare_pending(
        migrated_database, coordinator, created.run_id, context, fixture, plan_ref
    )
    await _approve(migrated_database, workspace, created.run_id, interaction_id)
    resumed = await coordinator.claim(uuid4())
    assert resumed is not None

    decision = await coordinator.commit(
        resumed.fence,
        SegmentOutcome(
            kind=SegmentOutcomeKind.COMPLETED,
            artifact_refs=(plan_ref,),
            plan_proposal=_proposal(fixture, plan_ref, interaction_id),
        ),
    )

    assert decision.kind is CompletionDecisionKind.COMMITTED
    saved = await runs.get(workspace, created.run_id)
    assert saved is not None and saved.status is RunStatus.FAILED
    assert await _error_code(migrated_database, created.run_id) == "audit_prefix_missing"
    view = await _plans(migrated_database).read(workspace, fixture.plan.plan_id)
    assert view is not None
    assert view.adoption is None and view.commitment is None
    assert view.readiness is not PlanReadiness.READY_FOR_MANUAL_EXECUTION


@pytest.mark.asyncio
async def test_stale_policy_with_current_generation_cannot_adopt(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    base = build_fixture()
    async with factory() as session, session.begin():
        await seed_planning_rows(session, workspace_id=workspace, fixture=base)
    inputs = SqlAlchemyPlanningInputRepository(factory, clock=lambda: NOW)
    await PlanningInputService(inputs, clock=lambda: NOW).create_policy(
        workspace,
        PlanningRiskPolicyDraft.model_validate(
            base.request.policy.model_dump(
                mode="json",
                by_alias=False,
                exclude={"ref", "pool_id", "pool_generation", "declared_at", "source"},
            )
            | {"max_quantity": "0.1"}
        ),
        request_id=uuid4(),
        expected_generation=base.plan.pool_generation,
    )
    stale_fixture = build_fixture(request=build_request(refs_generation=2))
    runs = SqlAlchemyAgentRunRepository(factory)
    coordinator = _coordinator(migrated_database)
    created, context = await enqueue_and_claim(runs, coordinator, workspace, stale_fixture)
    plan_ref = await _stage(migrated_database, context, stale_fixture)
    interaction_id = await _prepare_pending(
        migrated_database, coordinator, created.run_id, context, stale_fixture, plan_ref
    )
    await _approve(migrated_database, workspace, created.run_id, interaction_id)
    resumed = await coordinator.claim(uuid4())
    assert resumed is not None
    await write_audit_prefix(coordinator, resumed, stale_fixture)

    decision = await coordinator.commit(
        resumed.fence,
        SegmentOutcome(
            kind=SegmentOutcomeKind.COMPLETED,
            artifact_refs=(plan_ref,),
            plan_proposal=_proposal(stale_fixture, plan_ref, interaction_id),
        ),
    )

    assert decision.kind is CompletionDecisionKind.COMMITTED
    saved = await runs.get(workspace, created.run_id)
    assert saved is not None and saved.status is RunStatus.DEGRADED
    assert await _error_code(migrated_database, created.run_id) == "plan_revalidation_required"
    view = await _plans(migrated_database).read(workspace, stale_fixture.plan.plan_id)
    assert view is not None and view.adoption is None
    assert view.readiness is PlanReadiness.NEEDS_REVALIDATION


@pytest.mark.asyncio
async def test_adoption_sql_rejects_cross_product_run_revision(
    migrated_database: MigratedDatabase,
) -> None:
    # 模拟旧版本已持久化的同策略、跨产品 AP-01：任务运行 ETH，但待办材料指向 BTC
    # 计划。即使上层恢复检查缺失，最终采纳 SQL 也必须拒绝，不得写入采纳或占用。
    factory = migrated_database.session_factory
    workspace = uuid4()
    fixture = build_fixture()
    async with factory() as session, session.begin():
        await seed_planning_rows(session, workspace_id=workspace, fixture=fixture)
    runs = SqlAlchemyAgentRunRepository(factory)
    coordinator = _coordinator(migrated_database)
    eth = ProductKey(
        venue="binance_usdm",
        symbol="ETHUSDT",
        settlement="USDT",
        kind="linear_perpetual",
    )
    created = await runs.enqueue(
        workspace,
        run_input(fixture).model_copy(update={"product": eth}),
    )
    context = await coordinator.claim(uuid4())
    assert context is not None and context.fence.run_id == created.run_id
    plan_ref = await _stage(migrated_database, context, fixture)
    interaction_id = await _prepare_pending(
        migrated_database,
        coordinator,
        created.run_id,
        context,
        fixture,
        plan_ref,
    )
    await _approve(migrated_database, workspace, created.run_id, interaction_id)
    resumed = await coordinator.claim(uuid4())
    assert resumed is not None
    await write_audit_prefix(coordinator, resumed, fixture)

    decision = await coordinator.commit(
        resumed.fence,
        SegmentOutcome(
            kind=SegmentOutcomeKind.COMPLETED,
            artifact_refs=(plan_ref,),
            plan_proposal=_proposal(fixture, plan_ref, interaction_id),
        ),
    )

    assert decision.kind is CompletionDecisionKind.COMMITTED
    saved = await runs.get(workspace, created.run_id)
    assert await _error_code(migrated_database, created.run_id) == "plan_product_mismatch"
    assert saved is not None and saved.status is RunStatus.DEGRADED
    view = await _plans(migrated_database).read(workspace, fixture.plan.plan_id)
    assert view is not None
    assert view.adoption is None and view.commitment is None
    assert view.readiness is not PlanReadiness.READY_FOR_MANUAL_EXECUTION


@pytest.mark.asyncio
async def test_late_executed_feedback_reoccupies_released_slot(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="先前声明未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    released = await repository.read(workspace, fixture.plan.plan_id)
    assert released is not None and released.commitment is not None
    assert released.commitment.state is PlanCommitmentState.RELEASED_UNEXECUTED

    receipt = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
        ),
    )

    assert receipt.remaining_risk_retained is True
    assert receipt.net_profit is None
    view = await repository.read(workspace, fixture.plan.plan_id)
    assert view is not None and view.commitment is not None
    assert view.commitment.state is PlanCommitmentState.UNRESOLVED
    assert view.readiness is PlanReadiness.EXPIRED


@pytest.mark.asyncio
async def test_commitment_cannot_reference_another_plans_resolution(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    _, plan_a_ref, fixture_a = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="计划 A 未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    async with factory() as session:
        resolution_a = await session.scalar(
            select(ManualPlanCommitmentResolutionRecord).where(
                ManualPlanCommitmentResolutionRecord.plan_id == fixture_a.plan.plan_id
            )
        )
    assert resolution_a is not None
    fixture_b = build_fixture(request=build_request(refs_generation=2))
    await _adopt_plan(migrated_database, workspace, fixture_b, seed=False)

    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanCommitmentRecord)
                .where(ManualPlanCommitmentRecord.plan_id == fixture_b.plan.plan_id)
                .values(
                    state="released_unexecuted",
                    resolved_at=NOW,
                    resolution_id=resolution_a.id,
                )
            )


@pytest.mark.asyncio
async def test_stage_rejects_changed_plan_body_for_same_plan_id(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    fixture = build_fixture()
    async with factory() as session, session.begin():
        await seed_planning_rows(session, workspace_id=workspace, fixture=fixture)
    runs = SqlAlchemyAgentRunRepository(factory)
    coordinator = _coordinator(migrated_database)
    _, context = await enqueue_and_claim(runs, coordinator, workspace, fixture)
    await _stage(migrated_database, context, fixture)
    altered = PlanFixture(
        request=fixture.request,
        plan=fixture.plan.model_copy(update={"quantity": Decimal("2.9")}),
        checklist=fixture.checklist.model_copy(update={"quantity": Decimal("2.9")}),
        checks=fixture.checks,
    )

    with pytest.raises(ManualPlanConflictError) as error:
        await _stage(migrated_database, context, altered)
    assert error.value.code == "manual_plan_body_immutable"


@pytest.mark.asyncio
async def test_concurrent_same_feedback_returns_first_receipt(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    feedback = _feedback(plan_ref)

    first, second = await asyncio.gather(
        repository.record_feedback(workspace, feedback),
        repository.record_feedback(workspace, feedback),
    )

    assert first.feedback_id == second.feedback_id
    assert first.pool_generation == second.pool_generation == 2


@pytest.mark.asyncio
async def test_concurrent_same_resolution_returns_first_receipt(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    resolution = CommitmentResolution(
        request_id=uuid4(),
        plan_ref=plan_ref,
        expected_pool_generation=1,
        kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
        user_statement="并发声明未执行且无挂单",
        reported_unexecuted=True,
        reported_no_open_orders=True,
        checked_exchange_state=True,
    )

    first, second = await asyncio.gather(
        repository.resolve_commitment(workspace, resolution),
        repository.resolve_commitment(workspace, resolution),
    )

    assert first.commitment_id == second.commitment_id
    assert first.pool_generation == second.pool_generation == 2


@pytest.mark.asyncio
async def test_complete_execution_can_close_occupancy_with_auditable_feedback(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    feedback_receipt = await repository.record_feedback(
        workspace,
        _feedback(plan_ref, expected_generation=1),
    )
    assert feedback_receipt.net_profit is not None
    assert feedback_receipt.remaining_risk_retained is False

    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=2,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="已在交易所确认完整平仓且无相关挂单",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=feedback_receipt.feedback_id,
        ),
    )

    assert receipt.state is PlanCommitmentState.RESOLVED_AFTER_EXECUTION
    assert receipt.pool_generation == 3
    old_view = await repository.read(workspace, fixture.plan.plan_id)
    assert old_view is not None and old_view.commitment is not None
    assert old_view.commitment.state is PlanCommitmentState.RESOLVED_AFTER_EXECUTION
    assert old_view.readiness is PlanReadiness.EXPIRED

    next_fixture = build_fixture(request=build_request(refs_generation=3))
    await _adopt_plan(migrated_database, workspace, next_fixture, seed=False)
    next_view = await repository.read(workspace, next_fixture.plan.plan_id)
    assert next_view is not None and next_view.commitment is not None
    assert next_view.commitment.state is PlanCommitmentState.ACTIVE


@pytest.mark.asyncio
async def test_closed_occupancy_rejects_partial_feedback(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    feedback_receipt = await repository.record_feedback(
        workspace,
        _feedback(plan_ref, expected_generation=1, exit_quantity=Decimal("0.4")),
    )
    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_ref,
                expected_pool_generation=2,
                kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
                user_statement="部分成交不能作为完整平仓",
                reported_fully_closed=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
                execution_feedback_id=feedback_receipt.feedback_id,
            ),
        )
    assert error.value.code == "plan_closed_feedback_incomplete"


@pytest.mark.asyncio
async def test_resolved_commitment_requires_resolution_reference(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    _, _, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())

    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanCommitmentRecord)
                .where(ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id)
                .values(state="released_unexecuted", resolved_at=NOW)
            )


@pytest.mark.asyncio
async def test_read_rejects_extra_check_rows_not_present_in_document(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    async with factory() as session, session.begin():
        first = await session.scalar(
            select(ManualPlanCheckRecord)
            .where(ManualPlanCheckRecord.plan_version_id == plan_ref.artifact_id)
            .limit(1)
        )
        assert first is not None
        session.add(
            ManualPlanCheckRecord(
                plan_version_id=plan_ref.artifact_id,
                name="unexpected_check",
                required=first.required,
                status=first.status,
                basis=first.basis,
                source=first.source,
                time=first.time,
                material_hash=first.material_hash,
                expires_at=first.expires_at,
                reason_code=first.reason_code,
            )
        )

    with pytest.raises(ManualPlanStorageError):
        await _plans(migrated_database).read(workspace, fixture.plan.plan_id)


@pytest.mark.asyncio
async def test_stage_rejects_changed_checklist_stop_loss(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    fixture = build_fixture()
    async with factory() as session, session.begin():
        await seed_planning_rows(session, workspace_id=workspace, fixture=fixture)
    runs = SqlAlchemyAgentRunRepository(factory)
    coordinator = _coordinator(migrated_database)
    _, context = await enqueue_and_claim(runs, coordinator, workspace, fixture)
    await _stage(migrated_database, context, fixture)
    altered = PlanFixture(
        request=fixture.request,
        plan=fixture.plan,
        checklist=fixture.checklist.model_copy(update={"stop_loss": Decimal("1")}),
        checks=fixture.checks,
    )

    with pytest.raises(ManualPlanConflictError) as error:
        await _stage(migrated_database, context, altered)
    assert error.value.code == "manual_plan_integrity_violation"


@pytest.mark.asyncio
async def test_closed_resolution_rejects_older_complete_feedback_after_partial(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    complete = await repository.record_feedback(
        workspace, _feedback(plan_ref, expected_generation=1)
    )
    await repository.record_feedback(
        workspace,
        _feedback(plan_ref, expected_generation=2, exit_quantity=Decimal("0.4")),
    )

    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_ref,
                expected_pool_generation=3,
                kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
                user_statement="旧完整反馈不能覆盖后续部分成交",
                reported_fully_closed=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
                execution_feedback_id=complete.feedback_id,
            ),
        )
    assert error.value.code == "plan_closed_feedback_incomplete"


@pytest.mark.asyncio
async def test_partial_feedback_after_closed_reoccupies_empty_slot(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    complete = await repository.record_feedback(
        workspace, _feedback(plan_ref, expected_generation=1)
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=2,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="完整平仓且无挂单",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
        ),
    )

    receipt = await repository.record_feedback(
        workspace,
        _feedback(plan_ref, expected_generation=3, exit_quantity=Decimal("0.4")),
    )

    assert receipt.remaining_risk_retained is True
    view = await repository.read(workspace, fixture.plan.plan_id)
    assert view is not None and view.commitment is not None
    assert view.commitment.state is PlanCommitmentState.UNRESOLVED
    assert view.readiness is PlanReadiness.EXPIRED


@pytest.mark.asyncio
async def test_late_feedback_blocks_other_occupied_plan(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_a_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    fixture_b = build_fixture(request=build_request(refs_generation=2))
    await _adopt_plan(migrated_database, workspace, fixture_b, seed=False)

    receipt = await repository.record_feedback(
        workspace,
        _feedback(plan_a_ref, expected_generation=2, exit_quantity=Decimal("0.4")),
    )

    assert receipt.remaining_risk_retained is True
    view_b = await repository.read(workspace, fixture_b.plan.plan_id)
    assert view_b is not None and view_b.commitment is not None
    assert view_b.commitment.state is PlanCommitmentState.UNRESOLVED
    assert view_b.readiness is PlanReadiness.EXPIRED


@pytest.mark.asyncio
async def test_terminal_insert_with_null_resolution_kind_is_rejected(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    _, plan_a_ref, fixture_a = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    async with factory() as session:
        resolution_a = await session.scalar(
            select(ManualPlanCommitmentResolutionRecord).where(
                ManualPlanCommitmentResolutionRecord.plan_id == fixture_a.plan.plan_id
            )
        )
    assert resolution_a is not None
    fixture_c = build_fixture(request=build_request(refs_generation=2))
    runs = SqlAlchemyAgentRunRepository(factory)
    coordinator = _coordinator(migrated_database)
    _, context = await enqueue_and_claim(runs, coordinator, workspace, fixture_c)
    plan_c_ref = await _stage(migrated_database, context, fixture_c)

    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            session.add(
                ManualPlanCommitmentRecord(
                    id=uuid4(),
                    workspace_id=workspace,
                    pool_id=fixture_c.plan.pool_id,
                    plan_id=fixture_c.plan.plan_id,
                    plan_version_id=plan_c_ref.artifact_id,
                    pool_generation=fixture_c.plan.pool_generation,
                    state="released_unexecuted",
                    basis="user_declared_unexecuted",
                    created_at=NOW,
                    updated_at=NOW,
                    resolved_at=NOW,
                    resolution_id=resolution_a.id,
                    resolution_kind=None,
                )
            )


@pytest.mark.asyncio
async def test_commitment_cannot_reference_another_plans_resolution_with_kind(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    _, plan_a_ref, fixture_a = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="计划 A 未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    async with factory() as session:
        resolution_a = await session.scalar(
            select(ManualPlanCommitmentResolutionRecord).where(
                ManualPlanCommitmentResolutionRecord.plan_id == fixture_a.plan.plan_id
            )
        )
    assert resolution_a is not None
    fixture_b = build_fixture(request=build_request(refs_generation=2))
    await _adopt_plan(migrated_database, workspace, fixture_b, seed=False)

    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanCommitmentRecord)
                .where(ManualPlanCommitmentRecord.plan_id == fixture_b.plan.plan_id)
                .values(
                    state="released_unexecuted",
                    resolved_at=NOW,
                    resolution_id=resolution_a.id,
                    resolution_kind="unexecuted_no_orders",
                )
            )


@pytest.mark.asyncio
async def test_first_stage_rejects_checklist_plan_price_mismatch(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    fixture = build_fixture()
    async with factory() as session, session.begin():
        await seed_planning_rows(session, workspace_id=workspace, fixture=fixture)
    runs = SqlAlchemyAgentRunRepository(factory)
    coordinator = _coordinator(migrated_database)
    _, context = await enqueue_and_claim(runs, coordinator, workspace, fixture)
    altered = PlanFixture(
        request=fixture.request,
        plan=fixture.plan,
        checklist=fixture.checklist.model_copy(update={"stop_loss": Decimal("1")}),
        checks=fixture.checks,
    )

    with pytest.raises(ManualPlanConflictError) as error:
        await _stage(migrated_database, context, altered)
    assert error.value.code == "manual_plan_integrity_violation"


@pytest.mark.asyncio
async def test_unreconciled_risk_survives_other_plan_release_until_closed(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_a_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    fixture_b = build_fixture(request=build_request(refs_generation=2))
    _, plan_b_ref, _ = await _adopt_plan(migrated_database, workspace, fixture_b, seed=False)
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_a_ref,
            expected_generation=2,
            exit_quantity=Decimal("0.4"),
            trade_ref="trade-a",
        ),
    )

    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_b_ref,
                expected_pool_generation=3,
                kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
                user_statement="B 未执行且无挂单",
                reported_unexecuted=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
            ),
        )
    assert error.value.code == "plan_risk_unreconciled"

    complete = await repository.record_feedback(
        workspace,
        _feedback(plan_a_ref, expected_generation=3, trade_ref="trade-a"),
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=4,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="A 已完整平仓且无挂单",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
        ),
    )
    released_b = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_b_ref,
            expected_pool_generation=5,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 风险已闭环，B 未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    assert released_b.pool_generation == 6

    fixture_c = build_fixture(request=build_request(refs_generation=6))
    await _adopt_plan(migrated_database, workspace, fixture_c, seed=False)
    view_c = await repository.read(workspace, fixture_c.plan.plan_id)
    assert view_c is not None and view_c.commitment is not None
    assert view_c.commitment.state is PlanCommitmentState.ACTIVE


@pytest.mark.asyncio
async def test_release_checks_all_historical_risk_holds(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_a_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    fixture_c = build_fixture(request=build_request(refs_generation=2))
    _, plan_c_ref, _ = await _adopt_plan(migrated_database, workspace, fixture_c, seed=False)
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_c_ref,
            expected_pool_generation=2,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="C 未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    fixture_b = build_fixture(request=build_request(refs_generation=3))
    _, plan_b_ref, _ = await _adopt_plan(migrated_database, workspace, fixture_b, seed=False)
    await repository.record_feedback(
        workspace,
        _feedback(plan_a_ref, expected_generation=3, exit_quantity=Decimal("0.4")),
    )

    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_b_ref,
                expected_pool_generation=4,
                kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
                user_statement="B 未执行且无挂单",
                reported_unexecuted=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
            ),
        )
    assert error.value.code == "plan_risk_unreconciled"


@pytest.mark.asyncio
async def test_complete_feedback_does_not_clear_uncoordinated_risk(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_a_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    fixture_b = build_fixture(request=build_request(refs_generation=2))
    _, plan_b_ref, _ = await _adopt_plan(migrated_database, workspace, fixture_b, seed=False)
    await repository.record_feedback(
        workspace,
        _feedback(plan_a_ref, expected_generation=2, exit_quantity=Decimal("0.4")),
    )
    await repository.record_feedback(workspace, _feedback(plan_a_ref, expected_generation=3))

    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_b_ref,
                expected_pool_generation=4,
                kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
                user_statement="B 未执行且无挂单",
                reported_unexecuted=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
            ),
        )
    assert error.value.code == "plan_risk_unreconciled"


@pytest.mark.asyncio
async def test_first_stage_rejects_missing_protective_stop_step(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    fixture = build_fixture()
    async with factory() as session, session.begin():
        await seed_planning_rows(session, workspace_id=workspace, fixture=fixture)
    runs = SqlAlchemyAgentRunRepository(factory)
    coordinator = _coordinator(migrated_database)
    _, context = await enqueue_and_claim(runs, coordinator, workspace, fixture)
    items = tuple(
        item for item in fixture.checklist.items if item.code != "place_protective_stop_manually"
    )
    altered = PlanFixture(
        request=fixture.request,
        plan=fixture.plan,
        checklist=fixture.checklist.model_copy(update={"items": items}),
        checks=fixture.checks,
    )

    with pytest.raises(ManualPlanConflictError) as error:
        await _stage(migrated_database, context, altered)
    assert error.value.code == "manual_plan_integrity_violation"


@pytest.mark.asyncio
async def test_duplicate_closed_resolution_does_not_advance_generation(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_a_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    complete = await repository.record_feedback(
        workspace, _feedback(plan_a_ref, expected_generation=1)
    )
    resolution = CommitmentResolution(
        request_id=uuid4(),
        plan_ref=plan_a_ref,
        expected_pool_generation=2,
        kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
        user_statement="A 完整平仓且无挂单",
        reported_fully_closed=True,
        reported_no_open_orders=True,
        checked_exchange_state=True,
        execution_feedback_id=complete.feedback_id,
    )
    await repository.resolve_commitment(workspace, resolution)
    duplicate = resolution.model_copy(update={"request_id": uuid4(), "expected_pool_generation": 3})

    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(workspace, duplicate)
    assert error.value.code == "plan_commitment_resolved"


@pytest.mark.asyncio
async def test_released_commitment_cannot_reopen_without_risk_hold(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )

    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanCommitmentRecord)
                .where(ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id)
                .values(
                    state="unresolved",
                    resolved_at=None,
                    resolution_id=None,
                    resolution_kind=None,
                    risk_hold=False,
                )
            )


@pytest.mark.asyncio
async def test_multiple_risk_holds_carry_one_by_one_without_double_counting(
    migrated_database: MigratedDatabase,
) -> None:
    from tests.trade_planning.planning_fixtures import (
        cost_defaults,
        margin_defaults,
        profile_defaults,
    )

    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_a_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    fixture_b = build_fixture(request=build_request(refs_generation=2))
    _, plan_b_ref, _ = await _adopt_plan(migrated_database, workspace, fixture_b, seed=False)
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_b_ref,
            expected_pool_generation=2,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="B 未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    fixture_c = build_fixture(request=build_request(refs_generation=3))
    await _adopt_plan(migrated_database, workspace, fixture_c, seed=False)
    await repository.record_feedback(
        workspace,
        _feedback(plan_a_ref, expected_generation=3, exit_quantity=Decimal("0.4")),
    )
    await repository.record_feedback(
        workspace,
        _feedback(plan_b_ref, expected_generation=4, exit_quantity=Decimal("0.4")),
    )

    payload = profile_defaults(NOW)
    payload.update(
        {
            "existing_position_notional": "200",
            "existing_position_margin": "100",
            "existing_position_risk": "5",
        }
    )
    payload["costs"] = cost_defaults(NOW)
    payload["margin_evidence"] = margin_defaults(NOW)
    profile = await PlanningInputService(
        SqlAlchemyPlanningInputRepository(
            migrated_database.session_factory,
            clock=lambda: NOW,
        ),
        clock=lambda: NOW,
    ).create_profile(
        workspace,
        PlanningProfileDraft.model_validate(payload),
        request_id=uuid4(),
        expected_generation=5,
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=6,
            kind=CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE,
            user_statement="200 名义占用承接 A",
            new_profile_ref=profile.ref,
        ),
    )

    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_b_ref,
                expected_pool_generation=7,
                kind=CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE,
                user_statement="同一 200 名义占用不能再次承接 B",
                new_profile_ref=profile.ref,
            ),
        )
    assert error.value.code == "plan_carryover_incomplete"


@pytest.mark.asyncio
async def test_adoption_rejects_pool_risk_hold_until_a_reconciled(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_a_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    fixture_b = build_fixture(request=build_request(refs_generation=2))
    _, plan_b_ref, _ = await _adopt_plan(migrated_database, workspace, fixture_b, seed=False)
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_a_ref,
            expected_generation=2,
            exit_quantity=Decimal("0.4"),
            trade_ref="trade-a",
        ),
    )
    b_complete = await repository.record_feedback(
        workspace, _feedback(plan_b_ref, expected_generation=3)
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_b_ref,
            expected_pool_generation=4,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="B 完整平仓且无挂单",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=b_complete.feedback_id,
        ),
    )
    fixture_c = build_fixture(request=build_request(refs_generation=5))
    await _adopt_plan(migrated_database, workspace, fixture_c, seed=False)
    view_c = await repository.read(workspace, fixture_c.plan.plan_id)
    assert view_c is not None and view_c.adoption is None
    assert view_c.readiness is not PlanReadiness.READY_FOR_MANUAL_EXECUTION

    a_complete = await repository.record_feedback(
        workspace,
        _feedback(plan_a_ref, expected_generation=5, trade_ref="trade-a"),
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=6,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="A 完整平仓且无挂单",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=a_complete.feedback_id,
        ),
    )
    fixture_d = build_fixture(request=build_request(refs_generation=7))
    await _adopt_plan(migrated_database, workspace, fixture_d, seed=False)
    view_d = await repository.read(workspace, fixture_d.plan.plan_id)
    assert view_d is not None and view_d.adoption is not None
    assert view_d.commitment is not None
    assert view_d.commitment.state is PlanCommitmentState.ACTIVE


@pytest.mark.asyncio
async def test_new_complete_basis_can_replace_late_risk_after_close(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_a_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    first_complete = await repository.record_feedback(
        workspace, _feedback(plan_a_ref, expected_generation=1)
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=2,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="A 首次完整平仓",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=first_complete.feedback_id,
        ),
    )
    fixture_b = build_fixture(request=build_request(refs_generation=3))
    await _adopt_plan(migrated_database, workspace, fixture_b, seed=False)
    await repository.record_feedback(
        workspace,
        _feedback(plan_a_ref, expected_generation=3, exit_quantity=Decimal("0.4")),
    )
    second_complete = await repository.record_feedback(
        workspace, _feedback(plan_a_ref, expected_generation=4)
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=5,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="A 用新的完整反馈关闭迟到风险",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=second_complete.feedback_id,
        ),
    )
    assert receipt.state is PlanCommitmentState.RESOLVED_AFTER_EXECUTION
    view = await repository.read(workspace, fixture_b.plan.plan_id)
    assert view is not None and view.commitment is not None
    assert view.commitment.state is PlanCommitmentState.UNRESOLVED


@pytest.mark.asyncio
async def test_late_feedback_after_carried_is_recorded_and_idempotent(
    migrated_database: MigratedDatabase,
) -> None:
    from tests.trade_planning.planning_fixtures import (
        cost_defaults,
        margin_defaults,
        profile_defaults,
    )

    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(plan_ref, expected_generation=1, exit_quantity=Decimal("0.4")),
    )
    profile = await PlanningInputService(
        SqlAlchemyPlanningInputRepository(
            migrated_database.session_factory,
            clock=lambda: NOW,
        ),
        clock=lambda: NOW,
    ).create_profile(
        workspace,
        PlanningProfileDraft.model_validate(
            {
                **profile_defaults(NOW),
                "existing_position_notional": "200",
                "existing_position_margin": "100",
                "existing_position_risk": "5",
                "costs": cost_defaults(NOW),
                "margin_evidence": margin_defaults(NOW),
            }
        ),
        request_id=uuid4(),
        expected_generation=2,
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=3,
            kind=CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE,
            user_statement="承接 A 的仓位",
            new_profile_ref=profile.ref,
        ),
    )
    feedback = _feedback(plan_ref, expected_generation=4, exit_quantity=Decimal("0.2"))
    first = await repository.record_feedback(workspace, feedback)
    second = await repository.record_feedback(workspace, feedback)
    assert first.feedback_id == second.feedback_id
    history = await repository.list_feedback(workspace, first.plan_id)
    assert len(history) == 2


@pytest.mark.asyncio
async def test_unknown_execution_can_be_clarified_as_unexecuted(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            executed=None,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
            expected_generation=1,
        ),
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=2,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="核对交易所后确认未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    assert receipt.state is PlanCommitmentState.RELEASED_UNEXECUTED


@pytest.mark.asyncio
async def test_reopen_requires_verifiable_risk_feedback(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )

    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanCommitmentRecord)
                .where(ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id)
                .values(
                    state="unresolved",
                    resolved_at=None,
                    resolution_id=None,
                    resolution_kind=None,
                    risk_hold=True,
                    risk_hold_feedback_id=None,
                )
            )


def test_carryover_precision_boundary() -> None:
    from app.infrastructure.persistence.manual_plan_repository import (
        carryover_is_covered,
    )

    plan = Decimal("100000000000")
    assert carryover_is_covered(
        declared=Decimal("200000000000"),
        plan_notional=plan,
        used_notional=plan,
    )
    assert not carryover_is_covered(
        declared=Decimal("199999999999.999999999999999999"),
        plan_notional=plan,
        used_notional=plan,
    )


@pytest.mark.asyncio
async def test_late_complete_feedback_contradicts_unexecuted_release(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_a_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    complete = await repository.record_feedback(
        workspace, _feedback(plan_a_ref, expected_generation=2)
    )
    fixture_c = build_fixture(request=build_request(refs_generation=3))
    await _adopt_plan(migrated_database, workspace, fixture_c, seed=False)
    view_c = await repository.read(workspace, fixture_c.plan.plan_id)
    assert view_c is not None and view_c.adoption is None

    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=3,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="A 用迟到完整反馈平仓",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
        ),
    )
    fixture_d = build_fixture(request=build_request(refs_generation=4))
    await _adopt_plan(migrated_database, workspace, fixture_d, seed=False)
    view_d = await repository.read(workspace, fixture_d.plan.plan_id)
    assert view_d is not None and view_d.adoption is not None


@pytest.mark.asyncio
async def test_unknown_feedback_after_release_can_be_clarified(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_a_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    fixture_b = build_fixture(request=build_request(refs_generation=2))
    await _adopt_plan(migrated_database, workspace, fixture_b, seed=False)
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_a_ref,
            executed=None,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
            expected_generation=2,
        ),
    )

    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=3,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 核对交易所后确认未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    assert receipt.state is PlanCommitmentState.RELEASED_UNEXECUTED


@pytest.mark.asyncio
async def test_carryover_requires_profile_declared_after_risk_entry(
    migrated_database: MigratedDatabase,
) -> None:
    from datetime import timedelta

    from tests.trade_planning.planning_fixtures import (
        cost_defaults,
        margin_defaults,
        profile_defaults,
    )

    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(plan_ref, expected_generation=1, exit_quantity=Decimal("0.4")),
    )

    def profile_payload() -> dict[str, object]:
        return {
            **profile_defaults(NOW),
            "existing_position_notional": "200",
            "existing_position_margin": "100",
            "existing_position_risk": "5",
            "costs": cost_defaults(NOW),
            "margin_evidence": margin_defaults(NOW),
        }

    p1 = await PlanningInputService(
        SqlAlchemyPlanningInputRepository(
            migrated_database.session_factory,
            clock=lambda: NOW,
        ),
        clock=lambda: NOW,
    ).create_profile(
        workspace,
        PlanningProfileDraft.model_validate(profile_payload()),
        request_id=uuid4(),
        expected_generation=2,
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=3,
            kind=CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE,
            user_statement="P1 承接 A",
            new_profile_ref=p1.ref,
        ),
    )
    late = _feedback(plan_ref, expected_generation=4, exit_quantity=Decimal("0.2")).model_copy(
        update={
            "entry_at": NOW + timedelta(minutes=5),
            "exit_at": NOW + timedelta(minutes=6),
        }
    )
    await repository.record_feedback(workspace, late)
    p2 = await PlanningInputService(
        SqlAlchemyPlanningInputRepository(
            migrated_database.session_factory,
            clock=lambda: NOW,
        ),
        clock=lambda: NOW,
    ).create_profile(
        workspace,
        PlanningProfileDraft.model_validate(profile_payload()),
        request_id=uuid4(),
        expected_generation=5,
    )

    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_ref,
                expected_pool_generation=6,
                kind=CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE,
                user_statement="P2 早于迟到成交，不能覆盖",
                new_profile_ref=p2.ref,
            ),
        )
    assert error.value.code == "plan_carryover_incomplete"

    p3 = await PlanningInputService(
        SqlAlchemyPlanningInputRepository(
            migrated_database.session_factory,
            clock=lambda: NOW + timedelta(minutes=10),
        ),
        clock=lambda: NOW + timedelta(minutes=10),
    ).create_profile(
        workspace,
        PlanningProfileDraft.model_validate(profile_payload()),
        request_id=uuid4(),
        expected_generation=6,
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=7,
            kind=CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE,
            user_statement="P3 声明晚于成交，覆盖新风险",
            new_profile_ref=p3.ref,
        ),
    )
    assert receipt.state is PlanCommitmentState.RESOLVED_TO_DECLARATION


@pytest.mark.asyncio
async def test_direct_reopen_rejects_feedback_covered_by_current_resolution(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanFeedbackRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    partial = await repository.record_feedback(
        workspace, _feedback(plan_ref, expected_generation=1, exit_quantity=Decimal("0.4"))
    )
    complete = await repository.record_feedback(
        workspace, _feedback(plan_ref, expected_generation=2)
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=3,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="完整平仓",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
        ),
    )
    async with factory() as session:
        partial_row = await session.get(ManualPlanFeedbackRecord, partial.feedback_id)
    assert partial_row is not None

    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanCommitmentRecord)
                .where(ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id)
                .values(
                    state="unresolved",
                    resolved_at=None,
                    resolution_id=None,
                    resolution_kind=None,
                    risk_hold=True,
                    risk_hold_feedback_id=partial.feedback_id,
                    risk_hold_feedback_sequence=partial_row.sequence,
                )
            )


@pytest.mark.asyncio
async def test_direct_new_resolution_cannot_roll_back_to_older_basis(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanCommitmentResolutionRecord,
        ManualPlanFeedbackRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    first_complete = await repository.record_feedback(
        workspace, _feedback(plan_ref, expected_generation=1)
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=2,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="第一次完整平仓",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=first_complete.feedback_id,
        ),
    )
    fixture_b = build_fixture(request=build_request(refs_generation=3))
    await _adopt_plan(migrated_database, workspace, fixture_b, seed=False)
    await repository.record_feedback(
        workspace,
        _feedback(plan_ref, expected_generation=3, exit_quantity=Decimal("0.4")),
    )
    second_complete = await repository.record_feedback(
        workspace, _feedback(plan_ref, expected_generation=4)
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=5,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="第二次完整平仓",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=second_complete.feedback_id,
        ),
    )
    late = await repository.record_feedback(
        workspace,
        _feedback(plan_ref, expected_generation=6, exit_quantity=Decimal("0.2")),
    )
    async with factory() as session:
        late_row = await session.get(ManualPlanFeedbackRecord, late.feedback_id)
    # 用真正存在的 resolution 行和反馈序列校验触发器。
    async with factory() as session:
        resolutions = list(
            (
                await session.scalars(
                    select(ManualPlanCommitmentResolutionRecord)
                    .where(ManualPlanCommitmentResolutionRecord.plan_id == fixture.plan.plan_id)
                    .order_by(ManualPlanCommitmentResolutionRecord.created_at)
                )
            ).all()
        )
    assert len(resolutions) == 2
    assert late_row is not None

    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanCommitmentRecord)
                .where(ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id)
                .values(
                    state="resolved_after_execution",
                    resolved_at=NOW,
                    resolution_id=resolutions[0].id,
                    resolution_kind="closed_after_execution",
                    risk_hold=False,
                    risk_hold_feedback_id=None,
                    risk_hold_feedback_sequence=None,
                )
            )


@pytest.mark.asyncio
async def test_carryover_checks_all_pending_feedback_not_only_latest(
    migrated_database: MigratedDatabase,
) -> None:
    from datetime import timedelta

    from tests.trade_planning.planning_fixtures import (
        cost_defaults,
        margin_defaults,
        profile_defaults,
    )

    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(plan_ref, expected_generation=1, exit_quantity=Decimal("0.4")),
    )

    def payload() -> dict[str, object]:
        return {
            **profile_defaults(NOW),
            "existing_position_notional": "200",
            "existing_position_margin": "100",
            "existing_position_risk": "5",
            "costs": cost_defaults(NOW),
            "margin_evidence": margin_defaults(NOW),
        }

    p1 = await PlanningInputService(
        SqlAlchemyPlanningInputRepository(migrated_database.session_factory, clock=lambda: NOW),
        clock=lambda: NOW,
    ).create_profile(
        workspace,
        PlanningProfileDraft.model_validate(payload()),
        request_id=uuid4(),
        expected_generation=2,
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=3,
            kind=CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE,
            user_statement="P1 承接",
            new_profile_ref=p1.ref,
        ),
    )
    p2 = await PlanningInputService(
        SqlAlchemyPlanningInputRepository(migrated_database.session_factory, clock=lambda: NOW),
        clock=lambda: NOW,
    ).create_profile(
        workspace,
        PlanningProfileDraft.model_validate(payload()),
        request_id=uuid4(),
        expected_generation=4,
    )

    later_entry = _feedback(
        plan_ref, expected_generation=5, exit_quantity=Decimal("0.2")
    ).model_copy(
        update={
            "entry_at": NOW + timedelta(minutes=5),
            "exit_at": NOW + timedelta(minutes=6),
        }
    )
    await repository.record_feedback(workspace, later_entry)
    earlier_entry = _feedback(
        plan_ref, expected_generation=6, exit_quantity=Decimal("0.1")
    ).model_copy(
        update={
            "entry_at": NOW - timedelta(minutes=5),
            "exit_at": NOW - timedelta(minutes=4),
        }
    )
    await repository.record_feedback(workspace, earlier_entry)

    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_ref,
                expected_pool_generation=7,
                kind=CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE,
                user_statement="P2 无法覆盖较晚成交",
                new_profile_ref=p2.ref,
            ),
        )
    assert error.value.code == "plan_carryover_incomplete"


@pytest.mark.asyncio
async def test_two_unknown_history_plans_can_be_clarified_one_by_one(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_a_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 未执行",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    fixture_d = build_fixture(request=build_request(refs_generation=2))
    _, plan_d_ref, _ = await _adopt_plan(migrated_database, workspace, fixture_d, seed=False)
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_d_ref,
            expected_pool_generation=2,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="D 未执行",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    fixture_b = build_fixture(request=build_request(refs_generation=3))
    _, plan_b_ref, _ = await _adopt_plan(migrated_database, workspace, fixture_b, seed=False)
    unknown = {
        "executed": None,
        "entry_quantity": None,
        "entry_price": None,
        "entry_fee": None,
        "exit_quantity": None,
        "exit_price": None,
        "exit_fee": None,
    }
    await repository.record_feedback(
        workspace, _feedback(plan_a_ref, expected_generation=3, **unknown)
    )
    await repository.record_feedback(
        workspace, _feedback(plan_d_ref, expected_generation=4, **unknown)
    )

    first = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=5,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 已核对未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    assert first.state is PlanCommitmentState.RELEASED_UNEXECUTED
    with pytest.raises(ManualPlanConflictError) as blocked:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_b_ref,
                expected_pool_generation=6,
                kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
                user_statement="B 尝试释放",
                reported_unexecuted=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
            ),
        )
    assert blocked.value.code == "plan_risk_unreconciled"

    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_d_ref,
            expected_pool_generation=6,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="D 已核对未执行且无挂单",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    final = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_b_ref,
            expected_pool_generation=7,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="B 在 A/D 澄清后释放",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    assert final.state is PlanCommitmentState.RELEASED_UNEXECUTED


@pytest.mark.asyncio
async def test_risk_hold_requires_matching_new_risk_feedback(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanFeedbackRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    partial = await repository.record_feedback(
        workspace, _feedback(plan_ref, expected_generation=1, exit_quantity=Decimal("0.4"))
    )
    complete = await repository.record_feedback(
        workspace, _feedback(plan_ref, expected_generation=2)
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=3,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="完整平仓",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
        ),
    )
    unexecuted = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            executed=False,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
            expected_generation=4,
        ),
    )
    async with factory() as session:
        partial_row = await session.get(ManualPlanFeedbackRecord, partial.feedback_id)
        unexecuted_row = await session.get(ManualPlanFeedbackRecord, unexecuted.feedback_id)
    assert partial_row is not None and unexecuted_row is not None

    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanCommitmentRecord)
                .where(ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id)
                .values(
                    state="unresolved",
                    resolved_at=None,
                    resolution_id=None,
                    resolution_kind=None,
                    risk_hold=True,
                    risk_hold_feedback_id=partial.feedback_id,
                    risk_hold_feedback_sequence=partial_row.sequence + 2,
                )
            )
    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanCommitmentRecord)
                .where(ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id)
                .values(
                    state="unresolved",
                    resolved_at=None,
                    resolution_id=None,
                    resolution_kind=None,
                    risk_hold=True,
                    risk_hold_feedback_id=unexecuted.feedback_id,
                    risk_hold_feedback_sequence=unexecuted_row.sequence,
                )
            )


@pytest.mark.asyncio
async def test_same_state_cannot_roll_back_to_earlier_unexecuted_resolution(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanCommitmentResolutionRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 首次未执行",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            executed=None,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
            expected_generation=2,
        ),
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=3,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 澄清未知为未执行",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    await repository.record_feedback(workspace, _feedback(plan_ref, expected_generation=4))
    async with factory() as session:
        resolutions = list(
            (
                await session.scalars(
                    select(ManualPlanCommitmentResolutionRecord)
                    .where(ManualPlanCommitmentResolutionRecord.plan_id == fixture.plan.plan_id)
                    .order_by(ManualPlanCommitmentResolutionRecord.sequence)
                )
            ).all()
        )
    assert len(resolutions) == 2

    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanCommitmentRecord)
                .where(ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id)
                .values(
                    state="released_unexecuted",
                    resolved_at=NOW,
                    resolution_id=resolutions[0].id,
                    resolution_kind="unexecuted_no_orders",
                    risk_hold=False,
                    risk_hold_feedback_id=None,
                    risk_hold_feedback_sequence=None,
                )
            )


@pytest.mark.asyncio
async def test_closed_basis_must_cover_later_pending_entry(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanCommitmentRecord,
        ManualPlanRiskFeedbackRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.4"),
            entry_at=NOW + timedelta(hours=2),
            exit_at=NOW + timedelta(hours=3),
        ),
    )
    complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=NOW,
            exit_at=NOW + timedelta(hours=1),
        ),
    )

    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_ref,
                expected_pool_generation=3,
                kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
                user_statement="较早退出时间不能覆盖较晚部分成交",
                reported_fully_closed=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
                execution_feedback_id=complete.feedback_id,
            ),
        )
    assert error.value.code == "plan_closed_feedback_incomplete"

    async with factory() as session:
        commitment = await session.scalar(
            select(ManualPlanCommitmentRecord).where(
                ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id
            )
        )
        open_risk = list(
            (
                await session.scalars(
                    select(ManualPlanRiskFeedbackRecord).where(
                        ManualPlanRiskFeedbackRecord.plan_id == fixture.plan.plan_id,
                        ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
                    )
                )
            ).all()
        )
    assert commitment is not None
    assert commitment.risk_hold is True
    assert len(open_risk) == 1


@pytest.mark.asyncio
async def test_current_slot_with_own_unknown_cannot_ignore_other_risk_hold(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_a_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 未执行",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    fixture_b = build_fixture(request=build_request(refs_generation=2))
    _, plan_b_ref, _ = await _adopt_plan(migrated_database, workspace, fixture_b, seed=False)
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_a_ref,
            expected_generation=2,
            executed=None,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_b_ref,
            expected_generation=3,
            executed=None,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
        ),
    )

    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_b_ref,
                expected_pool_generation=4,
                kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
                user_statement="B 不能借自身未知跳过 A 的风险",
                reported_unexecuted=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
            ),
        )
    assert error.value.code == "plan_risk_unreconciled"

    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=4,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="先澄清历史 A",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    released = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_b_ref,
            expected_pool_generation=5,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 澄清后 B 可释放",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    assert released.state is PlanCommitmentState.RELEASED_UNEXECUTED


@pytest.mark.asyncio
async def test_cross_terminal_cannot_reference_earlier_resolution(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanCommitmentRecord,
        ManualPlanCommitmentResolutionRecord,
        ManualPlanRiskFeedbackRecord,
    )
    from tests.trade_planning.planning_fixtures import (
        cost_defaults,
        margin_defaults,
        profile_defaults,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_a_ref, fixture_a = await _adopt_plan(migrated_database, workspace, build_fixture())

    payload = profile_defaults(NOW)
    payload.update(
        {
            "existing_position_notional": "200",
            "existing_position_margin": "100",
            "existing_position_risk": "5",
            "costs": cost_defaults(NOW),
            "margin_evidence": margin_defaults(NOW),
        }
    )
    profile = await PlanningInputService(
        SqlAlchemyPlanningInputRepository(
            migrated_database.session_factory,
            clock=lambda: NOW,
        ),
        clock=lambda: NOW,
    ).create_profile(
        workspace,
        PlanningProfileDraft.model_validate(payload),
        request_id=uuid4(),
        expected_generation=1,
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=2,
            kind=CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE,
            user_statement="A 承接 200 名义占用",
            new_profile_ref=profile.ref,
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_a_ref,
            expected_generation=3,
            exit_quantity=Decimal("0.4"),
            trade_ref="trade-a",
        ),
    )
    complete = await repository.record_feedback(
        workspace, _feedback(plan_a_ref, expected_generation=4, trade_ref="trade-a")
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_a_ref,
            expected_pool_generation=5,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="A 按完整成交平仓",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_a_ref,
            expected_generation=6,
            exit_quantity=Decimal("0.4"),
            trade_ref="trade-a",
        ),
    )

    async with factory() as session:
        resolutions = list(
            (
                await session.scalars(
                    select(ManualPlanCommitmentResolutionRecord)
                    .where(ManualPlanCommitmentResolutionRecord.plan_id == fixture_a.plan.plan_id)
                    .order_by(ManualPlanCommitmentResolutionRecord.sequence)
                )
            ).all()
        )
    assert len(resolutions) == 2
    async with factory() as session:
        open_risk_row = await session.scalar(
            select(ManualPlanRiskFeedbackRecord).where(
                ManualPlanRiskFeedbackRecord.plan_id == fixture_a.plan.plan_id,
                ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
            )
        )
    assert open_risk_row is not None
    # 构造“closed 终态但仍有 active 风险行”的数据库状态：插入一个覆盖当前
    # 风险序号的 closed 处理，再尝试回指更早的承接处理。
    async with factory() as session, session.begin():
        current = await session.scalar(
            select(ManualPlanCommitmentRecord)
            .where(ManualPlanCommitmentRecord.plan_id == fixture_a.plan.plan_id)
            .with_for_update()
        )
        assert current is not None
        covering = ManualPlanCommitmentResolutionRecord(
            id=uuid4(),
            sequence=3,
            workspace_id=workspace,
            pool_id=current.pool_id,
            commitment_id=current.id,
            plan_id=fixture_a.plan.plan_id,
            request_id=uuid4(),
            request_sha256="e" * 64,
            kind="closed_after_execution",
            user_statement="覆盖当前风险行的 closed 依据",
            pool_generation=current.pool_generation,
            execution_feedback_id=open_risk_row.feedback_id,
            created_at=NOW,
        )
        session.add(covering)
        await session.flush()
        await session.execute(
            update(ManualPlanCommitmentRecord)
            .where(ManualPlanCommitmentRecord.plan_id == fixture_a.plan.plan_id)
            .values(
                state="resolved_after_execution",
                resolved_at=NOW,
                resolution_id=covering.id,
                resolution_kind="closed_after_execution",
                risk_hold=True,
                risk_hold_feedback_id=open_risk_row.feedback_id,
                risk_hold_feedback_sequence=open_risk_row.feedback_sequence,
            )
        )
    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanCommitmentRecord)
                .where(ManualPlanCommitmentRecord.plan_id == fixture_a.plan.plan_id)
                .values(
                    state="resolved_to_declaration",
                    resolved_at=NOW,
                    resolution_id=resolutions[0].id,
                    resolution_kind="carried_by_declared_exposure",
                    risk_hold=False,
                    risk_hold_feedback_id=None,
                    risk_hold_feedback_sequence=None,
                    updated_at=NOW,
                )
            )

    async with factory() as session:
        commitment = await session.scalar(
            select(ManualPlanCommitmentRecord).where(
                ManualPlanCommitmentRecord.plan_id == fixture_a.plan.plan_id
            )
        )
        open_risk = list(
            (
                await session.scalars(
                    select(ManualPlanRiskFeedbackRecord).where(
                        ManualPlanRiskFeedbackRecord.plan_id == fixture_a.plan.plan_id,
                        ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
                    )
                )
            ).all()
        )
    assert commitment is not None
    assert commitment.risk_hold is True
    assert len(open_risk) == 1


@pytest.mark.asyncio
async def test_risk_feedback_cannot_bind_missing_resolution(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanRiskFeedbackRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.4"),
            entry_at=NOW + timedelta(hours=2),
            exit_at=NOW + timedelta(hours=3),
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            exit_quantity=Decimal("0.4"),
            entry_at=NOW,
            exit_at=NOW + timedelta(hours=1),
        ),
    )
    async with factory() as session:
        risk_rows = list(
            (
                await session.scalars(
                    select(ManualPlanRiskFeedbackRecord)
                    .where(
                        ManualPlanRiskFeedbackRecord.plan_id == fixture.plan.plan_id,
                        ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
                    )
                    .order_by(ManualPlanRiskFeedbackRecord.feedback_sequence)
                )
            ).all()
        )
    assert len(risk_rows) == 2
    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanRiskFeedbackRecord)
                .where(ManualPlanRiskFeedbackRecord.id == risk_rows[-1].id)
                .values(resolved_at=NOW, resolution_id=uuid4())
            )
    async with factory() as session:
        still_open = list(
            (
                await session.scalars(
                    select(ManualPlanRiskFeedbackRecord).where(
                        ManualPlanRiskFeedbackRecord.plan_id == fixture.plan.plan_id,
                        ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
                    )
                )
            ).all()
        )
    assert len(still_open) == 2


@pytest.mark.asyncio
async def test_resolved_unknown_feedback_cannot_reopen_released_plan(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanCommitmentRecord,
        ManualPlanCommitmentResolutionRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    unknown = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            executed=None,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
        ),
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=2,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="未知已正式澄清为未执行",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanCommitmentRecord)
                .where(ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id)
                .values(
                    state="unresolved",
                    resolved_at=None,
                    resolution_id=None,
                    resolution_kind=None,
                    risk_hold=True,
                    risk_hold_feedback_id=unknown.feedback_id,
                    risk_hold_feedback_sequence=1,
                )
            )

    new_unknown = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=3,
            executed=None,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
        ),
    )
    async with factory() as session:
        commitment = await session.scalar(
            select(ManualPlanCommitmentRecord).where(
                ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id
            )
        )
    assert commitment is not None
    assert commitment.state == "unresolved"
    assert commitment.risk_hold is True
    assert commitment.risk_hold_feedback_id == new_unknown.feedback_id
    async with factory() as session:
        first_resolution = await session.scalar(
            select(ManualPlanCommitmentResolutionRecord).where(
                ManualPlanCommitmentResolutionRecord.plan_id == fixture.plan.plan_id,
                ManualPlanCommitmentResolutionRecord.sequence == 1,
            )
        )
    assert first_resolution is not None
    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanCommitmentRecord)
                .where(ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id)
                .values(
                    state="released_unexecuted",
                    resolved_at=NOW,
                    resolution_id=first_resolution.id,
                    resolution_kind="unexecuted_no_orders",
                    risk_hold=False,
                    risk_hold_feedback_id=None,
                    risk_hold_feedback_sequence=None,
                )
            )
    resolved = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=4,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="新未知也已核对未执行",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    assert resolved.state is PlanCommitmentState.RELEASED_UNEXECUTED


@pytest.mark.asyncio
async def test_closed_basis_must_cover_later_partial_exit(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.4"),
            entry_at=NOW + timedelta(seconds=10),
            exit_at=NOW + timedelta(seconds=30),
        ),
    )
    complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=NOW + timedelta(seconds=10),
            exit_at=NOW + timedelta(seconds=20),
        ),
    )
    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_ref,
                expected_pool_generation=3,
                kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
                user_statement="较早退出不能覆盖较晚部分退出",
                reported_fully_closed=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
                execution_feedback_id=complete.feedback_id,
            ),
        )
    assert error.value.code == "plan_closed_feedback_incomplete"


@pytest.mark.asyncio
async def test_risk_feedback_cannot_bind_resolution_created_before_it(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanCommitmentResolutionRecord,
        ManualPlanRiskFeedbackRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 先释放",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    late_repository = SqlAlchemyManualPlanRepository(
        factory, clock=lambda: NOW + timedelta(minutes=1)
    )
    await late_repository.record_feedback(
        workspace,
        _feedback(plan_ref, expected_generation=2, exit_quantity=Decimal("0.4")),
    )
    async with factory() as session:
        old_resolution = await session.scalar(
            select(ManualPlanCommitmentResolutionRecord).where(
                ManualPlanCommitmentResolutionRecord.plan_id == fixture.plan.plan_id,
                ManualPlanCommitmentResolutionRecord.sequence == 1,
            )
        )
        risk_row = await session.scalar(
            select(ManualPlanRiskFeedbackRecord).where(
                ManualPlanRiskFeedbackRecord.plan_id == fixture.plan.plan_id,
                ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
            )
        )
    assert old_resolution is not None and risk_row is not None
    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanRiskFeedbackRecord)
                .where(ManualPlanRiskFeedbackRecord.id == risk_row.id)
                .values(
                    resolved_at=NOW + timedelta(minutes=1),
                    resolution_id=old_resolution.id,
                )
            )


@pytest.mark.asyncio
async def test_closed_can_explicitly_clarify_old_unknown_feedback(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanCommitmentResolutionRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    unknown = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            executed=None,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
        ),
    )
    complete = await repository.record_feedback(
        workspace, _feedback(plan_ref, expected_generation=2)
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=3,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="绑定旧未知并确认完整成交",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
            clarified_feedback_id=unknown.feedback_id,
        ),
    )
    assert receipt.state is PlanCommitmentState.RESOLVED_AFTER_EXECUTION
    async with factory() as session:
        resolution = await session.scalar(
            select(ManualPlanCommitmentResolutionRecord).where(
                ManualPlanCommitmentResolutionRecord.request_id == receipt.request_id
            )
        )
    assert resolution is not None
    assert resolution.clarified_feedback_id == unknown.feedback_id


@pytest.mark.asyncio
async def test_carry_can_explicitly_clarify_old_unknown_feedback(
    migrated_database: MigratedDatabase,
) -> None:
    from tests.trade_planning.planning_fixtures import (
        cost_defaults,
        margin_defaults,
        profile_defaults,
    )

    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    unknown = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            executed=None,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
        ),
    )
    payload = profile_defaults(NOW)
    payload.update(
        {
            "existing_position_notional": "200",
            "existing_position_margin": "100",
            "existing_position_risk": "5",
            "costs": cost_defaults(NOW),
            "margin_evidence": margin_defaults(NOW),
        }
    )
    profile = await PlanningInputService(
        SqlAlchemyPlanningInputRepository(
            migrated_database.session_factory,
            clock=lambda: NOW,
        ),
        clock=lambda: NOW,
    ).create_profile(
        workspace,
        PlanningProfileDraft.model_validate(payload),
        request_id=uuid4(),
        expected_generation=2,
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=3,
            kind=CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE,
            user_statement="绑定旧未知并由新资料承接",
            new_profile_ref=profile.ref,
            clarified_feedback_id=unknown.feedback_id,
        ),
    )
    assert receipt.state is PlanCommitmentState.RESOLVED_TO_DECLARATION


def test_sql_profile_risk_date_follows_test_clock() -> None:
    from tests.trade_planning.planning_fixtures import profile_defaults

    shifted = NOW + timedelta(days=1)
    assert profile_defaults(shifted)["daily_risk_as_of"] == shifted.date()


@pytest.mark.asyncio
async def test_closed_basis_must_cover_outstanding_quantity(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            entry_quantity=Decimal("1"),
            exit_quantity=Decimal("0.4"),
            entry_at=NOW + timedelta(seconds=10),
            exit_at=NOW + timedelta(seconds=30),
        ),
    )
    complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_quantity=Decimal("0.1"),
            exit_quantity=Decimal("0.1"),
            entry_at=NOW + timedelta(seconds=10),
            exit_at=NOW + timedelta(seconds=40),
        ),
    )
    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_ref,
                expected_pool_generation=3,
                kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
                user_statement="数量不足的完整样本不能结清已知风险",
                reported_fully_closed=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
                execution_feedback_id=complete.feedback_id,
            ),
        )
    assert error.value.code == "plan_closed_feedback_incomplete"


@pytest.mark.asyncio
async def test_entry_only_feedback_can_be_completed_by_same_trade(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            entry_quantity=Decimal("1"),
            entry_price=Decimal("100"),
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
            entry_at=NOW + timedelta(seconds=10),
            omit_exit_at=True,
        ),
    )
    complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=NOW + timedelta(seconds=10),
            exit_at=NOW + timedelta(seconds=30),
        ),
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=3,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="后端完整成交补齐仅入场反馈",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
        ),
    )
    assert receipt.state is PlanCommitmentState.RESOLVED_AFTER_EXECUTION


@pytest.mark.asyncio
async def test_resolution_can_clarify_multiple_unknown_feedback(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanCommitmentResolutionRecord,
        ManualPlanResolutionClarificationRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    unknown_one = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            executed=None,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
        ),
    )
    unknown_two = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            executed=None,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
        ),
    )
    complete = await repository.record_feedback(
        workspace, _feedback(plan_ref, expected_generation=3)
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=4,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="一次澄清两条未知并确认完整成交",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
            clarified_feedback_ids=(unknown_one.feedback_id, unknown_two.feedback_id),
        ),
    )
    assert receipt.state is PlanCommitmentState.RESOLVED_AFTER_EXECUTION
    async with factory() as session:
        resolution = await session.scalar(
            select(ManualPlanCommitmentResolutionRecord).where(
                ManualPlanCommitmentResolutionRecord.request_id == receipt.request_id
            )
        )
        assert resolution is not None
        rows = list(
            (
                await session.scalars(
                    select(ManualPlanResolutionClarificationRecord).where(
                        ManualPlanResolutionClarificationRecord.resolution_id == resolution.id
                    )
                )
            ).all()
        )
    assert len(rows) == 2
    assert {row.feedback_id for row in rows} == {
        unknown_one.feedback_id,
        unknown_two.feedback_id,
    }


def test_build_sql_request_handles_utc_midnight(monkeypatch: pytest.MonkeyPatch) -> None:
    import tests.persistence.manual_plan_support as support

    midnight = datetime(2026, 11, 21, 0, 2, tzinfo=UTC)
    monkeypatch.setattr(support, "SQL_NOW", midnight)
    request = support.build_sql_request()
    assert request.profile.daily_risk_as_of == midnight.date()


@pytest.mark.asyncio
async def test_risk_feedback_rejects_old_resolution_same_timestamp(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanCommitmentResolutionRecord,
        ManualPlanRiskFeedbackRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="A 先释放",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(plan_ref, expected_generation=2, exit_quantity=Decimal("0.4")),
    )
    async with factory() as session:
        old_resolution = await session.scalar(
            select(ManualPlanCommitmentResolutionRecord).where(
                ManualPlanCommitmentResolutionRecord.plan_id == fixture.plan.plan_id,
                ManualPlanCommitmentResolutionRecord.sequence == 1,
            )
        )
        risk_row = await session.scalar(
            select(ManualPlanRiskFeedbackRecord).where(
                ManualPlanRiskFeedbackRecord.plan_id == fixture.plan.plan_id,
                ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
            )
        )
    assert old_resolution is not None and risk_row is not None
    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanRiskFeedbackRecord)
                .where(ManualPlanRiskFeedbackRecord.id == risk_row.id)
                .values(
                    resolved_at=NOW,
                    resolution_id=old_resolution.id,
                )
            )


@pytest.mark.asyncio
async def test_closed_can_audit_correct_misreported_quantity(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanResolutionClarificationRecord,
    )

    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    partial = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            entry_quantity=Decimal("1"),
            exit_quantity=Decimal("0.4"),
            entry_at=NOW + timedelta(seconds=10),
            exit_at=NOW + timedelta(seconds=30),
        ),
    )
    complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_quantity=Decimal("0.1"),
            exit_quantity=Decimal("0.1"),
            entry_at=NOW + timedelta(seconds=10),
            exit_at=NOW + timedelta(seconds=40),
        ),
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=3,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="显式更正误报数量并确认完整成交",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
            corrected_feedback_ids=(partial.feedback_id,),
        ),
    )
    assert receipt.state is PlanCommitmentState.RESOLVED_AFTER_EXECUTION
    async with migrated_database.session_factory() as session:
        relation = await session.scalar(
            select(ManualPlanResolutionClarificationRecord).where(
                ManualPlanResolutionClarificationRecord.feedback_id == partial.feedback_id
            )
        )
    assert relation is not None
    assert relation.relation_kind == "corrected"


@pytest.mark.asyncio
async def test_closed_cannot_use_another_trades_exit_to_cover_remaining_risk(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            entry_quantity=Decimal("1"),
            exit_quantity=Decimal("0.4"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=30),
        ),
    )
    other = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_quantity=Decimal("0.6"),
            exit_quantity=Decimal("0.6"),
            entry_at=NOW + timedelta(minutes=1),
            exit_at=NOW + timedelta(minutes=2),
        ),
    )
    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_ref,
                expected_pool_generation=3,
                kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
                user_statement="另一笔零净变动不能抵消第一笔剩余风险",
                reported_fully_closed=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
                execution_feedback_id=other.feedback_id,
            ),
        )
    assert error.value.code == "plan_closed_feedback_incomplete"


@pytest.mark.asyncio
async def test_two_entry_only_feedback_can_close_in_two_steps(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanCommitmentRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    first_entry = NOW
    second_entry = NOW + timedelta(minutes=1)
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            entry_quantity=Decimal("1"),
            entry_price=Decimal("100"),
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
            entry_at=first_entry,
            omit_exit_at=True,
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_quantity=Decimal("1"),
            entry_price=Decimal("100"),
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
            entry_at=second_entry,
            omit_exit_at=True,
        ),
    )
    first_complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=3,
            entry_at=first_entry,
            exit_at=first_entry + timedelta(minutes=2),
        ),
    )
    first_receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=4,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="先结算第一笔成交",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=first_complete.feedback_id,
        ),
    )
    assert first_receipt.state is PlanCommitmentState.RESOLVED_AFTER_EXECUTION
    async with factory() as session:
        partial = await session.scalar(
            select(ManualPlanCommitmentRecord).where(
                ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id
            )
        )
    assert partial is not None and partial.risk_hold is True

    second_complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=5,
            entry_at=second_entry,
            exit_at=second_entry + timedelta(minutes=2),
        ),
    )
    second_receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=6,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="再结算第二笔成交",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=second_complete.feedback_id,
        ),
    )
    assert second_receipt.state is PlanCommitmentState.RESOLVED_AFTER_EXECUTION
    async with factory() as session:
        closed = await session.scalar(
            select(ManualPlanCommitmentRecord).where(
                ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id
            )
        )
    assert closed is not None and closed.risk_hold is False


@pytest.mark.asyncio
async def test_resolution_audit_relation_is_immutable(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanResolutionClarificationRecord,
    )

    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    partial = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            entry_quantity=Decimal("1"),
            exit_quantity=Decimal("0.4"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=30),
        ),
    )
    unknown = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            executed=None,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
        ),
    )
    complete = await repository.record_feedback(
        workspace, _feedback(plan_ref, expected_generation=3)
    )
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=4,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="同时澄清未知并更正误报",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
            clarified_feedback_ids=(unknown.feedback_id,),
            corrected_feedback_ids=(partial.feedback_id,),
        ),
    )
    async with migrated_database.session_factory() as session:
        relation = await session.scalar(
            select(ManualPlanResolutionClarificationRecord).where(
                ManualPlanResolutionClarificationRecord.feedback_id == partial.feedback_id
            )
        )
    assert relation is not None
    with pytest.raises(DBAPIError):
        async with migrated_database.session_factory() as session, session.begin():
            await session.execute(
                update(ManualPlanResolutionClarificationRecord)
                .where(ManualPlanResolutionClarificationRecord.id == relation.id)
                .values(relation_kind="clarified")
            )


@pytest.mark.asyncio
async def test_default_sql_fixture_completes_adoption_at_utc_midnight(
    migrated_database: MigratedDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys

    import tests.persistence.manual_plan_support as support

    next_day = datetime.now(UTC).date() + timedelta(days=1)
    midnight = datetime.combine(next_day, datetime.min.time(), tzinfo=UTC).replace(hour=0, minute=2)
    monkeypatch.setattr(support, "SQL_NOW", midnight)
    monkeypatch.setattr(sys.modules[__name__], "NOW", midnight)
    workspace = uuid4()
    _, _, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    view = await _plans(migrated_database).read(workspace, fixture.plan.plan_id)
    assert view is not None and view.commitment is not None
    assert view.commitment.state is PlanCommitmentState.ACTIVE


@pytest.mark.asyncio
async def test_same_parameter_trades_are_not_merged_when_quantity_falls(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanCommitmentRecord,
        ManualPlanRiskFeedbackRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.8"),
            entry_at=NOW,
            trade_ref="trade-a",
            exit_at=NOW + timedelta(seconds=30),
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            exit_quantity=Decimal("0.1"),
            entry_at=NOW,
            trade_ref="trade-b",
            exit_at=NOW + timedelta(seconds=31),
        ),
    )
    complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=3,
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=40),
            trade_ref="trade-a",
        ),
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=4,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="只结算第一笔同参数成交",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
        ),
    )
    assert receipt.remaining_risk is True
    async with factory() as session:
        commitment = await session.scalar(
            select(ManualPlanCommitmentRecord).where(
                ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id
            )
        )
        open_risk = list(
            (
                await session.scalars(
                    select(ManualPlanRiskFeedbackRecord).where(
                        ManualPlanRiskFeedbackRecord.plan_id == fixture.plan.plan_id,
                        ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
                    )
                )
            ).all()
        )
    assert commitment is not None and commitment.risk_hold is True
    assert len(open_risk) == 1
    view = await repository.read(workspace, fixture.plan.plan_id)
    assert view is not None and view.commitment is not None
    assert view.commitment.risk_hold is True


@pytest.mark.asyncio
async def test_older_complete_feedback_can_close_its_own_trade(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    first_entry = NOW
    second_entry = NOW + timedelta(minutes=1)
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            entry_at=first_entry,
            omit_exit_at=True,
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=second_entry,
            omit_exit_at=True,
        ),
    )
    first_complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=3,
            entry_at=first_entry,
            exit_at=first_entry + timedelta(minutes=1),
        ),
    )
    second_complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=4,
            entry_at=second_entry,
            exit_at=second_entry + timedelta(minutes=1),
        ),
    )
    first_receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=5,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="用较早成交的原完整反馈结算",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=first_complete.feedback_id,
        ),
    )
    assert first_receipt.remaining_risk is True
    second_receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=6,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="再结算较晚成交",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=second_complete.feedback_id,
        ),
    )
    assert second_receipt.remaining_risk is False


@pytest.mark.asyncio
async def test_audit_relation_cannot_attach_to_old_resolution(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanCommitmentResolutionRecord,
        ManualPlanResolutionClarificationRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="先释放",
            reported_unexecuted=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
        ),
    )
    unknown = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            executed=None,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
        ),
    )
    async with factory() as session:
        old_resolution = await session.scalar(
            select(ManualPlanCommitmentResolutionRecord).where(
                ManualPlanCommitmentResolutionRecord.plan_id == fixture.plan.plan_id,
                ManualPlanCommitmentResolutionRecord.sequence == 1,
            )
        )
    assert old_resolution is not None
    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            session.add(
                ManualPlanResolutionClarificationRecord(
                    id=uuid4(),
                    resolution_id=old_resolution.id,
                    feedback_id=unknown.feedback_id,
                    relation_kind="corrected",
                    plan_id=fixture.plan.plan_id,
                    workspace_id=workspace,
                    created_at=NOW + timedelta(seconds=1),
                )
            )
            await session.flush()


@pytest.mark.asyncio
async def test_trade_ref_distinguishes_same_parameter_trades(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.1"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=10),
            trade_ref="trade-a",
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            exit_quantity=Decimal("0.1"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=11),
            trade_ref="trade-b",
        ),
    )
    complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=3,
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=20),
            trade_ref="trade-a",
        ),
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=4,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="仅结算 trade-a",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
        ),
    )
    assert receipt.remaining_risk is True


@pytest.mark.asyncio
async def test_same_parameter_without_trade_ref_remains_blocked(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.1"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=10),
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            exit_quantity=Decimal("0.8"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=11),
        ),
    )
    complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=3,
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=20),
        ),
    )
    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_ref,
                expected_pool_generation=4,
                kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
                user_statement="无引用同参数不能自动结算",
                reported_fully_closed=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
                execution_feedback_id=complete.feedback_id,
            ),
        )
    assert error.value.code == "plan_closed_feedback_incomplete"


@pytest.mark.asyncio
async def test_same_trade_ref_later_fact_invalidates_complete_basis(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.4"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=10),
            trade_ref="trade-a",
        ),
    )
    complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=20),
            trade_ref="trade-a",
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=3,
            exit_quantity=Decimal("0.2"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=30),
            trade_ref="trade-a",
        ),
    )
    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_ref,
                expected_pool_generation=4,
                kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
                user_statement="同引用后续事实使旧完整依据失效",
                reported_fully_closed=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
                execution_feedback_id=complete.feedback_id,
            ),
        )
    assert error.value.code == "plan_closed_feedback_incomplete"


@pytest.mark.asyncio
async def test_normal_resolution_cannot_append_undeclared_correction(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanCommitmentResolutionRecord,
        ManualPlanResolutionClarificationRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    partial = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.4"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=10),
        ),
    )
    complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=20),
        ),
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=3,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="正常结算",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
        ),
    )
    async with factory() as session:
        resolution = await session.scalar(
            select(ManualPlanCommitmentResolutionRecord).where(
                ManualPlanCommitmentResolutionRecord.request_id == receipt.request_id
            )
        )
    assert resolution is not None
    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            session.add(
                ManualPlanResolutionClarificationRecord(
                    id=uuid4(),
                    resolution_id=resolution.id,
                    feedback_id=partial.feedback_id,
                    relation_kind="corrected",
                    plan_id=resolution.plan_id,
                    workspace_id=workspace,
                    created_at=NOW + timedelta(seconds=1),
                )
            )
            await session.flush()


@pytest.mark.asyncio
async def test_two_trade_groups_can_close_after_complete_feedback_order(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.4"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=10),
            trade_ref="trade-a",
        ),
    )
    first_complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=20),
            trade_ref="trade-a",
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=3,
            exit_quantity=Decimal("0.4"),
            entry_at=NOW + timedelta(minutes=1),
            exit_at=NOW + timedelta(minutes=1, seconds=10),
            trade_ref="trade-b",
        ),
    )
    second_complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=4,
            entry_at=NOW + timedelta(minutes=1),
            exit_at=NOW + timedelta(minutes=1, seconds=20),
            trade_ref="trade-b",
        ),
    )
    first_receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=5,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="先结算 A 组",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=first_complete.feedback_id,
        ),
    )
    assert first_receipt.remaining_risk is True
    second_receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=6,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="再结算 B 组",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=second_complete.feedback_id,
        ),
    )
    assert second_receipt.remaining_risk is False


@pytest.mark.asyncio
async def test_mixed_trade_ref_attribution_is_ambiguous_for_untagged_close(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.1"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=10),
            trade_ref="trade-a",
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            exit_quantity=Decimal("0.2"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=11),
        ),
    )
    untagged_complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=3,
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=20),
        ),
    )
    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_ref,
                expected_pool_generation=4,
                kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
                user_statement="混合引用不能无歧义结算",
                reported_fully_closed=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
                execution_feedback_id=untagged_complete.feedback_id,
            ),
        )
    assert error.value.code == "plan_closed_feedback_incomplete"

    tagged_complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=4,
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=21),
            trade_ref="trade-a",
        ),
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=5,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="明确归属后只结算 A",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=tagged_complete.feedback_id,
        ),
    )
    assert receipt.remaining_risk is True


@pytest.mark.asyncio
async def test_resolution_cannot_settle_risk_not_declared_by_it(
    migrated_database: MigratedDatabase,
) -> None:
    from app.infrastructure.persistence.models.manual_plans import (
        ManualPlanCommitmentResolutionRecord,
        ManualPlanRiskFeedbackRecord,
    )

    factory = migrated_database.session_factory
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            entry_at=NOW,
            omit_exit_at=True,
            trade_ref="trade-a",
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=NOW + timedelta(minutes=1),
            omit_exit_at=True,
            trade_ref="trade-b",
        ),
    )
    complete_a = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=3,
            entry_at=NOW,
            exit_at=NOW + timedelta(minutes=1),
            trade_ref="trade-a",
        ),
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=4,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="只结算 A",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete_a.feedback_id,
        ),
    )
    assert receipt.remaining_risk is True
    async with factory() as session:
        resolution = await session.scalar(
            select(ManualPlanCommitmentResolutionRecord).where(
                ManualPlanCommitmentResolutionRecord.request_id == receipt.request_id
            )
        )
        open_b = await session.scalar(
            select(ManualPlanRiskFeedbackRecord).where(
                ManualPlanRiskFeedbackRecord.plan_id == fixture.plan.plan_id,
                ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
            )
        )
    assert resolution is not None and open_b is not None
    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanRiskFeedbackRecord)
                .where(ManualPlanRiskFeedbackRecord.id == open_b.id)
                .values(resolved_at=NOW, resolution_id=resolution.id)
            )


@pytest.mark.asyncio
async def test_ambiguous_old_basis_remains_blocked_after_other_trade_closes(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.1"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=10),
            trade_ref="trade-a",
        ),
    )
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            exit_quantity=Decimal("0.2"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=11),
        ),
    )
    ambiguous = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=3,
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=20),
        ),
    )
    with pytest.raises(ManualPlanConflictError):
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_ref,
                expected_pool_generation=4,
                kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
                user_statement="首次归属不明",
                reported_fully_closed=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
                execution_feedback_id=ambiguous.feedback_id,
            ),
        )
    tagged = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=4,
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=21),
            trade_ref="trade-a",
        ),
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=5,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="明确 A 后结算",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=tagged.feedback_id,
        ),
    )
    assert receipt.remaining_risk is True
    with pytest.raises(ManualPlanConflictError):
        await repository.resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_ref,
                expected_pool_generation=6,
                kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
                user_statement="原歧义依据仍不能结算 B",
                reported_fully_closed=True,
                reported_no_open_orders=True,
                checked_exchange_state=True,
                execution_feedback_id=ambiguous.feedback_id,
            ),
        )


@pytest.mark.asyncio
async def test_closed_can_clarify_later_unknown_feedback(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.4"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=10),
            trade_ref="trade-a",
        ),
    )
    complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=20),
            trade_ref="trade-a",
        ),
    )
    unknown = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=3,
            executed=None,
            entry_quantity=None,
            entry_price=None,
            entry_fee=None,
            exit_quantity=None,
            exit_price=None,
            exit_fee=None,
            trade_ref="trade-a",
        ),
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=4,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="用完整依据并澄清稍后未知",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
            clarified_feedback_ids=(unknown.feedback_id,),
        ),
    )
    assert receipt.remaining_risk is False


@pytest.mark.asyncio
async def test_same_trade_ref_can_fill_missing_entry_price(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=1,
            entry_price=None,
            exit_quantity=Decimal("0.2"),
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=10),
            trade_ref="trade-a",
        ),
    )
    complete = await repository.record_feedback(
        workspace,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=NOW,
            exit_at=NOW + timedelta(seconds=20),
            trade_ref="trade-a",
        ),
    )
    receipt = await repository.resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=3,
            kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
            user_statement="同引用补齐入场价并平仓",
            reported_fully_closed=True,
            reported_no_open_orders=True,
            checked_exchange_state=True,
            execution_feedback_id=complete.feedback_id,
        ),
    )
    assert receipt.remaining_risk is False
