# T13 可实施状态派生：把 T12 的逐项检查、计划有效期、资金池代次、采纳和占用
# 组合为只读状态。这里不写数据库、不生成订单，也不把“用户已批准”当作检查通过。
# 读取时以服务器当前时刻重算，避免客户端保留旧的绿色标记。
from __future__ import annotations

from datetime import datetime

from app.shared.agent_types import require_utc
from app.trade_planning.contracts import (
    PLANNING_CHECK_NAMES,
    CheckStatus,
    ManualTradePlan,
    PlanAdoption,
    PlanCommitment,
    PlanCommitmentState,
    PlanReadiness,
    ValidationCheck,
)
from app.trade_planning.inputs import PlanningRefs


# 派生顺序刻意固定：计划过期 > 检查失败 > 缺失/未知 > 已执行占用 > 检查过期/代次 > 采纳。
# 人工批准不能把 fail/unknown 变成通过；未知执行占用也不能通过重验自动释放。
def derive_readiness(
    plan: ManualTradePlan,
    checks: tuple[ValidationCheck, ...],
    *,
    now: datetime,
    pool_generation: int,
    adoption: PlanAdoption | None,
    commitment: PlanCommitment | None,
    current_refs: PlanningRefs | None = None,
) -> PlanReadiness:
    current = require_utc(now)
    if plan.expires_at <= current:
        return PlanReadiness.EXPIRED
    if not checks:
        return PlanReadiness.DRAFT

    names = tuple(check.name for check in checks)
    if len(set(names)) != len(names):
        return PlanReadiness.BLOCKED
    if any(name not in PLANNING_CHECK_NAMES for name in names):
        return PlanReadiness.BLOCKED
    if any(name not in names for name in PLANNING_CHECK_NAMES):
        return PlanReadiness.NEEDS_INPUTS

    required = tuple(check for check in checks if check.required)
    if any(check.status is CheckStatus.FAIL for check in required):
        return PlanReadiness.BLOCKED
    if any(check.status is CheckStatus.UNKNOWN for check in required):
        return PlanReadiness.NEEDS_INPUTS

    if adoption is not None:
        if (
            adoption.plan_id != plan.plan_id
            or adoption.material_hash != plan.material_hash
            or adoption.pool_id != plan.pool_id
            or adoption.pool_generation != plan.pool_generation
        ):
            return PlanReadiness.BLOCKED
        if commitment is None or commitment.plan_id != plan.plan_id:
            return PlanReadiness.BLOCKED
        if commitment.state is not PlanCommitmentState.ACTIVE:
            # 已报告执行、部分成交或用户声明承接/未执行后，旧计划不再作为新入场清单。
            return PlanReadiness.EXPIRED

    if any(check.expires_at is not None and check.expires_at <= current for check in required):
        return PlanReadiness.NEEDS_REVALIDATION
    if pool_generation < plan.pool_generation:
        return PlanReadiness.BLOCKED
    if pool_generation > plan.pool_generation:
        return PlanReadiness.NEEDS_REVALIDATION
    if current_refs is not None and current_refs != plan.refs:
        # 同一代次也可能由调用方拼入旧政策/旧规则；当前合法版本必须逐项匹配。
        return PlanReadiness.NEEDS_REVALIDATION
    if adoption is None:
        return PlanReadiness.READY_FOR_REVIEW
    return PlanReadiness.READY_FOR_MANUAL_EXECUTION


__all__ = ["derive_readiness"]
