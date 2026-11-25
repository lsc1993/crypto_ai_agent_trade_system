# T14 生产 lifespan 装配测试：注入 worker 与 MCP 运行时，验证应用启停同一生命周期。
# 不连接数据库、模型或真实 MCP 网络；真实 TCP 发送仍归 T10/T17 验证。
from __future__ import annotations

import socket
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette

from app.infrastructure.mcp.registry import McpServiceCredential
from app.infrastructure.mcp.server import ResearchMcpRuntime, build_research_mcp
from app.main import create_app
from app.shared.config import AppSettings
from tests.api import agent_fixtures as fixtures


class FakeMcpRuntime:
    def __init__(self) -> None:
        self.app = Starlette()
        self.mount_app = Starlette()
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


def test_host_mount_uses_single_mcp_prefix_and_requires_service_credential(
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

    class EmptyCatalog:
        async def get_published(self, workspace_id: Any, ref: Any) -> Any:
            _ = workspace_id, ref
            raise AssertionError("unauthenticated route must not read strategy")

    credential = McpServiceCredential.generate()
    runtime = build_research_mcp(
        EmptyCatalog(),  # type: ignore[arg-type]
        port=8000,
        credential=credential,
    )
    app = create_app(
        interactive_components=fixtures.components(),
        interactive_mcp_runtime=runtime,
    )

    with TestClient(app, base_url="http://localhost:8000") as client:
        # 宿主只应剥离一次 /internal/agent-mcp；未认证时到达 MCP 鉴权层返回 401。
        unauth = client.post("/internal/agent-mcp/mcp", json={})
        assert unauth.status_code == 401

        authorized = client.post(
            "/internal/agent-mcp/mcp",
            json={},
            headers={"Authorization": credential.authorization_header()},
        )
        assert authorized.status_code != 404


def test_unreachable_mcp_port_is_reported_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    monkeypatch.setattr(
        "app.main.AppSettings",
        lambda: AppSettings(
            database_url=None,
            cors_allowed_origins=(fixtures.ORIGIN,),
            interactive_agent_enabled=False,
            agent_internal_api_port=port,
        ),
    )
    components = replace(fixtures.components(), mcp_available=True)
    runtime = FakeMcpRuntime()
    app = create_app(
        interactive_components=components,
        interactive_mcp_runtime=cast(ResearchMcpRuntime, runtime),
    )

    with TestClient(app, base_url=f"http://127.0.0.1:{port}") as client:
        current = app.state.interactive_components
        assert current.mcp_available is False
        assert "mcp_unreachable" in current.unavailable_reasons

        boot = client.post("/api/v1/agent-session", headers={"Origin": fixtures.ORIGIN})
        assert boot.status_code == 200
        capabilities = client.get("/api/v1/agent-capabilities")
        assert capabilities.status_code == 200
        payload = capabilities.json()
        assert payload["mcpAvailable"] is False
        assert "mcp_unreachable" in payload["unavailableReasons"]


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
