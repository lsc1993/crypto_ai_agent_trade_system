# T14 手动计划受限 API：授权完整视图、人工清单、显式重验、用户报告反馈与占用处理。
# 财务计划只经所属工作台会话返回；公开事件/模型只看到引用和状态。不存在下单/撤单/账户接口。
# 重验建立新的关联任务而不重开旧运行；占用释放必须由用户声明或承接资料触发，不能由时间推断。
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.agent_dependencies import Components, ReadAccess, WriteAccess
from app.api.agent_responses import ManualPlanRevalidationInput, PageView
from app.api.errors import ApiError
from app.shared.agent_types import ArtifactRef
from app.trade_planning.commitments import (
    CommitmentResolution,
    CommitmentResolutionReceipt,
    CommitmentResolutionView,
)
from app.trade_planning.contracts import ManualChecklist, ManualPlanView
from app.trade_planning.feedback import ExecutionFeedback, PlanningFeedbackReceipt

router = APIRouter(prefix="/manual-plans", tags=["manual-plans"])


def _require_planning(components: Components) -> None:
    if not components.planning_enabled:
        raise ApiError(403, "manual_planning_disabled", "手动规划未启用")


# 路径 planId 是稳定计划身份；写入携带的 planRef 必须指向该计划的当前/精确版本。
async def _require_plan_ref(
    components: Components,
    workspace_id: UUID,
    plan_id: UUID,
    plan_ref: ArtifactRef,
) -> ManualPlanView:
    view = await components.plans.read(workspace_id, plan_id)
    if view is None:
        raise ApiError(404, "manual_plan_not_found", "手动计划不存在")
    if plan_ref != view.plan_ref:
        raise ApiError(400, "plan_reference_conflict", "计划引用与路径计划标识不匹配")
    return view


# 读取授权完整视图；readiness、serverNow 和 poolGeneration 由仓储按服务器时刻派生。
@router.get("/{plan_id}", response_model=ManualPlanView)
async def get_manual_plan(
    plan_id: UUID,
    components: Components,
    access: ReadAccess,
) -> ManualPlanView:
    _require_planning(components)
    view = await components.plans.read(access.workspace_id, plan_id)
    if view is None:
        raise ApiError(404, "manual_plan_not_found", "手动计划不存在")
    return view


# 人工清单与完整视图同源；导出/复制不能变成系统挂单或交易所请求。
@router.get("/{plan_id}/checklist", response_model=ManualChecklist)
async def get_manual_checklist(
    plan_id: UUID,
    components: Components,
    access: ReadAccess,
) -> ManualChecklist:
    _require_planning(components)
    view = await components.plans.read(access.workspace_id, plan_id)
    if view is None:
        raise ApiError(404, "manual_plan_not_found", "手动计划不存在")
    return view.checklist


# 显式重验：核对当前池代次后，基于原采纳任务 clone 出关联重验任务；不重开旧运行。
@router.post(
    "/{plan_id}/revalidations",
    status_code=status.HTTP_202_ACCEPTED,
)
async def revalidate_manual_plan(
    plan_id: UUID,
    body: ManualPlanRevalidationInput,
    components: Components,
    access: WriteAccess,
):
    _require_planning(components)
    view = await components.plans.read(access.workspace_id, plan_id)
    if view is None:
        raise ApiError(404, "manual_plan_not_found", "手动计划不存在")
    if body.expected_version != view.pool_generation:
        raise ApiError(409, "planning_generation_conflict", "资金池代次已变化，请重新读取计划")
    adoption = view.adoption
    if adoption is None:
        raise ApiError(409, "plan_not_adopted", "只有已采纳计划可以建立重验任务")
    parent = await components.runs.get(access.workspace_id, adoption.run_id)
    if parent is None or parent.finished_at is None:
        raise ApiError(409, "plan_revalidation_parent_unavailable", "关联的已采纳任务不可用")
    updated = parent.input.model_copy(
        update={
            "request_id": body.request_id,
            "thread_id": parent.thread_id,
            "parent_run_id": adoption.run_id,
            "product": view.plan.product,
            "timeframes": parent.input.timeframes,
            "goal": parent.input.goal,
            "strategy": view.plan.strategy_ref,
            "parameters": parent.input.parameters,
            "planning": view.plan.refs,
            "analysis_mode": "current",
            "as_of": None,
            "revalidate_plan_id": plan_id,
        }
    )
    return await components.run_service.start(access.workspace_id, updated)


# 用户报告的执行反馈历史；来源固定 user_reported，缺失/部分成交不填写虚构净收益。
@router.get(
    "/{plan_id}/execution-feedback",
    response_model=PageView[ExecutionFeedback],
)
async def list_execution_feedback(
    plan_id: UUID,
    components: Components,
    access: ReadAccess,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> PageView[ExecutionFeedback]:
    _require_planning(components)
    view = await components.plans.read(access.workspace_id, plan_id)
    if view is None:
        raise ApiError(404, "manual_plan_not_found", "手动计划不存在")
    _ = view
    items = await components.feedback.list(access.workspace_id, plan_id)
    start = (page - 1) * page_size
    return PageView(
        items=items[start : start + page_size],
        page=page,
        page_size=page_size,
        total=len(items),
    )


# 记录用户主动报告；回执只证明已保存，不代表交易所确认或计划已执行。
@router.post(
    "/{plan_id}/execution-feedback",
    status_code=status.HTTP_201_CREATED,
    response_model=PlanningFeedbackReceipt,
)
async def record_execution_feedback(
    plan_id: UUID,
    body: ExecutionFeedback,
    components: Components,
    access: WriteAccess,
) -> PlanningFeedbackReceipt:
    _require_planning(components)
    await _require_plan_ref(components, access.workspace_id, plan_id, body.plan_ref)
    return await components.feedback.record(access.workspace_id, body)


# 占用处理历史只读；返回用户声明与当前占用状态，不访问交易所或重放处理。
@router.get(
    "/{plan_id}/commitment-resolutions",
    response_model=tuple[CommitmentResolutionView, ...],
)
async def list_commitment_resolutions(
    plan_id: UUID,
    components: Components,
    access: ReadAccess,
) -> tuple[CommitmentResolutionView, ...]:
    _require_planning(components)
    return await components.commitments.list(access.workspace_id, plan_id)


# 占用处理只写本地规划状态，不撤单/对账/访问交易所；用户声明或承接资料是唯一依据。
@router.post(
    "/{plan_id}/commitment-resolutions",
    status_code=status.HTTP_201_CREATED,
    response_model=CommitmentResolutionReceipt,
)
async def resolve_plan_commitment(
    plan_id: UUID,
    body: CommitmentResolution,
    components: Components,
    access: WriteAccess,
) -> CommitmentResolutionReceipt:
    _require_planning(components)
    await _require_plan_ref(components, access.workspace_id, plan_id, body.plan_ref)
    return await components.commitments.resolve(access.workspace_id, body)


__all__ = ["router"]
