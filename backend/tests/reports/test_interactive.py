# T14 安全业务产物契约测试：内部 context_manifest 不可公开、计划只以引用投影。
# 使用合成文档，不连接数据库/模型；持久化归属/指纹由 SQL 回归另行证明。
from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.reports.interactive import (
    DECISION_ARTIFACT_TYPE,
    INTERNAL_ARTIFACT_TYPE,
    MARKET_REPORT_ARTIFACT_TYPE,
    ArtifactBlock,
    DecisionArtifact,
    InteractiveArtifactKind,
    MarketReportArtifact,
    StoredInteractiveArtifact,
    manual_plan_artifact_view,
    parse_public_artifact,
)
from app.shared.agent_types import ArtifactRef, JsonObject, sha256_json


def _stored(artifact_type: str, document: JsonObject) -> StoredInteractiveArtifact:
    return StoredInteractiveArtifact(
        artifact_id=uuid4(),
        workspace_id=uuid4(),
        run_id=uuid4(),
        revision=1,
        artifact_type=artifact_type,
        quality="complete",
        sha256=sha256_json(document),
        document=document,
        created_at=datetime(2026, 11, 25, tzinfo=UTC),
    )


def test_internal_context_manifest_is_never_projected_as_public_artifact() -> None:
    stored = _stored(INTERNAL_ARTIFACT_TYPE, {"blocks": []})
    with pytest.raises(ValueError):
        stored.public_view()


def test_report_and_decision_artifacts_round_trip_through_public_projection() -> None:
    report = MarketReportArtifact(
        blocks=(ArtifactBlock(text="合成市场结构。", evidence_ids=()),),
    )
    decision = DecisionArtifact(
        blocks=(ArtifactBlock(text="合成决策。", evidence_ids=()),),
        no_plan_reasons=("no_valid_candidate",),
        safe_summary="合成摘要。",
    )
    report_view = _stored(
        MARKET_REPORT_ARTIFACT_TYPE,
        report.model_dump(mode="json", by_alias=False),
    ).public_view()
    decision_view = _stored(
        DECISION_ARTIFACT_TYPE,
        decision.model_dump(mode="json", by_alias=False),
    ).public_view()

    assert report_view.artifact_type is InteractiveArtifactKind.MARKET_REPORT
    assert report_view.market_report == report
    assert decision_view.decision == decision
    assert (
        parse_public_artifact(
            artifact_type=MARKET_REPORT_ARTIFACT_TYPE,
            document=report.model_dump(mode="json", by_alias=False),
        )
        == report
    )


def test_manual_plan_projection_carries_only_reference() -> None:
    ref = ArtifactRef(artifact_id=uuid4(), sha256="a" * 64)
    view = manual_plan_artifact_view(
        plan_ref=ref,
        created_at=datetime(2026, 11, 25, tzinfo=UTC),
    )

    assert view.artifact_type is InteractiveArtifactKind.MANUAL_PLAN
    assert view.plan_ref == ref
    assert view.decision is None
    assert view.market_report is None
