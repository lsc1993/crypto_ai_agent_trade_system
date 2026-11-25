# T14 本地规划资料/风险政策 API：受限读写不可变版本，不改变模拟盘或交易权限。
# 财务资料只返回给所属工作台授权视图，不进入事件、模型上下文、RAG 或通用日志。
# 写入需要当前资金池 generation；资料/政策变化推进代次，使旧计划需要重验。
from __future__ import annotations

from fastapi import APIRouter, status

from app.api.agent_dependencies import Components, ReadAccess, WriteAccess
from app.api.agent_responses import (
    PlanningPoolView,
    PlanningProfileCreate,
    PlanningRiskPolicyCreate,
    VenueRuleRefreshInput,
    VenueRuleView,
)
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
    return await components.planning_inputs.get_current_profile(access.workspace_id)


# 当前风险政策；即使尚未创建 profile 也能重读已创建政策，不把组合为空误当无政策。
@router.get("/planning-risk-policies", response_model=PlanningRiskPolicy | None)
async def get_planning_risk_policy(
    components: Components,
    access: ReadAccess,
) -> PlanningRiskPolicy | None:
    _require_planning(components)
    return await components.planning_inputs.get_current_policy(access.workspace_id)


# 当前池代次与完整 refs；首次无池时 generation=0，客户端据此构造第一份资料/政策写入。
@router.get("/planning-pool", response_model=PlanningPoolView)
async def get_planning_pool(
    components: Components,
    access: ReadAccess,
) -> PlanningPoolView:
    _require_planning(components)
    pool = await components.planning_inputs.get_pool(access.workspace_id)
    refs = await components.planning_inputs.get_refs(access.workspace_id)
    return PlanningPoolView(
        pool_id=None if pool is None else pool.pool_id,
        generation=0 if pool is None else pool.generation,
        refs=refs,
    )


# 刷新并冻结公开 venue 规则；空工作台由此建立第一份规则快照，后续 refs 才可组合。
@router.post(
    "/planning-venue-rules/refresh",
    status_code=status.HTTP_201_CREATED,
    response_model=VenueRuleView,
)
async def refresh_planning_venue_rules(
    body: VenueRuleRefreshInput,
    components: Components,
    access: WriteAccess,
) -> VenueRuleView:
    _require_planning(components)
    rule = await components.planning_inputs.refresh_venue_rules(
        access.workspace_id,
        body.product,
        request_id=body.request_id,
    )
    return VenueRuleView(rule=rule)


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
