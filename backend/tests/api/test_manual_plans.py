# T14 手动计划受限 API：完整视图/清单、关联重验、用户反馈与本地占用处理。
# 使用合成计划替身；证明 202/404/409 与财务视图只在授权读取返回。
from __future__ import annotations

import httpx
import pytest

from app.agent_runs.contracts import RunStatus
from app.main import create_app
from app.shared.config import AppSettings
from app.trade_planning.commitments import CommitmentResolutionKind
from tests.api import agent_fixtures as fixtures


@pytest.mark.asyncio
async def test_manual_plan_view_revalidation_feedback_and_commitment(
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
    view = fixtures.plan_view(adopted=True)
    assert view.adoption is not None
    parent = fixtures.snapshot(status=RunStatus.COMPLETED).model_copy(
        update={"run_id": view.adoption.run_id}
    )
    runs = fixtures.FakeRuns(items=[parent])
    components = fixtures.components(
        runs=runs,
        plans=fixtures.FakePlans({view.plan.plan_id: view}),
    )
    app = create_app(interactive_components=components)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost:8000",
    ) as client:
        await client.post("/api/v1/agent-session", headers={"Origin": fixtures.ORIGIN})
        # 会话 cookie 已由 httpx 保存；读取 CSRF 仅用于写入。
        session = await client.get("/api/v1/agent-capabilities")
        assert session.status_code == 200
        csrf = (
            await client.post(
                "/api/v1/agent-session",
                headers={"Origin": fixtures.ORIGIN},
            )
        ).json()["csrfToken"]
        headers = {"Origin": fixtures.ORIGIN, "X-CSRF-Token": csrf}

        detail = await client.get(f"/api/v1/manual-plans/{view.plan.plan_id}")
        assert detail.status_code == 200
        assert detail.json()["readiness"] in {
            "ready_for_manual_execution",
            "ready_for_review",
        }
        assert detail.json()["plan"]["quantity"]

        checklist = await client.get(f"/api/v1/manual-plans/{view.plan.plan_id}/checklist")
        assert checklist.status_code == 200
        assert checklist.json()["executionMode"] == "manual"

        missing = await client.get(f"/api/v1/manual-plans/{fixtures.uuid4()}")
        assert missing.status_code == 404

        conflict = await client.post(
            f"/api/v1/manual-plans/{view.plan.plan_id}/revalidations",
            json={"requestId": str(fixtures.uuid4()), "expectedVersion": 999},
            headers=headers,
        )
        assert conflict.status_code == 409
        assert conflict.json()["code"] == "planning_generation_conflict"

        revalidation = await client.post(
            f"/api/v1/manual-plans/{view.plan.plan_id}/revalidations",
            json={
                "requestId": str(fixtures.uuid4()),
                "expectedVersion": view.pool_generation,
            },
            headers=headers,
        )
        assert revalidation.status_code == 202
        assert revalidation.json()["input"]["revalidatePlanId"] == str(view.plan.plan_id)
        assert revalidation.json()["input"]["planning"] == view.plan.refs.model_dump(
            mode="json", by_alias=True
        )

        feedback = await client.get(f"/api/v1/manual-plans/{view.plan.plan_id}/execution-feedback")
        assert feedback.status_code == 200
        assert feedback.json()["total"] == 0

        mismatch = await client.post(
            f"/api/v1/manual-plans/{view.plan.plan_id}/execution-feedback",
            json={
                "requestId": str(fixtures.uuid4()),
                "planRef": {
                    "artifactId": str(fixtures.uuid4()),
                    "sha256": "a" * 64,
                },
                "expectedPoolGeneration": view.pool_generation,
                "executed": False,
                "sourceType": "user_reported",
            },
            headers=headers,
        )
        assert mismatch.status_code == 400
        assert mismatch.json()["code"] == "plan_reference_conflict"

        recorded = await client.post(
            f"/api/v1/manual-plans/{view.plan.plan_id}/execution-feedback",
            json={
                "requestId": str(fixtures.uuid4()),
                "planRef": view.plan_ref.model_dump(mode="json"),
                "expectedPoolGeneration": view.pool_generation,
                "executed": False,
                "sourceType": "user_reported",
            },
            headers=headers,
        )
        assert recorded.status_code == 201
        assert recorded.json()["sourceType"] == "user_reported"
        assert recorded.json()["netProfit"] is None

        resolution = await client.post(
            f"/api/v1/manual-plans/{view.plan.plan_id}/commitment-resolutions",
            json={
                "requestId": str(fixtures.uuid4()),
                "planRef": view.plan_ref.model_dump(mode="json"),
                "expectedPoolGeneration": view.pool_generation,
                "kind": CommitmentResolutionKind.UNEXECUTED_NO_ORDERS.value,
                "userStatement": "已在交易所核对，未执行且无挂单。",
                "reportedUnexecuted": True,
                "reportedNoOpenOrders": True,
                "checkedExchangeState": True,
            },
            headers=headers,
        )
        assert resolution.status_code == 201
        assert resolution.json()["state"] == "released_unexecuted"
