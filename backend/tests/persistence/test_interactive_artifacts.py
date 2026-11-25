# T14 真实 PostgreSQL 回归：业务产物不可变/幂等、内部清单过滤、任务列表与消息历史。
# 使用隔离随机 schema 和合成数据；不连接业务库、模型、MCP、私有账户或交易执行。
from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.agent_runs.contracts import AgentRunError, RunStatus
from app.agent_runs.messages import MessageKind, UserMessage
from app.infrastructure.persistence.agent_commit_coordinator import (
    SqlAlchemyAgentCommitCoordinator,
)
from app.infrastructure.persistence.agent_interaction_repository import (
    SqlAlchemyAgentInteractionRepository,
    SqlAlchemyAgentMessageRepository,
)
from app.infrastructure.persistence.agent_run_repository import SqlAlchemyAgentRunRepository
from app.infrastructure.persistence.models.agent_runs import AgentArtifactRecord
from app.reports.interactive import MARKET_REPORT_ARTIFACT_TYPE
from app.shared.agent_types import JsonObject, sha256_json
from tests.conftest import MigratedDatabase
from tests.persistence.manual_plan_support import build_fixture, enqueue_and_claim

NOW = datetime(2026, 11, 25, 12, tzinfo=UTC)
DOCUMENT: JsonObject = {
    "contract_version": "interactive_market_report_v1",
    "blocks": [],
    "limitations": [],
}


def _coordinator(database: MigratedDatabase) -> SqlAlchemyAgentCommitCoordinator:
    return SqlAlchemyAgentCommitCoordinator(database.session_factory, clock=lambda: NOW)


@pytest.mark.asyncio
async def test_business_artifact_is_idempotent_and_context_manifest_is_not_public(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    runs = SqlAlchemyAgentRunRepository(migrated_database.session_factory, clock=lambda: NOW)
    coordinator = _coordinator(migrated_database)
    fixture = build_fixture()
    created, context = await enqueue_and_claim(runs, coordinator, workspace, fixture)

    first = await runs.save_business_artifact(
        context.fence,
        artifact_type=MARKET_REPORT_ARTIFACT_TYPE,
        quality="complete",
        document=DOCUMENT,
    )
    replay = await runs.save_business_artifact(
        context.fence,
        artifact_type=MARKET_REPORT_ARTIFACT_TYPE,
        quality="complete",
        document=DOCUMENT,
    )
    assert replay == first

    # 直接写入内部上下文清单；公开读取必须过滤该类型。
    internal_id = uuid4()
    internal_document: JsonObject = {"blocks": []}
    async with migrated_database.session_factory() as session, session.begin():
        session.add(
            AgentArtifactRecord(
                id=internal_id,
                workspace_id=context.fence.workspace_id,
                run_id=context.fence.run_id,
                revision=context.fence.revision,
                artifact_type="context_manifest",
                quality=None,
                sha256=sha256_json(internal_document),
                document=internal_document,
                parent_artifact_id=None,
                created_at=NOW,
            )
        )

    stored = await runs.list_business_artifacts(workspace, created.run_id)
    assert len(stored) == 1
    assert stored[0].artifact_id == first.artifact_id
    assert stored[0].artifact_type == MARKET_REPORT_ARTIFACT_TYPE
    assert internal_id not in {item.artifact_id for item in stored}

    listed, total = await runs.list_runs(workspace)
    assert total == 1
    assert listed[0].run_id == created.run_id
    assert listed[0].status is RunStatus.RUNNING


@pytest.mark.asyncio
async def test_business_artifact_batch_is_atomic_on_invalid_second_item(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    runs = SqlAlchemyAgentRunRepository(migrated_database.session_factory, clock=lambda: NOW)
    coordinator = _coordinator(migrated_database)
    created, context = await enqueue_and_claim(
        runs,
        coordinator,
        workspace,
        build_fixture(),
    )

    with pytest.raises(AgentRunError):
        await runs.save_business_artifacts(
            context.fence,
            (
                (MARKET_REPORT_ARTIFACT_TYPE, "complete", DOCUMENT),
                ("context_manifest", None, {"blocks": []}),
            ),
        )
    assert await runs.list_business_artifacts(workspace, created.run_id) == ()


@pytest.mark.asyncio
async def test_message_history_only_returns_applied_messages(
    migrated_database: MigratedDatabase,
) -> None:
    workspace = uuid4()
    runs = SqlAlchemyAgentRunRepository(migrated_database.session_factory, clock=lambda: NOW)
    coordinator = _coordinator(migrated_database)
    fixture = build_fixture()
    created, context = await enqueue_and_claim(runs, coordinator, workspace, fixture)
    messages = SqlAlchemyAgentMessageRepository(
        migrated_database.session_factory,
        clock=lambda: NOW,
    )
    interactions = SqlAlchemyAgentInteractionRepository(
        migrated_database.session_factory,
        clock=lambda: NOW,
    )
    receipt = await messages.record(
        workspace,
        created.run_id,
        UserMessage(
            request_id=uuid4(),
            kind=MessageKind.TEXT,
            text="合成补充上下文。",
        ),
    )
    assert receipt.received_message_seq == 1

    # 记录但尚未应用的消息不进入“已应用”历史；上下文构建专用读取必须包含它。
    before = await runs.load(context.fence, applied_seq=0)
    assert before.messages == ()
    pending = await runs.load_for_application(context.fence, through_seq=1)
    assert len(pending.messages) == 1
    assert pending.messages[0].text == "合成补充上下文。"

    applied = await messages.mark_applied(context.fence, 1)
    assert applied.applied_message_seq == 1
    after = await runs.load(context.fence, applied_seq=1)
    assert len(after.messages) == 1
    assert after.messages[0].text == "合成补充上下文。"

    page, total = await interactions.list_messages(
        workspace,
        created.run_id,
        page=1,
        page_size=20,
    )
    assert total == 1
    assert page[0].state == "applied"
