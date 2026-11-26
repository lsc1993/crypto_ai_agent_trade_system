# T14 生产装配冒烟：真实 SQL 仓储/服务构造 + 无 MCP/无密钥的明确不可用状态。
# 不启动 worker、不调用模型、不连接外部行情；仅证明组件组合与端口签名可构造。
from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import httpx
import pytest

from app.infrastructure.interactive_agent import (
    ManualPlanRevalidationAdapter,
    build_interactive_components,
)
from app.market.gateway import PublicMarketGateway
from app.shared.agent_types import ArtifactRef
from app.shared.config import AppSettings
from app.trade_planning.contracts import PlanReadiness
from app.trade_planning.service import ManualPlanningService
from tests.agent.interactive import graph_fixtures
from tests.conftest import MigratedDatabase


@pytest.mark.asyncio
async def test_revalidation_blocked_readiness_degrades_task_and_keeps_version() -> None:
    reference = ArtifactRef(artifact_id=uuid4(), sha256="a" * 64)
    view = SimpleNamespace(plan_ref=reference)
    plans = SimpleNamespace(read=_read_view(view))
    planning = SimpleNamespace(revalidate=_blocked_revalidation(reference))
    adapter = ManualPlanRevalidationAdapter(
        plans=cast(Any, plans),
        planning=cast(ManualPlanningService, planning),
    )
    result = await adapter.revalidate(
        graph_fixtures.context(),
        uuid4(),
    )
    assert result.refs == (reference,)
    assert result.reason_code == "plan_revalidation_blocked"


def _read_view(view: Any) -> Any:
    async def read(workspace_id: Any, plan_id: Any) -> Any:
        _ = workspace_id, plan_id
        return view

    return read


def _blocked_revalidation(plan_ref: ArtifactRef) -> Any:
    async def revalidate(context: Any, ref: Any) -> Any:
        _ = context, ref
        return SimpleNamespace(readiness=PlanReadiness.BLOCKED, plan_ref=plan_ref)

    return revalidate


class _QuoteMarketStub:
    # 装配只要求单端点 get_quote 存在；本测试不触发任何行情读取。
    async def get_quote(self, symbol: Any) -> Any:
        _ = symbol
        raise AssertionError("synthetic assembly must not read quotes")


@pytest.mark.asyncio
async def test_planning_disabled_removes_tool_from_production_catalog(
    migrated_database: MigratedDatabase,
) -> None:
    settings = AppSettings(
        database_url=None,
        interactive_agent_enabled=True,
        manual_planning_enabled=False,
    )
    transport = httpx.AsyncClient()
    try:
        components = await build_interactive_components(
            settings=settings,
            session_factory=migrated_database.session_factory,
            market=cast(PublicMarketGateway, _QuoteMarketStub()),
            mcp_runtime=None,
            model_transport=transport,
            allowed_origins=("http://localhost:5173",),
        )
    finally:
        await transport.aclose()

    assert components.planning_enabled is False
    assert "build_manual_trade_plan" not in components.tool_names
    assert "read_market_evidence" in components.tool_names


@pytest.mark.asyncio
async def test_interactive_components_assemble_with_real_sql_without_mcp_or_key(
    migrated_database: MigratedDatabase,
) -> None:
    settings = AppSettings(
        database_url=None,
        interactive_agent_enabled=True,
        manual_planning_enabled=True,
    )
    transport = httpx.AsyncClient()
    try:
        components = await build_interactive_components(
            settings=settings,
            session_factory=migrated_database.session_factory,
            market=cast(PublicMarketGateway, _QuoteMarketStub()),
            mcp_runtime=None,
            model_transport=transport,
            allowed_origins=("http://localhost:5173",),
        )
    finally:
        await transport.aclose()

    assert components.worker is not None
    assert components.planning_enabled is True
    assert components.mcp_available is False
    assert components.model_available is False
    assert {product.symbol for product in components.planning_products} == {
        "BTCUSDT",
        "ETHUSDT",
    }
    assert "model_not_configured" in components.unavailable_reasons
    assert "mcp_unavailable" in components.unavailable_reasons
    # 运行读取/计划读取端口可用；空工作台不返回伪造任务。
    workspace = uuid4()
    snapshot = await components.runs.get(workspace, uuid4())
    assert snapshot is None
