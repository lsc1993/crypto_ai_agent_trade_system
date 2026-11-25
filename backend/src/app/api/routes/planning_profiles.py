# T14 本地规划资料/风险政策 API：受限读写不可变版本，不改变模拟盘或交易权限。
# 财务资料只返回给所属工作台授权视图，不进入事件、模型上下文、RAG 或通用日志。
# 写入需要当前资金池 generation；资料/政策变化推进代次，使旧计划需要重验。
from __future__ import annotations

from fastapi import APIRouter, status

from app.api.agent_dependencies import Components, ReadAccess, WriteAccess
from app.api.agent_responses import PlanningProfileCreate, PlanningRiskPolicyCreate
from app.api.errors import ApiError
from app.trade_planning.inputs import (
    PlanningProfileDraft,
    PlanningProfileSnapshot,
    PlanningRiskPolicy,
    PlanningRiskPolicyDraft,
)

router = APIRouter(tags=["agent-planning-inputs"])


# 手动规划关闭时拒绝读写；能力接口会说明原因，不返回伪造空资料或零值。
def _require_planning(components: Components) -> None:
    if not components.planning_enabled:
        raise ApiError(403, "manual_planning_disabled", "手动规划未启用")


# 当前规划资料精确快照；未创建/不完整时返回 null，由前端提示补录，不填默认金额。
@router.get("/planning-profiles", response_model=PlanningProfileSnapshot | None)
async def get_planning_profile(
    components: Components,
    access: ReadAccess,
) -> PlanningProfileSnapshot | None:
    _require_planning(components)
    current = await components.planning_input_repository.resolve_current(access.workspace_id)
    return None if current is None else current.profile


# 当前风险政策；缺失/不完整返回 null，不把旧政策套用到新计划。
@router.get("/planning-risk-policies", response_model=PlanningRiskPolicy | None)
async def get_planning_risk_policy(
    components: Components,
    access: ReadAccess,
) -> PlanningRiskPolicy | None:
    _require_planning(components)
    current = await components.planning_input_repository.resolve_current(access.workspace_id)
    return None if current is None else current.policy


# 创建新不可变资料版本；expectedGeneration 由客户端先读取，不匹配时仓储拒绝。
@router.post(
    "/planning-profiles",
    status_code=status.HTTP_201_CREATED,
    response_model=PlanningProfileSnapshot,
)
async def create_planning_profile(
    body: PlanningProfileCreate,
    components: Components,
    access: WriteAccess,
) -> PlanningProfileSnapshot:
    _require_planning(components)
    draft = PlanningProfileDraft.model_validate(
        body.model_dump(
            mode="python",
            by_alias=False,
            exclude={"request_id", "expected_generation"},
        )
    )
    return await components.planning_inputs.create_profile(
        access.workspace_id,
        draft,
        request_id=body.request_id,
        expected_generation=body.expected_generation,
    )


# 创建新风险政策版本；缺项政策可保存，但不会被视为完整可规划政策。
@router.post(
    "/planning-risk-policies",
    status_code=status.HTTP_201_CREATED,
    response_model=PlanningRiskPolicy,
)
async def create_planning_risk_policy(
    body: PlanningRiskPolicyCreate,
    components: Components,
    access: WriteAccess,
) -> PlanningRiskPolicy:
    _require_planning(components)
    draft = PlanningRiskPolicyDraft.model_validate(
        body.model_dump(
            mode="python",
            by_alias=False,
            exclude={"request_id", "expected_generation"},
        )
    )
    return await components.planning_inputs.create_policy(
        access.workspace_id,
        draft,
        request_id=body.request_id,
        expected_generation=body.expected_generation,
    )


__all__ = ["router"]
