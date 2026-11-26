import {
  analysisReportSchema,
  analysisReportSummarySchema,
  reportFiltersSchema,
  type AnalysisReport,
  type AnalysisReportSummary,
  type AnalysisStreamEvent,
  type ReportFilters,
} from "../../domain/report";
import {
  backtestFiltersSchema,
  backtestRequestSchema,
  backtestRunDetailSchema,
  backtestRunSummarySchema,
  type BacktestFilters,
  type BacktestRequest,
  type BacktestRunDetail,
  type BacktestRunSummary,
} from "../../domain/backtest";
import {
  identifierSchema,
  uuidSchema,
  type Page,
  type Symbol,
  type Timeframe,
} from "../../domain/primitives";
import {
  researchSymbolEntrySchema,
  researchSymbolListSchema,
  researchSymbolSyncRunSchema,
  type ResearchSymbolEntry,
  type ResearchSymbolSyncRun,
} from "../../domain/research-symbol";
import {
  manualPaperIntentSchema,
  paperAccountCreateSchema,
  paperAccountDetailSchema,
  paperAccountFiltersSchema,
  paperAccountSummarySchema,
  paperPerformanceSnapshotSchema,
  type ManualPaperIntent,
  type PaperAccountCreate,
  type PaperAccountDetail,
  type PaperAccountFilters,
  type PaperAccountSummary,
  type PaperPerformanceSnapshot,
} from "../../domain/paper-trading";
import type {
  AnalyticsFilters,
  AnalyticsSnapshot,
} from "../../domain/analytics";
import {
  analyticsFiltersSchema,
  analyticsSnapshotSchema,
} from "../../domain/analytics";
import type {
  DashboardSnapshot,
  MarketDetail,
  MarketSummary,
} from "../../domain/market";
import {
  dashboardSnapshotSchema,
  marketDetailSchema,
  marketSummarySchema,
} from "../../domain/market";
import type {
  Trade,
  TradeDraft,
  TradeFilters,
} from "../../domain/trade";
import {
  tradeDraftSchema,
  tradeFiltersSchema,
  tradeSchema,
} from "../../domain/trade";
import {
  createWirePageSchema,
  HttpTransport,
  type HttpTransportOptions,
} from "./http-transport";
import {
  subscribeToReportStream,
  type ReportEventSourceFactory,
} from "./report-stream";
import type { ReportRunCreated, WorkbenchApi } from "./workbench-api";
import type { MarketDataSource } from "../config/env";
import { z } from "zod";
import {
  technicalReportFiltersSchema,
  technicalReportPageSchema,
  technicalReportSchema,
  technicalRunSchema,
  type TechnicalRun,
  type TechnicalReport,
  type TechnicalReportFilters,
} from "../../domain/technical-report";
import type {
  AgentCapabilities,
  AgentSession,
} from "../../domain/agent-run";
import type {
  CommandMeta,
  PageQuery,
  VersionRef,
} from "../../domain/agent-common";
import type {
  KnowledgeHit,
  KnowledgeImportInput,
  KnowledgeQuery,
  KnowledgeVersion,
} from "../../domain/knowledge";
import type {
  PlanningPool,
  PlanningProfileInput,
  PlanningProfileSnapshot,
  PlanningRiskPolicy,
  PlanningRiskPolicyInput,
} from "../../domain/manual-plan";
import type {
  StrategyDraft,
  StrategyDraftInput,
  StrategyVersion,
} from "../../domain/agent-strategy";
import { AgentHttpApi } from "./agent-http-api";

export class WorkbenchEndpointUnavailableError extends Error {
  readonly operation: keyof WorkbenchApi;

  constructor(operation: keyof WorkbenchApi) {
    super(
      `HTTP endpoint for ${operation} is unavailable until its backend route is defined`,
    );
    this.name = "WorkbenchEndpointUnavailableError";
    this.operation = operation;
  }
}

export interface HttpWorkbenchApiOptions extends HttpTransportOptions {
  marketDataSource?: MarketDataSource;
  eventSourceFactory?: ReportEventSourceFactory;
}

const marketInputSchema = z.object({
  symbol: identifierSchema.regex(/^[A-Z0-9]{1,28}USDT$/),
  timeframes: z.array(z.enum(["15m", "1h", "4h", "1d"])).min(1),
});
const marketSummaryListSchema = z.object({
  items: z.array(marketSummarySchema),
});
const reportStartSchema = z.object({
  symbol: identifierSchema.regex(/^[A-Z0-9]{1,28}USDT$/),
});
const researchSymbolInputSchema = z.object({
  symbol: identifierSchema.regex(/^[A-Z0-9]{1,28}USDT$/),
  keywords: z.array(z.string()).max(20).optional(),
});
const analysisRunResultSchema = z.object({
  analysisId: identifierSchema,
  reportId: identifierSchema,
});
const analysisReportPageSchema = createWirePageSchema(
  analysisReportSummarySchema,
);
const tradeWireSchema = z
  .object({
    id: identifierSchema,
    symbol: z.enum(["BTCUSDT", "ETHUSDT"]),
    direction: z.enum(["long", "short"]),
    horizon: z.enum(["short_term", "medium_term"]),
    labels: z.array(z.string()),
    linkedReportId: identifierSchema.nullable(),
    leverage: z.string(),
    legs: z.array(
      z.object({
        id: identifierSchema,
        action: z.enum(["open", "reduce", "close"]),
        executedAt: z.string(),
        price: z.string(),
        quantity: z.string(),
        fee: z.string(),
      }),
    ),
    cashflows: z.array(
      z.object({
        id: identifierSchema,
        occurredAt: z.string(),
        amount: z.string(),
        reason: z.string(),
      }),
    ),
    thesis: z.string(),
    review: z.string(),
    status: z.enum(["open", "closed"]),
    netPnl: z.string(),
    openedAt: z.string(),
    closedAt: z.string().nullable(),
    createdAt: z.string(),
    updatedAt: z.string(),
  })
  .transform((wire): Trade =>
    tradeSchema.parse({
      ...wire,
      fundingCashflows: wire.cashflows,
    }),
  );
const tradePageSchema = createWirePageSchema(tradeWireSchema);
const backtestPageSchema = createWirePageSchema(backtestRunSummarySchema);
const paperAccountPageSchema = z.object({
  items: z.array(paperAccountSummarySchema),
  page: z.number().int().positive(),
  pageSize: z.number().int().positive(),
  total: z.number().int().nonnegative(),
});

export class HttpWorkbenchApi implements WorkbenchApi {
  private readonly transport: HttpTransport;
  private readonly marketApiPrefix: string;
  private readonly eventSourceFactory: ReportEventSourceFactory | undefined;
  // Agent 目录固定同源 /api/v1，与旧行情/报告 API 的绝对地址分开；测试共享 fetchImpl。
  private readonly agentApi: AgentHttpApi;

  constructor(options: HttpWorkbenchApiOptions) {
    const {
      marketDataSource = "live",
      eventSourceFactory,
      ...transportOptions
    } = options;
    this.transport = new HttpTransport(transportOptions);
    this.marketApiPrefix =
      marketDataSource === "research" ? "/api/v1/research" : "/api/v1";
    this.eventSourceFactory = eventSourceFactory;
    this.agentApi = new AgentHttpApi({ fetchImpl: transportOptions.fetchImpl });
  }

  getAgentCapabilities(): Promise<AgentCapabilities> {
    return this.agentApi.getAgentCapabilities();
  }

  createAgentSession(): Promise<AgentSession> {
    return this.agentApi.createAgentSession();
  }

  listStrategies(query: PageQuery): Promise<Page<StrategyVersion>> {
    return this.agentApi.listStrategies(query);
  }

  createStrategyDraft(input: StrategyDraftInput): Promise<StrategyDraft> {
    return this.agentApi.createStrategyDraft(input);
  }

  updateStrategyDraft(
    id: string,
    input: StrategyDraftInput & CommandMeta,
  ): Promise<StrategyDraft> {
    return this.agentApi.updateStrategyDraft(id, input);
  }

  publishStrategy(
    id: string,
    meta: CommandMeta,
  ): Promise<StrategyVersion> {
    return this.agentApi.publishStrategy(id, meta);
  }

  archiveStrategy(id: string, meta: CommandMeta): Promise<void> {
    return this.agentApi.archiveStrategy(id, meta);
  }

  listKnowledge(query: PageQuery): Promise<Page<KnowledgeVersion>> {
    return this.agentApi.listKnowledge(query);
  }

  importKnowledge(
    input: KnowledgeImportInput,
  ): Promise<KnowledgeVersion> {
    return this.agentApi.importKnowledge(input);
  }

  publishKnowledge(
    documentId: string,
    ref: VersionRef,
    meta: CommandMeta,
  ): Promise<KnowledgeVersion> {
    return this.agentApi.publishKnowledge(documentId, ref, meta);
  }

  archiveKnowledge(id: string, meta: CommandMeta): Promise<void> {
    return this.agentApi.archiveKnowledge(id, meta);
  }

  searchKnowledge(input: KnowledgeQuery): Promise<KnowledgeHit[]> {
    return this.agentApi.searchKnowledge(input);
  }

  getPlanningPool(): Promise<PlanningPool> {
    return this.agentApi.getPlanningPool();
  }

  getPlanningProfile(): Promise<PlanningProfileSnapshot | null> {
    return this.agentApi.getPlanningProfile();
  }

  getPlanningRiskPolicy(): Promise<PlanningRiskPolicy | null> {
    return this.agentApi.getPlanningRiskPolicy();
  }

  createPlanningProfile(
    input: PlanningProfileInput & CommandMeta,
  ): Promise<PlanningProfileSnapshot> {
    return this.agentApi.createPlanningProfile(input);
  }

  createPlanningRiskPolicy(
    input: PlanningRiskPolicyInput & CommandMeta,
  ): Promise<PlanningRiskPolicy> {
    return this.agentApi.createPlanningRiskPolicy(input);
  }

  async listMarketSummaries(): Promise<MarketSummary[]> {
    return (
      await this.transport.request(
        `${this.marketApiPrefix}/markets?symbols=BTCUSDT&symbols=ETHUSDT`,
        marketSummaryListSchema,
      )
    ).items;
  }

  async listResearchSymbols(): Promise<ResearchSymbolEntry[]> {
    return (
      await this.transport.request(
        "/api/v1/research-symbols",
        researchSymbolListSchema,
      )
    ).items;
  }

  addResearchSymbol(input: {
    symbol: string;
    keywords?: string[];
  }): Promise<ResearchSymbolEntry> {
    const payload = researchSymbolInputSchema.parse({
      ...input,
      symbol: input.symbol.trim().toUpperCase(),
    });
    return this.transport.request(
      "/api/v1/research-symbols",
      researchSymbolEntrySchema,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
    );
  }

  archiveResearchSymbol(symbol: Symbol): Promise<ResearchSymbolEntry> {
    const parsedSymbol = identifierSchema
      .regex(/^[A-Z0-9]{1,28}USDT$/)
      .parse(symbol);
    return this.transport.request(
      `/api/v1/research-symbols/${encodeURIComponent(parsedSymbol)}`,
      researchSymbolEntrySchema,
      { method: "DELETE" },
    );
  }

  retryResearchSymbolSync(symbol: Symbol, runId: string): Promise<ResearchSymbolSyncRun> {
    const parsedSymbol = identifierSchema.regex(/^[A-Z0-9]{1,28}USDT$/).parse(symbol);
    const parsedRunId = uuidSchema.parse(runId);
    return this.transport.request(
      `/api/v1/research-symbols/${encodeURIComponent(parsedSymbol)}/sync/retry`,
      researchSymbolSyncRunSchema,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ runId: parsedRunId }),
      },
    );
  }

  getDashboard(input?: { symbol: Symbol }): Promise<DashboardSnapshot> {
    const query = input === undefined
      ? ""
      : `?${new URLSearchParams({ symbol: input.symbol }).toString()}`;
    return this.transport.request(
      `/api/v1/dashboard${query}`,
      dashboardSnapshotSchema,
    );
  }

  getMarket(input: {
    symbol: Symbol;
    timeframes: Timeframe[];
  }): Promise<MarketDetail> {
    const parsedInput = marketInputSchema.parse(input);
    const query = new URLSearchParams();
    for (const timeframe of parsedInput.timeframes) {
      query.append("timeframes", timeframe);
    }
    return this.transport.request(
      `${this.marketApiPrefix}/market/${parsedInput.symbol}?${query.toString()}`,
      marketDetailSchema,
    );
  }

  async listReports(
    filters: ReportFilters,
  ): Promise<Page<AnalysisReportSummary>> {
    const parsedFilters = reportFiltersSchema.parse(filters);
    const query = new URLSearchParams({
      page: String(parsedFilters.page),
      page_size: String(parsedFilters.pageSize),
    });
    if (parsedFilters.symbol !== undefined) {
      query.set("symbol", parsedFilters.symbol);
    }
    if (parsedFilters.status !== undefined) {
      query.set("status", parsedFilters.status);
    }
    return this.transport.request(
      `/api/v1/analysis-runs?${query.toString()}`,
      analysisReportPageSchema,
    );
  }

  getReport(reportId: string): Promise<AnalysisReport> {
    const parsedReportId = identifierSchema.parse(reportId);
    return this.transport.request(
      `/api/v1/analysis-runs/${encodeURIComponent(parsedReportId)}`,
      analysisReportSchema,
    );
  }

  async startReport(input: {
    symbol: Symbol;
  }): Promise<ReportRunCreated> {
    const parsedInput = reportStartSchema.parse(input);
    const result = await this.transport.request(
      "/api/v1/analysis-runs",
      analysisRunResultSchema,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(parsedInput),
      },
    );
    return result;
  }

  async retryReport(reportId: string): Promise<ReportRunCreated> {
    const parsedReportId = identifierSchema.parse(reportId);
    const result = await this.transport.request(
      `/api/v1/analysis-runs/${encodeURIComponent(parsedReportId)}/retry`,
      analysisRunResultSchema,
      { method: "POST" },
    );
    return result;
  }

  startTechnicalReportRun(input: { symbol: Symbol; requestId: string }): Promise<TechnicalRun> {
    const payload = {...reportStartSchema.parse({symbol: input.symbol}), requestId: uuidSchema.parse(input.requestId)};
    return this.transport.request("/api/v1/technical-reports/runs", technicalRunSchema, {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload),
    });
  }

  getTechnicalReportRun(runId: string): Promise<TechnicalRun> {
    return this.transport.request(`/api/v1/technical-reports/runs/${encodeURIComponent(uuidSchema.parse(runId))}`, technicalRunSchema);
  }

  startTechnicalReport(input: { symbol: Symbol }): Promise<TechnicalReport> {
    const payload = reportStartSchema.parse(input);
    return this.transport.request("/api/v1/technical-reports", technicalReportSchema, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  listTechnicalReports(filters: TechnicalReportFilters): Promise<Page<TechnicalReport>> {
    const parsed = technicalReportFiltersSchema.parse(filters);
    const query = new URLSearchParams({
      page: String(parsed.page),
      pageSize: String(parsed.pageSize),
    });
    if (parsed.symbol !== undefined) query.set("symbol", parsed.symbol);
    return this.transport.request(`/api/v1/technical-reports?${query.toString()}`, technicalReportPageSchema);
  }

  getTechnicalReport(reportId: string): Promise<TechnicalReport> {
    const id = uuidSchema.parse(reportId);
    return this.transport.request(`/api/v1/technical-reports/${encodeURIComponent(id)}`, technicalReportSchema);
  }

  subscribeReport(
    analysisId: string,
    onEvent: (event: AnalysisStreamEvent) => void,
  ): () => void {
    const parsedAnalysisId = identifierSchema.parse(analysisId);
    const options = {
      url: this.transport.absoluteUrl(
        `/api/v1/analysis-runs/${encodeURIComponent(parsedAnalysisId)}/events`,
      ),
      onEvent,
    };
    return this.eventSourceFactory === undefined
      ? subscribeToReportStream(options)
      : subscribeToReportStream({
          ...options,
          eventSourceFactory: this.eventSourceFactory,
        });
  }

  listTrades(filters: TradeFilters): Promise<Page<Trade>> {
    const parsedFilters = tradeFiltersSchema.parse(filters);
    const query = new URLSearchParams({
      page: String(parsedFilters.page),
      page_size: String(parsedFilters.pageSize),
    });
    if (parsedFilters.symbol !== undefined) {
      query.set("symbol", parsedFilters.symbol);
    }
    if (parsedFilters.direction !== undefined) {
      query.set("direction", parsedFilters.direction);
    }
    if (parsedFilters.horizon !== undefined) {
      query.set("horizon", parsedFilters.horizon);
    }
    if (parsedFilters.status !== undefined) {
      query.set("status", parsedFilters.status);
    }
    if (parsedFilters.label !== undefined) {
      query.set("label", parsedFilters.label);
    }
    if (parsedFilters.from !== undefined) {
      query.set("from", parsedFilters.from);
    }
    if (parsedFilters.to !== undefined) {
      query.set("to", parsedFilters.to);
    }
    return this.transport.request(`/api/v1/trades?${query.toString()}`, tradePageSchema);
  }

  createTrade(draft: TradeDraft): Promise<Trade> {
    return this.saveTrade("/api/v1/trades", "POST", draft);
  }

  updateTrade(tradeId: string, draft: TradeDraft): Promise<Trade> {
    const parsedTradeId = identifierSchema.parse(tradeId);
    return this.saveTrade(
      `/api/v1/trades/${encodeURIComponent(parsedTradeId)}`,
      "PUT",
      draft,
    );
  }

  getAnalytics(filters: AnalyticsFilters): Promise<AnalyticsSnapshot> {
    const parsedFilters = analyticsFiltersSchema.parse(filters);
    const query = new URLSearchParams();
    if (parsedFilters.symbol !== undefined) {
      query.set("symbol", parsedFilters.symbol);
    }
    if (parsedFilters.direction !== undefined) {
      query.set("direction", parsedFilters.direction);
    }
    if (parsedFilters.horizon !== undefined) {
      query.set("horizon", parsedFilters.horizon);
    }
    if (parsedFilters.label !== undefined) {
      query.set("label", parsedFilters.label);
    }
    if (parsedFilters.from !== undefined) {
      query.set("from", parsedFilters.from);
    }
    if (parsedFilters.to !== undefined) {
      query.set("to", parsedFilters.to);
    }
    const suffix = query.size === 0 ? "" : `?${query.toString()}`;
    return this.transport.request(`/api/v1/analytics${suffix}`, analyticsSnapshotSchema);
  }

  startBacktest(input: BacktestRequest): Promise<BacktestRunDetail> {
    const payload = backtestRequestSchema.parse(input);
    return this.transport.request("/api/v1/backtests", backtestRunDetailSchema, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  listBacktests(
    filters: BacktestFilters,
  ): Promise<Page<BacktestRunSummary>> {
    const parsedFilters = backtestFiltersSchema.parse(filters);
    const query = new URLSearchParams({
      page: String(parsedFilters.page),
      page_size: String(parsedFilters.pageSize),
    });
    return this.transport.request(
      `/api/v1/backtests?${query.toString()}`,
      backtestPageSchema,
    );
  }

  getBacktest(backtestId: string): Promise<BacktestRunDetail> {
    const parsedBacktestId = uuidSchema.parse(backtestId);
    return this.transport.request(
      `/api/v1/backtests/${encodeURIComponent(parsedBacktestId)}`,
      backtestRunDetailSchema,
    );
  }

  createPaperAccount(input: PaperAccountCreate): Promise<PaperAccountDetail> {
    const payload = paperAccountCreateSchema.parse(input);
    return this.transport.request(
      "/api/v1/paper-accounts",
      paperAccountDetailSchema,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
    );
  }

  listPaperAccounts(
    filters: PaperAccountFilters,
  ): Promise<Page<PaperAccountSummary>> {
    const parsedFilters = paperAccountFiltersSchema.parse(filters);
    const query = new URLSearchParams({
      page: String(parsedFilters.page),
      pageSize: String(parsedFilters.pageSize),
    });
    return this.transport.request(
      `/api/v1/paper-accounts?${query.toString()}`,
      paperAccountPageSchema,
    );
  }

  getPaperAccount(accountId: string): Promise<PaperAccountDetail> {
    const parsedAccountId = uuidSchema.parse(accountId);
    return this.transport.request(
      `/api/v1/paper-accounts/${encodeURIComponent(parsedAccountId)}`,
      paperAccountDetailSchema,
    );
  }

  getPaperPerformance(accountId: string): Promise<PaperPerformanceSnapshot> {
    const parsedAccountId = uuidSchema.parse(accountId);
    return this.transport.request(
      `/api/v1/paper-accounts/${encodeURIComponent(parsedAccountId)}/performance`,
      paperPerformanceSnapshotSchema,
    );
  }

  submitPaperManualIntent(
    accountId: string,
    input: ManualPaperIntent,
  ): Promise<PaperAccountDetail> {
    const parsedAccountId = uuidSchema.parse(accountId);
    const payload = manualPaperIntentSchema.parse(input);
    return this.transport.request(
      `/api/v1/paper-accounts/${encodeURIComponent(parsedAccountId)}/manual-intents`,
      paperAccountDetailSchema,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
    );
  }

  evaluatePaperStrategy(accountId: string): Promise<PaperAccountDetail> {
    const parsedAccountId = uuidSchema.parse(accountId);
    return this.transport.request(
      `/api/v1/paper-accounts/${encodeURIComponent(parsedAccountId)}/strategy-evaluations`,
      paperAccountDetailSchema,
      { method: "POST" },
    );
  }

  archivePaperAccount(accountId: string): Promise<PaperAccountDetail> {
    const parsedAccountId = uuidSchema.parse(accountId);
    return this.transport.request(
      `/api/v1/paper-accounts/${encodeURIComponent(parsedAccountId)}/archive`,
      paperAccountDetailSchema,
      { method: "POST" },
    );
  }

  private saveTrade(
    path: string,
    method: "POST" | "PUT",
    draft: TradeDraft,
  ): Promise<Trade> {
    const parsedDraft = tradeDraftSchema.parse(draft);
    const { fundingCashflows, ...requestDraft } = parsedDraft;
    return this.transport.request(path, tradeWireSchema, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...requestDraft,
        cashflows: fundingCashflows,
      }),
    });
  }
}
