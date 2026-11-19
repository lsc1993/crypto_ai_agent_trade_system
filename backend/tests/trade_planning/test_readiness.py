# 验证 T13 计划可实施状态派生：未采纳、已采纳、检查失败/未知、过期与资金池代次。
# 所有输入均为 T12 合成夹具；测试只调用纯函数，不访问数据库、模型、账户或订单。
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.shared.agent_types import ArtifactRef
from app.trade_planning.checklist import build_manual_checklist
from app.trade_planning.contracts import (
    CheckStatus,
    ManualTradePlan,
    PlanAdoption,
    PlanCommitment,
    PlanCommitmentState,
    PlanReadiness,
    ValidationCheck,
)
from app.trade_planning.readiness import derive_readiness
from app.trade_planning.risk_checks import evaluate_planning_risk
from app.trade_planning.sizing import calculate_size
from tests.trade_planning.planning_fixtures import NOW, build_request


# 由 T12 纯计算构造一份完整合成计划和检查集合；不写数据库。
def _plan_and_checks() -> tuple[ManualTradePlan, tuple[ValidationCheck, ...]]:
    request = build_request()
    size = calculate_size(request)
    checks = evaluate_planning_risk(request, size)
    checklist = build_manual_checklist(request, size, checks)
    plan = ManualTradePlan.build(
        plan_id=uuid4(),
        request=request,
        size=size,
        checklist=checklist,
        evaluated_at=NOW,
    )
    return plan, checks


def _artifact() -> ArtifactRef:
    return ArtifactRef(artifact_id=uuid4(), sha256="e" * 64)


def _adoption(
    plan: ManualTradePlan,
    *,
    plan_ref: ArtifactRef | None = None,
    material_hash: str | None = None,
    pool_generation: int | None = None,
) -> PlanAdoption:
    return PlanAdoption(
        plan_id=plan.plan_id,
        plan_ref=plan_ref or _artifact(),
        material_hash=material_hash or plan.material_hash,
        pool_id=plan.pool_id,
        pool_generation=pool_generation or plan.pool_generation,
        interaction_id=uuid4(),
        run_id=uuid4(),
        revision=1,
        adopted_at=NOW,
    )


def _commitment(
    plan: ManualTradePlan,
    *,
    state: PlanCommitmentState = PlanCommitmentState.ACTIVE,
    plan_ref: ArtifactRef | None = None,
) -> PlanCommitment:
    return PlanCommitment(
        commitment_id=uuid4(),
        plan_id=plan.plan_id,
        plan_ref=plan_ref or _artifact(),
        pool_id=plan.pool_id,
        pool_generation=plan.pool_generation,
        state=state,
        basis="user_approved",
        created_at=NOW,
        updated_at=NOW,
        resolved_at=(
            None
            if state in {PlanCommitmentState.ACTIVE, PlanCommitmentState.UNRESOLVED}
            else NOW + timedelta(minutes=1)
        ),
    )


def _replace(
    checks: tuple[ValidationCheck, ...],
    name: str,
    *,
    status: CheckStatus,
    reason_code: str | None = None,
    expires_at: object = ...,
) -> tuple[ValidationCheck, ...]:
    updated: list[ValidationCheck] = []
    for check in checks:
        if check.name != name:
            updated.append(check)
            continue
        payload = check.model_dump(mode="json", by_alias=False)
        payload["status"] = status.value
        payload["reason_code"] = reason_code
        if expires_at is not ...:
            payload["expires_at"] = expires_at
        updated.append(ValidationCheck.model_validate(payload))
    return tuple(updated)


def test_unreviewed_complete_plan_is_ready_for_review() -> None:
    plan, checks = _plan_and_checks()

    readiness = derive_readiness(
        plan,
        checks,
        now=NOW,
        pool_generation=plan.pool_generation,
        adoption=None,
        commitment=None,
    )

    assert readiness is PlanReadiness.READY_FOR_REVIEW


def test_adopted_plan_with_active_commitment_is_ready_for_manual_execution() -> None:
    plan, checks = _plan_and_checks()
    ref = _artifact()

    readiness = derive_readiness(
        plan,
        checks,
        now=NOW,
        pool_generation=plan.pool_generation,
        adoption=_adoption(plan, plan_ref=ref),
        commitment=_commitment(plan, plan_ref=ref),
    )

    assert readiness is PlanReadiness.READY_FOR_MANUAL_EXECUTION


def test_stale_quote_requires_revalidation_even_after_adoption() -> None:
    plan, checks = _plan_and_checks()
    ref = _artifact()
    stale_now = NOW + timedelta(seconds=51)

    assert (
        derive_readiness(
            plan,
            checks,
            now=stale_now,
            pool_generation=plan.pool_generation,
            adoption=None,
            commitment=None,
        )
        is PlanReadiness.NEEDS_REVALIDATION
    )
    assert (
        derive_readiness(
            plan,
            checks,
            now=stale_now,
            pool_generation=plan.pool_generation,
            adoption=_adoption(plan, plan_ref=ref),
            commitment=_commitment(plan, plan_ref=ref),
        )
        is PlanReadiness.NEEDS_REVALIDATION
    )


def test_adopted_plan_with_failed_required_check_stays_blocked() -> None:
    plan, checks = _plan_and_checks()
    ref = _artifact()
    failing = _replace(
        checks,
        "risk_within_budget",
        status=CheckStatus.FAIL,
        reason_code="risk_budget_exceeded",
    )

    readiness = derive_readiness(
        plan,
        failing,
        now=NOW,
        pool_generation=plan.pool_generation,
        adoption=_adoption(plan, plan_ref=ref),
        commitment=_commitment(plan, plan_ref=ref),
    )

    assert readiness is PlanReadiness.BLOCKED


def test_unknown_required_check_needs_inputs_and_is_not_green() -> None:
    plan, checks = _plan_and_checks()
    ref = _artifact()
    unknown = _replace(
        checks,
        "margin_evidence_complete",
        status=CheckStatus.UNKNOWN,
        reason_code="margin_evidence_incomplete",
    )

    assert (
        derive_readiness(
            plan,
            unknown,
            now=NOW,
            pool_generation=plan.pool_generation,
            adoption=None,
            commitment=None,
        )
        is PlanReadiness.NEEDS_INPUTS
    )
    assert (
        derive_readiness(
            plan,
            unknown,
            now=NOW,
            pool_generation=plan.pool_generation,
            adoption=_adoption(plan, plan_ref=ref),
            commitment=_commitment(plan, plan_ref=ref),
        )
        is PlanReadiness.NEEDS_INPUTS
    )


def test_missing_required_check_is_not_treated_as_pass() -> None:
    plan, checks = _plan_and_checks()
    missing = tuple(check for check in checks if check.name != "daily_risk_current")

    readiness = derive_readiness(
        plan,
        missing,
        now=NOW,
        pool_generation=plan.pool_generation,
        adoption=None,
        commitment=None,
    )

    assert readiness is PlanReadiness.NEEDS_INPUTS


def test_expired_plan_is_expired_even_with_active_adoption() -> None:
    plan, checks = _plan_and_checks()
    ref = _artifact()

    readiness = derive_readiness(
        plan,
        checks,
        now=plan.expires_at + timedelta(seconds=1),
        pool_generation=plan.pool_generation,
        adoption=_adoption(plan, plan_ref=ref),
        commitment=_commitment(plan, plan_ref=ref),
    )

    assert readiness is PlanReadiness.EXPIRED


def test_pool_generation_advance_requires_revalidation() -> None:
    plan, checks = _plan_and_checks()
    ref = _artifact()

    assert (
        derive_readiness(
            plan,
            checks,
            now=NOW,
            pool_generation=plan.pool_generation + 1,
            adoption=None,
            commitment=None,
        )
        is PlanReadiness.NEEDS_REVALIDATION
    )
    assert (
        derive_readiness(
            plan,
            checks,
            now=NOW,
            pool_generation=plan.pool_generation + 1,
            adoption=_adoption(plan, plan_ref=ref),
            commitment=_commitment(plan, plan_ref=ref),
        )
        is PlanReadiness.NEEDS_REVALIDATION
    )


def test_unresolved_or_resolved_commitment_is_not_a_new_entry() -> None:
    plan, checks = _plan_and_checks()
    ref = _artifact()
    adoption = _adoption(plan, plan_ref=ref)

    for state in (
        PlanCommitmentState.UNRESOLVED,
        PlanCommitmentState.RESOLVED_TO_DECLARATION,
        PlanCommitmentState.RELEASED_UNEXECUTED,
    ):
        readiness = derive_readiness(
            plan,
            checks,
            now=NOW,
            pool_generation=plan.pool_generation,
            adoption=adoption,
            commitment=_commitment(plan, state=state, plan_ref=ref),
        )
        assert readiness is PlanReadiness.EXPIRED, state


def test_mismatched_adoption_material_is_blocked() -> None:
    plan, checks = _plan_and_checks()
    ref = _artifact()

    readiness = derive_readiness(
        plan,
        checks,
        now=NOW,
        pool_generation=plan.pool_generation,
        adoption=_adoption(plan, plan_ref=ref, material_hash="f" * 64),
        commitment=_commitment(plan, plan_ref=ref),
    )

    assert readiness is PlanReadiness.BLOCKED


def test_midnight_requires_new_daily_risk_declaration() -> None:
    # 评估发生在午夜前 40 秒；报价和资料有效期跨越午夜，只有当日损益声明在 00:00 截止。
    evaluated_at = NOW.replace(hour=23, minute=59, second=59, microsecond=0)
    declared_at = evaluated_at - timedelta(seconds=9)
    request = build_request(
        evaluated_at=evaluated_at,
        declared_at=declared_at,
        candidate_overrides={"valid_until": evaluated_at + timedelta(seconds=20)},
        quote_overrides={
            "observed_at": evaluated_at - timedelta(seconds=4),
            "expires_at": evaluated_at + timedelta(seconds=16),
        },
        rules_observed_at=evaluated_at - timedelta(minutes=5),
    )
    size = calculate_size(request)
    checks = evaluate_planning_risk(request, size)
    checklist = build_manual_checklist(request, size, checks)
    plan = ManualTradePlan.build(
        plan_id=uuid4(),
        request=request,
        size=size,
        checklist=checklist,
        evaluated_at=evaluated_at,
    )
    daily = next(check for check in checks if check.name == "daily_risk_current")
    daily_expiry = daily.expires_at
    assert daily_expiry is not None
    assert daily_expiry == datetime(2026, 11, 21, tzinfo=UTC)
    after_midnight = daily_expiry + timedelta(seconds=1)
    ref = _artifact()

    # 逾期前仍可审核。
    assert (
        derive_readiness(
            plan,
            checks,
            now=evaluated_at,
            pool_generation=plan.pool_generation,
            adoption=None,
            commitment=None,
        )
        is PlanReadiness.READY_FOR_REVIEW
    )
    # 跨过 UTC 午夜后必须重新声明当日额度；采纳不能把旧声明变绿。
    assert (
        derive_readiness(
            plan,
            checks,
            now=after_midnight,
            pool_generation=plan.pool_generation,
            adoption=_adoption(plan, plan_ref=ref),
            commitment=_commitment(plan, plan_ref=ref),
        )
        is PlanReadiness.NEEDS_REVALIDATION
    )


def test_draft_without_checks_is_not_ready() -> None:
    plan, _ = _plan_and_checks()

    readiness = derive_readiness(
        plan,
        (),
        now=NOW,
        pool_generation=plan.pool_generation,
        adoption=None,
        commitment=None,
    )

    assert readiness is PlanReadiness.DRAFT
