# T14 安全投影测试：计划财务值不得进入模型投影、安全事件或普通报告/决策产物。
# 只使用合成计划与内存对象；不访问模型、数据库、账户或交易执行。
from __future__ import annotations

from datetime import UTC, datetime
from typing import cast
from uuid import uuid4

import pytest

from app.agent_runs.events import RunEvent, RunEventType
from app.reports.interactive import (
    ArtifactBlock,
    DecisionArtifact,
    MarketReportArtifact,
    manual_plan_artifact_view,
)
from app.shared.agent_types import JsonValue
from app.trade_planning.contracts import (
    ModelCheckProjection,
    ModelPlanProjection,
    PlanReadiness,
)
from tests.api import agent_fixtures


def _model_projection():
    view = agent_fixtures.plan_view()
    return view, ModelPlanProjection(
        plan_id=view.plan.plan_id,
        plan_ref=view.plan_ref,
        strategy_ref=view.plan.strategy_ref,
        candidate_id=view.plan.candidate.candidate_id,
        product=view.plan.product,
        direction=view.plan.candidate.direction,
        order_operation=view.plan.order_operation,
        readiness=PlanReadiness.READY_FOR_REVIEW,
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


def test_financial_projection_has_no_model_or_event_values() -> None:
    view, projection = _model_projection()
    event = RunEvent(
        run_id=view.plan.plan_id,
        revision=1,
        sequence=1,
        event_type=RunEventType.INTERACTION_APPLIED,
        occurred_at=datetime(2026, 11, 25, 12, tzinfo=UTC),
        payload={"interactionId": str(uuid4()), "revision": 1},
    )
    report = MarketReportArtifact(
        blocks=(ArtifactBlock(text="合成市场结构观察。", evidence_ids=()),),
    )
    decision = DecisionArtifact(
        blocks=(ArtifactBlock(text="当前等待更明确的确认。", evidence_ids=()),),
        no_plan_reasons=("no_valid_candidate",),
        safe_summary="合成决策摘要。",
    )
    plan_artifact = manual_plan_artifact_view(
        plan_ref=view.plan_ref,
        created_at=view.plan.evaluated_at,
    )
    serialized = {
        "model": projection.model_dump(mode="json", by_alias=True),
        "event": event.model_dump(mode="json", by_alias=True),
        "report": report.model_dump(mode="json", by_alias=True),
        "decision": decision.model_dump(mode="json", by_alias=True),
        "planArtifact": plan_artifact.model_dump(mode="json", by_alias=True),
    }
    strings = _all_strings(cast(JsonValue, serialized))
    for value in (
        view.plan.quantity,
        view.plan.notional,
        view.plan.initial_margin,
        view.plan.stop_path_loss,
        view.plan.target_net_reward,
        view.plan.entry_price,
        view.plan.stop_price,
        view.plan.target_price,
    ):
        # 用精确字符串比较，避免 UUID 偶然包含类似 "95" 的片段造成误报。
        if value is not None:
            assert str(value) not in strings


def _all_strings(value: JsonValue) -> set[str]:
    if isinstance(value, str):
        return {value}
    if isinstance(value, dict):
        found: set[str] = set()
        for item in value.values():
            found |= _all_strings(item)
        return found
    if isinstance(value, (list, tuple)):
        found = set()
        for item in value:
            found |= _all_strings(item)
        return found
    return set()


def test_plan_artifact_projection_never_embeds_financial_plan_body() -> None:
    view = agent_fixtures.plan_view()
    artifact = manual_plan_artifact_view(
        plan_ref=view.plan_ref,
        created_at=view.plan.evaluated_at,
    )

    payload = artifact.model_dump(mode="json", by_alias=True)
    assert payload["artifactType"] == "manual_plan"
    assert payload["planRef"]["artifactId"] == str(view.plan_ref.artifact_id)
    assert "plan" not in payload
    assert "checklist" not in payload
    assert "quantity" not in payload


def test_event_payload_rejects_unregistered_financial_fields() -> None:
    with pytest.raises(ValueError):
        RunEvent(
            run_id=uuid4(),
            revision=1,
            sequence=1,
            event_type=RunEventType.INTERACTION_APPLIED,
            occurred_at=datetime(2026, 11, 25, 12, tzinfo=UTC),
            payload={
                "interactionId": str(uuid4()),
                "quantity": "1.9",
            },
        )
