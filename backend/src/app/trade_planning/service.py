# T13 手动规划应用服务：按精确 C3 版本和当前候选/报价调用 T12 纯计算，构造不可变
# ManualTradePlan，暂存版本并派生可实施状态。服务不自行查“最新”版本、不读取账户、
# 不生成 TradeIntent、不发单；候选和报价由受控端口提供，模型不能提交最终数量/金额。
# 重验只追加检查版本，不延长原计划有效期、不重开旧任务、不自动重新采纳。
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.agent_runs.segments import ExecutionContext
from app.shared.agent_types import ArtifactRef, require_utc
from app.trade_planning.checklist import build_manual_checklist
from app.trade_planning.contracts import (
    CheckStatus,
    ManualChecklist,
    ManualPlanView,
    ManualTradePlan,
    ModelCheckProjection,
    ModelPlanProjection,
    OrderOperation,
    PlanAdoption,
    PlanCommitment,
    PlanningReason,
    PlanningRequest,
    PlanningResult,
    PlanReadiness,
    SizingStatus,
    ValidationCheck,
    plan_material_sha256,
)
from app.trade_planning.inputs import (
    CostAssumptions,
    PlanningProfileSnapshot,
    PlanningRefs,
    PlanningRiskPolicy,
    VenueRuleSnapshot,
)
from app.trade_planning.ports import (
    ManualPlanError,
    ManualPlanNotFoundError,
    ManualPlanRepository,
    ManualPlanStorageError,
    PlanningCandidateSource,
    PlanningInputReader,
    PlanningQuoteSource,
)
from app.trade_planning.risk_checks import evaluate_planning_risk
from app.trade_planning.sizing import calculate_size


class PlanningServiceError(ManualPlanError):
    def __init__(self, code: str) -> None:
        super().__init__("手动规划服务拒绝请求", code=code)


class PlanningMaterialChangedError(ManualPlanError):
    def __init__(self, message: str = "计划材料已发生重大变化，需要新的版本和审核") -> None:
        super().__init__(message, code="planning_material_changed")


# 规划应用服务；clock 注入用于稳定测试，生产必须返回带时区 UTC 的服务端时间。
class ManualPlanningService:
    def __init__(
        self,
        *,
        input_repository: PlanningInputReader,
        candidate_source: PlanningCandidateSource,
        quote_source: PlanningQuoteSource,
        plan_repository: ManualPlanRepository,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._inputs = input_repository
        self._candidates = candidate_source
        self._quotes = quote_source
        self._plans = plan_repository
        self._clock = clock or (lambda: datetime.now(UTC))

    def _now(self) -> datetime:
        return require_utc(self._clock())

    # 读取精确引用；任何缺失都拒绝，不回退“最新版本”或使用零值补齐。
    async def _load_inputs(
        self,
        workspace_id: UUID,
        refs: PlanningRefs,
    ) -> tuple[
        PlanningProfileSnapshot,
        PlanningRiskPolicy,
        VenueRuleSnapshot,
        CostAssumptions,
    ]:
        profile = await self._inputs.get_profile(workspace_id, refs.profile)
        policy = await self._inputs.get_policy(workspace_id, refs.policy)
        rules = await self._inputs.get_venue_rules(workspace_id, refs.venue_rules)
        costs = await self._inputs.get_costs(workspace_id, refs.costs)
        if profile is None or policy is None or rules is None or costs is None:
            raise PlanningServiceError("planning_inputs_unavailable")
        return profile, policy, rules, costs

    async def _current_generation(self, workspace_id: UUID, refs: PlanningRefs) -> int:
        pool = await self._inputs.get_pool(workspace_id)
        if pool is None or pool.pool_id != refs.pool_id:
            raise PlanningServiceError("planning_pool_unavailable")
        if refs.pool_generation > pool.generation:
            raise PlanningServiceError("planning_pool_generation_invalid")
        return pool.generation

    # 构建草稿：读取当前上下文候选和短时报价，调用 T12 纯函数并冻结计划版本。
    async def build(
        self,
        context: ExecutionContext,
        candidate_id: str,
        refs: PlanningRefs,
        *,
        order_operation: OrderOperation = OrderOperation.LIMIT,
    ) -> PlanningResult:
        workspace_id = context.fence.workspace_id
        await self._current_generation(workspace_id, refs)
        profile, policy, rules, costs = await self._load_inputs(workspace_id, refs)
        candidate = await self._candidates.load_candidate(context, candidate_id)
        if str(candidate.candidate_id) != candidate_id:
            raise PlanningServiceError("planning_candidate_mismatch")
        if candidate.strategy_ref != context.strategy_ref:
            raise PlanningServiceError("planning_candidate_strategy_mismatch")
        quote = await self._quotes.load_quote(workspace_id, profile.product)
        now = self._now()
        request = PlanningRequest(
            candidate=candidate,
            strategy_ref=context.strategy_ref,
            refs=refs,
            profile=profile,
            policy=policy,
            rules=rules,
            costs=costs,
            quote=quote,
            evaluated_at=now,
            order_operation=order_operation,
        )
        size = calculate_size(request)
        checks = evaluate_planning_risk(request, size)
        checklist = build_manual_checklist(request, size, checks)
        plan = ManualTradePlan.build(
            plan_id=uuid4(),
            request=request,
            size=size,
            checklist=checklist,
            evaluated_at=now,
        )
        plan_ref = await self._plans.stage(context.fence, plan, checklist, checks)
        view = await self._plans.read_version(workspace_id, plan_ref)
        if view is None:
            raise ManualPlanStorageError("计划暂存后无法读取")
        return self._result_from_view(view)

    # 显式重验：读取精确计划版本，用新报价重新检查；只追加版本，不改变计划语义/有效期。
    async def revalidate(
        self,
        context: ExecutionContext,
        plan_ref: ArtifactRef,
    ) -> PlanningResult:
        workspace_id = context.fence.workspace_id
        view = await self._plans.read_version(workspace_id, plan_ref)
        if view is None:
            raise ManualPlanNotFoundError()
        plan = view.plan
        if context.strategy_ref != plan.strategy_ref:
            raise PlanningServiceError("planning_strategy_mismatch")
        if plan.compute_material_hash() != plan.material_hash:
            raise ManualPlanStorageError("计划材料指纹校验失败")
        await self._current_generation(workspace_id, plan.refs)
        profile, policy, rules, costs = await self._load_inputs(workspace_id, plan.refs)
        quote = await self._quotes.load_quote(workspace_id, profile.product)
        now = self._now()

        # 市价计划的最大不利成交价属于已审材料；不自动把新上界套到旧计划。
        # 仍保存一条明确 blocked 的检查版本，供用户看到需新审核，而不是无记录失败。
        if (
            plan.order_operation is OrderOperation.MARKET
            and quote.max_adverse_price != plan.max_adverse_price
        ):
            blocked_checks = _blocked_market_checks(view.checks, now=now)
            blocked_checklist = _checklist_with_checks(view.checklist, blocked_checks)
            new_ref = await self._plans.stage(
                context.fence,
                plan,
                blocked_checklist,
                blocked_checks,
            )
            blocked_view = await self._plans.read_version(workspace_id, new_ref)
            if blocked_view is None:
                raise ManualPlanStorageError("阻断核验暂存后无法读取")
            return self._result_from_view(blocked_view)
        expected_material = plan_material_sha256(
            candidate=plan.candidate,
            strategy_ref=plan.strategy_ref,
            refs=plan.refs,
            order_operation=plan.order_operation,
            max_adverse_price=(
                quote.max_adverse_price if plan.order_operation is OrderOperation.MARKET else None
            ),
            contract_multiplier=plan.contract_multiplier,
            calculation_version=plan.calculation_version,
        )
        if expected_material != plan.material_hash:
            raise PlanningMaterialChangedError()

        request = PlanningRequest(
            candidate=plan.candidate,
            strategy_ref=plan.strategy_ref,
            refs=plan.refs,
            profile=profile,
            policy=policy,
            rules=rules,
            costs=costs,
            quote=quote,
            evaluated_at=now,
            order_operation=plan.order_operation,
        )
        size = calculate_size(request)
        checks = evaluate_planning_risk(request, size)
        if plan.order_operation is OrderOperation.MARKET and (
            size.status is not SizingStatus.SIZED
            or any(check.required and check.status is not CheckStatus.PASS for check in checks)
        ):
            # 报价越过已审最大不利价、T12 阻断或检查失败时，必须留下最新 blocked
            # 版本；不能把新清单与旧计划配对后抛完整性错误而保留旧可实施状态。
            blocked_checks = _merge_blocked_checks(view.checks, checks, now=now)
            blocked_checklist = _checklist_with_checks(view.checklist, blocked_checks)
            new_ref = await self._plans.stage(
                context.fence,
                plan,
                blocked_checklist,
                blocked_checks,
            )
            blocked_view = await self._plans.read_version(workspace_id, new_ref)
            if blocked_view is None:
                raise ManualPlanStorageError("阻断核验暂存后无法读取")
            return self._result_from_view(blocked_view)
        checklist = build_manual_checklist(request, size, checks)
        new_ref = await self._plans.stage(context.fence, plan, checklist, checks)
        refreshed = await self._plans.read_version(workspace_id, new_ref)
        if refreshed is None:
            raise ManualPlanStorageError("重验暂存后无法读取")
        return self._result_from_view(refreshed)

    # 以暂存后重新读取的权威视图组装结果，避免持锁前读取的采纳/占用/代次过期。
    def _result_from_view(self, view: ManualPlanView) -> PlanningResult:
        return self._result(
            plan=view.plan,
            plan_ref=view.plan_ref,
            checks=view.checks,
            checklist=view.checklist,
            readiness=view.readiness,
            adoption=view.adoption,
            commitment=view.commitment,
            now=view.server_now,
        )

    # 组装完整受限结果和模型安全投影；投影不复制任何数量/金额/保证金值。
    def _result(
        self,
        *,
        plan: ManualTradePlan,
        plan_ref: ArtifactRef,
        checks: tuple[ValidationCheck, ...],
        checklist: ManualChecklist,
        readiness: PlanReadiness,
        adoption: PlanAdoption | None,
        commitment: PlanCommitment | None,
        now: datetime,
    ) -> PlanningResult:
        projection = ModelPlanProjection(
            plan_id=plan.plan_id,
            plan_ref=plan_ref,
            strategy_ref=plan.strategy_ref,
            candidate_id=plan.candidate.candidate_id,
            product=plan.product,
            direction=plan.candidate.direction,
            order_operation=plan.order_operation,
            readiness=readiness,
            checks=tuple(
                ModelCheckProjection(
                    name=check.name,
                    required=check.required,
                    status=check.status,
                    reason_code=check.reason_code,
                )
                for check in checks
            ),
            expires_at=plan.expires_at,
        )
        return PlanningResult(
            plan=plan,
            plan_ref=plan_ref,
            checks=checks,
            checklist=checklist,
            readiness=readiness,
            model_projection=projection,
            adoption=adoption,
            commitment=commitment,
            server_now=now,
        )


def _merge_blocked_checks(
    old_checks: tuple[ValidationCheck, ...],
    new_checks: tuple[ValidationCheck, ...],
    *,
    now: datetime,
) -> tuple[ValidationCheck, ...]:
    new_by_name = {check.name: check for check in new_checks}
    updated: list[ValidationCheck] = []
    has_blocker = False
    for old in old_checks:
        new = new_by_name.get(old.name)
        if new is not None and new.status is not CheckStatus.PASS:
            payload = old.model_dump(mode="json", by_alias=False)
            payload["status"] = new.status.value
            payload["reason_code"] = new.reason_code
            payload["time"] = now
            payload["expires_at"] = now
            payload["source"] = new.source
            updated.append(ValidationCheck.model_validate(payload))
            if old.required:
                has_blocker = True
        else:
            updated.append(old)
    if not has_blocker:
        # T12 以 blocked sizing 表达但没有 required fail；仍要保留可审计阻断项。
        for index, check in enumerate(updated):
            if check.name == "market_price_bound_supported":
                payload = check.model_dump(mode="json", by_alias=False)
                payload["status"] = CheckStatus.FAIL.value
                payload["reason_code"] = PlanningReason.MARKET_PRICE_BOUND_INCONSISTENT.value
                payload["time"] = now
                payload["expires_at"] = now
                payload["source"] = "quote_revalidation"
                updated[index] = ValidationCheck.model_validate(payload)
                has_blocker = True
                break
    if not has_blocker:
        raise PlanningMaterialChangedError()
    return tuple(updated)


def _blocked_market_checks(
    checks: tuple[ValidationCheck, ...],
    *,
    now: datetime,
) -> tuple[ValidationCheck, ...]:
    updated: list[ValidationCheck] = []
    found = False
    for check in checks:
        if check.name == "market_price_bound_supported":
            found = True
            payload = check.model_dump(mode="json", by_alias=False)
            payload["status"] = CheckStatus.FAIL.value
            payload["reason_code"] = PlanningReason.MARKET_PRICE_BOUND_INCONSISTENT.value
            payload["time"] = now
            payload["expires_at"] = now
            payload["source"] = "quote_revalidation"
            updated.append(ValidationCheck.model_validate(payload))
        else:
            updated.append(check)
    if not found:
        raise PlanningMaterialChangedError()
    return tuple(updated)


def _checklist_with_checks(
    checklist: ManualChecklist,
    checks: tuple[ValidationCheck, ...],
) -> ManualChecklist:
    payload = checklist.model_dump(mode="json", by_alias=False)
    payload["checks"] = [check.model_dump(mode="json", by_alias=False) for check in checks]
    payload["blocking_checks"] = [
        check.name for check in checks if check.required and check.status is not CheckStatus.PASS
    ]
    return ManualChecklist.model_validate(payload)


__all__ = [
    "ManualPlanningService",
    "PlanningMaterialChangedError",
    "PlanningServiceError",
]
