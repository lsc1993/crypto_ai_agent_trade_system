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
    ManualChecklist,
    ManualTradePlan,
    ModelCheckProjection,
    ModelPlanProjection,
    OrderOperation,
    PlanAdoption,
    PlanCommitment,
    PlanningRequest,
    PlanningResult,
    PlanReadiness,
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
from app.trade_planning.readiness import derive_readiness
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
        current_generation = await self._current_generation(workspace_id, refs)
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
        readiness = derive_readiness(
            plan,
            checks,
            now=now,
            pool_generation=current_generation,
            adoption=None,
            commitment=None,
        )
        return self._result(
            plan=plan,
            plan_ref=plan_ref,
            checks=checks,
            checklist=checklist,
            readiness=readiness,
            adoption=None,
            commitment=None,
            now=now,
        )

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
        current_generation = await self._current_generation(workspace_id, plan.refs)
        profile, policy, rules, costs = await self._load_inputs(workspace_id, plan.refs)
        quote = await self._quotes.load_quote(workspace_id, profile.product)
        now = self._now()

        # 市价计划的最大不利成交价属于已审材料；新报价若改变上界，必须新版本/新审核。
        if plan.order_operation is OrderOperation.MARKET:
            if quote.max_adverse_price != plan.max_adverse_price:
                raise PlanningMaterialChangedError()
        expected_material = plan_material_sha256(
            candidate=plan.candidate,
            strategy_ref=plan.strategy_ref,
            refs=plan.refs,
            order_operation=plan.order_operation,
            max_adverse_price=(
                quote.max_adverse_price if plan.order_operation is OrderOperation.MARKET else None
            ),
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
        checklist = build_manual_checklist(request, size, checks)
        new_ref = await self._plans.stage(context.fence, plan, checklist, checks)
        readiness = derive_readiness(
            plan,
            checks,
            now=now,
            pool_generation=current_generation,
            adoption=view.adoption,
            commitment=view.commitment,
        )
        return self._result(
            plan=plan,
            plan_ref=new_ref,
            checks=checks,
            checklist=checklist,
            readiness=readiness,
            adoption=view.adoption,
            commitment=view.commitment,
            now=now,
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


__all__ = [
    "ManualPlanningService",
    "PlanningMaterialChangedError",
    "PlanningServiceError",
]
