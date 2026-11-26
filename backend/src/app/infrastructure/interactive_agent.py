# T14 生产装配工厂：把 SQL 仓储、预算/证据/上下文、工具/MCP、模型图、规划服务和 API 端口
# 显式组合为一个 InteractiveComponents；main 只调用本工厂并管理 lifespan，不重复业务装配。
# 功能关闭或数据库缺失时不构造任何伪服务；MCP 只挂载固定 loopback 只读服务，模型不拿凭据。
# 本模块不启动真实交易、私有账户或资金操作；真实模型是否可用由注入配置决定并如实暴露。
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import cast
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.interactive.adapters.planning_ports import (
    PublicMarketPlanningQuoteSource,
    SingleEndpointQuoteGateway,
    StrategyPlanningCandidateSource,
)
from app.agent.interactive.adapters.research_evidence import (
    MarketEvidenceFactProjector,
    MarketResearchEvidencePort,
)
from app.agent.interactive.adapters.technical_strategy import TechnicalStrategyEvaluator
from app.agent.interactive.artifacts import InteractiveArtifactService
from app.agent.interactive.components import InteractiveComponents
from app.agent.interactive.context import ContextBuilder
from app.agent.interactive.deepseek import DeepSeekToolCallingModel
from app.agent.interactive.graph import (
    GraphDependencies,
    build_interactive_graph,
)
from app.agent.interactive.model_port import (
    AnalysisArtifactStager,
    PlanRevalidationResult,
    PlanReviewPort,
)
from app.agent.interactive.tools.contracts import ToolHandler
from app.agent.interactive.tools.gateway import ToolGateway
from app.agent.interactive.tools.planning_tool import PlanningToolHandler
from app.agent.interactive.tools.registry import ToolRegistry
from app.agent.interactive.tools.research_tools import (
    ResearchToolService,
    strategy_definition_tool,
)
from app.agent.interactive.worker import InteractiveAgentWorker
from app.agent_runs.evidence import EvidenceService
from app.agent_runs.interactions import InteractionService
from app.agent_runs.messages import MessageService
from app.agent_runs.segments import ExecutionContext
from app.agent_runs.service import AgentRunService
from app.api.agent_session import AgentSessionManager
from app.infrastructure.market_rules.binance_usdm import (
    BinanceUsdmPublicRuleReader,
    ExchangeSymbolGateway,
)
from app.infrastructure.mcp.client import McpToolClient
from app.infrastructure.mcp.server import ResearchMcpRuntime
from app.infrastructure.persistence.agent_attempt_repository import SqlAlchemyBudgetLedger
from app.infrastructure.persistence.agent_commit_coordinator import (
    SqlAlchemyAgentCommitCoordinator,
)
from app.infrastructure.persistence.agent_interaction_repository import (
    SqlAlchemyAgentInteractionRepository,
    SqlAlchemyAgentMessageRepository,
)
from app.infrastructure.persistence.agent_run_repository import SqlAlchemyAgentRunRepository
from app.infrastructure.persistence.knowledge_index import SqlAlchemyKnowledgeIndex
from app.infrastructure.persistence.manual_plan_repository import (
    SqlAlchemyManualPlanRepository,
)
from app.infrastructure.persistence.planning_input_repository import (
    SqlAlchemyPlanningInputRepository,
)
from app.infrastructure.persistence.strategy_catalog import SqlAlchemyStrategyCatalog
from app.market.gateway import PublicMarketGateway
from app.research.knowledge.service import KnowledgeService
from app.research.strategies.service import StrategyEvaluatorRegistry, StrategyService
from app.shared.agent_types import ArtifactRef, JsonValue
from app.shared.config import AppSettings
from app.trade_planning.commitments import CommitmentService
from app.trade_planning.contracts import PlanReadiness
from app.trade_planning.feedback import FeedbackService
from app.trade_planning.input_service import PlanningInputService
from app.trade_planning.ports import ManualPlanConflictError, ManualPlanNotFoundError
from app.trade_planning.product_support import PlanningProductCatalog
from app.trade_planning.service import ManualPlanningService

# 与 T09 网关/T07 coordinator 共享的策略版本；修改需同时更新审计/工具门禁测试。
INTERACTIVE_POLICY_VERSION = "interactive_planning_v1"


# 冻结事实目录：重放当前策略评估，只允许本次工具/评估实际产生的事实标识。
class StrategyFactCatalog:
    def __init__(
        self,
        *,
        runs: SqlAlchemyAgentRunRepository,
        strategies: StrategyService,
    ) -> None:
        self._runs = runs
        self._strategies = strategies

    async def allowed_facts(
        self,
        context: ExecutionContext,
        snapshot: object,
    ) -> Mapping[str, frozenset[UUID]]:
        evidence = context.evidence_epoch
        if evidence is None:
            return {}
        if snapshot is None or not hasattr(snapshot, "input"):
            snapshot = await self._runs.get(
                context.fence.workspace_id,
                context.fence.run_id,
            )
        if snapshot is None:
            return {}
        input_data = getattr(snapshot, "input", None)
        parameters = getattr(input_data, "parameters", None)
        if not isinstance(parameters, dict):
            return {}
        evaluation = await self._strategies.evaluate(
            context.fence.workspace_id,
            context.strategy_ref,
            cast(dict[str, JsonValue], parameters),
            evidence,
        )
        return {fact.fact_id: frozenset(fact.evidence_ids) for fact in evaluation.facts}


# 显式重验端口：只读取稳定计划身份并追加新核验版本；不重新调用模型/工具。
class ManualPlanRevalidationAdapter:
    def __init__(
        self,
        *,
        plans: SqlAlchemyManualPlanRepository,
        planning: ManualPlanningService,
    ) -> None:
        self._plans = plans
        self._planning = planning

    async def revalidate(
        self,
        context: ExecutionContext,
        plan_id: UUID,
    ) -> PlanRevalidationResult:
        # 迟到留言会让同一 run 在版本已写、终态未提交时被 coordinator 重排。
        # 优先复用该 run/revision 已持久化的版本，避免再次取价或追加第二个检查版本。
        marker_ref = await self._plans.load_revalidation_result(
            context.fence,
            expected_plan_id=plan_id,
        )
        if marker_ref is not None:
            return await self._result_for_existing(context, plan_id, marker_ref)
        view = await self._plans.read(context.fence.workspace_id, plan_id)
        if view is None:
            raise ManualPlanNotFoundError("手动计划不存在")
        result = await self._planning.revalidate(context, view.plan_ref)
        # 重验可能已保存 blocked/needs_inputs 检查版本；任务不能显示 completed。
        return _revalidation_result(result.plan_ref, result.readiness)

    # 复用标记指向的版本时仍核对计划身份与策略，并按当前权威视图重新派生 readiness。
    async def _result_for_existing(
        self,
        context: ExecutionContext,
        plan_id: UUID,
        plan_ref: ArtifactRef,
    ) -> PlanRevalidationResult:
        view = await self._plans.read_version(context.fence.workspace_id, plan_ref)
        if (
            view is None
            or view.plan.plan_id != plan_id
            or view.plan.strategy_ref != context.strategy_ref
        ):
            raise ManualPlanConflictError(
                "重验复用的计划版本与请求不一致",
                code="manual_plan_integrity_violation",
            )
        return _revalidation_result(plan_ref, view.readiness)


# 重验 readiness 映射为稳定降级原因；ready_for_review/ready_for_manual_execution 视为成功。
def _revalidation_result(plan_ref: ArtifactRef, readiness: PlanReadiness) -> PlanRevalidationResult:
    allowed = {PlanReadiness.READY_FOR_REVIEW, PlanReadiness.READY_FOR_MANUAL_EXECUTION}
    reason = None if readiness in allowed else f"plan_revalidation_{readiness.value}"
    return PlanRevalidationResult(refs=(plan_ref,), reason_code=reason)


# 生产装配：session_factory 必备；MCP runtime 由 main 先构造/挂载，再在这里查询客户端登记。
async def build_interactive_components(
    *,
    settings: AppSettings,
    session_factory: async_sessionmaker[AsyncSession],
    market: PublicMarketGateway,
    mcp_runtime: ResearchMcpRuntime | None,
    model_transport: httpx.AsyncClient,
    allowed_origins: Sequence[str],
) -> InteractiveComponents:
    if not settings.interactive_agent_enabled:
        raise ValueError("交互式 Agent 未启用时不能构造生产组件")

    def clock() -> datetime:
        return datetime.now(UTC)

    # 规划关闭时仍装配研究图，但不能要求仅研究网关实现单端点报价；开启规划时
    # 必须在创建服务/worker 前明确拒绝缺少 get_quote 的注入网关，且不恢复聚合回退。
    planning_enabled = settings.manual_planning_enabled
    if planning_enabled and not callable(getattr(market, "get_quote", None)):
        raise ValueError("手动规划需要单端点 get_quote 行情网关")

    run_repository = SqlAlchemyAgentRunRepository(session_factory, clock=clock)
    interaction_repository = SqlAlchemyAgentInteractionRepository(session_factory, clock=clock)
    message_repository = SqlAlchemyAgentMessageRepository(session_factory, clock=clock)
    budget = SqlAlchemyBudgetLedger(session_factory, clock=clock)
    planning_repository = SqlAlchemyPlanningInputRepository(session_factory, clock=clock)
    plan_repository = SqlAlchemyManualPlanRepository(session_factory, clock=clock)
    strategy_catalog = SqlAlchemyStrategyCatalog(session_factory, clock=clock)
    knowledge_index = SqlAlchemyKnowledgeIndex(session_factory, clock=clock)

    evaluators = StrategyEvaluatorRegistry()
    evaluators.register(TechnicalStrategyEvaluator())
    strategy_service = StrategyService(catalog=strategy_catalog, evaluators=evaluators)
    knowledge_service = KnowledgeService(knowledge_index, clock=clock)
    product_catalog = PlanningProductCatalog()
    rule_reader = (
        BinanceUsdmPublicRuleReader(gateway=cast(ExchangeSymbolGateway, market))
        if hasattr(market, "get_exchange_symbol_rules")
        else None
    )
    planning_inputs = PlanningInputService(
        planning_repository,
        rule_reader=rule_reader,
        catalog=product_catalog,
        clock=clock,
    )
    planning_service = ManualPlanningService(
        input_repository=planning_repository,
        candidate_source=StrategyPlanningCandidateSource(
            runs=run_repository,
            strategies=strategy_service,
        ),
        quote_source=PublicMarketPlanningQuoteSource(
            market=cast(SingleEndpointQuoteGateway, market),
            budget=budget,
            clock=clock,
        ),
        plan_repository=plan_repository,
        clock=clock,
    )

    evidence = EvidenceService(
        run_reader=run_repository,
        evidence_port=MarketResearchEvidencePort(market),
        repository=run_repository,
        budget=budget,
        clock=clock,
    )
    research_tools = ResearchToolService(
        evidence=evidence,
        evidence_projector=MarketEvidenceFactProjector(),
        strategies=strategy_catalog,
        strategy_service=strategy_service,
        knowledge=knowledge_service,
        clock=clock,
    )
    planning_tool = PlanningToolHandler(planning_service, clock=clock)

    # MCP 可用时用真实 TCP 只读客户端替换同名本地策略处理器；不可用时保留受控本地实现，
    # 但能力接口明确 mcpAvailable=false，不能把本地调用冒充 MCP 发送。
    handlers: list[ToolHandler] = list(research_tools.handlers())
    # 只有具备宿主根挂载入口的 runtime 才算可用；仅有一个不完整对象不能报告 MCP 成功。
    mcp_available = mcp_runtime is not None and getattr(mcp_runtime, "mount_app", None) is not None
    if mcp_runtime is not None and mcp_available:
        mcp_registry = await mcp_runtime.build_client_registry()
        mcp_handler = McpToolClient(
            registry=mcp_registry,
            tool=strategy_definition_tool(),
            budget=budget,
            clock=clock,
        )
        handlers = [handler for handler in handlers if handler.tool.name != mcp_handler.tool.name]
        handlers.append(mcp_handler)
    # 手动规划关闭时目录中不得出现规划工具；旧任务即使携带 planning refs 也无工具可调用。
    if planning_enabled:
        handlers.append(planning_tool)
    tool_descriptors = [handler.tool for handler in handlers]
    tool_catalog = ToolRegistry(tool_descriptors)
    gateway = ToolGateway(
        runs=run_repository,
        budget=budget,
        catalog=tool_catalog,
        handlers={handler.tool.name: handler for handler in handlers},
        policy_version=INTERACTIVE_POLICY_VERSION,
        clock=clock,
    )
    if mcp_runtime is not None:
        # handlers 中的 McpToolClient 必须先绑定网关，否则其 call() 会 fail-closed。
        candidate = next(
            (handler for handler in handlers if isinstance(handler, McpToolClient)),
            None,
        )
        if candidate is not None:
            candidate.bind_gateway(gateway)

    artifact_service = InteractiveArtifactService(
        store=run_repository,
        plans=plan_repository,
        reviews=interaction_repository,
        runs=run_repository,
        facts=StrategyFactCatalog(runs=run_repository, strategies=strategy_service),
        planning_enabled=planning_enabled,
        clock=clock,
    )
    history = run_repository
    context_builder = ContextBuilder(
        run_reader=run_repository,
        strategies=strategy_catalog,
        knowledge=knowledge_index,
        history=history,
        evidence_projector=MarketEvidenceFactProjector(),
        tool_catalog=tool_catalog,
        clock=clock,
    )
    model = DeepSeekToolCallingModel(
        client=model_transport,
        api_key=settings.deepseek_api_key,
        model=settings.deepseek_model,
    )
    graph_dependencies = GraphDependencies(
        runs=run_repository,
        budget=budget,
        evidence=evidence,
        contexts=context_builder,
        tools=gateway,
        model=model,
        interactions=InteractionService(interaction_repository),
        messages=MessageService(message_repository),
        artifacts=cast(AnalysisArtifactStager, artifact_service),
        # 规划关闭时连 AP-01 恢复/重验端口也不注入；已有等待任务只能安全降级，
        # 不能因历史材料继续生成或采纳新计划。
        plan_reviews=cast(PlanReviewPort, artifact_service) if planning_enabled else None,
        revalidations=(
            ManualPlanRevalidationAdapter(
                plans=plan_repository,
                planning=planning_service,
            )
            if planning_enabled
            else None
        ),
        clock=clock,
    )
    runner = build_interactive_graph(graph_dependencies)
    coordinator = SqlAlchemyAgentCommitCoordinator(
        session_factory,
        clock=clock,
        tool_catalog_sha256=tool_catalog.catalog_sha256,
        policy_version=INTERACTIVE_POLICY_VERSION,
    )
    worker = InteractiveAgentWorker(
        run_repository=run_repository,
        segment_repository=coordinator,
        runner=runner,
        audit_coordinator=coordinator,
        clock=clock,
    )
    return InteractiveComponents(
        session_manager=AgentSessionManager(
            allowed_origins=tuple(allowed_origins),
            clock=clock,
        ),
        runs=run_repository,
        run_service=AgentRunService(run_repository),
        messages=interaction_repository,
        message_repository=message_repository,
        message_service=MessageService(message_repository),
        interactions=InteractionService(interaction_repository),
        plans=plan_repository,
        artifacts=run_repository,
        plan_reviews=interaction_repository,
        strategies=strategy_catalog,
        knowledge=knowledge_service,
        planning_inputs=planning_inputs,
        planning_input_repository=planning_repository,
        feedback=FeedbackService(plan_repository),
        commitments=CommitmentService(plan_repository),
        planning_products=product_catalog.supported_products,
        model_available=model.available,
        mcp_available=mcp_available,
        planning_enabled=planning_enabled,
        tool_names=tuple(tool.name for tool in tool_catalog.tools),
        unavailable_reasons=(
            *(() if model.available else ("model_not_configured",)),
            *(() if mcp_available else ("mcp_unavailable",)),
        ),
        worker=worker,
        mcp_runtime=mcp_runtime,
    )


__all__ = [
    "INTERACTIVE_POLICY_VERSION",
    "ManualPlanRevalidationAdapter",
    "build_interactive_components",
]
