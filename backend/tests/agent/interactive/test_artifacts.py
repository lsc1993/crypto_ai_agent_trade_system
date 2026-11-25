# T14 产物服务测试：报告/决策安全投影、计划引用复核、AP-01 材料与财务隔离。
# 使用合成证据/计划替身；不连接数据库、模型、订单或真实资金。
from __future__ import annotations

from datetime import timedelta
from typing import Any, cast
from uuid import UUID, uuid4

import pytest

from app.agent.interactive.artifacts import InteractiveArtifactService
from app.agent.interactive.model_port import AnalysisStagingError
from app.agent_runs.decisions import ControlAction
from app.agent_runs.interactions import (
    HumanInteraction,
    InteractionDecision,
    InteractionStatus,
)
from app.agent_runs.segments import ExecutionContext, RunFence
from app.reports.interactive import DECISION_ARTIFACT_TYPE, MARKET_REPORT_ARTIFACT_TYPE
from app.shared.agent_types import ArtifactRef, JsonObject
from app.trade_planning.contracts import ManualPlanView, PlanReadiness
from app.trade_planning.ports import ManualPlanRepository
from tests.agent.interactive import graph_fixtures
from tests.api import agent_fixtures


class FakeStore:
    def __init__(self) -> None:
        self.documents: list[tuple[str, JsonObject]] = []

    async def save_business_artifact(
        self,
        fence: RunFence,
        *,
        artifact_type: str,
        quality: str | None,
        document: JsonObject,
    ) -> ArtifactRef:
        _ = fence, quality
        self.documents.append((artifact_type, document))
        from app.shared.agent_types import ArtifactRef as Ref
        from app.shared.agent_types import sha256_json

        return Ref(artifact_id=uuid4(), sha256=sha256_json(document))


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


def _service(
    view: ManualPlanView,
    *,
    answer: tuple[HumanInteraction, InteractionDecision] | None = None,
) -> tuple[InteractiveArtifactService, FakeStore]:
    store = FakeStore()
    service = InteractiveArtifactService(
        store=store,
        plans=cast(ManualPlanRepository, FakePlans(view)),
        reviews=FakeReviewReader(answer),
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
    service, _ = _service(view, answer=(interaction, InteractionDecision.APPROVE))
    answered = await service.answered_for(_context(view))

    assert answered is not None
    assert answered.interaction_id == interaction.interaction_id
    assert answered.material.material_hash == view.plan.material_hash
    assert answered.material.pool_id == view.plan.pool_id
    assert answered.material_refs == (view.plan_ref,)
