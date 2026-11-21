# 使用真实 PostgreSQL 验证 T13 计划暂存、AP-01 采纳、单池占用与并发冲突。
# 所有计划/资料为合成值；不调用模型、私有账户、交易所订单或资金划转。
from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.agent_runs.contracts import RunStatus
from app.agent_runs.decisions import ControlAction
from app.agent_runs.events import RunEventType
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
    ManualPlanAdoptionRecord,
    ManualPlanCommitmentRecord,
    ManualPlanRecord,
    ManualPlanVersionRecord,
)
from app.infrastructure.persistence.models.planning_inputs import PlanningPoolRecord
from app.infrastructure.persistence.planning_input_repository import (
    SqlAlchemyPlanningInputRepository,
)
from app.shared.agent_types import ArtifactRef
from app.trade_planning.checklist import build_manual_checklist
from app.trade_planning.commitments import CommitmentResolution, CommitmentResolutionKind
from app.trade_planning.contracts import CheckStatus, PlanCommitmentState, PlanReadiness
from app.trade_planning.feedback import ExecutionFeedback
from app.trade_planning.input_service import PlanningInputService
from app.trade_planning.inputs import (
    PlanningProfileDraft,
)
from app.trade_planning.ports import ManualPlanConflictError
from app.trade_planning.sizing import calculate_size
from tests.conftest import MigratedDatabase
from tests.persistence.manual_plan_support import (
    SQL_NOW as NOW,
)
from tests.persistence.manual_plan_support import (
    PlanFixture,
    build_fixture,
    enqueue_and_claim,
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
    draft = InteractionDraft(
        request_id=uuid4(),
        action=ControlAction.ADOPT_MANUAL_PLAN,
        material_hash=fixture.plan.material_hash,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        material_refs=(plan_ref,),
        safe_reason="plan_ready",
    )
    interaction = await interactions.prepare(context.fence, draft)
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


async def _error_code(database: MigratedDatabase, run_id: UUID) -> str | None:
    async with database.session_factory() as session:
        return await session.scalar(
            select(AgentRunRecord.error_code).where(AgentRunRecord.id == run_id)
        )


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
async def test_adoption_is_atomic_with_interaction_application_and_commitment(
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
    saved = await runs.get(workspace, created.run_id)
    assert saved is not None
    assert saved.status is RunStatus.COMPLETED
    assert plan_ref in saved.result_refs
    interactions = SqlAlchemyAgentInteractionRepository(factory)
    applied = (await interactions.list_interactions(workspace, created.run_id))[-1]
    assert applied.interaction_id == interaction_id
    assert applied.status is InteractionStatus.APPLIED
    assert applied.applied_at is not None
    events = await runs.list_events(workspace, created.run_id, limit=100)
    types = [event.event_type for event in events.items]
    assert RunEventType.INTERACTION_APPLIED in types
    assert types[-1] is RunEventType.RUN_TERMINATED
    assert events.items[-1].payload == {"status": "completed"}

    view = await _plans(migrated_database).read(workspace, fixture.plan.plan_id)
    assert view is not None
    assert view.adoption is not None and view.adoption.interaction_id == interaction_id
    assert view.commitment is not None
    assert view.commitment.state is PlanCommitmentState.ACTIVE
    assert view.readiness is PlanReadiness.READY_FOR_MANUAL_EXECUTION

    async with factory() as session:
        adoptions = list((await session.scalars(select(ManualPlanAdoptionRecord))).all())
        commitments = list((await session.scalars(select(ManualPlanCommitmentRecord))).all())
    assert len(adoptions) == 1
    assert len(commitments) == 1


@pytest.mark.asyncio
async def test_adoption_requires_answered_approval_and_degrades_safely(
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
    await write_audit_prefix(coordinator, context, fixture)
    plan_ref = await _stage(migrated_database, context, fixture)
    interaction = await SqlAlchemyAgentInteractionRepository(factory).prepare(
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

    decision = await coordinator.commit(
        context.fence,
        SegmentOutcome(
            kind=SegmentOutcomeKind.COMPLETED,
            artifact_refs=(plan_ref,),
            plan_proposal=_proposal(fixture, plan_ref, interaction.interaction_id),
        ),
    )

    assert decision.kind is CompletionDecisionKind.COMMITTED
    saved = await runs.get(workspace, created.run_id)
    assert saved is not None
    assert saved.status is RunStatus.DEGRADED
    assert await _error_code(migrated_database, created.run_id) == "plan_interaction_invalid"
    view = await _plans(migrated_database).read(workspace, fixture.plan.plan_id)
    assert view is not None and view.adoption is None and view.commitment is None
    item = (
        await SqlAlchemyAgentInteractionRepository(factory).list_interactions(
            workspace, created.run_id
        )
    )[-1]
    assert item.status is InteractionStatus.EXPIRED


@pytest.mark.asyncio
async def test_material_mismatch_cannot_become_executable(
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
    await write_audit_prefix(coordinator, resumed, fixture)
    bad = _proposal(fixture, plan_ref, interaction_id).model_copy(
        update={"material_hash": "f" * 64}
    )

    decision = await coordinator.commit(
        resumed.fence,
        SegmentOutcome(
            kind=SegmentOutcomeKind.COMPLETED,
            artifact_refs=(plan_ref,),
            plan_proposal=bad,
        ),
    )

    assert decision.kind is CompletionDecisionKind.COMMITTED
    saved = await runs.get(workspace, created.run_id)
    assert saved is not None and saved.status is RunStatus.DEGRADED
    assert await _error_code(migrated_database, created.run_id) == "plan_material_mismatch"
    view = await _plans(migrated_database).read(workspace, fixture.plan.plan_id)
    assert view is not None and view.adoption is None


@pytest.mark.asyncio
async def test_failed_required_check_blocks_adoption_but_keeps_plan_artifact(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    fixture = build_fixture()
    bad_checks = tuple(
        check.model_copy(
            update={
                "status": CheckStatus.FAIL,
                "reason_code": "risk_budget_exceeded",
            }
        )
        if check.name == "risk_within_budget"
        else check
        for check in fixture.checks
    )
    fixture = build_fixture(request=fixture.request, checks=bad_checks)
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
    assert saved is not None and saved.status is RunStatus.DEGRADED
    assert await _error_code(migrated_database, created.run_id) == "plan_blocked"
    view = await _plans(migrated_database).read(workspace, fixture.plan.plan_id)
    assert view is not None
    assert view.adoption is None
    assert view.readiness is PlanReadiness.BLOCKED


@pytest.mark.asyncio
async def test_two_tabs_adopt_one_pool_and_second_is_degraded(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    first_fixture = build_fixture()
    second_fixture = build_fixture()
    async with factory() as session, session.begin():
        await seed_planning_rows(session, workspace_id=workspace, fixture=first_fixture)
    runs = SqlAlchemyAgentRunRepository(factory)
    coordinator = _coordinator(migrated_database)
    resumed: list[tuple[PlanFixture, UUID, ArtifactRef, UUID, ExecutionContext]] = []

    # 每个任务按“准备待办 -> 批准 -> 重新领取”推进；两个运行保持 running 后并发提交。
    for fixture in (first_fixture, second_fixture):
        created, context = await enqueue_and_claim(runs, coordinator, workspace, fixture)
        plan_ref = await _stage(migrated_database, context, fixture)
        interaction_id = await _prepare_pending(
            migrated_database, coordinator, created.run_id, context, fixture, plan_ref
        )
        await _approve(migrated_database, workspace, created.run_id, interaction_id)
        resumed_context = await coordinator.claim(uuid4())
        assert resumed_context is not None and resumed_context.fence.run_id == created.run_id
        await write_audit_prefix(coordinator, resumed_context, fixture)
        resumed.append((fixture, created.run_id, plan_ref, interaction_id, resumed_context))

    decisions = await asyncio.gather(
        *(
            coordinator.commit(
                context.fence,
                SegmentOutcome(
                    kind=SegmentOutcomeKind.COMPLETED,
                    artifact_refs=(plan_ref,),
                    plan_proposal=_proposal(fixture, plan_ref, interaction_id),
                ),
            )
            for fixture, _, plan_ref, interaction_id, context in resumed
        )
    )

    assert all(decision.kind is CompletionDecisionKind.COMMITTED for decision in decisions)
    saved = [await runs.get(workspace, run_id) for _, run_id, _, _, _ in resumed]
    statuses = sorted(item.status.value for item in saved if item is not None)
    assert statuses == ["completed", "degraded"]
    degraded = next(
        item for item in saved if item is not None and item.status is RunStatus.DEGRADED
    )
    assert await _error_code(migrated_database, degraded.run_id) == "plan_commitment_conflict"

    async with factory() as session:
        adoptions = list((await session.scalars(select(ManualPlanAdoptionRecord))).all())
        commitments = list((await session.scalars(select(ManualPlanCommitmentRecord))).all())
    assert len(adoptions) == 1
    assert len(commitments) == 1
    assert commitments[0].state in {"active", "unresolved"}


@pytest.mark.asyncio
async def test_stale_pool_generation_requires_revalidation(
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
    await write_audit_prefix(coordinator, resumed, fixture)
    async with factory() as session, session.begin():
        await session.execute(
            update(PlanningPoolRecord)
            .where(PlanningPoolRecord.id == fixture.plan.pool_id)
            .values(generation=fixture.plan.pool_generation + 1)
        )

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
    assert saved is not None and saved.status is RunStatus.DEGRADED
    assert await _error_code(migrated_database, created.run_id) == "plan_revalidation_required"
    view = await _plans(migrated_database).read(workspace, fixture.plan.plan_id)
    assert view is not None and view.adoption is None
    assert view.readiness is PlanReadiness.NEEDS_REVALIDATION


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
        entry_at=NOW if executed is True else None,
        exit_at=(NOW + timedelta(hours=1)) if executed is True else None,
        deviations=(),
    )


@pytest.mark.asyncio
async def test_complete_feedback_is_user_reported_and_net_of_costs(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)

    receipt = await repository.record_feedback(
        workspace,
        _feedback(plan_ref),
    )

    assert receipt.source_type == "user_reported"
    assert receipt.executed is True
    assert receipt.net_profit == Decimal("9.70")
    assert receipt.partial_fill is False
    assert receipt.remaining_risk_retained is False
    assert receipt.pool_generation == 2
    view = await repository.read(workspace, receipt.plan_id)
    assert view is not None
    assert view.commitment is not None
    assert view.commitment.state is PlanCommitmentState.UNRESOLVED
    assert view.readiness is PlanReadiness.EXPIRED


@pytest.mark.asyncio
async def test_partial_fill_keeps_remaining_risk_and_no_closed_profit(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())

    receipt = await _plans(migrated_database).record_feedback(
        workspace,
        _feedback(plan_ref, exit_quantity=Decimal("0.4")),
    )

    assert receipt.net_profit is None
    assert receipt.partial_fill is True
    assert receipt.remaining_risk_retained is True
    view = await _plans(migrated_database).read(workspace, receipt.plan_id)
    assert view is not None and view.commitment is not None
    assert view.commitment.state is PlanCommitmentState.UNRESOLVED


@pytest.mark.asyncio
async def test_unknown_execution_is_not_zero_and_is_not_auto_released(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    receipt = await _plans(migrated_database).record_feedback(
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
        ),
    )
    assert receipt.executed is None
    assert receipt.net_profit is None

    # 计划到期只改变读取投影，不会自动释放未知执行占用。
    expired_repo = SqlAlchemyManualPlanRepository(
        migrated_database.session_factory,
        clock=lambda: fixture.plan.expires_at + timedelta(seconds=1),
    )
    view = await expired_repo.read(workspace, receipt.plan_id)
    assert view is not None
    assert view.readiness is PlanReadiness.EXPIRED
    assert view.commitment is not None
    assert view.commitment.state is PlanCommitmentState.UNRESOLVED
    async with migrated_database.session_factory() as session:
        row = await session.scalar(
            select(ManualPlanCommitmentRecord).where(
                ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id
            )
        )
    assert row is not None and row.state == PlanCommitmentState.UNRESOLVED.value


@pytest.mark.asyncio
async def test_unexecuted_no_orders_resolution_releases_occupancy(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    resolution = CommitmentResolution(
        request_id=uuid4(),
        plan_ref=plan_ref,
        expected_pool_generation=fixture.plan.pool_generation,
        kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
        user_statement="已在交易所确认该计划未执行且无相关挂单",
        reported_unexecuted=True,
        reported_no_open_orders=True,
        checked_exchange_state=True,
    )

    receipt = await repository.resolve_commitment(workspace, resolution)

    assert receipt.state is PlanCommitmentState.RELEASED_UNEXECUTED
    assert receipt.pool_generation == 2
    old_view = await repository.read(workspace, fixture.plan.plan_id)
    assert old_view is not None and old_view.commitment is not None
    assert old_view.commitment.state is PlanCommitmentState.RELEASED_UNEXECUTED
    assert old_view.readiness is PlanReadiness.EXPIRED

    # 释放后同一资金池可用新代次资料暂存并采纳另一个计划。
    next_fixture = build_fixture(request=build_request(refs_generation=2))
    _, next_ref, _ = await _adopt_plan(
        migrated_database,
        workspace,
        next_fixture,
        seed=False,
    )
    next_view = await repository.read(workspace, next_fixture.plan.plan_id)
    assert next_view is not None
    assert next_view.adoption is not None
    assert next_view.adoption.plan_ref == next_ref
    assert next_view.commitment is not None
    assert next_view.commitment.state is PlanCommitmentState.ACTIVE


@pytest.mark.asyncio
async def test_carryover_requires_latest_complete_profile_with_declared_exposure(
    migrated_database: MigratedDatabase,
) -> None:
    from tests.trade_planning.planning_fixtures import (
        cost_defaults,
        margin_defaults,
        profile_defaults,
    )

    workspace = uuid4()
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    inputs = SqlAlchemyPlanningInputRepository(
        migrated_database.session_factory,
        clock=lambda: NOW,
    )
    service = PlanningInputService(inputs, clock=lambda: NOW)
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
    new_profile = await service.create_profile(
        workspace,
        PlanningProfileDraft.model_validate(payload),
        request_id=uuid4(),
        expected_generation=fixture.plan.pool_generation,
    )

    receipt = await _plans(migrated_database).resolve_commitment(
        workspace,
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=plan_ref,
            expected_pool_generation=2,
            kind=CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE,
            user_statement="新资料已覆盖已执行仓位和剩余挂单占用",
            new_profile_ref=new_profile.ref,
        ),
    )

    assert receipt.state is PlanCommitmentState.RESOLVED_TO_DECLARATION
    assert receipt.pool_generation == 3
    view = await _plans(migrated_database).read(workspace, fixture.plan.plan_id)
    assert view is not None and view.commitment is not None
    assert view.commitment.state is PlanCommitmentState.RESOLVED_TO_DECLARATION
    assert view.readiness is PlanReadiness.EXPIRED


def test_unexecuted_resolution_requires_explicit_exchange_confirmations() -> None:
    with pytest.raises(ValidationError):
        CommitmentResolution(
            request_id=uuid4(),
            plan_ref=ArtifactRef(artifact_id=uuid4(), sha256="a" * 64),
            expected_pool_generation=1,
            kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
            user_statement="仅声明",
            reported_unexecuted=True,
            reported_no_open_orders=False,
            checked_exchange_state=True,
        )


@pytest.mark.asyncio
async def test_carryover_rejects_exposure_below_original_plan_notional(
    migrated_database: MigratedDatabase,
) -> None:
    from tests.trade_planning.planning_fixtures import (
        cost_defaults,
        margin_defaults,
        profile_defaults,
    )

    workspace = uuid4()
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    inputs = SqlAlchemyPlanningInputRepository(
        migrated_database.session_factory,
        clock=lambda: NOW,
    )
    payload = profile_defaults(NOW)
    payload.update(
        {
            "existing_position_notional": "100",
            "existing_position_margin": "50",
            "existing_position_risk": "5",
        }
    )
    payload["costs"] = cost_defaults(NOW)
    payload["margin_evidence"] = margin_defaults(NOW)
    new_profile = await PlanningInputService(inputs, clock=lambda: NOW).create_profile(
        workspace,
        PlanningProfileDraft.model_validate(payload),
        request_id=uuid4(),
        expected_generation=fixture.plan.pool_generation,
    )

    with pytest.raises(ManualPlanConflictError) as error:
        await _plans(migrated_database).resolve_commitment(
            workspace,
            CommitmentResolution(
                request_id=uuid4(),
                plan_ref=plan_ref,
                expected_pool_generation=2,
                kind=CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE,
                user_statement="新资料仅覆盖部分仓位",
                new_profile_ref=new_profile.ref,
            ),
        )
    assert error.value.code == "plan_carryover_incomplete"


@pytest.mark.asyncio
async def test_feedback_request_is_idempotent_and_conflicts_on_reuse(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_ref, _ = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    feedback = _feedback(plan_ref)

    first = await repository.record_feedback(workspace, feedback)
    second = await repository.record_feedback(workspace, feedback)

    assert second.feedback_id == first.feedback_id
    assert second.pool_generation == first.pool_generation == 2
    conflicting = feedback.model_copy(update={"exit_price": Decimal("111")})
    with pytest.raises(ManualPlanConflictError) as error:
        await repository.record_feedback(workspace, conflicting)
    assert error.value.code == "manual_plan_request_conflict"


@pytest.mark.asyncio
async def test_commitment_resolution_is_idempotent(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())
    repository = _plans(migrated_database)
    resolution = CommitmentResolution(
        request_id=uuid4(),
        plan_ref=plan_ref,
        expected_pool_generation=fixture.plan.pool_generation,
        kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
        user_statement="已在交易所确认未执行且无挂单",
        reported_unexecuted=True,
        reported_no_open_orders=True,
        checked_exchange_state=True,
    )

    first = await repository.resolve_commitment(workspace, resolution)
    second = await repository.resolve_commitment(workspace, resolution)

    assert second.commitment_id == first.commitment_id
    assert second.pool_generation == first.pool_generation == 2
    view = await repository.read(workspace, fixture.plan.plan_id)
    assert view is not None and view.commitment is not None
    assert view.commitment.state is PlanCommitmentState.RELEASED_UNEXECUTED


@pytest.mark.asyncio
async def test_manual_plan_read_is_workspace_scoped(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())

    assert await _plans(migrated_database).read(uuid4(), fixture.plan.plan_id) is None
    assert await _plans(migrated_database).read_version(uuid4(), plan_ref) is None


@pytest.mark.asyncio
async def test_manual_plan_history_and_commitment_transitions_are_database_guarded(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace, build_fixture())

    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanVersionRecord)
                .where(ManualPlanVersionRecord.id == plan_ref.artifact_id)
                .values(sha256="f" * 64)
            )
    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                delete(ManualPlanRecord).where(ManualPlanRecord.id == fixture.plan.plan_id)
            )
    # active 不能直接跳到 released 而不写解决依据；必须经仓储的受控更新。
    with pytest.raises(DBAPIError):
        async with factory() as session, session.begin():
            await session.execute(
                update(ManualPlanCommitmentRecord)
                .where(ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id)
                .values(state="released_unexecuted")
            )


@pytest.mark.asyncio
async def test_partial_unique_index_blocks_second_occupied_commitment(
    migrated_database: MigratedDatabase,
) -> None:
    factory = migrated_database.session_factory
    workspace = uuid4()
    first_fixture = build_fixture()
    await _adopt_plan(migrated_database, workspace, first_fixture)
    second_fixture = build_fixture()
    runs = SqlAlchemyAgentRunRepository(factory)
    coordinator = _coordinator(migrated_database)
    _, context = await enqueue_and_claim(runs, coordinator, workspace, second_fixture)
    second_ref = await _stage(migrated_database, context, second_fixture)

    with pytest.raises(IntegrityError):
        async with factory() as session, session.begin():
            session.add(
                ManualPlanCommitmentRecord(
                    id=uuid4(),
                    workspace_id=workspace,
                    pool_id=second_fixture.plan.pool_id,
                    plan_id=second_fixture.plan.plan_id,
                    plan_version_id=second_ref.artifact_id,
                    pool_generation=second_fixture.plan.pool_generation,
                    state="active",
                    basis="user_approved",
                    created_at=NOW,
                    updated_at=NOW,
                    resolved_at=None,
                    resolution_id=None,
                )
            )


@pytest.mark.asyncio
async def test_adoption_rejects_plan_ref_superseded_by_revalidation(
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
    await write_audit_prefix(coordinator, resumed, fixture)

    # 新报价重验在批准与提交之间追加版本；旧批准不能用于已被替代的 ref。
    modified_checks = tuple(
        check.model_copy(update={"expires_at": check.expires_at + timedelta(seconds=30)})
        if check.name == "quote_current" and check.expires_at is not None
        else check
        for check in fixture.checks
    )
    size = calculate_size(fixture.request)
    modified_checklist = build_manual_checklist(fixture.request, size, modified_checks)
    newer_ref = await _stage(
        migrated_database,
        resumed,
        PlanFixture(
            request=fixture.request,
            plan=fixture.plan,
            checklist=modified_checklist,
            checks=modified_checks,
        ),
    )
    assert newer_ref != plan_ref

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
    assert saved is not None and saved.status is RunStatus.DEGRADED
    assert await _error_code(migrated_database, created.run_id) == "plan_not_latest"
    view = await _plans(migrated_database).read(workspace, fixture.plan.plan_id)
    assert view is not None and view.adoption is None
