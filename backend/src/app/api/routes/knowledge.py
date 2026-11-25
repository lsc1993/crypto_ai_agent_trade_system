# T14 研究知识 API：文本导入、分页版本、检索预览、发布与停用。
# 导入只接受显式文本/标题/来源，不接受 URL、文件路径、附件或抓取；正文作为不可信数据。
# 写操作沿用 requestId + expectedVersion；检索结果保留来源与可得时间，不自动进入模型。
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.agent_dependencies import Components, ReadAccess, WriteAccess
from app.api.agent_responses import (
    CommandMeta,
    KnowledgeImportInput,
    KnowledgePublishInput,
)
from app.api.errors import ApiError
from app.research.knowledge.contracts import (
    KnowledgeHit,
    KnowledgeImport,
    KnowledgeQuery,
    KnowledgeVersion,
)
from app.shared.agent_types import PageQuery, VersionPage

router = APIRouter(prefix="/research-knowledge", tags=["agent-knowledge"])


# 列出不可变知识版本；停用文档仍保留历史，检索按可用时间/状态过滤。
@router.get("", response_model=VersionPage[KnowledgeVersion])
async def list_knowledge(
    components: Components,
    access: ReadAccess,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> VersionPage[KnowledgeVersion]:
    return await components.knowledge.list_versions(
        access.workspace_id,
        PageQuery(page=page, page_size=page_size),
    )


# 导入纯文本草稿；服务端校验未来声明时间，只创建不可变草稿，发布后才进入检索。
@router.post("", status_code=status.HTTP_201_CREATED, response_model=KnowledgeVersion)
async def import_knowledge(
    body: KnowledgeImportInput,
    components: Components,
    access: WriteAccess,
) -> KnowledgeVersion:
    draft = KnowledgeImport.model_validate(
        body.model_dump(mode="python", by_alias=False, exclude={"request_id"})
    )
    return await components.knowledge.import_text(
        access.workspace_id,
        draft,
        request_id=body.request_id,
    )


# 检索预览：返回命中片段与来源时间；模型可见版本另由上下文构建器裁剪。
@router.post("/search", response_model=tuple[KnowledgeHit, ...])
async def search_knowledge(
    body: KnowledgeQuery,
    components: Components,
    access: ReadAccess,
) -> tuple[KnowledgeHit, ...]:
    return await components.knowledge.search(access.workspace_id, body)


# 发布精确草稿版本；不把正文改写、不改变历史版本。
@router.post("/{document_id}/versions", response_model=KnowledgeVersion)
async def publish_knowledge(
    document_id: UUID,
    body: KnowledgePublishInput,
    components: Components,
    access: WriteAccess,
) -> KnowledgeVersion:
    version = await components.knowledge.get_version(access.workspace_id, body.ref)
    if version is None or version.document_id != document_id:
        # 路径文档与正文引用必须绑定；不能发布路径之外的 B 文档。
        raise ApiError(409, "knowledge_document_mismatch", "知识路径文档与正文版本不一致")
    return await components.knowledge.publish(
        access.workspace_id,
        body.ref,
        expected_version=body.expected_version,
        request_id=body.request_id,
    )


# 停用文档：只改变目录状态，历史命中与引用仍保留，不能用来删除证据。
@router.post("/{document_id}/archive", status_code=status.HTTP_204_NO_CONTENT)
async def archive_knowledge(
    document_id: UUID,
    body: CommandMeta,
    components: Components,
    access: WriteAccess,
) -> Response:
    await components.knowledge.archive(
        access.workspace_id,
        document_id,
        expected_version=body.expected_version,
        request_id=body.request_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


__all__ = ["router"]
