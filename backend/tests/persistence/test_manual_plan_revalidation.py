# 使用真实 PostgreSQL 验证 T13 重验：只追加版本、不延长计划、不重开旧终态，代次变化即失效。
# 计划、资料和报价均为合成值；不访问模型、私有账户或交易所订单。
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.agent.interactive.graph import GraphDependencies, build_interactive_graph
from app.agent_runs.decisions import ControlAction
from app.agent_runs.interactions import (
    InteractionDecision,
    InteractionDraft,
    InteractionResponse,
)
from app.agent_runs.messages import MessageKind, MessageService, UserMessage
from app.agent_runs.segments import (
    CompletionDecisionKind,
    ExecutionContext,
    PlanAdoptionProposal,
    SegmentOutcome,
    SegmentOutcomeKind,
)
from app.infrastructure.interactive_agent import ManualPlanRevalidationAdapter
from app.infrastructure.persistence.agent_commit_coordinator import (
    SqlAlchemyAgentCommitCoordinator,
)
from app.infrastructure.persistence.agent_interaction_repository import (
    SqlAlchemyAgentInteractionRepository,
    SqlAlchemyAgentMessageRepository,
)
from app.infrastructure.persistence.agent_run_repository import SqlAlchemyAgentRunRepository
from app.infrastructure.persistence.manual_plan_repository import (
    SqlAlchemyManualPlanRepository,
)
from app.infrastructure.persistence.models.manual_plans import ManualPlanVersionRecord
from app.infrastructure.persistence.planning_input_repository import (
    SqlAlchemyPlanningInputRepository,
)
from app.research.strategies.contracts import PriceCandidate
from app.shared.agent_types import ArtifactRef, ProductKey
from app.trade_planning.contracts import (
    OrderOperation,
    PlanCommitmentState,
    PlanningQuote,
    PlanReadiness,
)
from app.trade_planning.input_service import PlanningInputService
from app.trade_planning.inputs import PlanningRiskPolicyDraft
from app.trade_planning.ports import ManualPlanConflictError
from app.trade_planning.service import ManualPlanningService
from tests.agent.interactive import graph_fixtures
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


@dataclass
class FixedCandidateSource:
    fixture: PlanFixture

    async def load_candidate(self, context: ExecutionContext, candidate_id: str) -> PriceCandidate:
        candidate = self.fixture.request.candidate
        assert str(candidate.candidate_id) == candidate_id
        assert candidate.strategy_ref == context.strategy_ref
        return candidate


@dataclass
class FixedQuoteSource:
    quote: PlanningQuote

    async def load_quote(self, context: ExecutionContext, product: ProductKey) -> PlanningQuote:
        _ = (context, product)
        return self.quote


@dataclass
class CountingQuoteSource:
    quote: PlanningQuote
    calls: int = 0

    async def load_quote(self, context: ExecutionContext, product: ProductKey) -> PlanningQuote:
        _ = (context, product)
        self.calls += 1
        return self.quote


def _plans(database: MigratedDatabase) -> SqlAlchemyManualPlanRepository:
    return SqlAlchemyManualPlanRepository(database.session_factory, clock=lambda: NOW)


async def _version_count(database: MigratedDatabase, plan_id: UUID) -> int:
    async with database.session_factory() as session:
        value = await session.scalar(
            select(func.count())
            .select_from(ManualPlanVersionRecord)
            .where(ManualPlanVersionRecord.plan_id == plan_id)
        )
    return int(value or 0)


def _coordinator(database: MigratedDatabase) -> SqlAlchemyAgentCommitCoordinator:
    return SqlAlchemyAgentCommitCoordinator(
        database.session_factory,
        clock=lambda: datetime.now(NOW.tzinfo),
    )


async def _adopt(
    database: MigratedDatabase,
    workspace: UUID,
    fixture: PlanFixture,
    *,
    seed: bool = True,
) -> tuple[UUID, ArtifactRef]:
    if seed:
        async with database.session_factory() as session, session.begin():
            await seed_planning_rows(session, workspace_id=workspace, fixture=fixture)
    runs = SqlAlchemyAgentRunRepository(database.session_factory)
    coordinator = _coordinator(database)
    created, context = await enqueue_and_claim(runs, coordinator, workspace, fixture)
    plan_ref = await _plans(database).stage(
        context.fence, fixture.plan, fixture.checklist, fixture.checks
    )
    interactions = SqlAlchemyAgentInteractionRepository(database.session_factory)
    interaction = await interactions.prepare(
        context.fence,
        InteractionDraft(
            request_id=uuid4(),
            action=ControlAction.ADOPT_MANUAL_PLAN,
            material_hash=fixture.plan.material_hash,
            expires_at=datetime.now(NOW.tzinfo) + timedelta(hours=1),
            material_refs=(plan_ref,),
            safe_reason="plan_ready",
        ),
    )
    await write_audit_prefix(coordinator, context, fixture)
    wait = await coordinator.commit(
        context.fence,
        SegmentOutcome(
            kind=SegmentOutcomeKind.WAIT_APPROVAL,
            preparing_interaction_id=interaction.interaction_id,
        ),
    )
    assert wait.kind is CompletionDecisionKind.COMMITTED
    pending = await interactions.list_interactions(workspace, created.run_id)
    item = pending[-1]
    await interactions.respond(
        workspace,
        created.run_id,
        InteractionResponse(
            request_id=uuid4(),
            interaction_id=item.interaction_id,
            expected_state_version=item.state_version,
            reviewed_payload_hash=item.material_hash,
            decision=InteractionDecision.APPROVE,
        ),
    )
    resumed = await coordinator.claim(uuid4())
    assert resumed is not None and resumed.fence.run_id == created.run_id
    await write_audit_prefix(coordinator, resumed, fixture)
    decision = await coordinator.commit(
        resumed.fence,
        SegmentOutcome(
            kind=SegmentOutcomeKind.COMPLETED,
            artifact_refs=(plan_ref,),
            plan_proposal=PlanAdoptionProposal(
                plan_ref=plan_ref,
                interaction_id=item.interaction_id,
                material_hash=fixture.plan.material_hash,
                pool_id=fixture.plan.pool_id,
                pool_generation=fixture.plan.pool_generation,
            ),
        ),
    )
    assert decision.kind is CompletionDecisionKind.COMMITTED
    return created.run_id, plan_ref


async def _revalidating_service(
    database: MigratedDatabase,
    fixture: PlanFixture,
    *,
    now: datetime,
    quote: PlanningQuote,
) -> ManualPlanningService:
    return ManualPlanningService(
        input_repository=SqlAlchemyPlanningInputRepository(
            database.session_factory,
            clock=lambda: now,
        ),
        candidate_source=FixedCandidateSource(fixture),
        quote_source=FixedQuoteSource(quote),
        plan_repository=_plans(database),
        clock=lambda: now,
    )


async def _running_context(
    database: MigratedDatabase,
    workspace: UUID,
    fixture: PlanFixture,
) -> ExecutionContext:
    # 重验同样在合法租约片段内写新版本；这里创建关联的新任务而非重开旧终态。
    runs = SqlAlchemyAgentRunRepository(database.session_factory)
    coordinator = _coordinator(database)
    created = await runs.enqueue(workspace, run_input(fixture))
    context = await coordinator.claim(uuid4())
    assert context is not None and context.fence.run_id == created.run_id
    await write_audit_prefix(coordinator, context, fixture)
    return context


@pytest.mark.asyncio
async def test_revalidation_appends_version_without_extending_plan_or_reopening_run(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    fixture = build_fixture()
    old_run_id, plan_ref = await _adopt(migrated_database, workspace, fixture)
    repository = _plans(migrated_database)
    before = await repository.read_version(workspace, plan_ref)
    assert before is not None
    fresh_quote = fixture.request.quote.model_copy(
        update={
            "artifact": ArtifactRef(artifact_id=uuid4(), sha256="c" * 64),
            "observed_at": NOW + timedelta(seconds=1),
            "expires_at": NOW + timedelta(seconds=61),
        }
    )
    now = NOW + timedelta(seconds=2)
    context = await _running_context(migrated_database, workspace, fixture)
    service = await _revalidating_service(migrated_database, fixture, now=now, quote=fresh_quote)

    result = await service.revalidate(context, plan_ref)

    assert result.plan.plan_id == fixture.plan.plan_id
    assert result.plan.expires_at == fixture.plan.expires_at
    assert result.plan.material_hash == fixture.plan.material_hash
    assert result.plan_ref != plan_ref
    assert result.readiness is PlanReadiness.READY_FOR_MANUAL_EXECUTION
    assert result.commitment is not None
    assert result.commitment.state is PlanCommitmentState.ACTIVE
    old_view = await repository.read_version(workspace, plan_ref)
    assert old_view is not None
    assert old_view.plan_ref == plan_ref
    assert old_view.checks == before.checks
    latest = await repository.read(workspace, fixture.plan.plan_id)
    assert latest is not None
    assert latest.plan_ref == result.plan_ref
    runs = SqlAlchemyAgentRunRepository(migrated_database.session_factory)
    old_run = await runs.get(workspace, old_run_id)
    assert old_run is not None
    assert old_run.status.value == "completed"


@pytest.mark.asyncio
async def test_revalidation_marker_reuses_same_run_version_on_reclaim(
    migrated_database: MigratedDatabase,
) -> None:
    # 模拟“版本已写、终态未提交”的迟到留言重排：同一 run/revision 重领后必须复用
    # 已持久化检查版本，不追加第二份；另一个独立 run 仍可正常重新取价。
    workspace = uuid4()
    fixture = build_fixture()
    _, plan_ref = await _adopt(migrated_database, workspace, fixture)
    repository = _plans(migrated_database)
    fresh_quote = fixture.request.quote.model_copy(
        update={
            "artifact": ArtifactRef(artifact_id=uuid4(), sha256="e" * 64),
            "observed_at": NOW + timedelta(seconds=1),
            "expires_at": NOW + timedelta(seconds=61),
        }
    )
    context = await _running_context(migrated_database, workspace, fixture)
    service = await _revalidating_service(
        migrated_database,
        fixture,
        now=NOW + timedelta(seconds=2),
        quote=fresh_quote,
    )

    first = await service.revalidate(context, plan_ref)
    assert await _version_count(migrated_database, fixture.plan.plan_id) == 2
    marker = await repository.load_revalidation_result(context.fence)
    assert marker == first.plan_ref

    # 同一 run/revision 重排：服务或仓储都不会写出第二个版本。
    second = await service.revalidate(context, plan_ref)
    assert second.plan_ref == first.plan_ref
    assert await _version_count(migrated_database, fixture.plan.plan_id) == 2

    # 独立的后续重验请求仍会重新取价并生成新版本，不能被前一个 run 的标记吞掉。
    other_context = await _running_context(migrated_database, workspace, fixture)
    other_quote = fixture.request.quote.model_copy(
        update={
            "artifact": ArtifactRef(artifact_id=uuid4(), sha256="f" * 64),
            "observed_at": NOW + timedelta(seconds=3),
            "expires_at": NOW + timedelta(seconds=63),
        }
    )
    other_service = await _revalidating_service(
        migrated_database,
        fixture,
        now=NOW + timedelta(seconds=4),
        quote=other_quote,
    )
    third = await other_service.revalidate(other_context, plan_ref)
    assert third.plan_ref != first.plan_ref
    assert await _version_count(migrated_database, fixture.plan.plan_id) == 3


@pytest.mark.asyncio
async def test_revalidation_same_key_with_different_plan_returns_stable_conflict(
    migrated_database: MigratedDatabase,
) -> None:
    # 同一 run/revision 的幂等键只能绑定一个计划；传入另一个计划必须稳定冲突，
    # 不能把第一个计划的核验/财务视图返回给第二个计划的调用者。
    workspace = uuid4()
    fixture_a = build_fixture()
    _, plan_ref_a = await _adopt(migrated_database, workspace, fixture_a)
    fixture_b = build_fixture(plan_id=uuid4())
    repository = _plans(migrated_database)
    context = await _running_context(migrated_database, workspace, fixture_a)
    plan_ref_b = await repository.stage(
        context.fence,
        fixture_b.plan,
        fixture_b.checklist,
        fixture_b.checks,
    )
    fresh_quote = fixture_a.request.quote.model_copy(
        update={
            "artifact": ArtifactRef(artifact_id=uuid4(), sha256="b" * 64),
            "observed_at": NOW + timedelta(seconds=1),
            "expires_at": NOW + timedelta(seconds=61),
        }
    )
    service = await _revalidating_service(
        migrated_database,
        fixture_a,
        now=NOW + timedelta(seconds=2),
        quote=fresh_quote,
    )

    first = await service.revalidate(context, plan_ref_a)
    assert first.plan.plan_id == fixture_a.plan.plan_id
    assert await _version_count(migrated_database, fixture_a.plan.plan_id) == 2

    with pytest.raises(ManualPlanConflictError) as error:
        await service.revalidate(context, plan_ref_b)

    assert error.value.code == "manual_plan_revalidation_conflict"
    # B 的调用者不能收到 A 的结果，也不能在 B 上新增检查版本。
    assert await _version_count(migrated_database, fixture_a.plan.plan_id) == 2
    assert await _version_count(migrated_database, fixture_b.plan.plan_id) == 1
    latest_b = await repository.read(workspace, fixture_b.plan.plan_id)
    assert latest_b is not None
    assert latest_b.plan_ref == plan_ref_b
    assert latest_b.plan.plan_id == fixture_b.plan.plan_id


@pytest.mark.asyncio
async def test_late_message_requeue_reuses_revalidation_result_without_second_quote(
    migrated_database: MigratedDatabase,
) -> None:
    # 精确复现复审时序：版本已写、终态未提交时追加留言，coordinator 返回
    # messages_pending；重新认领后应用留言并复用已持久化版本，报价只取一次。
    workspace = uuid4()
    fixture = build_fixture()
    await _adopt(migrated_database, workspace, fixture)
    now = NOW + timedelta(seconds=2)
    fresh_quote = fixture.request.quote.model_copy(
        update={
            "artifact": ArtifactRef(artifact_id=uuid4(), sha256="a" * 64),
            "observed_at": NOW + timedelta(seconds=1),
            "expires_at": NOW + timedelta(seconds=61),
        }
    )
    quote_source = CountingQuoteSource(fresh_quote)
    planning = ManualPlanningService(
        input_repository=SqlAlchemyPlanningInputRepository(
            migrated_database.session_factory,
            clock=lambda: now,
        ),
        candidate_source=FixedCandidateSource(fixture),
        quote_source=quote_source,
        plan_repository=_plans(migrated_database),
        clock=lambda: now,
    )
    adapter = ManualPlanRevalidationAdapter(
        plans=_plans(migrated_database),
        planning=planning,
    )
    runs = SqlAlchemyAgentRunRepository(migrated_database.session_factory)
    coordinator = _coordinator(migrated_database)
    data = run_input(fixture).model_copy(update={"revalidate_plan_id": fixture.plan.plan_id})
    created = await runs.enqueue(workspace, data)
    context = await coordinator.claim(uuid4())
    assert context is not None and context.fence.run_id == created.run_id
    await write_audit_prefix(coordinator, context, fixture)

    message_service = MessageService(
        SqlAlchemyAgentMessageRepository(migrated_database.session_factory)
    )
    runner = build_interactive_graph(
        GraphDependencies(
            runs=runs,
            budget=graph_fixtures.FakeBudget(),
            evidence=graph_fixtures.FakeEvidence(),
            contexts=graph_fixtures.FakeContexts(graph_fixtures.model_context(context)),
            tools=graph_fixtures.FakeTools(),
            model=graph_fixtures.FakeModel([]),
            interactions=graph_fixtures.FakeInteractions(),
            artifacts=graph_fixtures.FakeStager(),
            plan_reviews=None,
            revalidations=adapter,
            messages=message_service,
            clock=lambda: now,
        )
    )

    first = await runner.run(context)
    assert first.kind is SegmentOutcomeKind.COMPLETED
    assert len(first.artifact_refs) == 1
    assert quote_source.calls == 1

    # 在图返回之后、终态提交之前写入迟到留言，强制 coordinator 重排同一 run。
    await message_service.record(
        workspace,
        created.run_id,
        UserMessage(
            request_id=uuid4(),
            kind=MessageKind.TEXT,
            text="迟到的留言",
        ),
    )
    deferred = await coordinator.commit(context.fence, first)
    assert deferred.kind is CompletionDecisionKind.MESSAGES_PENDING

    resumed = await coordinator.claim(uuid4())
    assert resumed is not None and resumed.fence.run_id == created.run_id
    await write_audit_prefix(coordinator, resumed, fixture)

    second = await runner.run(resumed)
    assert second.kind is SegmentOutcomeKind.COMPLETED
    assert second.applied_message_seq == 1
    assert second.artifact_refs == first.artifact_refs
    # 标记命中后不得再次取价；同一重验 run 只留下一个新增检查版本。
    assert quote_source.calls == 1
    assert await _version_count(migrated_database, fixture.plan.plan_id) == 2

    committed = await coordinator.commit(resumed.fence, second)
    assert committed.kind is CompletionDecisionKind.COMMITTED
    saved = await runs.get(workspace, created.run_id)
    assert saved is not None
    assert saved.status.value == "completed"
    assert saved.applied_message_seq == 1


@pytest.mark.asyncio
async def test_generation_advance_invalidates_readiness_and_revalidation_does_not_green(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    fixture = build_fixture()
    _, plan_ref = await _adopt(migrated_database, workspace, fixture)
    repository = _plans(migrated_database)
    current = await repository.read(workspace, fixture.plan.plan_id)
    assert current is not None
    assert current.readiness is PlanReadiness.READY_FOR_MANUAL_EXECUTION
    inputs = SqlAlchemyPlanningInputRepository(
        migrated_database.session_factory,
        clock=lambda: NOW,
    )
    input_service = PlanningInputService(inputs, clock=lambda: NOW)
    await input_service.create_policy(
        workspace,
        PlanningRiskPolicyDraft.model_validate(
            fixture.request.policy.model_dump(
                mode="json",
                by_alias=False,
                exclude={
                    "ref",
                    "pool_id",
                    "pool_generation",
                    "declared_at",
                    "source",
                },
            )
        ),
        request_id=uuid4(),
        expected_generation=fixture.plan.pool_generation,
    )
    invalidated = await repository.read(workspace, fixture.plan.plan_id)
    assert invalidated is not None
    assert invalidated.pool_generation == 2
    assert invalidated.readiness is PlanReadiness.NEEDS_REVALIDATION

    fresh_quote = fixture.request.quote.model_copy(
        update={
            "artifact": ArtifactRef(artifact_id=uuid4(), sha256="d" * 64),
            "observed_at": NOW + timedelta(seconds=1),
            "expires_at": NOW + timedelta(seconds=61),
        }
    )
    context = await _running_context(migrated_database, workspace, fixture)
    service = await _revalidating_service(
        migrated_database,
        fixture,
        now=NOW + timedelta(seconds=2),
        quote=fresh_quote,
    )

    result = await service.revalidate(context, plan_ref)

    assert result.readiness is PlanReadiness.NEEDS_REVALIDATION
    assert result.plan.expires_at == fixture.plan.expires_at
    updated = await repository.read(workspace, fixture.plan.plan_id)
    assert updated is not None
    assert updated.pool_generation == 2
    assert updated.readiness is PlanReadiness.NEEDS_REVALIDATION


@pytest.mark.asyncio
async def test_historical_version_is_not_executable_after_newer_checks(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    fixture = build_fixture()
    _, plan_ref = await _adopt(migrated_database, workspace, fixture)
    repository = _plans(migrated_database)
    stale_quote = fixture.request.quote.model_copy(
        update={
            "artifact": ArtifactRef(artifact_id=uuid4(), sha256="a" * 64),
            "observed_at": NOW - timedelta(seconds=120),
            "expires_at": NOW - timedelta(seconds=61),
        }
    )
    context = await _running_context(migrated_database, workspace, fixture)
    service = await _revalidating_service(
        migrated_database,
        fixture,
        now=NOW + timedelta(seconds=2),
        quote=stale_quote,
    )
    latest = await service.revalidate(context, plan_ref)

    assert latest.readiness is PlanReadiness.BLOCKED
    historical = await repository.read_version(workspace, plan_ref)
    assert historical is not None
    assert historical.readiness is PlanReadiness.EXPIRED
    current = await repository.read(workspace, fixture.plan.plan_id)
    assert current is not None
    assert current.plan_ref == latest.plan_ref
    assert current.readiness is PlanReadiness.BLOCKED


@pytest.mark.asyncio
async def test_market_revalidation_persists_blocked_result_when_bound_changes(
    migrated_database: MigratedDatabase,
) -> None:
    from decimal import Decimal

    workspace = uuid4()
    fixture = build_fixture(
        request=build_request(
            order_operation=OrderOperation.MARKET,
            quote_overrides={"max_adverse_price": Decimal("100")},
        )
    )
    _, plan_ref = await _adopt(migrated_database, workspace, fixture)
    changed_quote = fixture.request.quote.model_copy(
        update={
            "artifact": ArtifactRef(artifact_id=uuid4(), sha256="b" * 64),
            "observed_at": NOW + timedelta(seconds=1),
            "expires_at": NOW + timedelta(seconds=61),
            "max_adverse_price": Decimal("100.5"),
        }
    )
    context = await _running_context(migrated_database, workspace, fixture)
    service = await _revalidating_service(
        migrated_database,
        fixture,
        now=NOW + timedelta(seconds=2),
        quote=changed_quote,
    )

    result = await service.revalidate(context, plan_ref)

    assert result.readiness is PlanReadiness.BLOCKED
    assert result.plan_ref != plan_ref
    assert result.plan.material_hash == fixture.plan.material_hash
    latest = await _plans(migrated_database).read(workspace, fixture.plan.plan_id)
    assert latest is not None
    assert latest.plan_ref == result.plan_ref
    assert latest.readiness is PlanReadiness.BLOCKED
    historical = await _plans(migrated_database).read_version(workspace, plan_ref)
    assert historical is not None and historical.readiness is PlanReadiness.EXPIRED


@pytest.mark.asyncio
async def test_market_quote_crossing_approved_bound_persists_blocked_version(
    migrated_database: MigratedDatabase,
) -> None:
    from decimal import Decimal

    workspace = uuid4()
    fixture = build_fixture(
        request=build_request(
            order_operation=OrderOperation.MARKET,
            quote_overrides={"max_adverse_price": Decimal("100")},
        )
    )
    _, plan_ref = await _adopt(migrated_database, workspace, fixture)
    changed_quote = fixture.request.quote.model_copy(
        update={
            "artifact": ArtifactRef(artifact_id=uuid4(), sha256="c" * 64),
            "price": Decimal("101"),
            "observed_at": NOW + timedelta(seconds=1),
            "expires_at": NOW + timedelta(seconds=61),
            "max_adverse_price": Decimal("100"),
        }
    )
    context = await _running_context(migrated_database, workspace, fixture)
    service = await _revalidating_service(
        migrated_database,
        fixture,
        now=NOW + timedelta(seconds=2),
        quote=changed_quote,
    )

    result = await service.revalidate(context, plan_ref)

    assert result.readiness is PlanReadiness.BLOCKED
    assert result.plan.quantity == fixture.plan.quantity
    assert result.plan_ref != plan_ref
    latest = await _plans(migrated_database).read(workspace, fixture.plan.plan_id)
    assert latest is not None
    assert latest.plan_ref == result.plan_ref
    assert latest.readiness is PlanReadiness.BLOCKED
    historical = await _plans(migrated_database).read_version(workspace, plan_ref)
    assert historical is not None and historical.readiness is PlanReadiness.EXPIRED


@pytest.mark.asyncio
async def test_different_blocked_quote_evidence_produces_distinct_plan_refs(
    migrated_database: MigratedDatabase,
) -> None:
    from decimal import Decimal

    workspace = uuid4()
    fixture = build_fixture(
        request=build_request(
            order_operation=OrderOperation.MARKET,
            quote_overrides={"max_adverse_price": Decimal("100")},
        )
    )
    _, plan_ref = await _adopt(migrated_database, workspace, fixture)

    def quote_at(price: str, suffix: str) -> PlanningQuote:
        return fixture.request.quote.model_copy(
            update={
                "artifact": ArtifactRef(
                    artifact_id=uuid4(),
                    sha256=(suffix * 64)[:64],
                ),
                "price": Decimal(price),
                "observed_at": NOW + timedelta(seconds=1),
                "expires_at": NOW + timedelta(seconds=61),
                "max_adverse_price": Decimal("100"),
            }
        )

    first_context = await _running_context(migrated_database, workspace, fixture)
    first_service = await _revalidating_service(
        migrated_database,
        fixture,
        now=NOW + timedelta(seconds=2),
        quote=quote_at("101", "a"),
    )
    first = await first_service.revalidate(first_context, plan_ref)
    second_context = await _running_context(migrated_database, workspace, fixture)
    second_service = await _revalidating_service(
        migrated_database,
        fixture,
        now=NOW + timedelta(seconds=2),
        quote=quote_at("102", "b"),
    )
    second = await second_service.revalidate(second_context, plan_ref)

    assert first.readiness is PlanReadiness.BLOCKED
    assert second.readiness is PlanReadiness.BLOCKED
    assert first.plan_ref != second.plan_ref
    assert first.checks != second.checks
