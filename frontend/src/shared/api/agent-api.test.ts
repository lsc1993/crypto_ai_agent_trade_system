// T15 前端 Agent 目录契约回归：Zod 金融字符串、同源 HTTP 会话/CSRF、Mock 显式演示与 Hybrid 不回退。
// 这些测试只使用固定合成响应，不连接真实后端、模型、账户或交易所；HTTP 替身只证明客户端契约。
import { describe, expect, it, vi } from "vitest";

import type { CommandMeta, Page } from "../../domain/agent-common";
import {
  agentDecimalStringSchema,
  agentNonNegativeDecimalStringSchema,
  agentPositiveDecimalStringSchema,
} from "../../domain/agent-common";
import {
  ManualPlanViewSchema,
  type ManualPlanView,
} from "../../domain/manual-plan";
import type {
  StrategyDraft,
  StrategyDraftInput,
  StrategyVersion,
} from "../../domain/agent-strategy";
import type {
  KnowledgeHit,
  KnowledgeVersion,
} from "../../domain/knowledge";
import type {
  PlanningProfileInput,
  PlanningProfileSnapshot,
  PlanningRiskPolicy,
} from "../../domain/manual-plan";
import { HttpWorkbenchApi } from "./http-workbench-api";
import { HybridWorkbenchApi } from "./hybrid-workbench-api";
import { WorkbenchHttpError } from "./http-transport";
import { AgentHttpApi } from "./agent-http-api";
import { AgentMockApi } from "./agent-mock-api";
import { MockWorkbenchApi } from "./mock-workbench-api";

const STRATEGY_ID = "11111111-1111-4111-8111-111111111111";
const DRAFT_ID = "22222222-2222-4222-8222-222222222222";
const POOL_ID = "33333333-3333-4333-8333-333333333333";
const PLAN_ID = "44444444-4444-4444-8444-444444444444";
const KNOWLEDGE_VERSION_ID = "66666666-6666-4666-8666-666666666666";
const REQUEST_ID = "77777777-7777-4777-8777-777777777777";
const PROFILE_VERSION_ID = "88888888-8888-4888-8888-888888888888";
const POLICY_VERSION_ID = "99999999-9999-4999-8999-999999999999";

const SHA_A = "a".repeat(64);
const SHA_B = "b".repeat(64);
const SHA_C = "c".repeat(64);
const SHA_D = "d".repeat(64);
const NOW = "2026-11-26T12:00:00Z";
const LATER = "2026-11-26T12:15:00Z";

const product = {
  venue: "binance_usdm" as const,
  symbol: "BTCUSDT",
  settlement: "USDT" as const,
  kind: "linear_perpetual" as const,
};

const strategyRef = { versionId: STRATEGY_ID, sha256: SHA_A };

const strategyVersion: StrategyVersion = {
  ref: strategyRef,
  strategyId: STRATEGY_ID,
  name: "突破规则适配（演示）",
  methodText: "仅在确定性结构突破满足时生成候选。",
  kind: "single",
  components: [],
  compositionRules: null,
  parameterSchema: {
    type: "object",
    properties: {},
    additionalProperties: false,
  },
  supportedSymbols: ["BTCUSDT"],
  supportedTimeframes: ["1h"],
  warmupCandles: 50,
  evaluatorId: "technical_breakout",
  capabilities: ["research", "price_candidate", "manual_planning"],
  riskNotes: "候选仍需确定性规划、市场规则和风险检查。",
  publishedAt: NOW,
  stateVersion: 1,
  archived: false,
  archivedAt: null,
};

const strategyDraft: StrategyDraft = {
  draftId: DRAFT_ID,
  stateVersion: 0,
  strategyId: STRATEGY_ID,
  name: "突破规则适配（演示）",
  methodText: "仅在确定性结构突破满足时生成候选。",
  kind: "single",
  components: [],
  compositionRules: null,
  parameterSchema: {
    type: "object",
    properties: {},
    additionalProperties: false,
  },
  supportedSymbols: ["BTCUSDT"],
  supportedTimeframes: ["1h"],
  warmupCandles: 50,
  evaluatorId: "technical_breakout",
  capabilities: ["research", "price_candidate", "manual_planning"],
  riskNotes: "候选仍需确定性规划、市场规则和风险检查。",
};


const planningProfile: PlanningProfileSnapshot = {
  ref: { versionId: PROFILE_VERSION_ID, sha256: SHA_D },
  poolId: POOL_ID,
  poolGeneration: 3,
  product,
  planningCapital: "10000",
  availableMargin: "5000",
  remainingSingleTradeRisk: "100",
  remainingDailyLoss: "300",
  remainingPortfolioRisk: "500",
  existingPositionNotional: "0",
  existingPositionMargin: "0",
  existingPositionRisk: "0",
  openOrderNotional: "0",
  openOrderMargin: "0",
  openOrderRisk: "0",
  dailyRiskAsOf: "2026-11-26",
  cooldownStatus: "none",
  cooldownUntil: null,
  circuitBreakerActive: false,
  leverage: "3",
  marginMode: "isolated",
  positionMode: "one_way",
  marginEvidence: null,
  costsRef: null,
  declaredAt: NOW,
  expiresAt: LATER,
  source: "user_declared",
};

const strategyDraftInput: StrategyDraftInput = {
  requestId: REQUEST_ID,
  draftId: DRAFT_ID,
  strategyId: STRATEGY_ID,
  name: strategyDraft.name,
  methodText: strategyDraft.methodText,
  kind: "single",
  components: [],
  compositionRules: null,
  parameterSchema: strategyDraft.parameterSchema,
  supportedSymbols: ["BTCUSDT"],
  supportedTimeframes: ["1h"],
  warmupCandles: 50,
  evaluatorId: "technical_breakout",
  capabilities: ["research", "price_candidate", "manual_planning"],
  riskNotes: strategyDraft.riskNotes,
};

const commandMeta: CommandMeta = { requestId: REQUEST_ID, expectedVersion: 1 };

const knowledgeDraft: KnowledgeVersion = {
  ref: { versionId: KNOWLEDGE_VERSION_ID, sha256: SHA_B },
  documentId: "55555555-5555-4555-8555-555555555555",
  title: "合成方法资料",
  source: "合成测试资料",
  scope: "strategy",
  access: "workspace",
  text: "这是只用于前端契约测试的合成知识正文。",
  textSha256: SHA_C,
  chunkCount: 1,
  firstAvailableAt: NOW,
  declaredPublishedAt: null,
  status: "draft",
  stateVersion: 0,
  publishedAt: null,
  archived: false,
  archivedAt: null,
};

const knowledgeHit: KnowledgeHit = {
  documentId: knowledgeDraft.documentId,
  versionRef: knowledgeDraft.ref,
  chunkId: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  chunkIndex: 0,
  title: knowledgeDraft.title,
  text: knowledgeDraft.text,
  source: knowledgeDraft.source,
  scope: knowledgeDraft.scope,
  firstAvailableAt: NOW,
  declaredPublishedAt: null,
  publishedAt: NOW,
  chunkSha256: SHA_C,
  score: 4,
};

const planningPolicy: PlanningRiskPolicy = {
  ref: { versionId: POLICY_VERSION_ID, sha256: SHA_A },
  poolId: POOL_ID,
  poolGeneration: 2,
  maxRiskPerTrade: "100",
  maxNotional: "3000",
  maxQuantity: "10",
  maxLeverage: "3",
  minRewardRiskRatio: "1.5",
  maxDailyLoss: "300",
  maxPortfolioRisk: "500",
  stopLossRequired: true,
  enforceCooldown: true,
  enforceCircuitBreaker: true,
  declaredAt: NOW,
  source: "user_declared",
};

function manualPlanViewFixture(): ManualPlanView {
  const poolId = POOL_ID;
  const refs = {
    profile: { versionId: PROFILE_VERSION_ID, sha256: SHA_D },
    policy: { versionId: POLICY_VERSION_ID, sha256: SHA_A },
    venueRules: { versionId: KNOWLEDGE_VERSION_ID, sha256: SHA_B },
    costs: { versionId: DRAFT_ID, sha256: SHA_C },
    poolId,
    poolGeneration: 0,
  };
  const candidate = {
    candidateId: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    strategyRef,
    componentRefs: [],
    parametersSha256: SHA_B,
    evaluatorId: "technical_breakout",
    evaluatorVersion: "v1",
    evidenceSha256: SHA_C,
    evidenceAsOf: NOW,
    direction: "long" as const,
    entryLower: "100",
    trigger: "101",
    entryUpper: "102",
    stopLoss: "95",
    target: "110",
    validUntil: LATER,
    state: "triggered" as const,
    priceRounding: "strict" as const,
    applicabilityConditions: [],
  };
  const check = {
    name: "profile_complete",
    required: true,
    status: "pass" as const,
    basis: "deterministic_calculation" as const,
    source: "manual_planner",
    time: NOW,
    materialHash: SHA_D,
    expiresAt: LATER,
    reasonCode: null,
  };
  const plan = {
    planId: PLAN_ID,
    poolId,
    poolGeneration: 0,
    product,
    strategyRef,
    candidate,
    refs,
    materialHash: SHA_D,
    orderOperation: "limit" as const,
    orderType: "LIMIT",
    timeInForce: "GTC",
    quantityUnit: "base_asset" as const,
    contractMultiplier: "1",
    quantity: "1",
    notional: "101",
    initialMargin: "34",
    stopPathLoss: "6",
    targetNetReward: "9",
    netRewardRiskRatio: "1.5",
    entryPrice: "101",
    stopPrice: "95",
    targetPrice: "110",
    entryLower: "100",
    trigger: "101",
    entryUpper: "102",
    stopExitQuantity: "1",
    targetExitQuantity: "1",
    quantityStep: "0.001",
    priceTick: "0.1",
    maxAdversePrice: null,
    calculationVersion: "manual_sizing_v1" as const,
    evaluatedAt: NOW,
    expiresAt: LATER,
  };
  const planRef = { artifactId: PLAN_ID, sha256: SHA_C };
  const checklist = {
    materialHash: SHA_D,
    executionMode: "manual" as const,
    direction: "long" as const,
    orderOperation: "limit" as const,
    orderType: "LIMIT",
    timeInForce: "GTC",
    quantityUnit: "base_asset" as const,
    quantity: "1",
    notional: "101",
    initialMargin: "34",
    stopPathLoss: "6",
    targetNetReward: "9",
    entryLower: "100",
    trigger: "101",
    entryUpper: "102",
    plannedEntry: "101",
    stopLoss: "95",
    target: "110",
    expiresAt: LATER,
    items: [
      {
        code: "confirm_exchange_account",
        verification: "manual_confirmation_required" as const,
        required: true,
      },
    ],
    exceptionBranches: [
      {
        code: "unfilled",
        requiresUserAction: true,
        automaticOrderAction: false as const,
        recalculateRequired: false,
      },
    ],
    blockingChecks: [],
    checks: [check],
  };
  return {
    plan,
    planRef,
    checklist,
    checks: [check],
    adoption: null,
    commitment: null,
    readiness: "ready_for_manual_execution",
    serverNow: NOW,
    poolGeneration: 0,
    checkedAt: NOW,
    expiresAt: LATER,
  };
}

function sessionResponse(
  csrfToken = "csrf-token-for-synthetic-test",
) {
  return { csrfToken, expiresAt: LATER };
}

function urlOf(input: RequestInfo | URL): string {
  if (typeof input === "string") {
    return input;
  }
  if (input instanceof URL) {
    return input.toString();
  }
  return input.url;
}

function jsonRequestDetails(init: RequestInit | undefined): {
  body: Record<string, unknown>;
  headers: Headers;
} {
  const rawBody = init?.body;
  if (typeof rawBody !== "string") {
    throw new Error("expected a JSON request body");
  }
  return {
    body: JSON.parse(rawBody) as Record<string, unknown>,
    headers: new Headers(init?.headers),
  };
}

describe("manual agent front-end contracts", () => {
  it("matches the backend decimal integer, fraction and absolute-value bounds", () => {
    expect(
      agentDecimalStringSchema.safeParse(
        "123456789012345678901.123456789012345678",
      ).success,
    ).toBe(true);
    expect(
      agentDecimalStringSchema.safeParse("1".repeat(30)).success,
    ).toBe(true);
    expect(
      agentDecimalStringSchema.safeParse("1".repeat(31)).success,
    ).toBe(false);
    expect(
      agentDecimalStringSchema.safeParse("9".repeat(30)).success,
    ).toBe(false);
    expect(
      agentDecimalStringSchema.safeParse(`1.${"0".repeat(19)}`).success,
    ).toBe(false);
    expect(agentPositiveDecimalStringSchema.safeParse("0").success).toBe(
      false,
    );
    expect(agentPositiveDecimalStringSchema.safeParse("-1").success).toBe(
      false,
    );
    expect(agentDecimalStringSchema.safeParse("-0").success).toBe(false);
    expect(agentDecimalStringSchema.safeParse("-0.0").success).toBe(false);
    expect(
      agentNonNegativeDecimalStringSchema.safeParse("0").success,
    ).toBe(true);
  });

  it("keeps plan financial values as decimal strings in the restricted view", () => {
    const view = manualPlanViewFixture();

    expect(ManualPlanViewSchema.safeParse(view).success).toBe(true);
    expect(
      ManualPlanViewSchema.safeParse({
        ...view,
        plan: { ...view.plan, quantity: 1 },
      }).success,
    ).toBe(false);
  });

  it("bootstraps a same-origin session before catalog reads and decodes camelCase pages", async () => {
    const calls: Array<{ url: string; init: RequestInit }> = [];
    const fetchImpl = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
        calls.push({ url: urlOf(input), init: init ?? {} });
        if (calls.length === 1) {
          return Promise.resolve(Response.json(sessionResponse()));
        }
        return Promise.resolve(
          Response.json({
            items: [strategyVersion],
            page: 2,
            pageSize: 5,
            total: 1,
          }),
        );
      },
    );
    const api = new AgentHttpApi({ fetchImpl });

    const page: Page<StrategyVersion> = await api.listStrategies({
      page: 2,
      pageSize: 5,
    });

    expect(page.pageSize).toBe(5);
    expect(calls.map((call) => call.url)).toEqual([
      "/api/v1/agent-session",
      "/api/v1/research-strategies?page=2&pageSize=5",
    ]);
    expect(calls[0]?.init.method).toBe("POST");
    expect(calls[0]?.init.credentials).toBe("same-origin");
    expect(calls[1]?.init.credentials).toBe("same-origin");
    expect(new Headers(calls[1]?.init.headers).get("x-csrf-token")).toBeNull();
  });

  it("applies CSRF to writes and maps planning generation without inventing expectedVersion", async () => {
    const calls: Array<{ url: string; init: RequestInit }> = [];
    const responses: Array<() => Response> = [
      () => Response.json(sessionResponse()),
      () => Response.json(strategyDraft),
      () => Response.json(planningProfile),
    ];
    const fetchImpl = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
        calls.push({ url: urlOf(input), init: init ?? {} });
        const next = responses.shift();
        if (next === undefined) {
          return Promise.reject(new Error("unexpected extra HTTP request"));
        }
        return Promise.resolve(next());
      },
    );
    const api = new AgentHttpApi({ fetchImpl });

    await api.createStrategyDraft(strategyDraftInput);
    await api.createPlanningProfile({
      ...planningProfileDraft(),
      requestId: REQUEST_ID,
      expectedVersion: planningProfile.poolGeneration,
    });

    const draftRequest = jsonRequestDetails(calls[1]?.init);
    expect(calls[1]?.url).toBe("/api/v1/research-strategies");
    expect(calls[1]?.init.method).toBe("POST");
    expect(draftRequest.headers.get("x-csrf-token")).toBe(
      sessionResponse().csrfToken,
    );
    expect(draftRequest.body.requestId).toBe(REQUEST_ID);
    expect(draftRequest.body.draftId).toBe(DRAFT_ID);

    const profileRequest = jsonRequestDetails(calls[2]?.init);
    expect(calls[2]?.url).toBe("/api/v1/planning-profiles");
    expect(profileRequest.body.expectedGeneration).toBe(
      planningProfile.poolGeneration,
    );
    expect(profileRequest.body).not.toHaveProperty("expectedVersion");
    expect(profileRequest.body.requestId).toBe(REQUEST_ID);
  });

  it("recovers once from a cross-tab CSRF rejection without replaying unknown results", async () => {
    const calls: Array<{ url: string; init: RequestInit }> = [];
    const responses: Array<() => Response> = [
      () => Response.json(sessionResponse("first-tab-csrf-token")),
      () =>
        Response.json(
          { code: "csrf_invalid", message: "CSRF 凭据与当前会话不匹配" },
          { status: 403 },
        ),
      () => Response.json(sessionResponse("second-tab-csrf-token")),
      () => Response.json(strategyDraft),
    ];
    const fetchImpl = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
        calls.push({ url: urlOf(input), init: init ?? {} });
        const next = responses.shift();
        if (next === undefined) {
          return Promise.reject(new Error("unexpected extra HTTP request"));
        }
        return Promise.resolve(next());
      },
    );
    const api = new AgentHttpApi({ fetchImpl });

    await expect(
      api.createStrategyDraft(strategyDraftInput),
    ).resolves.toMatchObject({ draftId: DRAFT_ID });

    expect(calls.map((call) => call.url)).toEqual([
      "/api/v1/agent-session",
      "/api/v1/research-strategies",
      "/api/v1/agent-session",
      "/api/v1/research-strategies",
    ]);
    const firstWrite = jsonRequestDetails(calls[1]?.init);
    const retriedWrite = jsonRequestDetails(calls[3]?.init);
    expect(firstWrite.body).toEqual(retriedWrite.body);
    expect(firstWrite.headers.get("x-csrf-token")).toBe(
      "first-tab-csrf-token",
    );
    expect(retriedWrite.headers.get("x-csrf-token")).toBe(
      "second-tab-csrf-token",
    );
  });

  it("shares one CSRF recovery across concurrent writes and never writes back a stale token", async () => {
    let sessionCalls = 0;
    let writeCalls = 0;
    const writes: Array<{ body: Record<string, unknown>; token: string | null }> =
      [];
    const fetchImpl = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
        const url = urlOf(input);
        if (url === "/api/v1/agent-session") {
          sessionCalls += 1;
          if (sessionCalls === 1) {
            return Promise.resolve(
              Response.json(sessionResponse("initial-csrf-token")),
            );
          }
          if (sessionCalls === 2) {
            return Promise.resolve(
              Response.json(sessionResponse("recovered-csrf-token")),
            );
          }
          return Promise.reject(
            new Error("duplicate concurrent session recovery"),
          );
        }
        if (url === "/api/v1/research-strategies") {
          writeCalls += 1;
          writes.push({
            body: jsonRequestDetails(init).body,
            token: new Headers(init?.headers).get("x-csrf-token"),
          });
          if (writeCalls <= 2) {
            return Promise.resolve(
              Response.json(
                {
                  code: "csrf_invalid",
                  message: "CSRF 凭据与当前会话不匹配",
                },
                { status: 403 },
              ),
            );
          }
          return Promise.resolve(Response.json(strategyDraft));
        }
        return Promise.reject(new Error(`unexpected URL ${url}`));
      },
    );
    const api = new AgentHttpApi({ fetchImpl });

    await Promise.all([
      api.createStrategyDraft(strategyDraftInput),
      api.createStrategyDraft(strategyDraftInput),
    ]);

    expect(sessionCalls).toBe(2);
    expect(writeCalls).toBe(4);
    expect(writes[0]?.token).toBe("initial-csrf-token");
    expect(writes[1]?.token).toBe("initial-csrf-token");
    expect(writes[2]?.token).toBe("recovered-csrf-token");
    expect(writes[3]?.token).toBe("recovered-csrf-token");
    expect(writes[2]?.body).toEqual(writes[0]?.body);
    expect(writes[3]?.body).toEqual(writes[1]?.body);
  });

  it("covers knowledge and risk-policy catalog writes without Mock fallback", async () => {
    const calls: Array<{ url: string; init: RequestInit }> = [];
    const responses: Array<() => Response> = [
      () => Response.json(sessionResponse()),
      () => Response.json(knowledgeDraft),
      () =>
        Response.json({
          ...knowledgeDraft,
          status: "published",
          stateVersion: 1,
          publishedAt: NOW,
        }),
      () => new Response(null, { status: 204 }),
      () => Response.json([knowledgeHit]),
      () => Response.json(planningPolicy),
      () =>
        Response.json({
          enabled: true,
          modelAvailable: false,
          mcpAvailable: false,
          planningProducts: [product],
          monitoring: false,
          unavailableReasons: ["model_not_configured"],
        }),
    ];
    const fetchImpl = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
        calls.push({ url: urlOf(input), init: init ?? {} });
        const next = responses.shift();
        if (next === undefined) {
          return Promise.reject(new Error("unexpected extra HTTP request"));
        }
        return Promise.resolve(next());
      },
    );
    const api = new AgentHttpApi({ fetchImpl });

    await api.importKnowledge({
      title: knowledgeDraft.title,
      source: knowledgeDraft.source,
      scope: knowledgeDraft.scope,
      text: knowledgeDraft.text,
      requestId: REQUEST_ID,
    });
    await api.publishKnowledge(
      knowledgeDraft.documentId,
      knowledgeDraft.ref,
      commandMeta,
    );
    await api.archiveKnowledge(knowledgeDraft.documentId, commandMeta);
    await expect(
      api.searchKnowledge({ text: "合成方法" }),
    ).resolves.toHaveLength(1);
    await api.createPlanningRiskPolicy({
      maxRiskPerTrade: planningPolicy.maxRiskPerTrade,
      maxNotional: planningPolicy.maxNotional,
      maxQuantity: planningPolicy.maxQuantity,
      maxLeverage: planningPolicy.maxLeverage,
      minRewardRiskRatio: planningPolicy.minRewardRiskRatio,
      maxDailyLoss: planningPolicy.maxDailyLoss,
      maxPortfolioRisk: planningPolicy.maxPortfolioRisk,
      stopLossRequired: true,
      enforceCooldown: true,
      enforceCircuitBreaker: true,
      requestId: REQUEST_ID,
      expectedVersion: 1,
    });
    await api.getAgentCapabilities();

    expect(calls.map((call) => call.url)).toEqual([
      "/api/v1/agent-session",
      "/api/v1/research-knowledge",
      `/api/v1/research-knowledge/${knowledgeDraft.documentId}/versions`,
      `/api/v1/research-knowledge/${knowledgeDraft.documentId}/archive`,
      "/api/v1/research-knowledge/search",
      "/api/v1/planning-risk-policies",
      "/api/v1/agent-capabilities",
    ]);
    const importRequest = jsonRequestDetails(calls[1]?.init);
    expect(importRequest.body.requestId).toBe(REQUEST_ID);
    expect(importRequest.body.title).toBe(knowledgeDraft.title);
    const publishRequest = jsonRequestDetails(calls[2]?.init);
    expect(knowledgeDraft.documentId).not.toBe(
      knowledgeDraft.ref.versionId,
    );
    expect(calls[2]?.url).toContain(knowledgeDraft.documentId);
    expect(calls[2]?.url).not.toContain(knowledgeDraft.ref.versionId);
    expect(publishRequest.body.ref).toEqual(knowledgeDraft.ref);
    expect(publishRequest.body.expectedVersion).toBe(1);
    expect(
      new Headers(calls[4]?.init.headers).get("x-csrf-token"),
    ).toBeNull();
    const policyRequest = jsonRequestDetails(calls[5]?.init);
    expect(policyRequest.body.expectedGeneration).toBe(1);
    expect(policyRequest.body).not.toHaveProperty("expectedVersion");
  });

  it("handles a 204 archive response and does not replay an unknown write after 401", async () => {
    const calls: Array<{ url: string; init: RequestInit }> = [];
    const fetchImpl = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
        calls.push({ url: urlOf(input), init: init ?? {} });
        if (calls.length === 1) {
          return Promise.resolve(Response.json(sessionResponse()));
        }
        return Promise.resolve(new Response(null, { status: 204 }));
      },
    );
    const api = new AgentHttpApi({ fetchImpl });

    await expect(
      api.archiveStrategy(STRATEGY_ID, commandMeta),
    ).resolves.toBeUndefined();

    expect(calls[1]?.url).toBe(
      `/api/v1/research-strategies/${STRATEGY_ID}/archive`,
    );
    expect(calls[1]?.init.method).toBe("POST");

    const failingFetch = vi.fn(
      (input: RequestInfo | URL): Promise<Response> => {
        if (urlOf(input) === "/api/v1/agent-session") {
          return Promise.resolve(Response.json(sessionResponse()));
        }
        return Promise.resolve(
          Response.json(
            { code: "session_expired", message: "会话已过期" },
            { status: 401 },
          ),
        );
      },
    );
    const failingApi = new AgentHttpApi({ fetchImpl: failingFetch });

    await expect(
      failingApi.createStrategyDraft(strategyDraftInput),
    ).rejects.toBeInstanceOf(WorkbenchHttpError);
    expect(failingFetch).toHaveBeenCalledTimes(2);
  });

  it("serves explicit composite and research-only Mock catalogs without inventing hits", async () => {
    const api = new AgentMockApi();
    const page = await api.listStrategies({ page: 1, pageSize: 20 });
    const composite = page.items.find((item) => item.kind === "composite");
    expect(composite?.components.length).toBeGreaterThan(0);
    expect(composite?.capabilities).not.toContain("price_candidate");
    expect(
      page.items.some((item) => item.capabilities.includes("manual_planning")),
    ).toBe(true);

    await expect(
      api.searchKnowledge({ text: "完全不存在的合成术语" }),
    ).resolves.toEqual([]);

    const capabilities = await api.getAgentCapabilities();
    expect(capabilities.planningProducts.length).toBeGreaterThan(0);
    expect(capabilities.monitoring).toBe(false);
    expect(capabilities.unavailableReasons).toContain("mock_demo_only");
  });

  it("keeps unknown Mock planning inputs unknown instead of turning them into zero", async () => {
    const api = new AgentMockApi();
    const profile = await api.createPlanningProfile({
      ...planningProfileDraft(),
      requestId: REQUEST_ID,
      expectedVersion: 0,
    });

    expect(profile.planningCapital).toBe("10000");
    expect(profile.availableMargin).toBeNull();
    expect(profile.remainingDailyLoss).toBeNull();
  });

  it("rejects stale Mock archive generations and keeps the old state unchanged", async () => {
    const api = new AgentMockApi();
    const strategyPage = await api.listStrategies({ page: 1, pageSize: 100 });
    const breakout = strategyPage.items.find(
      (item) => item.name === "突破规则适配（演示）",
    );
    if (breakout === undefined) {
      throw new Error("missing breakout strategy fixture");
    }
    const oldStrategyVersion = breakout.stateVersion;
    const newDraft = await api.createStrategyDraft({
      ...strategyDraftInput,
      draftId: crypto.randomUUID(),
      strategyId: breakout.strategyId,
    });
    await api.publishStrategy(newDraft.draftId, {
      requestId: REQUEST_ID,
      expectedVersion: newDraft.stateVersion,
    });

    await expect(
      api.archiveStrategy(breakout.strategyId, {
        requestId: REQUEST_ID,
        expectedVersion: oldStrategyVersion,
      }),
    ).rejects.toMatchObject({ status: 409, code: "strategy_conflict" });
    const afterReject = await api.listStrategies({ page: 1, pageSize: 100 });
    expect(
      afterReject.items.find(
        (item) => item.strategyId === breakout.strategyId,
      )?.archived,
    ).toBe(false);

    await expect(
      api.archiveStrategy(breakout.strategyId, {
        requestId: REQUEST_ID,
        expectedVersion: oldStrategyVersion + 1,
      }),
    ).resolves.toBeUndefined();
    const afterArchive = await api.listStrategies({ page: 1, pageSize: 100 });
    expect(
      afterArchive.items
        .filter((item) => item.strategyId === breakout.strategyId)
        .every((item) => item.archived),
    ).toBe(true);

    const knowledgePage = await api.listKnowledge({ page: 1, pageSize: 100 });
    const published = knowledgePage.items.find(
      (item) => item.title === "突破方法说明（演示）",
    );
    if (published === undefined) {
      throw new Error("missing knowledge fixture");
    }
    const oldKnowledgeVersion = published.stateVersion;
    const newKnowledge = await api.importKnowledge({
      documentId: published.documentId,
      title: "同文档新版本（演示）",
      source: "合成测试资料",
      scope: "strategy",
      text: "同文档新版本正文。",
      requestId: REQUEST_ID,
    });
    await api.publishKnowledge(
      newKnowledge.documentId,
      newKnowledge.ref,
      { requestId: REQUEST_ID, expectedVersion: newKnowledge.stateVersion },
    );

    await expect(
      api.archiveKnowledge(published.documentId, {
        requestId: REQUEST_ID,
        expectedVersion: oldKnowledgeVersion,
      }),
    ).rejects.toMatchObject({ status: 409, code: "knowledge_conflict" });
    const knowledgeAfterReject = await api.listKnowledge({
      page: 1,
      pageSize: 100,
    });
    expect(
      knowledgeAfterReject.items.find(
        (item) => item.ref.versionId === published.ref.versionId,
      )?.archived,
    ).toBe(false);

    await expect(
      api.archiveKnowledge(published.documentId, {
        requestId: REQUEST_ID,
        expectedVersion: oldKnowledgeVersion + 1,
      }),
    ).resolves.toBeUndefined();
  });

  it("rejects wrong knowledge fingerprints and republishing a published version", async () => {
    const api = new AgentMockApi();
    const page = await api.listKnowledge({ page: 1, pageSize: 100 });
    const target = page.items.find(
      (item) => item.title === "突破方法说明（演示）",
    );
    if (target === undefined) {
      throw new Error("missing knowledge fixture");
    }
    const before = target.stateVersion;

    await expect(
      api.publishKnowledge(
        target.documentId,
        { ...target.ref, sha256: "f".repeat(64) },
        { requestId: REQUEST_ID, expectedVersion: target.stateVersion },
      ),
    ).rejects.toMatchObject({ status: 409, code: "knowledge_conflict" });
    const afterWrongSha = await api.listKnowledge({
      page: 1,
      pageSize: 100,
    });
    expect(
      afterWrongSha.items.find(
        (item) => item.ref.versionId === target.ref.versionId,
      )?.stateVersion,
    ).toBe(before);

    await expect(
      api.publishKnowledge(target.documentId, target.ref, {
        requestId: REQUEST_ID,
        expectedVersion: target.stateVersion,
      }),
    ).rejects.toMatchObject({ status: 409, code: "knowledge_conflict" });
    const afterRepublish = await api.listKnowledge({
      page: 1,
      pageSize: 100,
    });
    const unchanged = afterRepublish.items.find(
      (item) => item.ref.versionId === target.ref.versionId,
    );
    expect(unchanged?.stateVersion).toBe(before);
    expect(unchanged?.status).toBe("published");
  });

  it("rejects knowledge imports and drafts after document-level archive", async () => {
    const api = new AgentMockApi();

    const imported = await api.importKnowledge({
      title: "归档前文档",
      source: "合成测试资料",
      scope: "strategy",
      text: "归档前正文。",
      requestId: REQUEST_ID,
    });
    const published = await api.publishKnowledge(
      imported.documentId,
      imported.ref,
      { requestId: REQUEST_ID, expectedVersion: imported.stateVersion },
    );
    await api.archiveKnowledge(imported.documentId, {
      requestId: REQUEST_ID,
      expectedVersion: published.stateVersion,
    });
    const beforeImport = await api.listKnowledge({ page: 1, pageSize: 100 });
    await expect(
      api.importKnowledge({
        documentId: imported.documentId,
        title: "归档后新版本",
        source: "合成测试资料",
        scope: "strategy",
        text: "归档后新版本正文。",
        requestId: REQUEST_ID,
      }),
    ).rejects.toMatchObject({
      status: 409,
      code: "knowledge_not_available",
    });
    const afterImport = await api.listKnowledge({ page: 1, pageSize: 100 });
    expect(afterImport.total).toBe(beforeImport.total);

    const draft = await api.importKnowledge({
      title: "先导入后归档",
      source: "合成测试资料",
      scope: "strategy",
      text: "先导入后归档正文。",
      requestId: REQUEST_ID,
    });
    await api.archiveKnowledge(draft.documentId, {
      requestId: REQUEST_ID,
      expectedVersion: draft.stateVersion,
    });
    await expect(
      api.publishKnowledge(draft.documentId, draft.ref, {
        requestId: REQUEST_ID,
        expectedVersion: draft.stateVersion,
      }),
    ).rejects.toMatchObject({
      status: 409,
      code: "knowledge_not_available",
    });
    const afterPublishAttempt = await api.listKnowledge({
      page: 1,
      pageSize: 100,
    });
    expect(
      afterPublishAttempt.items.find(
        (item) => item.ref.versionId === draft.ref.versionId,
      ),
    ).toBeUndefined();
  });

  it("reads the authoritative planning pool generation", async () => {
    const calls: Array<{ url: string; init: RequestInit }> = [];
    const responses: Array<() => Response> = [
      () => Response.json(sessionResponse()),
      () =>
        Response.json({
          poolId: POOL_ID,
          generation: 4,
          refs: null,
        }),
    ];
    const fetchImpl = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
        calls.push({ url: urlOf(input), init: init ?? {} });
        const next = responses.shift();
        if (next === undefined) {
          return Promise.reject(new Error("unexpected extra HTTP request"));
        }
        return Promise.resolve(next());
      },
    );
    const api = new AgentHttpApi({ fetchImpl });

    await expect(api.getPlanningPool()).resolves.toMatchObject({
      poolId: POOL_ID,
      generation: 4,
      refs: null,
    });
    expect(calls[1]?.url).toBe("/api/v1/planning-pool");
  });

  it("propagates a failing HTTP catalog read through Hybrid without Mock fallback", async () => {
    const mockApi = new MockWorkbenchApi();
    const mockList = vi.spyOn(mockApi, "listStrategies");
    const remote = new HttpWorkbenchApi({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: vi.fn(
        (): Promise<Response> =>
          Promise.resolve(
            Response.json(
              { code: "session_required", message: "需要先建立本地会话" },
              { status: 401 },
            ),
          ),
      ),
    });
    const api = new HybridWorkbenchApi(mockApi, remote);

    await expect(
      api.listStrategies({ page: 1, pageSize: 20 }),
    ).rejects.toBeInstanceOf(WorkbenchHttpError);
    expect(mockList).not.toHaveBeenCalled();
  });
});

function planningProfileDraft(): PlanningProfileInput {
  return {
    product,
    planningCapital: "10000",
    availableMargin: null,
    remainingSingleTradeRisk: null,
    remainingDailyLoss: null,
    remainingPortfolioRisk: null,
    existingPositionNotional: null,
    existingPositionMargin: null,
    existingPositionRisk: null,
    openOrderNotional: null,
    openOrderMargin: null,
    openOrderRisk: null,
    dailyRiskAsOf: null,
    cooldownStatus: null,
    cooldownUntil: null,
    circuitBreakerActive: null,
    leverage: null,
    marginMode: null,
    positionMode: null,
    marginEvidence: null,
    costs: null,
  };
}
