# T14 交互式产物服务：把已校验的 FinalAnalysis 保存为不可变市场报告/决策，
# 并复核模型引用的手动计划版本，生产 AP-01 所需计划语义材料。
# 本模块只接收服务端 ExecutionContext；不调用模型/工具/订单/私有账户，也不复制财务正文。
# 报告与决策由 reports/interactive.py 的受限类型构造，公开 API 只能读取这些安全投影。
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from app.agent.interactive.model_port import (
    AnalysisStagingError,
    AnsweredPlanReview,
    ClaimBlock,
    FinalAnalysis,
    PlanReviewMaterial,
)
from app.agent.numeric_facts import contains_unbound_numeric_claim
from app.agent_runs.interactions import HumanInteraction, InteractionDecision, InteractionStatus
from app.agent_runs.ports import AgentRunReader
from app.agent_runs.segments import ExecutionContext, RunFence
from app.reports.interactive import (
    DECISION_ARTIFACT_TYPE,
    MARKET_REPORT_ARTIFACT_TYPE,
    ArtifactBlock,
    ArtifactFactRef,
    DecisionArtifact,
    MarketReportArtifact,
    StoredInteractiveArtifact,
)
from app.shared.agent_types import ArtifactRef, JsonObject, ProductKey, require_utc
from app.trade_planning.contracts import PlanReadiness
from app.trade_planning.ports import ManualPlanRepository

_PLAN_REVIEW_ACTIONS = frozenset({"adopt_manual_plan", "adopt_revised_plan"})


# 业务产物仓储端口；实现负责按 fence 校验归属并在同一事务写入不可变 agent_artifacts 行。
class InteractiveArtifactStore(Protocol):
    async def save_business_artifacts(
        self,
        fence: RunFence,
        artifacts: Sequence[tuple[str, str | None, JsonObject]],
    ) -> tuple[ArtifactRef, ...]: ...


# 冻结事实目录端口；返回 fact_id -> 该事实绑定的证据标识集合。
class FactCatalogPort(Protocol):
    async def allowed_facts(
        self,
        context: ExecutionContext,
        snapshot: object,
    ) -> Mapping[str, frozenset[UUID]]: ...


# 公开产物读取端口；实现必须过滤内部 context_manifest，并只返回公开业务类型。
class InteractiveArtifactReader(Protocol):
    async def list_business_artifacts(
        self,
        workspace_id: UUID,
        run_id: UUID,
    ) -> tuple[StoredInteractiveArtifact, ...]: ...


# 审核回答读取端口；只返回当前任务修订下已响应、尚未应用的 AP-01 交互和用户决定。
class PlanReviewAnswerReader(Protocol):
    async def latest_answered_plan_review(
        self,
        workspace_id: UUID,
        run_id: UUID,
        revision: int,
    ) -> tuple[HumanInteraction, InteractionDecision] | None: ...


# 产物服务同时实现 T11 暂存协议与 T14 计划审核端口；clock 只用于有效期复核。
class InteractiveArtifactService:
    def __init__(
        self,
        *,
        store: InteractiveArtifactStore,
        plans: ManualPlanRepository,
        reviews: PlanReviewAnswerReader,
        runs: AgentRunReader | None = None,
        facts: FactCatalogPort | None = None,
        planning_enabled: bool = True,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._store = store
        self._plans = plans
        self._reviews = reviews
        self._runs = runs
        self._facts = facts
        self._planning_enabled = planning_enabled
        self._clock = clock or (lambda: datetime.now(UTC))

    def _now(self) -> datetime:
        return require_utc(self._clock())

    # 保存报告/决策，并仅当模型引用计划时复核计划版本；任何证据/事实/计划不一致都拒绝。
    # 计划校验全部通过后才批量写产物，避免失败时公开列表留下半成品或被拒计划引用。
    async def validate_and_stage(
        self,
        context: ExecutionContext,
        analysis: FinalAnalysis,
    ) -> tuple[ArtifactRef, ...]:
        evidence = context.evidence_epoch
        if evidence is None:
            raise AnalysisStagingError("evidence_required", "缺少本次冻结证据")
        if analysis.plan_ref is not None and not self._planning_enabled:
            # 旗标关闭时普通研究仍可能输出带计划引用的分析；不得把该引用作为
            # complete 公开决策保存，否则会误导为可审核计划产物。
            raise AnalysisStagingError("manual_planning_disabled", "手动规划未启用")
        snapshot = None
        if self._runs is not None:
            snapshot = await self._runs.get(
                context.fence.workspace_id,
                context.fence.run_id,
            )
            if snapshot is None or snapshot.revision != context.fence.revision:
                raise AnalysisStagingError("run_state_conflict", "任务快照与当前片段不一致")
        symbol = "" if snapshot is None else str(snapshot.input.product.symbol)
        allowed_evidence = {item.evidence_id for item in evidence.items}
        fact_refs = tuple(
            ref
            for block in (*analysis.market_blocks, *analysis.decision_blocks)
            for ref in block.fact_refs
        )
        allowed_facts: Mapping[str, frozenset[UUID]] = {}
        if fact_refs:
            if self._facts is None:
                raise AnalysisStagingError(
                    "analysis_fact_catalog_unavailable",
                    "没有可验证的冻结事实目录，拒绝事实引用",
                )
            allowed_facts = await self._facts.allowed_facts(context, snapshot)
        for block in (*analysis.market_blocks, *analysis.decision_blocks):
            if not set(block.evidence_ids) <= allowed_evidence:
                raise AnalysisStagingError(
                    "analysis_evidence_unknown",
                    "分析引用了不属于当前冻结证据的内容",
                )
            for ref in block.fact_refs:
                fact_evidence = allowed_facts.get(ref.fact_id)
                if fact_evidence is None:
                    raise AnalysisStagingError(
                        "analysis_fact_unknown",
                        "分析引用了不属于本次冻结事实目录的内容",
                    )
                # 事实只能在声明其证据的块内被引用，避免把已验证事实错配到别的证据。
                if not fact_evidence <= set(block.evidence_ids):
                    raise AnalysisStagingError(
                        "analysis_fact_evidence_mismatch",
                        "事实绑定的证据与引用块不一致",
                    )
            if _contains_inline_fact_marker(block.text):
                raise AnalysisStagingError(
                    "analysis_inline_fact_marker",
                    "正文包含未渲染的程序事实标记",
                )
            if contains_unbound_numeric_claim(block.text, symbol=symbol):
                raise AnalysisStagingError(
                    "analysis_numeric_claim",
                    "正文包含未经程序事实绑定的数值",
                )
        if _contains_inline_fact_marker(analysis.safe_summary):
            raise AnalysisStagingError(
                "analysis_inline_fact_marker",
                "安全摘要包含未渲染的程序事实标记",
            )
        if contains_unbound_numeric_claim(analysis.safe_summary, symbol=symbol):
            raise AnalysisStagingError(
                "analysis_numeric_claim",
                "安全摘要包含未经程序事实绑定的数值",
            )

        report = MarketReportArtifact(
            blocks=tuple(_report_block(block) for block in analysis.market_blocks),
            limitations=analysis.limitations,
        )
        decision = DecisionArtifact(
            blocks=tuple(_report_block(block) for block in analysis.decision_blocks),
            selected_candidate_id=analysis.selected_candidate_id,
            plan_ref=analysis.plan_ref,
            no_plan_reasons=analysis.no_plan_reasons,
            limitations=analysis.limitations,
            safe_summary=analysis.safe_summary,
        )
        if analysis.plan_ref is not None:
            material = await self._checked_plan_material(
                context,
                analysis.plan_ref,
                expected_product=None if snapshot is None else snapshot.input.product,
            )
            view = await self._plans.read_version(
                context.fence.workspace_id,
                analysis.plan_ref,
            )
            if view is None:
                raise AnalysisStagingError(
                    "plan_ref_not_found",
                    "计划引用不存在或不属于当前工作台",
                )
            # FINALIZE 可直接引用同工作台已有计划；必须把计划产品绑定到本次运行产品，
            # 否则同策略的另一产品计划会绕过 build 的产品检查进入 AP-01。
            if snapshot is not None and view.plan.product != snapshot.input.product:
                raise AnalysisStagingError("plan_product_mismatch", "计划产品与本次运行不一致")
            expected_candidate = analysis.selected_candidate_id
            if (
                expected_candidate is None
                or str(view.plan.candidate.candidate_id) != expected_candidate
            ):
                raise AnalysisStagingError("plan_candidate_mismatch", "计划候选与分析不一致")
            if view.plan.expires_at <= self._now():
                raise AnalysisStagingError("plan_expired", "计划已过期，不能进入审核")
            if view.adoption is not None:
                raise AnalysisStagingError("plan_already_adopted", "计划已经采纳，不能重复审核")
            if view.readiness is not PlanReadiness.READY_FOR_REVIEW:
                raise AnalysisStagingError(
                    "plan_not_ready_for_review",
                    "计划仍有阻断/缺项或已过期，不能进入 AP-01",
                )
            if material.material_hash != view.plan.material_hash:
                raise AnalysisStagingError("plan_material_mismatch", "计划材料指纹不一致")

        refs = await self._store.save_business_artifacts(
            context.fence,
            (
                (
                    MARKET_REPORT_ARTIFACT_TYPE,
                    "complete",
                    report.model_dump(mode="json", by_alias=False),
                ),
                (
                    DECISION_ARTIFACT_TYPE,
                    "complete",
                    decision.model_dump(mode="json", by_alias=False),
                ),
            ),
        )
        if len(refs) != 2:
            raise AnalysisStagingError("artifact_storage_invalid", "业务产物写入数量不一致")
        return (
            (refs[0], refs[1], analysis.plan_ref)
            if analysis.plan_ref is not None
            else (refs[0], refs[1])
        )

    # 读取并复核计划语义材料；只返回引用、指纹和池代次，不复制完整财务计划。
    # 调用方可能处于 FINALIZE 或恢复路径，因此这里也绑定当前运行产品；无法读取运行
    # 快照时由 _run_product 明确失败，不能仅凭工作台内计划放行。
    async def material_for(
        self,
        context: ExecutionContext,
        plan_ref: ArtifactRef,
    ) -> PlanReviewMaterial:
        product = await self._run_product(context)
        return await self._checked_plan_material(
            context,
            plan_ref,
            expected_product=product,
        )

    # 恢复已响应 AP-01：只在当前修订存在 ANSWERED 审核时返回；拒绝/修改意见也返回材料，
    # 由图决定是否终结任务；APPLIED/EXPIRED 或已进入下一修订的旧审核不会被复用。
    # 恢复路径同样重做产品核对，拒绝旧版本可能已持久化的同策略、跨产品 AP-01。
    async def answered_for(
        self,
        context: ExecutionContext,
    ) -> AnsweredPlanReview | None:
        answer = await self._reviews.latest_answered_plan_review(
            context.fence.workspace_id,
            context.fence.run_id,
            context.fence.revision,
        )
        if answer is None:
            return None
        interaction, decision = answer
        if (
            interaction.status is not InteractionStatus.ANSWERED
            or interaction.action.value not in _PLAN_REVIEW_ACTIONS
            or interaction.revision != context.fence.revision
        ):
            return None
        plan_ref = await self._plan_ref_from_interaction(context, interaction)
        if plan_ref is None:
            raise AnalysisStagingError("plan_review_material_missing", "审核材料缺少计划引用")
        product = await self._run_product(context)
        if product is None:
            # 生产装配必须注入运行仓储；无法核对产品时 fail-closed，避免沿用旧待办材料。
            raise AnalysisStagingError("plan_product_unverified", "无法核对运行产品")
        material = await self._checked_plan_material(
            context,
            plan_ref,
            expected_product=product,
        )
        return AnsweredPlanReview(
            interaction_id=interaction.interaction_id,
            revision=interaction.revision,
            decision=decision,
            material_refs=interaction.material_refs,
            material=material,
        )

    # 读取当前运行修订的产品；没有运行仓储或快照/修订不一致时不能静默跳过产品核对。
    async def _run_product(self, context: ExecutionContext) -> ProductKey | None:
        if self._runs is None:
            return None
        snapshot = await self._runs.get(
            context.fence.workspace_id,
            context.fence.run_id,
        )
        if snapshot is None or snapshot.revision != context.fence.revision:
            raise AnalysisStagingError("run_state_conflict", "任务快照与当前片段不一致")
        return snapshot.input.product

    # 从材料引用中反向查找可读取的计划版本；报告/决策引用先跳过，避免误把报告当计划。
    async def _plan_ref_from_interaction(
        self,
        context: ExecutionContext,
        interaction: HumanInteraction,
    ) -> ArtifactRef | None:
        for ref in reversed(interaction.material_refs):
            view = await self._plans.read_version(context.fence.workspace_id, ref)
            if view is not None:
                if view.plan.strategy_ref != context.strategy_ref:
                    raise AnalysisStagingError(
                        "plan_strategy_mismatch",
                        "计划策略版本与当前运行不一致",
                    )
                return ref
        return None

    # 计划版本必须属于当前工作台、当前策略版本与当前运行产品，并重新计算语义指纹后
    # 才能用于 AP-01；expected_product 为空只用于无法读取运行快照的测试路径。
    async def _checked_plan_material(
        self,
        context: ExecutionContext,
        plan_ref: ArtifactRef,
        *,
        expected_product: ProductKey | None = None,
    ) -> PlanReviewMaterial:
        view = await self._plans.read_version(context.fence.workspace_id, plan_ref)
        if view is None:
            raise AnalysisStagingError("plan_ref_not_found", "计划引用不存在或不属于当前工作台")
        if view.plan.strategy_ref != context.strategy_ref:
            raise AnalysisStagingError("plan_strategy_mismatch", "计划策略版本与当前运行不一致")
        if expected_product is not None and view.plan.product != expected_product:
            # 直接引用和旧 AP-01 恢复共用同一绑定：同策略的另一产品计划不能进入采纳。
            raise AnalysisStagingError("plan_product_mismatch", "计划产品与本次运行不一致")
        if view.plan.compute_material_hash() != view.plan.material_hash:
            raise AnalysisStagingError("plan_material_mismatch", "计划语义材料指纹不一致")
        if view.pool_generation != view.plan.pool_generation:
            raise AnalysisStagingError("plan_pool_mismatch", "计划资金池代次不一致")
        return PlanReviewMaterial(
            plan_ref=plan_ref,
            material_hash=view.plan.material_hash,
            pool_id=view.plan.pool_id,
            pool_generation=view.plan.pool_generation,
            expires_at=view.plan.expires_at,
        )


# 把 T11 的 ClaimBlock 投影为不含数值的产物块；事实引用只保留标识。
def _contains_inline_fact_marker(value: str) -> bool:
    # 模型正文不应带内部 [[fact:...]] 标记；公开产物只保存可直接展示的安全文本。
    return "[[" in value or "]]" in value


def _report_block(block: ClaimBlock) -> ArtifactBlock:
    return ArtifactBlock(
        text=block.text,
        evidence_ids=block.evidence_ids,
        fact_refs=tuple(
            ArtifactFactRef(target=item.target, fact_id=item.fact_id) for item in block.fact_refs
        ),
    )


__all__ = [
    "InteractiveArtifactReader",
    "InteractiveArtifactService",
    "InteractiveArtifactStore",
    "PlanReviewAnswerReader",
]
