# T14 生产 lifespan 装配测试：注入 worker 与 MCP 运行时，验证应用启停同一生命周期。
# 除 TestClient 外，使用真实 loopback uvicorn 验证“宿主开始监听后”的 MCP 可用性刷新；
# 不连接数据库、模型或外部 MCP 网络。
from __future__ import annotations

import asyncio
import socket
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any, cast

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from app.infrastructure.mcp.registry import McpServiceCredential
from app.infrastructure.mcp.server import ResearchMcpRuntime, build_research_mcp
from app.main import create_app
from app.shared.config import AppSettings
from tests.api import agent_fixtures as fixtures
from tests.mcp.support import reserve_loopback_port, serve_loopback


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


# 轮询应用状态，直到后台 MCP 探测反映期望结果；仅用于真实 loopback 生命周期测试。
async def _wait_for(predicate: Callable[[], bool], *, timeout: float = 5.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("应用状态未在限定时间内满足预期")


# 构造真实 MCP 运行时；目录只在工具调用时读取，本测试不需要有效策略版本。
def _probe_runtime(port: int) -> ResearchMcpRuntime:
    class EmptyCatalog:
        async def get_published(self, workspace_id: Any, ref: Any) -> Any:
            _ = workspace_id, ref
            raise AssertionError("lifespan probe must not read strategy")

    return build_research_mcp(
        EmptyCatalog(),  # type: ignore[arg-type]
        port=port,
        credential=McpServiceCredential.generate(),
    )


@pytest.mark.asyncio
async def test_mcp_availability_refreshes_after_host_starts_listening(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 复现原缺陷：lifespan 启动时 uvicorn 尚未监听，一次失败不能固定 mcp_unreachable。
    port = reserve_loopback_port()
    settings = AppSettings(
        database_url=None,
        cors_allowed_origins=(fixtures.ORIGIN,),
        interactive_agent_enabled=False,
        agent_internal_api_port=port,
    )
    monkeypatch.setattr("app.main.AppSettings", lambda: settings)
    runtime = _probe_runtime(port)
    components = replace(fixtures.components(), mcp_available=True)
    app = create_app(interactive_components=components, interactive_mcp_runtime=runtime)

    async with serve_loopback(app, port=port):
        await _wait_for(
            lambda: bool(getattr(app.state.interactive_components, "mcp_available", False))
        )
        current = app.state.interactive_components
        assert "mcp_unreachable" not in current.unavailable_reasons

        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            boot = await client.post(
                "/api/v1/agent-session",
                headers={"Origin": fixtures.ORIGIN},
            )
            assert boot.status_code == 200
            capabilities = await client.get("/api/v1/agent-capabilities")

        assert capabilities.status_code == 200
        payload = capabilities.json()
        assert payload["mcpAvailable"] is True
        assert "mcp_unreachable" not in payload["unavailableReasons"]


@pytest.mark.asyncio
async def test_mcp_availability_recovers_after_temporary_probe_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_port = reserve_loopback_port()
    probe_port = reserve_loopback_port()
    settings = AppSettings(
        database_url=None,
        cors_allowed_origins=(fixtures.ORIGIN,),
        interactive_agent_enabled=False,
        agent_internal_api_port=probe_port,
    )
    monkeypatch.setattr("app.main.AppSettings", lambda: settings)
    runtime = _probe_runtime(probe_port)
    components = replace(fixtures.components(), mcp_available=True)
    app = create_app(interactive_components=components, interactive_mcp_runtime=runtime)
    probe_status = {"value": 401}

    async def probe(request: Request) -> JSONResponse:
        _ = request
        return JSONResponse({}, status_code=probe_status["value"])

    target = Starlette(
        routes=[Route("/internal/agent-mcp/mcp", probe, methods=["POST"])],
    )

    async with serve_loopback(app, port=app_port):
        # 内部探针端口暂时不可达时必须 fail-closed。
        await _wait_for(
            lambda: not bool(getattr(app.state.interactive_components, "mcp_available", True))
        )
        assert "mcp_unreachable" in app.state.interactive_components.unavailable_reasons

        async with serve_loopback(target, port=probe_port):
            await _wait_for(
                lambda: bool(getattr(app.state.interactive_components, "mcp_available", False))
            )
            # 端点暂时返回 503 时恢复为不可用；恢复 401 后再次报告可用。
            probe_status["value"] = 503
            await _wait_for(
                lambda: not bool(getattr(app.state.interactive_components, "mcp_available", True))
            )
            probe_status["value"] = 401
            await _wait_for(
                lambda: bool(getattr(app.state.interactive_components, "mcp_available", False))
            )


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
