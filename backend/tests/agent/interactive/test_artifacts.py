# T14 产物服务测试：报告/决策安全投影、计划引用复核、AP-01 材料与财务隔离。
# 使用合成证据/计划替身；不连接数据库、模型、订单或真实资金。
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import timedelta
from typing import Any, cast
from uuid import UUID, uuid4

import pytest

from app.agent.interactive.artifacts import InteractiveArtifactService
from app.agent.interactive.model_port import AnalysisStagingError, ClaimFactRef
from app.agent_runs.decisions import ControlAction
from app.agent_runs.interactions import (
    HumanInteraction,
    InteractionDecision,
    InteractionStatus,
)
from app.agent_runs.segments import ExecutionContext, RunFence
from app.reports.interactive import DECISION_ARTIFACT_TYPE, MARKET_REPORT_ARTIFACT_TYPE
from app.shared.agent_types import ArtifactRef, JsonObject, ProductKey
from app.trade_planning.contracts import ManualPlanView, PlanReadiness
from app.trade_planning.ports import ManualPlanRepository
from tests.agent.interactive import graph_fixtures
from tests.api import agent_fixtures


class FakeStore:
    def __init__(self) -> None:
        self.documents: list[tuple[str, JsonObject]] = []
        self.fail = False

    async def save_business_artifacts(
        self,
        fence: RunFence,
        artifacts: Sequence[tuple[str, str | None, JsonObject]],
    ) -> tuple[ArtifactRef, ...]:
        _ = fence
        if self.fail:
            raise RuntimeError("synthetic storage failure")
        from app.shared.agent_types import ArtifactRef as Ref
        from app.shared.agent_types import sha256_json

        refs: list[Ref] = []
        for artifact_type, _quality, document in artifacts:
            self.documents.append((artifact_type, document))
            refs.append(Ref(artifact_id=uuid4(), sha256=sha256_json(document)))
        return tuple(refs)


class FakePlans:
    def __init__(self, view: ManualPlanView) -> None:
        self.view = view

    async def read(self, workspace_id: UUID, plan_id: UUID) -> ManualPlanView | None:
        _ = workspace_id, plan_id
        return self.view

    async def read_version(
        self,
        workspace_id: UUID,
        plan_ref: ArtifactRef,
    ) -> ManualPlanView | None:
        _ = workspace_id
        return self.view if plan_ref == self.view.plan_ref else None

    async def stage(self, *args: Any, **kwargs: Any) -> ArtifactRef:
        _ = args, kwargs
        raise AssertionError("not used")


class FakeReviewReader:
    def __init__(
        self,
        answer: tuple[HumanInteraction, InteractionDecision] | None = None,
    ) -> None:
        self.answer = answer

    async def latest_answered_plan_review(
        self,
        workspace_id: UUID,
        run_id: UUID,
        revision: int,
    ) -> tuple[HumanInteraction, InteractionDecision] | None:
        _ = workspace_id, run_id, revision
        return self.answer


class FakeFacts:
    def __init__(self, facts: Mapping[str, frozenset[UUID]]) -> None:
        self.facts = dict(facts)
        self.calls = 0

    async def allowed_facts(
        self,
        context: ExecutionContext,
        snapshot: object,
    ) -> Mapping[str, frozenset[UUID]]:
        _ = context, snapshot
        self.calls += 1
        return self.facts


class FakeRuns:
    def __init__(self, snapshot: Any) -> None:
        self.snapshot = snapshot

    async def get(self, workspace_id: UUID, run_id: UUID) -> Any:
        _ = workspace_id, run_id
        return self.snapshot


def _service(
    view: ManualPlanView,
    *,
    answer: tuple[HumanInteraction, InteractionDecision] | None = None,
    facts: FakeFacts | None = None,
    runs: FakeRuns | None = None,
    planning_enabled: bool = True,
) -> tuple[InteractiveArtifactService, FakeStore]:
    store = FakeStore()
    service = InteractiveArtifactService(
        store=store,
        plans=cast(ManualPlanRepository, FakePlans(view)),
        reviews=FakeReviewReader(answer),
        facts=facts,
        runs=runs,
        planning_enabled=planning_enabled,
        clock=lambda: graph_fixtures.NOW,
    )
    return service, store


def _context(view: ManualPlanView) -> ExecutionContext:
    base = graph_fixtures.context()
    return base.model_copy(
        update={
            "strategy_ref": view.plan.strategy_ref,
            "evidence_epoch": graph_fixtures.evidence_epoch(),
        }
    )


@pytest.mark.asyncio
async def test_report_and_decision_stage_without_plan_financial_values() -> None:
    view = agent_fixtures.plan_view()
    service, store = _service(view)
    context = _context(view)
    analysis = graph_fixtures.final_analysis(
        plan_ref=view.plan_ref,
        selected_candidate_id=str(view.plan.candidate.candidate_id),
    )

    refs = await service.validate_and_stage(context, analysis)

    assert len(refs) == 3
    assert refs[-1] == view.plan_ref
    assert [item[0] for item in store.documents] == [
        MARKET_REPORT_ARTIFACT_TYPE,
        DECISION_ARTIFACT_TYPE,
    ]
    serialized = repr(store.documents)
    # 计划财务正文不得进入公开报告/决策文档。
    for value in (
        view.plan.quantity,
        view.plan.notional,
        view.plan.initial_margin,
        view.plan.stop_path_loss,
        view.plan.target_net_reward,
    ):
        assert str(value) not in serialized


@pytest.mark.asyncio
async def test_unverified_numeric_text_and_fact_references_are_rejected() -> None:
    view = agent_fixtures.plan_view()
    context = _context(view)
    base = graph_fixtures.final_analysis()
    numeric_block = base.market_blocks[0].model_copy(update={"text": "价格 100 USDT 正在突破。"})
    numeric = base.model_copy(update={"market_blocks": (numeric_block,)})
    numeric_service, numeric_store = _service(view)
    with pytest.raises(AnalysisStagingError) as numeric_error:
        await numeric_service.validate_and_stage(context, numeric)
    assert numeric_error.value.code == "analysis_numeric_claim"
    assert numeric_store.documents == []

    summary = base.model_copy(update={"safe_summary": "目标价 120 USDT。"})
    with pytest.raises(AnalysisStagingError) as summary_error:
        await _service(view)[0].validate_and_stage(context, summary)
    assert summary_error.value.code == "analysis_numeric_claim"

    fact_block = base.market_blocks[0].model_copy(
        update={"fact_refs": (ClaimFactRef(target="market_structure", fact_id="known_fact"),)}
    )
    fact_analysis = base.model_copy(update={"market_blocks": (fact_block,)})
    with pytest.raises(AnalysisStagingError) as fact_error:
        await _service(view)[0].validate_and_stage(context, fact_analysis)
    assert fact_error.value.code == "analysis_fact_catalog_unavailable"

    mismatch_service, mismatch_store = _service(
        view,
        facts=FakeFacts({"known_fact": frozenset({uuid4()})}),
    )
    with pytest.raises(AnalysisStagingError) as mismatch_error:
        await mismatch_service.validate_and_stage(context, fact_analysis)
    assert mismatch_error.value.code == "analysis_fact_evidence_mismatch"
    assert mismatch_store.documents == []

    marker_block = base.market_blocks[0].model_copy(
        update={"text": "旧格式引用 [[fact:abcdefabcdefabcdefabcdef]]。"}
    )
    marker = base.model_copy(update={"market_blocks": (marker_block,)})
    with pytest.raises(AnalysisStagingError) as marker_error:
        await _service(view)[0].validate_and_stage(context, marker)
    assert marker_error.value.code == "analysis_inline_fact_marker"

    facts = FakeFacts({"known_fact": frozenset(fact_block.evidence_ids)})
    valid_service, valid_store = _service(view, facts=facts)
    refs = await valid_service.validate_and_stage(context, fact_analysis)
    assert len(refs) == 2
    assert facts.calls == 1
    assert len(valid_store.documents) == 2


@pytest.mark.asyncio
async def test_plan_reference_is_rejected_when_planning_is_disabled() -> None:
    view = agent_fixtures.plan_view()
    service, store = _service(view, planning_enabled=False)
    with pytest.raises(AnalysisStagingError) as error:
        await service.validate_and_stage(
            _context(view),
            graph_fixtures.final_analysis(
                plan_ref=view.plan_ref,
                selected_candidate_id=str(view.plan.candidate.candidate_id),
            ),
        )
    assert error.value.code == "manual_planning_disabled"
    assert store.documents == []


@pytest.mark.asyncio
async def test_direct_plan_reference_must_match_current_run_product() -> None:
    view = agent_fixtures.plan_view()
    base = agent_fixtures.snapshot()
    eth = ProductKey(
        venue="binance_usdm",
        symbol="ETHUSDT",
        settlement="USDT",
        kind="linear_perpetual",
    )
    snapshot = base.model_copy(update={"input": base.input.model_copy(update={"product": eth})})
    service, store = _service(view, runs=FakeRuns(snapshot))

    with pytest.raises(AnalysisStagingError) as error:
        await service.validate_and_stage(
            _context(view),
            graph_fixtures.final_analysis(
                plan_ref=view.plan_ref,
                selected_candidate_id=str(view.plan.candidate.candidate_id),
            ),
        )
    assert error.value.code == "plan_product_mismatch"
    assert store.documents == []


@pytest.mark.asyncio
async def test_plan_validation_happens_before_any_public_artifact_is_written() -> None:
    view = agent_fixtures.plan_view()
    blocked = view.model_copy(update={"readiness": PlanReadiness.BLOCKED})
    blocked_service, blocked_store = _service(blocked)
    with pytest.raises(AnalysisStagingError):
        await blocked_service.validate_and_stage(
            _context(view),
            graph_fixtures.final_analysis(
                plan_ref=view.plan_ref,
                selected_candidate_id=str(view.plan.candidate.candidate_id),
            ),
        )
    assert blocked_store.documents == []

    failing_service, failing_store = _service(view)
    failing_store.fail = True
    with pytest.raises(RuntimeError):
        await failing_service.validate_and_stage(
            _context(view),
            graph_fixtures.final_analysis(
                plan_ref=view.plan_ref,
                selected_candidate_id=str(view.plan.candidate.candidate_id),
            ),
        )
    assert failing_store.documents == []


@pytest.mark.asyncio
async def test_plan_staging_rejects_unknown_evidence_blocked_and_expired_plan() -> None:
    view = agent_fixtures.plan_view()
    service, _ = _service(view)
    context = _context(view)
    bad_evidence = graph_fixtures.final_analysis(
        plan_ref=view.plan_ref,
        selected_candidate_id=str(view.plan.candidate.candidate_id),
        evidence_id=uuid4(),
    )
    with pytest.raises(AnalysisStagingError) as evidence_error:
        await service.validate_and_stage(context, bad_evidence)
    assert evidence_error.value.code == "analysis_evidence_unknown"

    blocked = view.model_copy(update={"readiness": PlanReadiness.BLOCKED})
    blocked_service, _ = _service(blocked)
    with pytest.raises(AnalysisStagingError) as blocked_error:
        await blocked_service.validate_and_stage(
            context,
            graph_fixtures.final_analysis(
                plan_ref=view.plan_ref,
                selected_candidate_id=str(view.plan.candidate.candidate_id),
            ),
        )
    assert blocked_error.value.code == "plan_not_ready_for_review"

    expired_plan = view.plan.model_copy(
        update={
            "expires_at": graph_fixtures.NOW - timedelta(minutes=1),
        }
    )
    expired = view.model_copy(update={"plan": expired_plan})
    expired_service, _ = _service(expired)
    with pytest.raises(AnalysisStagingError) as expired_error:
        await expired_service.validate_and_stage(
            context,
            graph_fixtures.final_analysis(
                plan_ref=view.plan_ref,
                selected_candidate_id=str(expired_plan.candidate.candidate_id),
            ),
        )
    assert expired_error.value.code == "plan_expired"


@pytest.mark.asyncio
async def test_answered_plan_review_uses_plan_semantic_material() -> None:
    view = agent_fixtures.plan_view()
    interaction = HumanInteraction(
        interaction_id=uuid4(),
        workspace_id=graph_fixtures.SYNTHETIC_WORKSPACE_ID,
        run_id=graph_fixtures.SYNTHETIC_RUN_ID,
        revision=1,
        action=ControlAction.ADOPT_MANUAL_PLAN,
        status=InteractionStatus.ANSWERED,
        material_hash=view.plan.material_hash,
        state_version=1,
        expires_at=graph_fixtures.NOW + timedelta(hours=1),
        material_refs=(view.plan_ref,),
        safe_reason="plan_requires_review",
        created_at=graph_fixtures.NOW,
        published_at=graph_fixtures.NOW,
        responded_at=graph_fixtures.NOW,
    )
    service, _ = _service(
        view,
        answer=(interaction, InteractionDecision.APPROVE),
        runs=FakeRuns(agent_fixtures.snapshot()),
    )
    answered = await service.answered_for(_context(view))

    assert answered is not None
    assert answered.interaction_id == interaction.interaction_id
    assert answered.material.material_hash == view.plan.material_hash
    assert answered.material.pool_id == view.plan.pool_id
    assert answered.material_refs == (view.plan_ref,)


@pytest.mark.asyncio
async def test_answered_plan_review_restore_rejects_cross_product_material() -> None:
    # 旧版本可能已持久化同策略、跨产品 AP-01；恢复路径必须重做产品比较，
    # 在形成采纳提案前拒绝，而不是信任旧待办材料。
    view = agent_fixtures.plan_view()
    interaction = HumanInteraction(
        interaction_id=uuid4(),
        workspace_id=graph_fixtures.SYNTHETIC_WORKSPACE_ID,
        run_id=graph_fixtures.SYNTHETIC_RUN_ID,
        revision=1,
        action=ControlAction.ADOPT_MANUAL_PLAN,
        status=InteractionStatus.ANSWERED,
        material_hash=view.plan.material_hash,
        state_version=1,
        expires_at=graph_fixtures.NOW + timedelta(hours=1),
        material_refs=(view.plan_ref,),
        safe_reason="plan_requires_review",
        created_at=graph_fixtures.NOW,
        published_at=graph_fixtures.NOW,
        responded_at=graph_fixtures.NOW,
    )
    base = agent_fixtures.snapshot()
    eth = ProductKey(
        venue="binance_usdm",
        symbol="ETHUSDT",
        settlement="USDT",
        kind="linear_perpetual",
    )
    cross_product = base.model_copy(
        update={"input": base.input.model_copy(update={"product": eth})}
    )
    service, _ = _service(
        view,
        answer=(interaction, InteractionDecision.APPROVE),
        runs=FakeRuns(cross_product),
    )

    with pytest.raises(AnalysisStagingError) as error:
        await service.answered_for(_context(view))
    assert error.value.code == "plan_product_mismatch"


@pytest.mark.asyncio
async def test_answered_plan_review_restore_fails_closed_without_run_snapshot() -> None:
    # 没有运行仓储时无法证明产品归属，恢复必须 fail-closed，不能跳过产品比较。
    view = agent_fixtures.plan_view()
    interaction = HumanInteraction(
        interaction_id=uuid4(),
        workspace_id=graph_fixtures.SYNTHETIC_WORKSPACE_ID,
        run_id=graph_fixtures.SYNTHETIC_RUN_ID,
        revision=1,
        action=ControlAction.ADOPT_MANUAL_PLAN,
        status=InteractionStatus.ANSWERED,
        material_hash=view.plan.material_hash,
        state_version=1,
        expires_at=graph_fixtures.NOW + timedelta(hours=1),
        material_refs=(view.plan_ref,),
        safe_reason="plan_requires_review",
        created_at=graph_fixtures.NOW,
        published_at=graph_fixtures.NOW,
        responded_at=graph_fixtures.NOW,
    )
    service, _ = _service(
        view,
        answer=(interaction, InteractionDecision.APPROVE),
    )

    with pytest.raises(AnalysisStagingError) as error:
        await service.answered_for(_context(view))
    assert error.value.code == "plan_product_unverified"
