# T14 交互式 Agent 运行 API：会话/能力、任务启动与读取、消息、审核、取消、事件和产物。
# 所有读取要求本地会话，写入另验 Origin/CSRF；响应只返回安全 DTO，不内嵌模型原文或完整计划。
# SSE 首期做“按 seq 补拉后关闭”，浏览器重连继续；断开不会取消 worker，也不产生新业务事件。
from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import StreamingResponse

from app.agent.interactive.components import InteractiveComponents
from app.agent_runs.contracts import RunSnapshot
from app.agent_runs.decisions import ControlAction
from app.agent_runs.interactions import FeedbackReceipt, HumanInteraction, InteractionResponse
from app.agent_runs.messages import MessageReceipt, UserMessage
from app.api.agent_dependencies import (
    Components,
    ReadAccess,
    WriteAccess,
    get_session_manager,
)
from app.api.agent_responses import (
    AgentCapabilitiesView,
    AgentRunPage,
    AgentSessionView,
    CancelAgentRunInput,
    MessagePage,
    StartAgentRun,
)
from app.api.agent_session import (
    SESSION_COOKIE_NAME,
    AgentSessionManager,
)
from app.api.errors import ApiError
from app.reports.interactive import InteractiveArtifactView, manual_plan_artifact_view

router = APIRouter(tags=["agent-runs"])
# 与 PostgreSQL Integer 事件序号列对齐；超出范围必须在 SQL 前稳定拒绝。
_MAX_EVENT_SEQUENCE = 2_147_483_647


# 能力接口：只返回旗标/可用性和稳定原因，不回显配置值、密钥、模型版本或 MCP 凭据。
@router.get("/agent-capabilities", response_model=AgentCapabilitiesView)
async def get_capabilities(
    request: Request,
    access: ReadAccess,
) -> AgentCapabilitiesView:
    _ = access
    components = getattr(request.app.state, "interactive_components", None)
    settings = getattr(request.app.state, "app_settings", None)
    enabled = isinstance(components, InteractiveComponents)
    flag_enabled = settings is not None and bool(
        getattr(settings, "interactive_agent_enabled", False)
    )
    reasons: list[str] = []
    if not enabled:
        # 旗标开启但装配失败时不能误报“功能未开启”；报告稳定的装配不可用原因。
        reasons.append(
            "interactive_agent_unavailable" if flag_enabled else "interactive_agent_disabled"
        )
    model_available = bool(getattr(components, "model_available", False))
    if enabled and not model_available:
        reasons.append("model_not_configured")
    mcp_available = bool(getattr(components, "mcp_available", False))
    if enabled and not mcp_available:
        reasons.extend(
            reason
            for reason in getattr(components, "unavailable_reasons", ())
            if reason == "mcp_unreachable"
        )
        if "mcp_unreachable" not in reasons:
            reasons.append("mcp_unavailable")
    planning_enabled = bool(getattr(components, "planning_enabled", False))
    if enabled and not planning_enabled:
        reasons.append("manual_planning_disabled")
    products = getattr(components, "planning_products", ()) if planning_enabled else ()
    reasons.append("monitoring_unavailable")
    return AgentCapabilitiesView(
        enabled=enabled,
        model_available=model_available,
        mcp_available=mcp_available,
        planning_products=tuple(products),
        monitoring=False,
        unavailable_reasons=tuple(reasons),
    )


# 同源 bootstrap：验证 Origin/Host 后建立 HttpOnly SameSite=Strict Cookie，并返回内存 CSRF。
@router.post("/agent-session", response_model=AgentSessionView)
async def create_session(
    request: Request,
    response: Response,
    sessions: Annotated[AgentSessionManager, Depends(get_session_manager)],
) -> AgentSessionView:
    session, secure = sessions.create(request)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session.session_id,
        max_age=max(1, int((session.expires_at - datetime.now(UTC)).total_seconds())),
        httponly=True,
        samesite="strict",
        secure=secure,
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    return AgentSessionView(csrf_token=session.csrf_token, expires_at=session.expires_at)


# 创建任务返回 202：入队不等于研究完成，也不代表计划可实施。
@router.post("/agent-runs", status_code=status.HTTP_202_ACCEPTED, response_model=RunSnapshot)
async def start_agent_run(
    body: StartAgentRun,
    components: Components,
    access: WriteAccess,
):
    # 关闭手动规划时拒绝带规划资料的准入；旧任务恢复由装配层不注册规划工具兜底。
    if body.planning is not None and not components.planning_enabled:
        raise ApiError(403, "manual_planning_disabled", "手动规划未启用，不能启动规划任务")
    snapshot = await components.run_service.start(access.workspace_id, body)
    return snapshot


# 分页列出当前工作台任务；不按客户端传入的 workspace 过滤。
@router.get("/agent-runs", response_model=AgentRunPage)
async def list_agent_runs(
    components: Components,
    access: ReadAccess,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> AgentRunPage:
    items, total = await components.runs.list_runs(
        access.workspace_id,
        page=page,
        page_size=page_size,
    )
    return AgentRunPage(items=items, page=page, page_size=page_size, total=total)


# 单任务读取；跨工作台/不存在统一 404，不泄露其他工作台任务是否存在。
@router.get("/agent-runs/{run_id}")
async def get_agent_run(
    run_id: UUID,
    components: Components,
    access: ReadAccess,
):
    snapshot = await components.runs.get(access.workspace_id, run_id)
    if snapshot is None:
        raise ApiError(404, "run_not_found", "Agent 任务不存在")
    return snapshot


# 产物读取：公开市场报告/决策 + 已保存计划引用；内部 context_manifest 永不返回。
@router.get("/agent-runs/{run_id}/artifacts")
async def list_agent_artifacts(
    run_id: UUID,
    components: Components,
    access: ReadAccess,
) -> tuple[InteractiveArtifactView, ...]:
    snapshot = await components.runs.get(access.workspace_id, run_id)
    if snapshot is None:
        raise ApiError(404, "run_not_found", "Agent 任务不存在")
    stored = await components.artifacts.list_business_artifacts(access.workspace_id, run_id)
    views: list[InteractiveArtifactView] = [item.public_view() for item in stored]
    seen = {view.artifact_id for view in views}
    candidate_refs = list(snapshot.result_refs)
    for interaction in await components.interactions.list_interactions(access.workspace_id, run_id):
        candidate_refs.extend(interaction.material_refs)
    for ref in candidate_refs:
        if ref.artifact_id in seen:
            continue
        plan = await components.plans.read_version(access.workspace_id, ref)
        if plan is None:
            continue
        views.append(
            manual_plan_artifact_view(
                plan_ref=ref,
                created_at=plan.plan.evaluated_at,
            )
        )
        seen.add(ref.artifact_id)
    return tuple(views)


# 用户消息分页重读；正文只经所属工作台返回，不进入 SSE。
@router.get("/agent-runs/{run_id}/messages", response_model=MessagePage)
async def list_agent_messages(
    run_id: UUID,
    components: Components,
    access: ReadAccess,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> MessagePage:
    items, total = await components.messages.list_messages(
        access.workspace_id,
        run_id,
        page=page,
        page_size=page_size,
    )
    return MessagePage(items=items, page=page, page_size=page_size, total=total)


# 记录用户补充上下文；只返回 recorded 回执，不表示已被模型消费或构成审批。
@router.post("/agent-runs/{run_id}/messages", response_model=MessageReceipt)
async def record_agent_message(
    run_id: UUID,
    body: UserMessage,
    components: Components,
    access: WriteAccess,
) -> MessageReceipt:
    return await components.message_service.record(access.workspace_id, run_id, body)


# 列出历史/当前人工待办；响应不含用户正文或完整计划，材料只以引用出现。
@router.get("/agent-runs/{run_id}/interactions")
async def list_agent_interactions(
    run_id: UUID,
    components: Components,
    access: ReadAccess,
) -> tuple[HumanInteraction, ...]:
    return await components.interactions.list_interactions(access.workspace_id, run_id)


# 提交类型化审核响应；回执 fixed recorded，计划采纳由 worker/协调器后续原子应用。
@router.post(
    "/agent-runs/{run_id}/interactions/{item_id}/responses",
    response_model=FeedbackReceipt,
)
async def respond_agent_interaction(
    run_id: UUID,
    item_id: UUID,
    body: InteractionResponse,
    components: Components,
    access: WriteAccess,
) -> FeedbackReceipt:
    if body.interaction_id != item_id:
        raise ApiError(400, "review_conflict", "审核响应与路径待办标识不一致")
    if not components.planning_enabled:
        items = await components.interactions.list_interactions(access.workspace_id, run_id)
        target = next((item for item in items if item.interaction_id == item_id), None)
        if target is not None and target.action in {
            ControlAction.ADOPT_MANUAL_PLAN,
            ControlAction.ADOPT_REVISED_PLAN,
        }:
            # 旗标关闭后旧 AP-01 仍可能可见；可读取历史，但不能接收新的计划采纳响应。
            raise ApiError(403, "manual_planning_disabled", "手动规划未启用")
    return await components.interactions.respond(access.workspace_id, run_id, body)


# 取消请求：只停止本地 worker 边界，不取消交易所订单；running 任务仅置取消标记。
@router.post("/agent-runs/{run_id}/cancel")
async def cancel_agent_run(
    run_id: UUID,
    body: CancelAgentRunInput,
    components: Components,
    access: WriteAccess,
):
    return await components.run_service.cancel(
        access.workspace_id,
        run_id,
        request_id=body.request_id,
        expected_version=body.expected_version,
    )


# 事件读取：普通 JSON 分页或 SSE 补拉。SSE 使用 id=seq，浏览器重连从最后序号继续。
@router.get("/agent-runs/{run_id}/events")
async def list_agent_events(
    run_id: UUID,
    request: Request,
    components: Components,
    access: ReadAccess,
    after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    if after > _MAX_EVENT_SEQUENCE:
        raise ApiError(400, "invalid_event_page", "事件游标超出可表示范围")
    last_event_id = request.headers.get("last-event-id")
    if last_event_id is not None:
        try:
            last_seq = int(last_event_id)
        except ValueError:
            raise ApiError(400, "invalid_event_page", "Last-Event-ID 必须是序号") from None
        if last_seq < 0 or last_seq > _MAX_EVENT_SEQUENCE:
            raise ApiError(400, "invalid_event_page", "Last-Event-ID 超出可表示范围")
        after = max(after, last_seq)
    page = await components.runs.list_events(
        access.workspace_id,
        run_id,
        after_seq=after,
        limit=limit,
    )
    if "text/event-stream" not in request.headers.get("accept", ""):
        return page

    async def stream() -> AsyncIterator[bytes]:
        cursor = after
        current = page
        while True:
            for event in current.items:
                payload = event.model_dump_json(by_alias=True)
                yield f"id: {event.sequence}\ndata: {payload}\n\n".encode()
                cursor = event.sequence
            if current.next_after is None:
                # 首期只补拉当前可用事件后关闭；浏览器按 SSE 规则重连并携带新的 after。
                break
            current = await components.runs.list_events(
                access.workspace_id,
                run_id,
                after_seq=cursor,
                limit=limit,
            )

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


__all__ = ["router"]
