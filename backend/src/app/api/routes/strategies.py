# T14 策略池受限 API：列表、草稿创建/修改、发布与停用，统一写操作 requestId/expectedVersion。
# 路由只转发到 StrategyCatalog，不执行用户策略代码、参数表达式或任何交易/评估器逻辑。
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.agent_dependencies import Components, ReadAccess, WriteAccess
from app.api.agent_responses import (
    CommandMeta,
    StrategyDraftCreate,
    StrategyDraftUpdate,
    StrategyPublishInput,
)
from app.research.strategies.contracts import StrategyDraft, StrategyVersion
from app.shared.agent_types import PageQuery, VersionPage

router = APIRouter(prefix="/research-strategies", tags=["agent-strategies"])


# 列表返回不可变发布版本；分页参数与 C8 的 page/pageSize 对齐。
@router.get("", response_model=VersionPage[StrategyVersion])
async def list_strategies(
    components: Components,
    access: ReadAccess,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> VersionPage[StrategyVersion]:
    return await components.strategies.list_versions(
        access.workspace_id,
        PageQuery(page=page, page_size=page_size),
    )


# 创建草稿由客户端提供稳定 draftId/strategyId；重试必须复用 requestId 与同一内容。
@router.post("", status_code=status.HTTP_201_CREATED, response_model=StrategyDraft)
async def create_strategy(
    body: StrategyDraftCreate,
    components: Components,
    access: WriteAccess,
) -> StrategyDraft:
    draft = body.to_draft(draft_id=body.draft_id, state_version=0)
    return await components.strategies.create_draft(
        access.workspace_id,
        draft,
        request_id=body.request_id,
    )


# 修改草稿：仓储以 expectedVersion 做 CAS，并由服务端递增 stateVersion。
@router.put("/{draft_id}", response_model=StrategyDraft)
async def update_strategy(
    draft_id: UUID,
    body: StrategyDraftUpdate,
    components: Components,
    access: WriteAccess,
) -> StrategyDraft:
    draft = body.to_draft(draft_id=draft_id, state_version=body.expected_version + 1)
    return await components.strategies.update_draft(
        access.workspace_id,
        draft_id,
        draft,
        expected_version=body.expected_version,
        request_id=body.request_id,
    )


# 发布草稿为不可变版本；发布后正文不能改写，只能归档/新建版本。
@router.post("/{draft_id}/versions", response_model=StrategyVersion)
async def publish_strategy(
    draft_id: UUID,
    body: StrategyPublishInput,
    components: Components,
    access: WriteAccess,
) -> StrategyVersion:
    return await components.strategies.publish(
        access.workspace_id,
        draft_id,
        expected_version=body.expected_version,
        request_id=body.request_id,
    )


# 停用策略：只改变目录状态，不删除历史报告/计划引用，也不改变已保存内容。
@router.post("/{strategy_id}/archive", status_code=status.HTTP_204_NO_CONTENT)
async def archive_strategy(
    strategy_id: UUID,
    body: CommandMeta,
    components: Components,
    access: WriteAccess,
) -> Response:
    await components.strategies.archive(
        access.workspace_id,
        strategy_id,
        expected_version=body.expected_version,
        request_id=body.request_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


__all__ = ["router"]
