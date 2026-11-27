// T15 Agent 目录 Mock：只服务页面/契约测试的本地演示数据，不代表真实后端、模型或规划结果。
// 所有金额/风险/价格均为合成演示值；未声明值保持 null，不能被页面填成 0。
// 写操作在内存中生效但不持久化，也不访问浏览器存储、网络、模型、账户或交易所。
import type {
  AgentCapabilities,
  AgentSession,
} from "../../domain/agent-run";
import type {
  CommandMeta,
  Page,
  PageQuery,
  VersionRef,
} from "../../domain/agent-common";
import type {
  KnowledgeHit,
  KnowledgeImportInput,
  KnowledgeQuery,
  KnowledgeVersion,
} from "../../domain/knowledge";
import {
  knowledgeVersionSchema,
} from "../../domain/knowledge";
import type {
  PlanningPool,
  PlanningProfileInput,
  PlanningProfileSnapshot,
  PlanningRiskPolicy,
  PlanningRiskPolicyInput,
} from "../../domain/manual-plan";
import {
  planningProfileSnapshotSchema,
  planningRiskPolicySchema,
} from "../../domain/manual-plan";
import type {
  StrategyDraft,
  StrategyDraftInput,
  StrategyVersion,
} from "../../domain/agent-strategy";
import {
  strategyDraftSchema,
  strategyVersionSchema,
} from "../../domain/agent-strategy";
import type { AgentCatalogApi } from "./agent-workbench-contract";
import { WorkbenchHttpError } from "./http-transport";

const PRODUCT_BTC = {
  venue: "binance_usdm" as const,
  symbol: "BTCUSDT",
  settlement: "USDT" as const,
  kind: "linear_perpetual" as const,
};

const PRODUCT_ETH = {
  ...PRODUCT_BTC,
  symbol: "ETHUSDT",
};

const POOL_ID = "10000000-0000-4000-8000-000000000001";

function nowIso(): string {
  return new Date().toISOString();
}

function laterIso(minutes = 15): string {
  return new Date(Date.now() + minutes * 60_000).toISOString();
}

// 由稳定种子派生 64 位小写十六进制演示指纹；不是密码学内容哈希，也不用于真实完整性校验。
function fakeSha(seed: string): string {
  const hex = seed.toLowerCase().replace(/[^0-9a-f]/g, "");
  return (hex + "0".repeat(64)).slice(0, 64);
}

function versionRef(versionId: string, seed: string): VersionRef {
  return { versionId, sha256: fakeSha(seed) };
}

export class AgentMockApi implements AgentCatalogApi {
  private readonly strategies: StrategyVersion[];
  private readonly drafts = new Map<string, StrategyDraft>();
  private readonly knowledge: KnowledgeVersion[];
  // 策略/知识目录的当前代次与发布版本行分离，模拟生产仓储的 definition/document
  // state_version；归档/发布 CAS 以这里为准，而不是按某个版本行猜测。
  private readonly strategyGeneration = new Map<string, number>();
  private readonly knowledgeGeneration = new Map<string, number>();
  // 文档级归档状态独立于版本行；生产在导入和发布时都检查 document.archived_at。
  private readonly knowledgeArchived = new Set<string>();
  private profile: PlanningProfileSnapshot | null = null;
  private policy: PlanningRiskPolicy | null = null;
  private poolGeneration = 0;

  constructor() {
    this.strategies = demoStrategies();
    this.knowledge = demoKnowledge();
    for (const version of this.strategies) {
      this.strategyGeneration.set(
        version.strategyId,
        Math.max(
          this.strategyGeneration.get(version.strategyId) ?? 0,
          version.stateVersion,
        ),
      );
    }
    for (const version of this.knowledge) {
      this.knowledgeGeneration.set(
        version.documentId,
        Math.max(
          this.knowledgeGeneration.get(version.documentId) ?? 0,
          version.stateVersion,
        ),
      );
      if (version.archived) {
        this.knowledgeArchived.add(version.documentId);
      }
    }
  }

  getAgentCapabilities(): Promise<AgentCapabilities> {
    return Promise.resolve({
      enabled: true,
      modelAvailable: false,
      mcpAvailable: false,
      planningProducts: [PRODUCT_BTC, PRODUCT_ETH],
      monitoring: false,
      unavailableReasons: [
        "mock_demo_only",
        "model_not_configured",
        "mcp_unavailable",
        "monitoring_unavailable",
      ],
    });
  }

  createAgentSession(): Promise<AgentSession> {
    return Promise.resolve({
      csrfToken: "mock-csrf-token-for-ui-contract",
      expiresAt: laterIso(480),
    });
  }

  listStrategies(query: PageQuery): Promise<Page<StrategyVersion>> {
    return Promise.resolve(pageOf(sortByPublishedDesc(this.strategies), query));
  }

  createStrategyDraft(input: StrategyDraftInput): Promise<StrategyDraft> {
    const draft = strategyDraftSchema.parse({
      draftId: input.draftId,
      stateVersion: 0,
      strategyId: input.strategyId,
      name: input.name,
      methodText: input.methodText,
      kind: input.kind,
      components: input.components,
      compositionRules: input.compositionRules,
      parameterSchema: input.parameterSchema,
      supportedSymbols: input.supportedSymbols,
      supportedTimeframes: input.supportedTimeframes,
      warmupCandles: input.warmupCandles,
      evaluatorId: input.evaluatorId,
      capabilities: input.capabilities,
      riskNotes: input.riskNotes,
    });
    this.drafts.set(draft.draftId, draft);
    return Promise.resolve(draft);
  }

  updateStrategyDraft(
    id: string,
    input: StrategyDraftInput & CommandMeta,
  ): Promise<StrategyDraft> {
    const current = this.drafts.get(id);
    if (current === undefined) {
      return Promise.reject(new Error("strategy draft not found"));
    }
    if (current.stateVersion !== input.expectedVersion) {
      return Promise.reject(new Error("strategy draft version conflict"));
    }
    const updated = strategyDraftSchema.parse({
      ...current,
      ...input,
      draftId: id,
      stateVersion: current.stateVersion + 1,
    });
    this.drafts.set(id, updated);
    return Promise.resolve(updated);
  }

  publishStrategy(id: string, meta: CommandMeta): Promise<StrategyVersion> {
    const draft = this.drafts.get(id);
    if (draft === undefined) {
      return Promise.reject(new Error("strategy draft not found"));
    }
    if (draft.stateVersion !== meta.expectedVersion) {
      return Promise.reject(new Error("strategy draft version conflict"));
    }
    const publishedAt = nowIso();
    const nextGeneration =
      (this.strategyGeneration.get(draft.strategyId) ?? 0) + 1;
    const version = strategyVersionSchema.parse({
      ...draft,
      ref: versionRef(draft.draftId, JSON.stringify(draft)),
      publishedAt,
      stateVersion: nextGeneration,
      archived: false,
      archivedAt: null,
    });
    this.strategies.push(version);
    this.strategyGeneration.set(draft.strategyId, nextGeneration);
    this.drafts.delete(id);
    return Promise.resolve(version);
  }

  archiveStrategy(id: string, meta: CommandMeta): Promise<void> {
    const currentGeneration = this.strategyGeneration.get(id) ?? 0;
    if (meta.expectedVersion !== currentGeneration) {
      return Promise.reject(
        new WorkbenchHttpError(
          409,
          "strategy_conflict",
          "策略目录版本已变化，请重新读取",
        ),
      );
    }
    const archivedAt = nowIso();
    let changed = false;
    for (let index = 0; index < this.strategies.length; index += 1) {
      const version = this.strategies[index];
      if (version?.strategyId !== id || version.archived) {
        continue;
      }
      this.strategies[index] = strategyVersionSchema.parse({
        ...version,
        archived: true,
        archivedAt,
      });
      changed = true;
    }
    if (changed) {
      this.strategyGeneration.set(id, currentGeneration + 1);
    }
    return Promise.resolve();
  }

  listKnowledge(query: PageQuery): Promise<Page<KnowledgeVersion>> {
    // 生产公开目录只返回已发布版本（含已归档文档）；草稿不在列表中。
    const published = this.knowledge.filter(
      (version) => version.status === "published",
    );
    return Promise.resolve(
      pageOf(sortByPublishedDesc(published), query),
    );
  }

  importKnowledge(input: KnowledgeImportInput): Promise<KnowledgeVersion> {
    if (
      input.documentId !== null &&
      input.documentId !== undefined &&
      this.knowledgeArchived.has(input.documentId)
    ) {
      return Promise.reject(
        new WorkbenchHttpError(
          409,
          "knowledge_not_available",
          "知识文档已停用，不能导入新版本",
        ),
      );
    }
    const documentId = input.documentId ?? crypto.randomUUID();
    const versionId = crypto.randomUUID();
    const version = knowledgeVersionSchema.parse({
      ref: versionRef(versionId, `${documentId}:${input.title}`),
      documentId,
      title: input.title,
      text: input.text,
      source: input.source,
      scope: input.scope,
      access: input.access ?? "workspace",
      textSha256: fakeSha(input.text),
      chunkCount: 1,
      firstAvailableAt: nowIso(),
      declaredPublishedAt: input.declaredPublishedAt ?? null,
      status: "draft",
      stateVersion: 0,
      publishedAt: null,
      archived: false,
      archivedAt: null,
    });
    this.knowledge.push(version);
    return Promise.resolve(version);
  }

  publishKnowledge(
    documentId: string,
    ref: VersionRef,
    meta: CommandMeta,
  ): Promise<KnowledgeVersion> {
    const index = this.knowledge.findIndex(
      (version) => version.ref.versionId === ref.versionId,
    );
    const current = this.knowledge[index];
    if (current === undefined) {
      return Promise.reject(new Error("knowledge version not found"));
    }
    if (current.documentId !== documentId) {
      return Promise.reject(
        new WorkbenchHttpError(
          409,
          "knowledge_document_mismatch",
          "知识路径文档与正文版本不一致",
        ),
      );
    }
    if (this.knowledgeArchived.has(documentId)) {
      return Promise.reject(
        new WorkbenchHttpError(
          409,
          "knowledge_not_available",
          "知识文档已停用，不能发布新版本",
        ),
      );
    }
    if (current.ref.sha256 !== ref.sha256) {
      return Promise.reject(
        new WorkbenchHttpError(
          409,
          "knowledge_conflict",
          "知识版本引用指纹不一致",
        ),
      );
    }
    if (current.status !== "draft") {
      return Promise.reject(
        new WorkbenchHttpError(
          409,
          "knowledge_conflict",
          "只有草稿可以发布",
        ),
      );
    }
    if (current.archived) {
      return Promise.reject(
        new WorkbenchHttpError(
          409,
          "knowledge_not_available",
          "知识文档已停用，不能发布",
        ),
      );
    }
    if (current.stateVersion !== meta.expectedVersion) {
      return Promise.reject(
        new WorkbenchHttpError(
          409,
          "knowledge_conflict",
          "知识草稿代次已变化，请重新读取",
        ),
      );
    }
    const nextGeneration =
      (this.knowledgeGeneration.get(documentId) ?? 0) + 1;
    const published = knowledgeVersionSchema.parse({
      ...current,
      status: "published",
      stateVersion: nextGeneration,
      publishedAt: nowIso(),
    });
    this.knowledge[index] = published;
    this.knowledgeGeneration.set(documentId, nextGeneration);
    return Promise.resolve(published);
  }

  archiveKnowledge(id: string, meta: CommandMeta): Promise<void> {
    const currentGeneration = this.knowledgeGeneration.get(id) ?? 0;
    if (meta.expectedVersion !== currentGeneration) {
      return Promise.reject(
        new WorkbenchHttpError(
          409,
          "knowledge_conflict",
          "知识文档代次已变化，请重新读取",
        ),
      );
    }
    const archivedAt = nowIso();
    let changed = false;
    for (let index = 0; index < this.knowledge.length; index += 1) {
      const version = this.knowledge[index];
      if (version?.documentId !== id || version.archived) {
        continue;
      }
      this.knowledge[index] = knowledgeVersionSchema.parse({
        ...version,
        archived: true,
        archivedAt,
      });
      changed = true;
    }
    if (changed) {
      this.knowledgeArchived.add(id);
      this.knowledgeGeneration.set(id, currentGeneration + 1);
    }
    return Promise.resolve();
  }

  searchKnowledge(input: KnowledgeQuery): Promise<KnowledgeHit[]> {
    const needle = input.text.trim().toLocaleLowerCase();
    const hits = this.knowledge
      .filter(
        (version) =>
          version.status === "published" &&
          !version.archived &&
          (input.scope === null ||
            input.scope === undefined ||
            version.scope === input.scope),
      )
      .filter((version) => {
        const haystack =
          `${version.title}\n${version.text}`.toLocaleLowerCase();
        return haystack.includes(needle) || this.termMatches(haystack, needle);
      })
      .slice(0, 6)
      .map((version, index) =>
        ({
          documentId: version.documentId,
          versionRef: version.ref,
          chunkId: crypto.randomUUID(),
          chunkIndex: 0,
          title: version.title,
          text: version.text,
          source: version.source,
          scope: version.scope,
          firstAvailableAt: version.firstAvailableAt,
          declaredPublishedAt: version.declaredPublishedAt,
          publishedAt: version.publishedAt ?? version.firstAvailableAt,
          chunkSha256: fakeSha(version.text),
          score: 4 - Math.min(index, 3),
        }),
      );
    return Promise.resolve(hits);
  }

  // 公开权威资金池视图；页面写入必须使用这里的 generation。
  getPlanningPool(): Promise<PlanningPool> {
    return Promise.resolve({
      poolId: this.poolGeneration === 0 ? null : POOL_ID,
      generation: this.poolGeneration,
      refs: null,
    });
  }

  // 仅供 Mock 页面测试模拟“刷新场所规则会单独推进资金池代次”；
  // 不是 AgentCatalogApi 能力，也不代表生产页面提供规则刷新入口。
  simulateVenueRuleRefresh(): number {
    this.poolGeneration += 1;
    return this.poolGeneration;
  }

  getPlanningProfile(): Promise<PlanningProfileSnapshot | null> {
    return Promise.resolve(this.profile);
  }

  getPlanningRiskPolicy(): Promise<PlanningRiskPolicy | null> {
    return Promise.resolve(this.policy);
  }

  createPlanningProfile(
    input: PlanningProfileInput & CommandMeta,
  ): Promise<PlanningProfileSnapshot> {
    if (input.expectedVersion !== this.poolGeneration) {
      return Promise.reject(
        new WorkbenchHttpError(
          409,
          "planning_generation_conflict",
          "资金池代次已变化，请重新读取",
        ),
      );
    }
    const generation = this.poolGeneration + 1;
    const declaredAt = nowIso();
    const profile = planningProfileSnapshotSchema.parse({
      ...input,
      ref: versionRef(crypto.randomUUID(), `${declaredAt}:profile:${generation}`),
      poolId: POOL_ID,
      poolGeneration: generation,
      marginEvidence:
        input.marginEvidence === null
          ? null
          : {
              ...input.marginEvidence,
              declaredAt,
              expiresAt: laterIso(15),
              sourceType: "user_declared",
            },
      costsRef:
        input.costs === null
          ? null
          : versionRef(crypto.randomUUID(), `${declaredAt}:costs:${generation}`),
      declaredAt,
      expiresAt: laterIso(15),
      source: "user_declared",
    });
    this.profile = profile;
    this.poolGeneration = generation;
    return Promise.resolve(profile);
  }

  createPlanningRiskPolicy(
    input: PlanningRiskPolicyInput & CommandMeta,
  ): Promise<PlanningRiskPolicy> {
    if (input.expectedVersion !== this.poolGeneration) {
      return Promise.reject(
        new WorkbenchHttpError(
          409,
          "planning_generation_conflict",
          "资金池代次已变化，请重新读取",
        ),
      );
    }
    const generation = this.poolGeneration + 1;
    const declaredAt = nowIso();
    const policy = planningRiskPolicySchema.parse({
      ...input,
      ref: versionRef(crypto.randomUUID(), `${declaredAt}:policy:${generation}`),
      poolId: POOL_ID,
      poolGeneration: generation,
      declaredAt,
      source: "user_declared",
    });
    this.policy = policy;
    this.poolGeneration = generation;
    return Promise.resolve(policy);
  }

  // 极简词项匹配仅用于演示检索；不实现后端 NFKC/中文双字词/排序，也不得作为质量证据。
  private termMatches(haystack: string, needle: string): boolean {
    const tokens = needle
      .split(/[\s，。,:：;；、]+/)
      .map((token) => token.trim())
      .filter((token) => token.length >= 2);
    return tokens.some((token) => haystack.includes(token));
  }
}

function pageOf<T>(items: T[], query: PageQuery): Page<T> {
  const start = (query.page - 1) * query.pageSize;
  return {
    items: items.slice(start, start + query.pageSize),
    page: query.page,
    pageSize: query.pageSize,
    total: items.length,
  };
}

// 与生产仓储一致：published_at 倒序，同刻按版本 ID 倒序，保证分页稳定。
function sortByPublishedDesc<
  T extends { publishedAt: string | null; ref: { versionId: string } },
>(items: T[]): T[] {
  return [...items].sort((left, right) => {
    const timeOrder = (right.publishedAt ?? "").localeCompare(
      left.publishedAt ?? "",
    );
    return timeOrder !== 0
      ? timeOrder
      : right.ref.versionId.localeCompare(left.ref.versionId);
  });
}

function demoStrategies(): StrategyVersion[] {
  const trendId = "20000000-0000-4000-8000-000000000001";
  const filterId = "20000000-0000-4000-8000-000000000002";
  const breakoutId = "20000000-0000-4000-8000-000000000003";
  const compositeId = "20000000-0000-4000-8000-000000000004";
  const trendRef = versionRef(trendId, "trend");
  const filterRef = versionRef(filterId, "filter");
  const publishedAt = "2026-11-20T00:00:00Z";
  return [
    {
      ref: trendRef,
      strategyId: trendId,
      name: "趋势跟随（演示）",
      methodText: "演示用趋势趋势方法文本；不实现具体策略算法。",
      kind: "single",
      components: [],
      compositionRules: null,
      parameterSchema: {
        type: "object",
        properties: {},
        additionalProperties: false,
      },
      supportedSymbols: ["BTCUSDT"],
      supportedTimeframes: ["4h"],
      warmupCandles: 100,
      evaluatorId: "demo_trend",
      capabilities: ["research", "price_candidate"],
      riskNotes: "演示方法，未实现用户未来策略逻辑。",
      publishedAt,
      stateVersion: 1,
      archived: false,
      archivedAt: null,
    },
    {
      ref: filterRef,
      strategyId: filterId,
      name: "波动过滤（演示）",
      methodText: "演示用波动过滤方法文本；不实现具体策略算法。",
      kind: "single",
      components: [],
      compositionRules: null,
      parameterSchema: {
        type: "object",
        properties: {},
        additionalProperties: false,
      },
      supportedSymbols: ["BTCUSDT"],
      supportedTimeframes: ["4h"],
      warmupCandles: 60,
      evaluatorId: "demo_filter",
      capabilities: ["research"],
      riskNotes: "演示方法，不能生成数值计划。",
      publishedAt,
      stateVersion: 2,
      archived: false,
      archivedAt: null,
    },
    {
      ref: versionRef(breakoutId, "breakout"),
      strategyId: breakoutId,
      name: "突破规则适配（演示）",
      methodText: "演示用突破规则适配；实际信号仍由后端确定性评估器校验。",
      kind: "single",
      components: [],
      compositionRules: null,
      parameterSchema: {
        type: "object",
        properties: {},
        additionalProperties: false,
      },
      supportedSymbols: ["BTCUSDT", "ETHUSDT"],
      supportedTimeframes: ["1h"],
      warmupCandles: 50,
      evaluatorId: "technical_breakout",
      capabilities: ["research", "price_candidate", "manual_planning"],
      riskNotes: "候选仍需确定性规划、市场规则和风险检查。",
      publishedAt,
      stateVersion: 3,
      archived: false,
      archivedAt: null,
    },
    {
      ref: versionRef(compositeId, "composite"),
      strategyId: compositeId,
      name: "趋势组合（演示）",
      methodText: "演示组合只冻结组成版本，不执行任意表达式。",
      kind: "composite",
      components: [
        { role: "trend", strategyRef: trendRef, parameters: {} },
        { role: "filter", strategyRef: filterRef, parameters: {} },
      ],
      compositionRules: "仅在两个冻结组成版本同时满足时形成研究结论。",
      parameterSchema: {
        type: "object",
        properties: {},
        additionalProperties: false,
      },
      supportedSymbols: ["BTCUSDT"],
      supportedTimeframes: ["4h"],
      warmupCandles: 100,
      evaluatorId: "demo_composite",
      capabilities: ["research"],
      riskNotes: "演示组合未接入评估器，不能生成数值计划。",
      publishedAt,
      stateVersion: 4,
      archived: false,
      archivedAt: null,
    },
  ];
}

function demoKnowledge(): KnowledgeVersion[] {
  const at = "2026-11-20T00:00:00Z";
  const publishedId = "30000000-0000-4000-8000-000000000001";
  const draftId = "30000000-0000-4000-8000-000000000002";
  const archivedId = "30000000-0000-4000-8000-000000000003";
  return [
    {
      ref: versionRef("40000000-0000-4000-8000-000000000001", "knowledge-published"),
      documentId: publishedId,
      title: "突破方法说明（演示）",
      source: "合成演示资料",
      scope: "strategy",
      access: "workspace",
      text: "演示正文：突破方法仅作为研究知识，不构成当前行情事实。",
      textSha256: fakeSha("published"),
      chunkCount: 1,
      firstAvailableAt: at,
      declaredPublishedAt: null,
      status: "published",
      stateVersion: 1,
      publishedAt: at,
      archived: false,
      archivedAt: null,
    },
    {
      ref: versionRef("40000000-0000-4000-8000-000000000002", "knowledge-draft"),
      documentId: draftId,
      title: "待审方法草稿（演示）",
      source: "合成演示资料",
      scope: "method",
      access: "workspace",
      text: "演示草稿正文；发布前不能参与新任务检索。",
      textSha256: fakeSha("draft"),
      chunkCount: 1,
      firstAvailableAt: at,
      declaredPublishedAt: null,
      status: "draft",
      stateVersion: 0,
      publishedAt: null,
      archived: false,
      archivedAt: null,
    },
    {
      ref: versionRef("40000000-0000-4000-8000-000000000003", "knowledge-archived"),
      documentId: archivedId,
      title: "停用方法说明（演示）",
      source: "合成演示资料",
      scope: "method",
      access: "workspace",
      text: "演示已停用正文；停用后新检索不返回，但历史引用保留。",
      textSha256: fakeSha("archived"),
      chunkCount: 1,
      firstAvailableAt: at,
      declaredPublishedAt: null,
      status: "published",
      stateVersion: 2,
      publishedAt: at,
      archived: true,
      archivedAt: "2026-11-21T00:00:00Z",
    },
  ];
}
