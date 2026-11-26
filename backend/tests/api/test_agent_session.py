# T14 本地会话/CSRF/能力接口契约测试：使用注入组件，不连接数据库/模型/MCP。
# 断言同源 bootstrap、HttpOnly Cookie、Origin/CSRF 写入保护和 monitoring=false。
from __future__ import annotations

from dataclasses import replace

import httpx
import pytest

from app.agent.interactive.components import InteractiveComponents
from app.main import create_app
from app.shared.config import AppSettings
from tests.api import agent_fixtures as fixtures


def _app(
    monkeypatch: pytest.MonkeyPatch,
    *,
    components: InteractiveComponents | None = None,
):
    monkeypatch.setattr(
        "app.main.AppSettings",
        lambda: AppSettings(
            database_url=None,
            cors_allowed_origins=(fixtures.ORIGIN,),
            interactive_agent_enabled=False,
        ),
    )
    return create_app(interactive_components=components or fixtures.components())


async def _bootstrap(client: httpx.AsyncClient) -> tuple[str, httpx.Response]:
    response = await client.post(
        "/api/v1/agent-session",
        headers={"Origin": fixtures.ORIGIN},
    )
    assert response.status_code == 200
    return response.json()["csrfToken"], response


@pytest.mark.asyncio
async def test_session_requires_same_origin_and_returns_http_only_cookie(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(monkeypatch)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost:8000",
    ) as client:
        rejected = await client.post(
            "/api/v1/agent-session",
            headers={"Origin": "http://evil.example"},
        )
        assert rejected.status_code == 403
        assert rejected.json()["code"] == "origin_rejected"

        csrf, response = await _bootstrap(client)
        assert csrf
        set_cookie = response.headers["set-cookie"]
        assert "HttpOnly" in set_cookie
        assert "SameSite=strict" in set_cookie
        assert "agent_session=" in set_cookie
        # 固定时钟夹具下 Max-Age 仍按管理器 TTL 计算，避免 1 秒后测试会话过期。
        assert "Max-Age=28800" in set_cookie

        # 读取只要求会话；能力接口明确 monitoring 不可用且不回显配置值。
        capabilities = await client.get("/api/v1/agent-capabilities")
        assert capabilities.status_code == 200
        payload = capabilities.json()
        assert payload["enabled"] is True
        assert payload["monitoring"] is False
        assert "monitoring_unavailable" in payload["unavailableReasons"]


@pytest.mark.asyncio
async def test_read_requires_session_and_write_requires_origin_and_csrf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(monkeypatch)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost:8000",
    ) as client:
        no_session = await client.get("/api/v1/agent-runs")
        assert no_session.status_code == 401
        assert no_session.json()["code"] == "session_required"

        csrf, _ = await _bootstrap(client)
        body = fixtures.snapshot().input.model_dump(mode="json", by_alias=True)
        no_csrf = await client.post(
            "/api/v1/agent-runs",
            json=body,
            headers={"Origin": fixtures.ORIGIN},
        )
        assert no_csrf.status_code == 403
        assert no_csrf.json()["code"] == "csrf_invalid"

        no_origin = await client.post(
            "/api/v1/agent-runs",
            json=body,
            headers={"X-CSRF-Token": csrf},
        )
        assert no_origin.status_code == 403
        assert no_origin.json()["code"] == "origin_required"

        accepted = await client.post(
            "/api/v1/agent-runs",
            json=body,
            headers={"Origin": fixtures.ORIGIN, "X-CSRF-Token": csrf},
        )
        assert accepted.status_code == 202
        assert accepted.json()["status"] == "queued"
        assert accepted.json()["runId"]


@pytest.mark.asyncio
async def test_planning_task_is_rejected_when_manual_planning_flag_is_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(
        monkeypatch,
        components=replace(fixtures.components(), planning_enabled=False),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost:8000",
    ) as client:
        csrf, _ = await _bootstrap(client)
        view = fixtures.plan_view()
        body = fixtures.snapshot(planning=view.plan.refs).input.model_dump(
            mode="json", by_alias=True
        )
        response = await client.post(
            "/api/v1/agent-runs",
            json=body,
            headers={"Origin": fixtures.ORIGIN, "X-CSRF-Token": csrf},
        )
        assert response.status_code == 403
        assert response.json()["code"] == "manual_planning_disabled"
