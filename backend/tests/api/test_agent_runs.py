# T14 Agent 运行读取 API：任务分页/详情、消息重读、交互、产物和事件补拉。
# 只使用注入替身，证明 HTTP 契约与安全投影；SQL/worker 事务由持久化回归另行验证。
from __future__ import annotations

from dataclasses import replace
from typing import cast
from uuid import UUID, uuid4

import httpx
import pytest

from app.agent_runs.contracts import RunStatus
from app.agent_runs.events import RunEvent, RunEventType
from app.agent_runs.messages import MessageKind, RecordedUserMessage
from app.main import create_app
from app.reports.interactive import (
    MARKET_REPORT_ARTIFACT_TYPE,
    MarketReportArtifact,
    StoredInteractiveArtifact,
)
from app.shared.agent_types import ArtifactRef, JsonValue, sha256_json
from app.shared.config import AppSettings
from tests.api import agent_fixtures as fixtures


def _stored_report(run_id: UUID) -> StoredInteractiveArtifact:
    document = MarketReportArtifact(
        blocks=(),
        limitations=(),
    ).model_dump(mode="json", by_alias=False)
    return StoredInteractiveArtifact(
        artifact_id=uuid4(),
        workspace_id=fixtures.WORKSPACE,
        run_id=run_id,
        revision=1,
        artifact_type=MARKET_REPORT_ARTIFACT_TYPE,
        quality="complete",
        sha256=sha256_json(cast(JsonValue, document)),
        document=document,
        created_at=fixtures.NOW,
    )


@pytest.mark.asyncio
async def test_run_detail_messages_artifacts_and_event_catch_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.main.AppSettings",
        lambda: AppSettings(
            database_url=None,
            cors_allowed_origins=(fixtures.ORIGIN,),
            interactive_agent_enabled=False,
        ),
    )
    view = fixtures.plan_view()
    report_ref = ArtifactRef(artifact_id=fixtures.uuid4(), sha256="2" * 64)
    run = fixtures.snapshot(
        status=RunStatus.COMPLETED,
        result_refs=(report_ref, view.plan_ref),
    )
    runs = fixtures.FakeRuns(items=[run], artifacts=(_stored_report(run.run_id),))
    event = RunEvent(
        run_id=run.run_id,
        revision=1,
        sequence=1,
        event_type=RunEventType.RUN_QUEUED,
        occurred_at=fixtures.NOW,
        payload={"status": "queued", "product": run.input.product.model_dump(mode="json")},
    )
    second_event = RunEvent(
        run_id=run.run_id,
        revision=1,
        sequence=2,
        event_type=RunEventType.RUN_STARTED,
        occurred_at=fixtures.NOW,
        payload={"status": "running"},
    )
    runs.events = (event, second_event)
    record = RecordedUserMessage(
        request_id=fixtures.uuid4(),
        message_id=fixtures.uuid4(),
        run_id=run.run_id,
        sequence=1,
        kind=MessageKind.TEXT,
        text="合成补充上下文",
        received_at=fixtures.NOW,
        state="recorded",
    )
    components = fixtures.components(runs=runs, plans=fixtures.FakePlans({view.plan.plan_id: view}))
    components = replace(components, messages=fixtures.FakeMessages((record,)))
    app = create_app(interactive_components=components)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost:8000",
    ) as client:
        session = await client.post(
            "/api/v1/agent-session",
            headers={"Origin": fixtures.ORIGIN},
        )
        assert session.status_code == 200

        listing = await client.get("/api/v1/agent-runs")
        assert listing.status_code == 200
        assert listing.json()["total"] == 1
        assert listing.json()["items"][0]["runId"] == str(run.run_id)

        detail = await client.get(f"/api/v1/agent-runs/{run.run_id}")
        assert detail.status_code == 200
        assert detail.json()["resultRefs"][0]["artifactId"] == str(report_ref.artifact_id)

        messages = await client.get(f"/api/v1/agent-runs/{run.run_id}/messages")
        assert messages.status_code == 200
        assert messages.json()["items"][0]["text"] == "合成补充上下文"

        artifacts = await client.get(f"/api/v1/agent-runs/{run.run_id}/artifacts")
        assert artifacts.status_code == 200
        types = {item["artifactType"] for item in artifacts.json()}
        assert types == {"market_report", "manual_plan"}
        # 计划产物只暴露引用，不内嵌完整财务计划。
        plan_item = next(item for item in artifacts.json() if item["artifactType"] == "manual_plan")
        assert plan_item["planRef"]["artifactId"] == str(view.plan_ref.artifact_id)
        assert "quantity" not in plan_item

        events = await client.get(f"/api/v1/agent-runs/{run.run_id}/events?after=0")
        assert events.status_code == 200
        assert events.json()["items"][0]["sequence"] == 1

        streamed = await client.get(
            f"/api/v1/agent-runs/{run.run_id}/events?after=0",
            headers={"Accept": "text/event-stream"},
        )
        assert streamed.status_code == 200
        assert streamed.headers["content-type"].startswith("text/event-stream")
        assert streamed.headers["x-accel-buffering"] == "no"
        assert "id: 1" in streamed.text
        assert '"eventType":"run.queued"' in streamed.text

        resumed = await client.get(
            f"/api/v1/agent-runs/{run.run_id}/events",
            headers={"Accept": "text/event-stream", "Last-Event-ID": "1"},
        )
        assert resumed.status_code == 200
        assert "id: 1" not in resumed.text
        assert "id: 2" in resumed.text
        assert '"eventType":"run.started"' in resumed.text

        invalid = await client.get(
            f"/api/v1/agent-runs/{run.run_id}/events",
            headers={"Accept": "text/event-stream", "Last-Event-ID": "bad"},
        )
        assert invalid.status_code == 400
        assert invalid.json()["code"] == "invalid_event_page"

        too_high = await client.get(
            f"/api/v1/agent-runs/{run.run_id}/events",
            params={"after": "2147483648"},
            headers={"Accept": "text/event-stream"},
        )
        assert too_high.status_code == 400
        assert too_high.json()["code"] == "invalid_event_page"

        header_too_high = await client.get(
            f"/api/v1/agent-runs/{run.run_id}/events",
            headers={"Accept": "text/event-stream", "Last-Event-ID": "2147483648"},
        )
        assert header_too_high.status_code == 400
        assert header_too_high.json()["code"] == "invalid_event_page"
