# T14 目录/资料 API 基本契约：同源会话读取、空目录、停用调用与规划关闭时的明确拒绝。
# 使用注入替身；不证明策略/知识 SQL 发布或真实规划资料写入。
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import httpx
import pytest

from app.main import create_app
from app.research.knowledge.service import KnowledgeService
from app.shared.config import AppSettings
from tests.api import agent_fixtures as fixtures


async def _bootstrap(client: httpx.AsyncClient) -> str:
    response = await client.post("/api/v1/agent-session", headers={"Origin": fixtures.ORIGIN})
    assert response.status_code == 200
    return response.json()["csrfToken"]


@pytest.mark.asyncio
async def test_empty_catalogs_and_archive_write_require_csrf(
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
    components = fixtures.components()
    catalog = cast(fixtures.FakeCatalog, components.strategies)
    app = create_app(interactive_components=components)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost:8000",
    ) as client:
        csrf = await _bootstrap(client)
        strategies = await client.get("/api/v1/research-strategies")
        assert strategies.status_code == 200
        assert strategies.json() == {"items": [], "page": 1, "pageSize": 20, "total": 0}

        knowledge = await client.get("/api/v1/research-knowledge")
        assert knowledge.status_code == 200
        assert knowledge.json()["items"] == []

        strategy_id = uuid4()
        no_csrf = await client.post(
            f"/api/v1/research-strategies/{strategy_id}/archive",
            json={"requestId": str(uuid4()), "expectedVersion": 1},
            headers={"Origin": fixtures.ORIGIN},
        )
        assert no_csrf.status_code == 403

        archived = await client.post(
            f"/api/v1/research-strategies/{strategy_id}/archive",
            json={"requestId": str(uuid4()), "expectedVersion": 1},
            headers={"Origin": fixtures.ORIGIN, "X-CSRF-Token": csrf},
        )
        assert archived.status_code == 204
        assert catalog.archived == [strategy_id]


@pytest.mark.asyncio
async def test_planning_inputs_are_explicitly_disabled_when_flag_off(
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
    components = replace(fixtures.components(), planning_enabled=False)
    app = create_app(interactive_components=components)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost:8000",
    ) as client:
        await _bootstrap(client)
        profile = await client.get("/api/v1/planning-profiles")
        assert profile.status_code == 403
        assert profile.json()["code"] == "manual_planning_disabled"


@pytest.mark.asyncio
async def test_planning_pool_and_policy_reads_do_not_require_existing_profile(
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
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost:8000",
    ) as client:
        await _bootstrap(client)
        pool = await client.get("/api/v1/planning-pool")
        assert pool.status_code == 200
        assert pool.json() == {"poolId": None, "generation": 0, "refs": None}

        policy = await client.get("/api/v1/planning-risk-policies")
        assert policy.status_code == 200
        assert policy.json() is None

        invalid = await client.post(
            "/api/v1/planning-venue-rules/refresh",
            json={
                "requestId": str(uuid4()),
                "product": {
                    "venue": "binance_usdm",
                    "symbol": "BTCUSDT",
                    "settlement": "USDT",
                    "kind": "linear_perpetual",
                },
            },
            headers={"Origin": fixtures.ORIGIN},
        )
        assert invalid.status_code == 403


@pytest.mark.asyncio
async def test_knowledge_publish_rejects_path_document_mismatch(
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
    actual_document = uuid4()
    body_document = uuid4()
    version = SimpleNamespace(document_id=actual_document)
    components = replace(
        fixtures.components(),
        knowledge=cast(KnowledgeService, fixtures.FakeKnowledge(version)),
    )
    app = create_app(interactive_components=components)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost:8000",
    ) as client:
        csrf = await _bootstrap(client)
        response = await client.post(
            f"/api/v1/research-knowledge/{body_document}/versions",
            json={
                "requestId": str(uuid4()),
                "expectedVersion": 1,
                "ref": {"versionId": str(uuid4()), "sha256": "a" * 64},
            },
            headers={"Origin": fixtures.ORIGIN, "X-CSRF-Token": csrf},
        )
        assert response.status_code == 409
        assert response.json()["code"] == "knowledge_document_mismatch"
