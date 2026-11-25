# T14 生产装配冒烟：真实 SQL 仓储/服务构造 + 无 MCP/无密钥的明确不可用状态。
# 不启动 worker、不调用模型、不连接外部行情；仅证明组件组合与端口签名可构造。
from __future__ import annotations

from typing import cast
from uuid import uuid4

import httpx
import pytest

from app.infrastructure.interactive_agent import build_interactive_components
from app.market.gateway import PublicMarketGateway
from app.shared.config import AppSettings
from tests.conftest import MigratedDatabase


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
            market=cast(PublicMarketGateway, object()),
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
