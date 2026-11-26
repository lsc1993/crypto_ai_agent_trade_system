# 组装 FastAPI 应用、领域服务、公开 HTTP 客户端和数据库仓储。
# 先读取配置并选择注入依赖或默认实现，再在 lifespan 中启动 worker 和 checkpoint。
# 关闭时按依赖顺序回收后台任务、客户端与引擎；研究工作流与确定性模拟盘分别装配。
import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from typing import NoReturn, cast
from uuid import UUID

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy.ext.asyncio import AsyncEngine

from app.agent.interactive.components import InteractiveComponents
from app.agent.model import DeepSeekResearchLanguageModel
from app.agent.service import (
    AgentResearchDependencies,
    AgentResearchService,
    AgentSnapshotInputReader,
    PersistedAgentMarketCapture,
)
from app.agent.technical.model import DeepSeekTechnicalLanguageModel
from app.agent.technical.plan_model import DeepSeekTechnicalPlanLanguageModel
from app.agent.technical.plan_service import TechnicalPlanResearchService
from app.agent.technical.service import TechnicalResearchService
from app.agent.technical.worker import TechnicalResearchWorker
from app.api.agent_session import AgentSessionManager
from app.api.errors import install_exception_handlers
from app.api.router import API_NAME
from app.api.router import router as api_router
from app.api.routes.health import router as health_router
from app.dashboard.service import DashboardService
from app.governance.market_research import (
    GovernedMarketResearchService,
    MarketResearchWorkflow,
)
from app.governance.policy import MARKET_RESEARCH_POLICY
from app.governance.runtime import GovernanceRuntime
from app.governance.technical_research import (
    TECHNICAL_RESEARCH_POLICY,
    GovernedTechnicalPlanExecutor,
    GovernedTechnicalResearchService,
    TechnicalReportGenerator,
    TechnicalResearchWorkflow,
    UnavailableTechnicalResearchService,
)
from app.infrastructure.interactive_agent import build_interactive_components
from app.infrastructure.mcp.registry import MCP_MOUNT_PATH
from app.infrastructure.mcp.server import ResearchMcpRuntime, build_research_mcp
from app.infrastructure.persistence.backtest_repository import SqlAlchemyBacktestRepository
from app.infrastructure.persistence.harness_audit_repository import (
    SqlAlchemyHarnessAuditRepository,
)
from app.infrastructure.persistence.news_repository import SqlAlchemyNewsRepository
from app.infrastructure.persistence.paper_trading_repository import (
    SqlAlchemyPaperTradingRepository,
)
from app.infrastructure.persistence.report_repository import (
    SqlAlchemyAnalysisReportRepository,
)
from app.infrastructure.persistence.repository import SqlAlchemyMarketRepository
from app.infrastructure.persistence.research_reader import SqlAlchemyPersistedMarketReader
from app.infrastructure.persistence.strategy_catalog import SqlAlchemyStrategyCatalog
from app.infrastructure.persistence.symbol_repository import SqlAlchemySymbolRepository
from app.infrastructure.persistence.technical_report_repository import (
    SqlAlchemyTechnicalReportRepository,
)
from app.infrastructure.persistence.technical_run_repository import SqlAlchemyTechnicalRunRepository
from app.infrastructure.persistence.trade_repository import SqlAlchemyTradeRepository
from app.market.binance_usdm import (
    BINANCE_USDM_BASE_URL,
    BinanceUsdmPublicMarketGateway,
)
from app.market.capture import MarketCaptureService
from app.market.contracts import (
    Candle,
    ContractSymbol,
    MarketDataUnavailableError,
    MarketTimeframe,
)
from app.market.etf_flows import FARSIDE_BASE_URL, FarsideEtfFlowGateway
from app.market.gateway import HistoricalCandleGateway, PublicMarketGateway
from app.market.research import (
    MarketResearchQueryService,
    PersistedMarketReader,
)
from app.market.research_context import (
    ALTERNATIVE_ME_BASE_URL,
    AlternativeMeFearGreedGateway,
    PublicResearchContextCollector,
)
from app.market.service import MarketQueryService
from app.market.symbols import ResearchSymbol
from app.news.contracts import ALLOWED_NEWS_SOURCES
from app.news.rss import RssNewsSourceAdapter
from app.news.service import NewsIngestionService
from app.paper_trading.contracts import (
    PaperAccountCreate,
    PaperAccountFilters,
    PaperStorageUnavailableError,
    PaperTransition,
)
from app.paper_trading.repository import PaperTradingRepository
from app.paper_trading.service import PaperTradingService
from app.reports.contracts import (
    AnalysisReportCreation,
    AnalysisReportStatus,
    PersistedAnalysisReport,
    ReportStorageUnavailableError,
)
from app.reports.repository import AnalysisReportRepository
from app.reports.service import AnalysisReportService, DeterministicResearchReportService
from app.reports.technical import TechnicalReport
from app.reports.technical_repository import (
    TechnicalReportRepository,
    UnavailableTechnicalReportRepository,
)
from app.reports.technical_run_repository import TechnicalRunRepository
from app.research.backtests.contracts import (
    BacktestFilters,
    BacktestRequest,
    BacktestResult,
    BacktestStorageUnavailableError,
)
from app.research.backtests.engine import DeterministicBacktestEngine
from app.research.backtests.repository import BacktestRepository
from app.research.backtests.service import BacktestService
from app.shared.config import AppSettings
from app.shared.database import (
    checkpoint_connection_string,
    create_database_engine,
    create_session_factory,
)
from app.shared.logging import configure_logging
from app.symbols.memory import StaticSymbolRepository
from app.symbols.repository import SymbolRepository
from app.symbols.service import SymbolProbeGateway, SymbolService
from app.symbols.sync import ResearchSymbolSyncWorker
from app.trades.analytics import PerformanceAnalyticsService
from app.trades.calculator import TradePnl
from app.trades.contracts import (
    TradeDraft,
    TradeFilters,
    TradeStorageUnavailableError,
)
from app.trades.repository import TradeRepository
from app.trades.service import TradeService


# 缺少对应依赖时使用的显式失败实现；保留协议形状，不用伪造数据冒充可用服务。
class _UnavailablePersistedMarketReader(PersistedMarketReader):
    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def load_snapshot(self, snapshot_id: UUID) -> NoReturn:
        del snapshot_id
        _raise_market_research_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def load_latest_snapshot(
        self,
        symbol: ResearchSymbol,
    ) -> NoReturn:
        del symbol
        _raise_market_research_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def load_recent_candles(
        self,
        symbol: ResearchSymbol,
        timeframe: MarketTimeframe,
        limit: int,
    ) -> NoReturn:
        del symbol, timeframe, limit
        _raise_market_research_unavailable()


# 缺少对应依赖时使用的显式失败实现；保留协议形状，不用伪造数据冒充可用服务。
class _UnavailableAnalysisReportRepository(AnalysisReportRepository):
    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def persist(
        self,
        creation: AnalysisReportCreation,
    ) -> NoReturn:
        del creation
        _raise_analysis_report_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def get_by_id(self, report_id: UUID) -> NoReturn:
        del report_id
        _raise_analysis_report_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def get_by_analysis_id(self, analysis_id: UUID) -> NoReturn:
        del analysis_id
        _raise_analysis_report_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def list(
        self,
        *,
        page: int,
        page_size: int,
        symbol: ContractSymbol | None,
        status: AnalysisReportStatus | None,
    ) -> NoReturn:
        del page, page_size, symbol, status
        _raise_analysis_report_storage_unavailable()


# 缺少对应依赖时使用的显式失败实现；保留协议形状，不用伪造数据冒充可用服务。
class _UnavailableTradeRepository(TradeRepository):
    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def create(
        self,
        *,
        draft: TradeDraft,
        pnl: TradePnl,
        occurred_at: datetime,
        correlation_id: UUID,
    ) -> NoReturn:
        del draft, pnl, occurred_at, correlation_id
        _raise_trade_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def replace(
        self,
        *,
        trade_id: UUID,
        draft: TradeDraft,
        pnl: TradePnl,
        occurred_at: datetime,
        correlation_id: UUID,
    ) -> NoReturn:
        del trade_id, draft, pnl, occurred_at, correlation_id
        _raise_trade_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def archive(
        self,
        trade_id: UUID,
        *,
        occurred_at: datetime,
        correlation_id: UUID,
    ) -> NoReturn:
        del trade_id, occurred_at, correlation_id
        _raise_trade_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def get_by_id(self, trade_id: UUID) -> NoReturn:
        del trade_id
        _raise_trade_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def list(self, filters: TradeFilters) -> NoReturn:
        del filters
        _raise_trade_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def list_closed(self, filters: TradeFilters) -> NoReturn:
        del filters
        _raise_trade_storage_unavailable()


# 缺少对应依赖时使用的显式失败实现；保留协议形状，不用伪造数据冒充可用服务。
class _UnavailableHistoricalCandleGateway(HistoricalCandleGateway):
    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def load_closed_candles(
        self,
        symbol: ContractSymbol,
        timeframe: MarketTimeframe,
        *,
        start_at: datetime,
        end_at: datetime,
    ) -> NoReturn:
        del symbol, timeframe, start_at, end_at
        _raise_backtest_history_unavailable()


# 缺少对应依赖时使用的显式失败实现；保留协议形状，不用伪造数据冒充可用服务。
class _UnavailableBacktestRepository(BacktestRepository):
    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def create_pending(
        self,
        request: BacktestRequest,
        *,
        occurred_at: datetime,
    ) -> NoReturn:
        del request, occurred_at
        _raise_backtest_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def complete(
        self,
        run_id: UUID,
        result: BacktestResult,
        candles: tuple[Candle, ...],
        *,
        occurred_at: datetime,
    ) -> NoReturn:
        del run_id, result, candles, occurred_at
        _raise_backtest_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def fail(
        self,
        run_id: UUID,
        *,
        code: str,
        message: str,
        occurred_at: datetime,
    ) -> NoReturn:
        del run_id, code, message, occurred_at
        _raise_backtest_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def list(self, filters: BacktestFilters) -> NoReturn:
        del filters
        _raise_backtest_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def get_by_id(self, run_id: UUID) -> NoReturn:
        del run_id
        _raise_backtest_storage_unavailable()


# 缺少对应依赖时使用的显式失败实现；保留协议形状，不用伪造数据冒充可用服务。
class _UnavailablePaperTradingRepository(PaperTradingRepository):
    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def create_account(
        self,
        request: PaperAccountCreate,
        *,
        occurred_at: datetime,
    ) -> NoReturn:
        del request, occurred_at
        _raise_paper_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def list(self, filters: PaperAccountFilters) -> NoReturn:
        del filters
        _raise_paper_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def get_by_id(self, account_id: UUID) -> NoReturn:
        del account_id
        _raise_paper_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def get_performance_data(self, account_id: UUID) -> NoReturn:
        del account_id
        _raise_paper_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def find_outcome(
        self,
        account_id: UUID,
        idempotency_key: str,
    ) -> NoReturn:
        del account_id, idempotency_key
        _raise_paper_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def apply_transition(
        self,
        account_id: UUID,
        idempotency_key: str,
        transition: PaperTransition,
        *,
        occurred_at: datetime,
    ) -> NoReturn:
        del account_id, idempotency_key, transition, occurred_at
        _raise_paper_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def record_market_failure(
        self,
        account_id: UUID,
        idempotency_key: str,
        *,
        code: str,
        occurred_at: datetime,
    ) -> NoReturn:
        del account_id, idempotency_key, code, occurred_at
        _raise_paper_storage_unavailable()

    # 实现缺失依赖的协议方法：接受原契约输入后抛出固定不可用异常，不返回占位成功结果。
    async def archive(self, account_id: UUID, *, occurred_at: datetime) -> NoReturn:
        del account_id, occurred_at
        _raise_paper_storage_unavailable()


# 仅对默认 Binance 公共网关组合衍生品和情绪采集器，注入其他网关时返回 None。
def build_public_research_context_collector(
    *,
    market_gateway: PublicMarketGateway,
    alternative_client: httpx.AsyncClient,
    clock: Callable[[], datetime],
) -> PublicResearchContextCollector | None:
    """Build the public-only context collector without replacing injected gateways."""

    if not isinstance(market_gateway, BinanceUsdmPublicMarketGateway):
        return None
    return PublicResearchContextCollector(
        derivatives=market_gateway,
        fear_greed=AlternativeMeFearGreedGateway(
            client=alternative_client,
            clock=clock,
        ),
    )


# 按已登记来源顺序共享一个 HTTP 客户端创建 RSS 适配器；不扩展来源或抓取范围。
def build_news_sources(
    *,
    client: httpx.AsyncClient,
    timeout_seconds: int,
) -> tuple[RssNewsSourceAdapter, ...]:
    """Construct the complete, registered RSS source set in registry order."""

    return tuple(
        RssNewsSourceAdapter(
            source=source,
            client=client,
            timeout_seconds=timeout_seconds,
        )
        for source in ALLOWED_NEWS_SOURCES.values()
    )


# 接收可替换的网关、仓储与时钟，返回完成路由及 state 装配的 FastAPI；资源启停交给 lifespan。
# 宿主监听端口就绪探测：只发送未认证请求并期待内部鉴权 401，不读取凭据或业务响应。
# 端口不一致/不可达时能力接口不能报告 MCP 可用；探测超时只影响能力标记，不阻止启动。
async def _mcp_endpoint_ready(port: int, *, timeout: float = 1.0) -> bool:
    writer = None
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", port),
            timeout=timeout,
        )
        writer.write(
            (
                "POST /internal/agent-mcp/mcp HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                "Content-Type: application/json\r\n"
                "Content-Length: 2\r\n"
                "Connection: close\r\n\r\n{}"
            ).encode()
        )
        await writer.drain()
        status_line = await asyncio.wait_for(reader.readline(), timeout=timeout)
        return b" 401 " in status_line
    except (TimeoutError, OSError):
        return False
    finally:
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass


# lifespan 启动时 uvicorn 尚未监听宿主端口；一次失败不能固化为 mcp_unreachable。
# 后台探测在开始接受连接后刷新状态，并在临时不可达恢复后重新报告可用。
# 启动窗口内使用短间隔快速确认监听；之后回落到常规周期，避免长期高频轮询。
_MCP_PROBE_INTERVAL_SECONDS = 0.5
_MCP_PROBE_FAST_INTERVAL_SECONDS = 0.05
_MCP_PROBE_FAST_ATTEMPTS = 20


# 返回带 MCP 可用性标记的新组件；只增删固定原因，不改写其他可用性事实。
def _with_mcp_availability(
    components: InteractiveComponents,
    *,
    available: bool,
) -> InteractiveComponents:
    reasons = tuple(
        reason for reason in components.unavailable_reasons if reason != "mcp_unreachable"
    )
    if available:
        return replace(components, mcp_available=True, unavailable_reasons=reasons)
    return replace(
        components,
        mcp_available=False,
        unavailable_reasons=(*reasons, "mcp_unreachable"),
    )


# 原子替换 app.state 中的组件引用；能力路由每次请求都会重新读取该 state。
def _set_mcp_availability(app: FastAPI, *, available: bool) -> None:
    current = getattr(app.state, "interactive_components", None)
    if not isinstance(current, InteractiveComponents):
        return
    updated = _with_mcp_availability(current, available=available)
    if updated != current:
        app.state.interactive_components = updated


# 后台探测循环；stop 由 lifespan 关闭时触发，避免任务泄漏或关闭后继续连接。
async def _watch_mcp_availability(
    app: FastAPI,
    port: int,
    stop: asyncio.Event,
) -> None:
    attempts = 0
    while not stop.is_set():
        ready = await _mcp_endpoint_ready(port)
        _set_mcp_availability(app, available=ready)
        attempts += 1
        interval = (
            _MCP_PROBE_FAST_INTERVAL_SECONDS
            if not ready and attempts <= _MCP_PROBE_FAST_ATTEMPTS
            else _MCP_PROBE_INTERVAL_SECONDS
        )
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except TimeoutError:
            continue


def create_app(
    market_gateway: PublicMarketGateway | None = None,
    market_research_reader: PersistedMarketReader | None = None,
    analysis_report_repository: AnalysisReportRepository | None = None,
    agent_research_service: AnalysisReportService | None = None,
    trade_repository: TradeRepository | None = None,
    historical_candle_gateway: HistoricalCandleGateway | None = None,
    backtest_repository: BacktestRepository | None = None,
    backtest_clock: Callable[[], datetime] | None = None,
    paper_repository: PaperTradingRepository | None = None,
    paper_clock: Callable[[], datetime] | None = None,
    dashboard_clock: Callable[[], datetime] | None = None,
    symbol_repository: SymbolRepository | None = None,
    symbol_service: SymbolService | None = None,
    technical_report_repository: TechnicalReportRepository | None = None,
    technical_research_service: TechnicalReportGenerator | None = None,
    technical_run_repository: TechnicalRunRepository | None = None,
    interactive_components: InteractiveComponents | None = None,
    interactive_mcp_runtime: ResearchMcpRuntime | None = None,
) -> FastAPI:
    settings = AppSettings()
    configure_logging(settings.log_level)
    # Dependency-injected apps are used for tests and local component wiring;
    # they deliberately keep the legacy BTC/ETH read-only directory in memory.
    # The default production composition uses the durable PostgreSQL directory.
    use_durable_symbol_directory = all(
        dependency is None
        for dependency in (
            market_gateway,
            market_research_reader,
            analysis_report_repository,
            agent_research_service,
            trade_repository,
            historical_candle_gateway,
            backtest_repository,
            paper_repository,
            technical_report_repository,
            technical_research_service,
            technical_run_repository,
        )
    )

    market_client: httpx.AsyncClient | None = None
    if market_gateway is None:
        market_client = httpx.AsyncClient(
            base_url=BINANCE_USDM_BASE_URL,
            headers={"Accept": "application/json"},
        )
        market_gateway = BinanceUsdmPublicMarketGateway(
            client=market_client,
            clock=lambda: datetime.now(UTC),
        )

    # 历史网关只复用能够提供公开历史的默认适配器；其他注入网关不被强行替换。
    if historical_candle_gateway is None:
        historical_candle_gateway = (
            market_gateway
            if isinstance(market_gateway, BinanceUsdmPublicMarketGateway)
            else _UnavailableHistoricalCandleGateway()
        )

    research_engine: AsyncEngine | None = None
    session_factory = None
    if (
        market_research_reader is None
        or analysis_report_repository is None
        or trade_repository is None
        or backtest_repository is None
        or paper_repository is None
        or symbol_repository is None
    ):
        if settings.database_url is not None:
            research_engine = create_database_engine(settings.database_url)
            session_factory = create_session_factory(research_engine)

    # T14 交互式组件按旗标显式装配；没有数据库/依赖时保持 None，能力接口明确不可用。
    interactive_model_client: httpx.AsyncClient | None = None
    if (
        settings.interactive_agent_enabled
        and session_factory is not None
        and interactive_components is None
    ):
        interactive_model_client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.agent_request_timeout_seconds),
        )
        if interactive_mcp_runtime is None:
            try:
                interactive_mcp_runtime = build_research_mcp(
                    SqlAlchemyStrategyCatalog(session_factory),
                    port=settings.agent_internal_api_port,
                )
            except Exception:
                # 本地 MCP 不可用时保留明确不可用状态；研究工具仍可走受控本地处理器，
                # 但客户端不会伪造 MCP 成功，能力接口报告 mcpAvailable=false。
                interactive_mcp_runtime = None

    if market_research_reader is None:
        if session_factory is None:
            market_research_reader = _UnavailablePersistedMarketReader()
        else:
            market_research_reader = SqlAlchemyPersistedMarketReader(
                session_factory,
            )

    if analysis_report_repository is None:
        analysis_report_repository = (
            _UnavailableAnalysisReportRepository()
            if session_factory is None
            else SqlAlchemyAnalysisReportRepository(session_factory)
        )

    if technical_report_repository is None:
        technical_report_repository = (
            UnavailableTechnicalReportRepository()
            if session_factory is None
            else SqlAlchemyTechnicalReportRepository(session_factory)
        )

    if trade_repository is None:
        trade_repository = (
            _UnavailableTradeRepository()
            if session_factory is None
            else SqlAlchemyTradeRepository(session_factory)
        )

    if backtest_repository is None:
        backtest_repository = (
            _UnavailableBacktestRepository()
            if session_factory is None
            else SqlAlchemyBacktestRepository(session_factory)
        )

    if paper_repository is None:
        paper_repository = (
            _UnavailablePaperTradingRepository()
            if session_factory is None
            else SqlAlchemyPaperTradingRepository(session_factory)
        )

    if symbol_repository is None:
        symbol_repository = (
            StaticSymbolRepository()
            if session_factory is None or not use_durable_symbol_directory
            else SqlAlchemySymbolRepository(session_factory)
        )
    if symbol_service is None:
        symbol_service = SymbolService(
            symbol_repository,
            cast(SymbolProbeGateway, market_gateway),
            clock=lambda: datetime.now(UTC),
        )

    market_capture_service: MarketCaptureService | None = None
    symbol_sync_worker: ResearchSymbolSyncWorker | None = None
    if session_factory is not None:
        market_capture_service = MarketCaptureService(
            market_gateway,
            SqlAlchemyMarketRepository(session_factory),
            admission=(
                (lambda symbol: _is_enabled_research_symbol(symbol_repository, symbol))
                if isinstance(symbol_repository, SqlAlchemySymbolRepository)
                else None
            ),
        )
    if market_capture_service is not None and isinstance(
        symbol_repository, SqlAlchemySymbolRepository
    ):
        symbol_sync_worker = ResearchSymbolSyncWorker(
            repository=symbol_repository,
            capture=market_capture_service,
            funding=(
                market_gateway
                if isinstance(market_gateway, BinanceUsdmPublicMarketGateway)
                else None
            ),
            clock=lambda: datetime.now(UTC),
        )

    news_client: httpx.AsyncClient | None = None
    alternative_client: httpx.AsyncClient | None = None
    etf_client: httpx.AsyncClient | None = None
    model_client: httpx.AsyncClient | None = None
    checkpoint_connection: str | None = None
    agent_service_factory: Callable[[AsyncPostgresSaver], AnalysisReportService] | None = None
    agent_report_repository = (
        analysis_report_repository
        if isinstance(analysis_report_repository, SqlAlchemyAnalysisReportRepository)
        else None
    )
    if (
        agent_research_service is None
        and session_factory is not None
        and settings.database_url is not None
        and agent_report_repository is not None
    ):
        news_client = httpx.AsyncClient(headers={"Accept": "application/xml"})
        etf_client = httpx.AsyncClient(
            base_url=FARSIDE_BASE_URL,
            headers={"Accept": "text/html"},
            timeout=5.0,
            follow_redirects=False,
        )
        etf_gateway = FarsideEtfFlowGateway(client=etf_client, clock=lambda: datetime.now(UTC))
        if isinstance(market_gateway, BinanceUsdmPublicMarketGateway):
            alternative_client = httpx.AsyncClient(
                base_url=ALTERNATIVE_ME_BASE_URL,
                headers={"Accept": "application/json"},
                timeout=httpx.Timeout(settings.news_http_timeout_seconds),
            )
        model_client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.agent_request_timeout_seconds),
        )
        if market_capture_service is None:
            raise RuntimeError("研究币对同步服务未初始化")
        market_capture = PersistedAgentMarketCapture(
            capture_service=market_capture_service,
            reader=cast(AgentSnapshotInputReader, market_research_reader),
            research_context=(
                None
                if alternative_client is None
                else build_public_research_context_collector(
                    market_gateway=market_gateway,
                    alternative_client=alternative_client,
                    clock=lambda: datetime.now(UTC),
                )
            ),
        )
        news_ingestion = NewsIngestionService(
            sources=build_news_sources(
                client=news_client,
                timeout_seconds=settings.news_http_timeout_seconds,
            ),
            repository=SqlAlchemyNewsRepository(session_factory),
            symbol_repository=symbol_repository,
        )
        model = DeepSeekResearchLanguageModel(
            client=model_client,
            api_key=settings.deepseek_api_key,
            model=settings.deepseek_model,
        )
        harness_audit_repository = SqlAlchemyHarnessAuditRepository(session_factory)

        def create_agent_service(checkpointer: AsyncPostgresSaver) -> AnalysisReportService:
            agent_service = AgentResearchService(
                dependencies=AgentResearchDependencies(
                    market=market_capture,
                    news=news_ingestion,
                    model=model,
                    repository=agent_report_repository,
                    clock=lambda: datetime.now(UTC),
                    funding=(
                        market_gateway
                        if isinstance(
                            market_gateway,
                            BinanceUsdmPublicMarketGateway,
                        )
                        else None
                    ),
                    etf=etf_gateway,
                ),
                checkpointer=checkpointer,
            )
            runtime = GovernanceRuntime[PersistedAnalysisReport](
                policies=(MARKET_RESEARCH_POLICY,),
                workflows=(MarketResearchWorkflow(agent_service),),
                audit_repository=harness_audit_repository,
                symbol_authorizer=lambda symbol: _is_research_ready_symbol(
                    symbol_repository,
                    symbol,
                ),
            )
            return GovernedMarketResearchService(
                runtime,
                clock=lambda: datetime.now(UTC),
            )

        agent_service_factory = create_agent_service
        checkpoint_connection = checkpoint_connection_string(settings.database_url)

    technical_model_client: httpx.AsyncClient | None = None
    if technical_research_service is None:
        if session_factory is None:
            technical_research_service = UnavailableTechnicalResearchService()
        else:
            technical_model_client = httpx.AsyncClient(
                timeout=httpx.Timeout(settings.agent_request_timeout_seconds),
            )
            technical_service = TechnicalResearchService(
                market=market_gateway,
                repository=technical_report_repository,
                model=DeepSeekTechnicalLanguageModel(
                    client=technical_model_client,
                    api_key=settings.deepseek_api_key,
                    model=settings.deepseek_model,
                ),
                clock=lambda: datetime.now(UTC),
            )
            technical_runtime = GovernanceRuntime[TechnicalReport](
                policies=(TECHNICAL_RESEARCH_POLICY,),
                workflows=(TechnicalResearchWorkflow(technical_service),),
                audit_repository=SqlAlchemyHarnessAuditRepository(session_factory),
                symbol_authorizer=lambda symbol: _is_research_ready_symbol(
                    symbol_repository, symbol
                ),
            )
            technical_research_service = GovernedTechnicalResearchService(
                technical_runtime,
                clock=lambda: datetime.now(UTC),
            )

    # v2 技术任务使用独立客户端和专用 worker，与 v1 同步服务分别装配。
    technical_plan_client: httpx.AsyncClient | None = None
    technical_plan_worker: TechnicalResearchWorker | None = None
    if technical_run_repository is None and session_factory is not None:
        technical_run_repository = SqlAlchemyTechnicalRunRepository(session_factory)
        technical_plan_client = httpx.AsyncClient(
            timeout=settings.technical_analysis_timeout_seconds
        )
        plan_service = TechnicalPlanResearchService(
            market=market_gateway,
            repository=technical_report_repository,
            model=DeepSeekTechnicalPlanLanguageModel(
                client=technical_plan_client,
                api_key=settings.deepseek_api_key,
                model=settings.deepseek_model,
                settings=settings,
            ),
            clock=lambda: datetime.now(UTC),
            timeout_seconds=settings.technical_run_timeout_seconds,
        )
        executor = GovernedTechnicalPlanExecutor(
            plan_service,
            audit=SqlAlchemyHarnessAuditRepository(session_factory),
            authorizer=lambda symbol: _is_research_ready_symbol(symbol_repository, symbol),
            clock=lambda: datetime.now(UTC),
        )
        technical_plan_worker = TechnicalResearchWorker(
            repository=technical_run_repository, executor=executor, clock=lambda: datetime.now(UTC)
        )

    # 在服务存活期间运行同步与技术研究 worker；退出时停止任务并关闭本函数组装的资源。
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        # 每次 lifespan 创建独立停止信号；worker 消费既有队列，不定时生成报告。
        stop_sync = asyncio.Event()
        stop_plan = asyncio.Event()
        stop_interactive = asyncio.Event()
        stop_mcp_probe = asyncio.Event()
        plan_task = (
            None
            if technical_plan_worker is None
            else asyncio.create_task(technical_plan_worker.run_forever(stop_plan))
        )
        sync_task = (
            None
            if symbol_sync_worker is None
            else asyncio.create_task(symbol_sync_worker.run_forever(stop_sync))
        )
        interactive_task: asyncio.Task[None] | None = None
        mcp_probe_task: asyncio.Task[None] | None = None
        interactive_lifespan = None
        built_components = interactive_components
        try:
            # 内部 MCP 服务与 worker 必须由同一 lifespan 启停；先启动 MCP，再构造客户端。
            if interactive_mcp_runtime is not None:
                interactive_lifespan = interactive_mcp_runtime.lifespan()
                await interactive_lifespan.__aenter__()
            if (
                built_components is None
                and settings.interactive_agent_enabled
                and session_factory is not None
            ):
                assert interactive_model_client is not None
                built_components = await build_interactive_components(
                    settings=settings,
                    session_factory=session_factory,
                    market=market_gateway,
                    mcp_runtime=interactive_mcp_runtime,
                    model_transport=interactive_model_client,
                    allowed_origins=settings.cors_allowed_origins,
                )
                app.state.interactive_components = built_components
            if (
                built_components is not None
                and interactive_mcp_runtime is not None
                and built_components.mcp_available
            ):
                # 此时 uvicorn 尚未开始监听宿主端口，不能把一次连接失败固化为
                # mcp_unreachable。先 fail-closed 标记不可用，再由后台探测在监听后刷新。
                built_components = _with_mcp_availability(
                    built_components,
                    available=False,
                )
                app.state.interactive_components = built_components
                mcp_probe_task = asyncio.create_task(
                    _watch_mcp_availability(
                        app,
                        settings.agent_internal_api_port,
                        stop_mcp_probe,
                    )
                )
            if built_components is not None and built_components.worker is not None:
                interactive_task = asyncio.create_task(
                    built_components.worker.run_forever(stop_interactive)
                )
            if agent_service_factory is not None and checkpoint_connection is not None:
                async with AsyncPostgresSaver.from_conn_string(
                    checkpoint_connection,
                ) as checkpointer:
                    # checkpoint 的准备与连接仅覆盖服务 lifespan，
                    # 固定研究服务在资源就绪后才替换默认实现。
                    await checkpointer.setup()
                    app.state.analysis_report_service = agent_service_factory(checkpointer)
                    yield
            else:
                yield
        finally:
            # 先停止 MCP 后台探测，避免关闭过程中继续连接宿主端口。
            stop_mcp_probe.set()
            if mcp_probe_task is not None:
                mcp_probe_task.cancel()
                await asyncio.gather(mcp_probe_task, return_exceptions=True)
            # 交互式 worker 先协作停止；超时后取消并等待，随后关闭 MCP lifespan 与客户端。
            stop_interactive.set()
            if interactive_task is not None:
                try:
                    await asyncio.wait_for(asyncio.shield(interactive_task), timeout=5)
                except TimeoutError:
                    interactive_task.cancel()
                    await asyncio.gather(interactive_task, return_exceptions=True)
            if interactive_lifespan is not None:
                await interactive_lifespan.__aexit__(None, None, None)
            if interactive_model_client is not None:
                await interactive_model_client.aclose()
            # 技术任务先协作停止；超过五秒取消并收集结果，再关闭其 HTTP 客户端。
            stop_plan.set()
            if plan_task is not None:
                try:
                    await asyncio.wait_for(asyncio.shield(plan_task), timeout=5)
                except TimeoutError:
                    plan_task.cancel()
                    await asyncio.gather(plan_task, return_exceptions=True)
            if technical_plan_client is not None:
                await technical_plan_client.aclose()
            if technical_model_client is not None:
                await technical_model_client.aclose()
            # 币种同步使用停止事件后等待退出；此处没有套用技术 worker 的五秒取消逻辑。
            stop_sync.set()
            if sync_task is not None:
                await sync_task
            if model_client is not None:
                await model_client.aclose()
            if news_client is not None:
                await news_client.aclose()
            if alternative_client is not None:
                await alternative_client.aclose()
            if etf_client is not None:
                await etf_client.aclose()
            if market_client is not None:
                await market_client.aclose()
            if research_engine is not None:
                await research_engine.dispose()

    app = FastAPI(
        title=API_NAME,
        version="0.1.0",
        lifespan=lifespan,
    )
    # state 是路由依赖桥接点，集中注入可避免 HTTP 处理器私自创建网关或数据库连接。
    app.state.app_settings = settings
    app.state.interactive_components = interactive_components
    app.state.agent_session_manager = (
        interactive_components.session_manager
        if interactive_components is not None
        else AgentSessionManager(allowed_origins=settings.cors_allowed_origins)
    )
    app.state.market_service = MarketQueryService(market_gateway)
    app.state.symbol_repository = symbol_repository
    app.state.symbol_service = symbol_service
    app.state.dashboard_service = DashboardService(
        app.state.market_service,
        analysis_report_repository,
        clock=dashboard_clock or (lambda: datetime.now(UTC)),
    )
    app.state.market_research_service = MarketResearchQueryService(
        market_research_reader,
        clock=lambda: datetime.now(UTC),
    )
    app.state.analysis_report_repository = analysis_report_repository
    app.state.technical_report_repository = technical_report_repository
    app.state.technical_research_service = technical_research_service
    app.state.technical_run_repository = technical_run_repository
    app.state.analysis_report_service = (
        agent_research_service
        if agent_research_service is not None
        else DeterministicResearchReportService(
            market_research_reader,
            analysis_report_repository,
            clock=lambda: datetime.now(UTC),
        )
    )
    app.state.trade_repository = trade_repository
    app.state.trade_service = TradeService(
        repository=trade_repository,
        clock=lambda: datetime.now(UTC),
    )
    app.state.performance_analytics_service = PerformanceAnalyticsService(
        repository=trade_repository,
        clock=lambda: datetime.now(UTC),
    )
    app.state.backtest_repository = backtest_repository
    app.state.backtest_service = BacktestService(
        history=historical_candle_gateway,
        repository=backtest_repository,
        engine=DeterministicBacktestEngine(),
        clock=backtest_clock or (lambda: datetime.now(UTC)),
    )
    app.state.paper_trading_repository = paper_repository
    app.state.paper_trading_service = PaperTradingService(
        market=market_gateway,
        history=historical_candle_gateway,
        repository=paper_repository,
        clock=paper_clock or (lambda: datetime.now(UTC)),
    )
    install_exception_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Accept", "Content-Type"],
    )
    app.include_router(health_router)
    app.include_router(api_router)
    if interactive_mcp_runtime is not None:
        # 外层 FastAPI 已匹配并剥离 MCP_MOUNT_PATH；内层 mount_app 以根路径匹配工具端点。
        app.mount(MCP_MOUNT_PATH, interactive_mcp_runtime.mount_app)
    return app


app = create_app()


# 查询目录项并返回其是否存在且启用，仅检查目录状态，不检查同步已就绪。
async def _is_enabled_research_symbol(
    repository: SymbolRepository,
    symbol: ResearchSymbol,
) -> bool:
    entry = await repository.get(symbol)
    return entry is not None and entry.enabled


# 只有目录项存在、启用且 can_research 为真才授权研究，供治理内核的注入门禁调用。
async def _is_research_ready_symbol(
    repository: SymbolRepository,
    symbol: ResearchSymbol,
) -> bool:
    entry = await repository.get(symbol)
    return entry is not None and entry.enabled and entry.can_research


def _raise_market_research_unavailable() -> NoReturn:
    raise MarketDataUnavailableError(
        "market_research_unavailable",
        "持久化市场研究数据不可用",
    )


def _raise_analysis_report_storage_unavailable() -> NoReturn:
    raise ReportStorageUnavailableError("研究报告存储不可用")


def _raise_trade_storage_unavailable() -> NoReturn:
    raise TradeStorageUnavailableError("交易日志存储不可用")


def _raise_backtest_history_unavailable() -> NoReturn:
    raise MarketDataUnavailableError(
        "backtest_history_unavailable",
        "历史回测行情不可用",
    )


def _raise_backtest_storage_unavailable() -> NoReturn:
    raise BacktestStorageUnavailableError("回测存储不可用")


def _raise_paper_storage_unavailable() -> NoReturn:
    raise PaperStorageUnavailableError("模拟盘存储不可用")
