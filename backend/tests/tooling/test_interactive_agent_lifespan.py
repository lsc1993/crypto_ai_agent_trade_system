# T14 生产 lifespan 装配测试：注入 worker 与 MCP 运行时，验证应用启停同一生命周期。
# 不连接数据库、模型或真实 MCP 网络；真实 TCP 发送仍归 T10/T17 验证。
from __future__ import annotations

from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette

from app.main import create_app
from app.shared.config import AppSettings
from tests.api import agent_fixtures as fixtures


class FakeMcpRuntime:
    def __init__(self) -> None:
        self.app = Starlette()
        self.entered = False
        self.exited = False

    @asynccontextmanager
    async def lifespan(self):
        self.entered = True
        try:
            yield
        finally:
            self.exited = True


def test_create_app_starts_and_stops_interactive_worker_and_mcp_lifespan(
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
    worker = fixtures.FakeWorker()
    runtime = FakeMcpRuntime()
    app = create_app(
        interactive_components=fixtures.components(worker=worker),
        interactive_mcp_runtime=runtime,  # type: ignore[arg-type]
    )

    with TestClient(app, base_url="http://localhost:8000") as client:
        assert worker.started is True
        assert runtime.entered is True
        response = client.post("/api/v1/agent-session", headers={"Origin": fixtures.ORIGIN})
        assert response.status_code == 200

    assert worker.stopped is True
    assert runtime.exited is True


def test_mcp_port_and_mount_are_not_enabled_without_flag(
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
    app = create_app(interactive_components=fixtures.components())
    paths = {getattr(route, "path", "") for route in app.routes}
    assert all(not path.startswith("/internal/agent-mcp") for path in paths)
