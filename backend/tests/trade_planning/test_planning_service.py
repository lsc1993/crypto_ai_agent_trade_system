# 验证 T13 规划服务：读取精确版本、调用 T12 纯计算、不可变暂存、重验与材料变化拒绝。
# 使用内存端口替身证明服务边界；真实 SQL 采纳/占用由 persistence 测试覆盖。
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from typing import Any, cast
from uuid import UUID, uuid4

import pytest

from app.agent_runs.segments import ExecutionContext, RunFence
from app.shared.agent_types import (
    ArtifactRef,
    JsonValue,
    ProductKey,
    VersionRef,
    sha256_json,
)
from app.trade_planning.contracts import (
    ManualChecklist,
    ManualPlanView,
    ManualTradePlan,
    OrderOperation,
    PlanAdoption,
    PlanCommitment,
    PlanCommitmentState,
    PlanningResult,
    PlanReadiness,
    ValidationCheck,
)
from app.trade_planning.input_repository import (
    CurrentPlanningInputs,
    CurrentPlanningView,
    PlanningInputRepository,
    PlanningPool,
)
from app.trade_planning.input_service import PlanningInputService
from app.trade_planning.inputs import (
    CostAssumptions,
    PlanningProfileSnapshot,
    PlanningRiskPolicy,
    VenueRuleSnapshot,
)
from app.trade_planning.readiness import derive_readiness
from app.trade_planning.service import (
    ManualPlanningService,
    PlanningServiceError,
)
from tests.trade_planning.planning_fixtures import (
    NOW,
    STRATEGY_REF,
    build_request,
)


def _context() -> ExecutionContext:
    return ExecutionContext(
        fence=RunFence(
            workspace_id=uuid4(),
            run_id=uuid4(),
            revision=1,
            segment_id=uuid4(),
            owner=uuid4(),
            lease_epoch=1,
        ),
        strategy_ref=STRATEGY_REF,
        tool_catalog_sha256="b" * 64,
        policy_version="interactive_planning_v1",
        budget_authorization_id=uuid4(),
    )


# 精确版本读取替身：只返回构造时冻结的 C3 快照，不查库、不刷新最新版本。
@dataclass
class StaticInputRepository:
    profile: PlanningProfileSnapshot
    policy: PlanningRiskPolicy
    rules: VenueRuleSnapshot
    costs: CostAssumptions
    generation: int = 1
    calls: list[str] = field(default_factory=list[str])
    pool_reads: int = 0
    current_reads: int = 0

    async def get_pool(self, workspace_id: UUID) -> PlanningPool:
        self.pool_reads += 1
        return PlanningPool(
            pool_id=self.profile.pool_id,
            workspace_id=workspace_id,
            generation=self.generation,
        )

    async def get_profile(
        self, workspace_id: UUID, ref: VersionRef
    ) -> PlanningProfileSnapshot | None:
        self.calls.append("profile")
        return self.profile if ref == self.profile.ref else None

    async def get_policy(self, workspace_id: UUID, ref: VersionRef) -> PlanningRiskPolicy | None:
        self.calls.append("policy")
        return self.policy if ref == self.policy.ref else None

    async def get_venue_rules(
        self, workspace_id: UUID, ref: VersionRef
    ) -> VenueRuleSnapshot | None:
        self.calls.append("rules")
        return self.rules if ref == self.rules.ref else None

    async def get_costs(self, workspace_id: UUID, ref: VersionRef | None) -> CostAssumptions | None:
        self.calls.append("costs")
        return self.costs if ref == self.costs.ref else None

    async def resolve_current(self, workspace_id: UUID) -> CurrentPlanningInputs | None:
        self.current_reads += 1
        return CurrentPlanningInputs(
            pool=PlanningPool(
                pool_id=self.profile.pool_id,
                workspace_id=workspace_id,
                generation=self.generation,
            ),
            profile=self.profile,
            policy=self.policy,
            venue_rules=self.rules,
            costs=self.costs,
        )

    async def resolve_current_view(self, workspace_id: UUID) -> CurrentPlanningView:
        current = await self.resolve_current(workspace_id)
        return CurrentPlanningView(
            pool=None if current is None else current.pool,
            current=current,
        )


@dataclass
class FixedCandidateSource:
    candidate: Any
    calls: int = 0

    async def load_candidate(self, context: ExecutionContext, candidate_id: str) -> Any:
        self.calls += 1
        if str(self.candidate.candidate_id) != candidate_id:
            raise PlanningServiceError("planning_candidate_not_found")
        if self.candidate.strategy_ref != context.strategy_ref:
            raise PlanningServiceError("planning_candidate_strategy_mismatch")
        return self.candidate


@dataclass
class FixedQuoteSource:
    quote: Any

    async def load_quote(self, context: ExecutionContext, product: ProductKey) -> Any:
        _ = (context, product)
        return self.quote


# 内存计划仓储：记录 fence、递增版本并返回精确版本视图；不模拟数据库采纳。
@dataclass
class InMemoryPlanRepository:
    versions: list[ManualPlanView] = field(default_factory=list[ManualPlanView])
    staged: list[tuple[RunFence, ManualTradePlan, ManualChecklist, tuple[ValidationCheck, ...]]] = (
        field(
            default_factory=list[
                tuple[RunFence, ManualTradePlan, ManualChecklist, tuple[ValidationCheck, ...]]
            ]
        )
    )
    adoption: PlanAdoption | None = None
    commitment: PlanCommitment | None = None
    after_stage: Callable[[], None] | None = None
    revalidation_markers: dict[tuple[UUID, int], ArtifactRef] = field(
        default_factory=dict[tuple[UUID, int], ArtifactRef]
    )

    async def stage(
        self,
        fence: RunFence,
        plan: ManualTradePlan,
        checklist: ManualChecklist,
        checks: tuple[ValidationCheck, ...],
    ) -> ArtifactRef:
        self.staged.append((fence, plan, checklist, checks))
        payload = {
            "plan": plan.model_dump(mode="json"),
            "checklist": checklist.model_dump(mode="json"),
            "checks": [check.model_dump(mode="json") for check in checks],
        }
        ref = ArtifactRef(
            artifact_id=uuid4(),
            sha256=sha256_json(cast(JsonValue, payload)),
        )
        view = ManualPlanView(
            plan=plan,
            plan_ref=ref,
            checklist=checklist,
            checks=checks,
            adoption=self.adoption,
            commitment=self.commitment,
            readiness=derive_readiness(
                plan,
                checks,
                now=NOW,
                pool_generation=plan.pool_generation,
                adoption=self.adoption,
                commitment=self.commitment,
            ),
            server_now=NOW,
            pool_generation=plan.pool_generation,
            checked_at=max(
                (check.time for check in checks if check.time is not None),
                default=None,
            ),
            expires_at=plan.expires_at,
        )
        self.versions.append(view)
        if self.after_stage is not None:
            self.after_stage()
        return ref

    async def stage_revalidation(
        self,
        fence: RunFence,
        plan: ManualTradePlan,
        checklist: ManualChecklist,
        checks: tuple[ValidationCheck, ...],
    ) -> ArtifactRef:
        # 内存替身模拟 SQL 标记：同一 run/revision 重排时复用第一次版本。
        marker = self.revalidation_markers.get((fence.run_id, fence.revision))
        if marker is not None:
            return marker
        ref = await self.stage(fence, plan, checklist, checks)
        self.revalidation_markers[(fence.run_id, fence.revision)] = ref
        return ref

    async def read(self, workspace_id: UUID, plan_id: UUID) -> ManualPlanView | None:
        _ = workspace_id
        matches = [view for view in self.versions if view.plan.plan_id == plan_id]
        if not matches:
            return None
        return self._refresh(matches[-1])

    async def read_version(
        self, workspace_id: UUID, plan_ref: ArtifactRef
    ) -> ManualPlanView | None:
        _ = workspace_id
        view = next((view for view in self.versions if view.plan_ref == plan_ref), None)
        if view is None:
            return None
        return self._refresh(view)

    def _refresh(self, view: ManualPlanView) -> ManualPlanView:
        return view.model_copy(
            update={
                "adoption": self.adoption,
                "commitment": self.commitment,
                "readiness": derive_readiness(
                    view.plan,
                    view.checks,
                    now=NOW,
                    pool_generation=view.plan.pool_generation,
                    adoption=self.adoption,
                    commitment=self.commitment,
                ),
                "server_now": NOW,
            }
        )


def _inputs() -> tuple[StaticInputRepository, Any]:
    request = build_request()
    repository = StaticInputRepository(
        profile=request.profile,
        policy=request.policy,
        rules=request.rules,
        costs=request.costs,
        generation=request.refs.pool_generation,
    )
    return repository, request


def _service(
    repository: StaticInputRepository,
    request: Any,
    *,
    quote: Any | None = None,
    plan_repository: InMemoryPlanRepository | None = None,
) -> tuple[ManualPlanningService, InMemoryPlanRepository]:
    plans = plan_repository or InMemoryPlanRepository()
    service = ManualPlanningService(
        input_repository=repository,
        candidate_source=FixedCandidateSource(request.candidate),
        quote_source=FixedQuoteSource(quote or request.quote),
        plan_repository=plans,
        clock=lambda: NOW,
    )
    return service, plans


@pytest.mark.asyncio
async def test_pool_and_refs_share_one_consistent_current_read() -> None:
    inputs, _ = _inputs()
    service = PlanningInputService(
        cast(PlanningInputRepository, inputs),
        clock=lambda: NOW,
    )

    pool, refs = await service.get_pool_and_refs(uuid4())

    assert inputs.current_reads == 1
    assert inputs.pool_reads == 0
    assert pool is not None and refs is not None
    assert refs.pool_generation == pool.generation


# 只提供单次视图读的仓储替身；get_pool 若被调用会暴露第二次读取。
@dataclass
class ViewInputRepository:
    view: CurrentPlanningView
    view_reads: int = 0
    pool_reads: int = 0

    async def resolve_current_view(self, workspace_id: UUID) -> CurrentPlanningView:
        _ = workspace_id
        self.view_reads += 1
        return self.view

    async def get_pool(self, workspace_id: UUID) -> PlanningPool | None:
        _ = workspace_id
        self.pool_reads += 1
        return None


@pytest.mark.asyncio
async def test_pool_and_refs_express_no_pool_pool_without_profile_and_complete() -> None:
    workspace = uuid4()
    no_pool = ViewInputRepository(CurrentPlanningView(pool=None, current=None))
    no_pool_service = PlanningInputService(
        cast(PlanningInputRepository, no_pool),
        clock=lambda: NOW,
    )
    assert await no_pool_service.get_pool_and_refs(workspace) == (None, None)
    assert no_pool.view_reads == 1
    assert no_pool.pool_reads == 0

    _, request = _inputs()
    pool = PlanningPool(
        pool_id=request.profile.pool_id,
        workspace_id=workspace,
        generation=request.refs.pool_generation,
    )
    without_profile = ViewInputRepository(CurrentPlanningView(pool=pool, current=None))
    without_profile_service = PlanningInputService(
        cast(PlanningInputRepository, without_profile),
        clock=lambda: NOW,
    )
    assert await without_profile_service.get_pool_and_refs(workspace) == (pool, None)
    assert without_profile.view_reads == 1
    assert without_profile.pool_reads == 0

    complete = CurrentPlanningInputs(
        pool=pool,
        profile=request.profile,
        policy=request.policy,
        venue_rules=request.rules,
        costs=request.costs,
    )
    complete_repo = ViewInputRepository(CurrentPlanningView(pool=pool, current=complete))
    complete_service = PlanningInputService(
        cast(PlanningInputRepository, complete_repo),
        clock=lambda: NOW,
    )
    complete_pool, refs = await complete_service.get_pool_and_refs(workspace)
    assert complete_pool is pool
    assert refs is not None
    assert refs.profile == request.profile.ref
    assert refs.pool_generation == pool.generation
    assert complete_repo.view_reads == 1
    assert complete_repo.pool_reads == 0


@pytest.mark.asyncio
async def test_pool_and_refs_returns_generation_for_verified_legacy_view() -> None:
    # 旧版快照在视图层被标记 legacy 时，池代次仍可返回；refs 为空，页面可新建版本。
    workspace = uuid4()
    pool = PlanningPool(
        pool_id=uuid4(),
        workspace_id=workspace,
        generation=7,
    )
    repository = ViewInputRepository(CurrentPlanningView(pool=pool, current=None, legacy=True))
    service = PlanningInputService(
        cast(PlanningInputRepository, repository),
        clock=lambda: NOW,
    )

    assert await service.get_pool_and_refs(workspace) == (pool, None)
    assert repository.view_reads == 1
    assert repository.pool_reads == 0


@pytest.mark.asyncio
async def test_pool_and_refs_read_a_profile_completed_during_interleaving_once() -> None:
    # 模拟“第一次读取尚无 profile，随后资料补齐”的交错：服务只使用一次视图读取，
    # 已补齐的响应同时携带新代次与完整 refs，不会出现新 gen + 旧空 refs。
    workspace = uuid4()
    _, request = _inputs()
    pool = PlanningPool(
        pool_id=request.profile.pool_id,
        workspace_id=workspace,
        generation=request.refs.pool_generation,
    )
    repository = ViewInputRepository(CurrentPlanningView(pool=pool, current=None))
    service = PlanningInputService(
        cast(PlanningInputRepository, repository),
        clock=lambda: NOW,
    )
    assert await service.get_pool_and_refs(workspace) == (pool, None)

    repository.view = CurrentPlanningView(
        pool=pool,
        current=CurrentPlanningInputs(
            pool=pool,
            profile=request.profile,
            policy=request.policy,
            venue_rules=request.rules,
            costs=request.costs,
        ),
    )
    completed_pool, refs = await service.get_pool_and_refs(workspace)
    assert completed_pool is pool
    assert refs is not None
    assert refs.pool_generation == pool.generation
    assert refs.profile == request.profile.ref
    assert repository.view_reads == 2
    assert repository.pool_reads == 0


@pytest.mark.asyncio
async def test_build_rejects_run_product_that_differs_from_planning_profile() -> None:
    inputs, request = _inputs()
    service, _ = _service(inputs, request)
    eth = ProductKey(
        venue="binance_usdm",
        symbol="ETHUSDT",
        settlement="USDT",
        kind="linear_perpetual",
    )
    with pytest.raises(PlanningServiceError) as error:
        await service.build(
            _context(),
            str(request.candidate.candidate_id),
            request.refs,
            expected_product=eth,
        )
    assert error.value.code == "planning_product_mismatch"


@pytest.mark.asyncio
async def test_build_stages_deterministic_plan_and_hides_financial_values_from_model() -> None:
    inputs, request = _inputs()
    service, plans = _service(inputs, request)
    context = _context()

    result = await service.build(context, str(request.candidate.candidate_id), request.refs)

    assert isinstance(result, PlanningResult)
    assert result.readiness is PlanReadiness.READY_FOR_REVIEW
    assert result.plan.material_hash == result.plan.compute_material_hash()
    assert result.plan.candidate == request.candidate
    assert result.plan.expires_at == result.checklist.expires_at
    assert result.plan_ref == plans.versions[0].plan_ref
    assert plans.staged[0][0] == context.fence
    assert result.checklist.checks == result.checks

    projected = json.loads(result.model_projection.model_dump_json(by_alias=False))
    forbidden = {
        "quantity",
        "notional",
        "initial_margin",
        "stop_path_loss",
        "target_net_reward",
        "planning_capital",
        "available_margin",
        "max_risk_per_trade",
    }
    assert forbidden.isdisjoint(projected)
    assert all(forbidden.isdisjoint(check) for check in projected["checks"])


@pytest.mark.asyncio
async def test_build_rejects_candidate_from_another_strategy() -> None:
    inputs, request = _inputs()
    service = ManualPlanningService(
        input_repository=inputs,
        candidate_source=FixedCandidateSource(request.candidate),
        quote_source=FixedQuoteSource(request.quote),
        plan_repository=InMemoryPlanRepository(),
        clock=lambda: NOW,
    )
    other_context = _context().model_copy(
        update={"strategy_ref": VersionRef(version_id=uuid4(), sha256="c" * 64)}
    )

    with pytest.raises(PlanningServiceError) as error:
        await service.build(
            other_context,
            str(request.candidate.candidate_id),
            request.refs,
        )
    assert error.value.code == "planning_candidate_strategy_mismatch"


@pytest.mark.asyncio
async def test_build_rejects_missing_exact_input_version() -> None:
    inputs, request = _inputs()
    inputs.costs = request.costs.model_copy(
        update={"ref": VersionRef(version_id=uuid4(), sha256="d" * 64)}
    )
    service, _ = _service(inputs, request)

    with pytest.raises(PlanningServiceError) as error:
        await service.build(_context(), str(request.candidate.candidate_id), request.refs)
    assert error.value.code == "planning_inputs_unavailable"


@pytest.mark.asyncio
async def test_revalidate_appends_new_check_version_without_extending_plan_expiry() -> None:
    inputs, request = _inputs()
    service, plans = _service(inputs, request)
    context = _context()
    built = await service.build(context, str(request.candidate.candidate_id), request.refs)
    original_view = plans.versions[-1]
    fresh_quote = request.quote.model_copy(
        update={
            "artifact": ArtifactRef(artifact_id=uuid4(), sha256="e" * 64),
            "observed_at": NOW + timedelta(seconds=5),
            "expires_at": NOW + timedelta(seconds=65),
        }
    )
    revalidating = ManualPlanningService(
        input_repository=inputs,
        candidate_source=FixedCandidateSource(request.candidate),
        quote_source=FixedQuoteSource(fresh_quote),
        plan_repository=plans,
        clock=lambda: NOW + timedelta(seconds=10),
    )

    result = await revalidating.revalidate(context, built.plan_ref)

    assert result.plan.plan_id == built.plan.plan_id
    assert result.plan.expires_at == built.plan.expires_at
    assert result.plan.material_hash == built.plan.material_hash
    assert result.plan_ref != built.plan_ref
    assert original_view.plan_ref == built.plan_ref
    assert len(plans.versions) == 2


@pytest.mark.asyncio
async def test_revalidate_same_run_reuses_persisted_check_version_on_reclaim() -> None:
    inputs, request = _inputs()
    service, plans = _service(inputs, request)
    context = _context()
    built = await service.build(context, str(request.candidate.candidate_id), request.refs)

    first = await service.revalidate(context, built.plan_ref)
    assert len(plans.versions) == 2

    # 同一 run/revision 重排时不追加第二个检查版本；即使上层重复调用服务，
    # 仓储标记也会返回第一次持久化的引用。
    second = await service.revalidate(context, built.plan_ref)
    assert second.plan_ref == first.plan_ref
    assert len(plans.versions) == 2


@pytest.mark.asyncio
async def test_revalidate_keeps_adoption_and_can_become_ready_for_manual_execution() -> None:
    inputs, request = _inputs()
    service, plans = _service(inputs, request)
    context = _context()
    built = await service.build(context, str(request.candidate.candidate_id), request.refs)
    adoption = PlanAdoption(
        plan_id=built.plan.plan_id,
        plan_ref=built.plan_ref,
        material_hash=built.plan.material_hash,
        pool_id=built.plan.pool_id,
        pool_generation=built.plan.pool_generation,
        interaction_id=uuid4(),
        run_id=context.fence.run_id,
        revision=1,
        adopted_at=NOW,
    )
    plans.adoption = adoption
    plans.commitment = PlanCommitment(
        commitment_id=uuid4(),
        plan_id=built.plan.plan_id,
        plan_ref=built.plan_ref,
        pool_id=built.plan.pool_id,
        pool_generation=built.plan.pool_generation,
        state=PlanCommitmentState.ACTIVE,
        basis="user_approved",
        created_at=NOW,
        updated_at=NOW,
        resolved_at=None,
    )
    fresh_quote = request.quote.model_copy(
        update={
            "artifact": ArtifactRef(artifact_id=uuid4(), sha256="f" * 64),
            "observed_at": NOW + timedelta(seconds=5),
            "expires_at": NOW + timedelta(seconds=65),
        }
    )
    revalidating = ManualPlanningService(
        input_repository=inputs,
        candidate_source=FixedCandidateSource(request.candidate),
        quote_source=FixedQuoteSource(fresh_quote),
        plan_repository=plans,
        clock=lambda: NOW + timedelta(seconds=10),
    )

    result = await revalidating.revalidate(context, built.plan_ref)

    assert result.adoption == adoption
    assert result.commitment is not None
    assert result.readiness is PlanReadiness.READY_FOR_MANUAL_EXECUTION


@pytest.mark.asyncio
async def test_market_revalidation_rejects_changed_adverse_price_bound() -> None:
    base = build_request(
        order_operation=OrderOperation.MARKET,
        quote_overrides={"max_adverse_price": Decimal("100")},
    )
    inputs = StaticInputRepository(
        profile=base.profile,
        policy=base.policy,
        rules=base.rules,
        costs=base.costs,
        generation=base.refs.pool_generation,
    )
    service, plans = _service(inputs, base)
    context = _context()
    built = await service.build(
        context,
        str(base.candidate.candidate_id),
        base.refs,
        order_operation=OrderOperation.MARKET,
    )
    changed_quote = base.quote.model_copy(
        update={
            "artifact": ArtifactRef(artifact_id=uuid4(), sha256="a" * 64),
            "observed_at": NOW + timedelta(seconds=5),
            "expires_at": NOW + timedelta(seconds=65),
            "max_adverse_price": Decimal("100.5"),
        }
    )
    revalidating = ManualPlanningService(
        input_repository=inputs,
        candidate_source=FixedCandidateSource(base.candidate),
        quote_source=FixedQuoteSource(changed_quote),
        plan_repository=plans,
        clock=lambda: NOW + timedelta(seconds=10),
    )

    result = await revalidating.revalidate(context, built.plan_ref)

    assert result.readiness is PlanReadiness.BLOCKED
    assert result.plan_ref != built.plan_ref
    assert result.plan.material_hash == built.plan.material_hash


@pytest.mark.asyncio
async def test_limit_plan_material_hash_ignores_quote_observation() -> None:
    inputs, request = _inputs()
    service, _ = _service(inputs, request)
    context = _context()
    first = await service.build(context, str(request.candidate.candidate_id), request.refs)
    fresh_quote = request.quote.model_copy(
        update={
            "artifact": ArtifactRef(artifact_id=uuid4(), sha256="b" * 64),
            "price": Decimal("101"),
            "observed_at": NOW + timedelta(seconds=5),
            "expires_at": NOW + timedelta(seconds=65),
        }
    )
    second_service = ManualPlanningService(
        input_repository=inputs,
        candidate_source=FixedCandidateSource(request.candidate),
        quote_source=FixedQuoteSource(fresh_quote),
        plan_repository=InMemoryPlanRepository(),
        clock=lambda: NOW + timedelta(seconds=10),
    )
    second = await second_service.build(context, str(request.candidate.candidate_id), request.refs)

    assert second.plan.material_hash == first.plan.material_hash


@pytest.mark.asyncio
async def test_revalidate_rejects_context_for_another_strategy() -> None:
    inputs, request = _inputs()
    service, _ = _service(inputs, request)
    built = await service.build(_context(), str(request.candidate.candidate_id), request.refs)
    other_context = _context().model_copy(
        update={"strategy_ref": VersionRef(version_id=uuid4(), sha256="9" * 64)}
    )

    with pytest.raises(PlanningServiceError) as error:
        await service.revalidate(other_context, built.plan_ref)
    assert error.value.code == "planning_strategy_mismatch"


@pytest.mark.asyncio
async def test_revalidate_returns_state_from_post_stage_authoritative_view() -> None:
    inputs, request = _inputs()
    service, plans = _service(inputs, request)
    context = _context()
    built = await service.build(context, str(request.candidate.candidate_id), request.refs)
    adoption = PlanAdoption(
        plan_id=built.plan.plan_id,
        plan_ref=built.plan_ref,
        material_hash=built.plan.material_hash,
        pool_id=built.plan.pool_id,
        pool_generation=built.plan.pool_generation,
        interaction_id=uuid4(),
        run_id=context.fence.run_id,
        revision=1,
        adopted_at=NOW,
    )
    commitment = PlanCommitment(
        commitment_id=uuid4(),
        plan_id=built.plan.plan_id,
        plan_ref=built.plan_ref,
        pool_id=built.plan.pool_id,
        pool_generation=built.plan.pool_generation,
        state=PlanCommitmentState.ACTIVE,
        basis="user_approved",
        created_at=NOW,
        updated_at=NOW,
        resolved_at=None,
    )
    plans.adoption = adoption
    plans.commitment = commitment
    fresh_quote = request.quote.model_copy(
        update={
            "artifact": ArtifactRef(artifact_id=uuid4(), sha256="7" * 64),
            "observed_at": NOW + timedelta(seconds=1),
            "expires_at": NOW + timedelta(seconds=61),
        }
    )
    revalidating = ManualPlanningService(
        input_repository=inputs,
        candidate_source=FixedCandidateSource(request.candidate),
        quote_source=FixedQuoteSource(fresh_quote),
        plan_repository=plans,
        clock=lambda: NOW + timedelta(seconds=2),
    )

    def mark_unresolved() -> None:
        plans.commitment = commitment.model_copy(update={"state": PlanCommitmentState.UNRESOLVED})

    plans.after_stage = mark_unresolved
    result = await revalidating.revalidate(context, built.plan_ref)

    assert result.readiness is PlanReadiness.EXPIRED
    assert result.commitment is not None
    assert result.commitment.state is PlanCommitmentState.UNRESOLVED
