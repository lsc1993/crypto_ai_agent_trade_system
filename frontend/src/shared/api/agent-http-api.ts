// T15 Agent 目录 HTTP 客户端：固定同源 /api/v1、先 bootstrap 内存 CSRF、写请求显式携带令牌。
// 不使用旧工作台的绝对 API 地址或跨源 CORS；开发/preview 由 Vite 受控 proxy 转发同源请求。
// 对未知副作用的 401 不自动重放：会话刷新只由用户重新加载或显式 bootstrap 触发。
import { z } from "zod";

import type {
  AgentCapabilities,
  AgentSession,
} from "../../domain/agent-run";
import { agentCapabilitiesSchema, agentSessionSchema } from "../../domain/agent-run";
import {
  agentPageSchema,
  type CommandMeta,
  type Page,
  type PageQuery,
  type VersionRef,
} from "../../domain/agent-common";
import {
  knowledgeHitSchema,
  knowledgeImportInputSchema,
  knowledgeQuerySchema,
  knowledgeVersionSchema,
  type KnowledgeHit,
  type KnowledgeImportInput,
  type KnowledgeQuery,
  type KnowledgeVersion,
} from "../../domain/knowledge";
import {
  planningPoolSchema,
  planningProfileInputSchema,
  planningProfileSnapshotSchema,
  planningRiskPolicyInputSchema,
  planningRiskPolicySchema,
  type PlanningPool,
  type PlanningProfileInput,
  type PlanningProfileSnapshot,
  type PlanningRiskPolicy,
  type PlanningRiskPolicyInput,
} from "../../domain/manual-plan";
import {
  strategyDraftSchema,
  strategyVersionSchema,
  type StrategyDraft,
  type StrategyDraftInput,
  type StrategyVersion,
} from "../../domain/agent-strategy";
import { uuidSchema } from "../../domain/primitives";
import {
  WorkbenchHttpError,
  WorkbenchResponseError,
} from "./http-transport";
import type { AgentCatalogApi } from "./agent-workbench-contract";

const API_PREFIX = "/api/v1";
const errorEnvelopeSchema = z.object({
  code: z.string(),
  message: z.string(),
  details: z.unknown().optional(),
});

export interface AgentHttpApiOptions {
  fetchImpl?: typeof fetch | undefined;
}

interface JsonRequestOptions {
  method?: "GET" | "POST" | "PUT";
  body?: unknown;
  write?: boolean;
}

// 同源客户端只保存 CSRF 与会话到期时间；Cookie 由浏览器 HttpOnly 管理，不读取也不写日志。
export class AgentHttpApi implements AgentCatalogApi {
  private readonly fetchImpl: typeof fetch;
  private session: AgentSession | null = null;
  private sessionPromise: Promise<AgentSession> | null = null;
  private sessionRecovery: Promise<void> | null = null;
  private bootstrapEpoch = 0;

  constructor(options: AgentHttpApiOptions = {}) {
    this.fetchImpl =
      options.fetchImpl ?? ((input, init) => globalThis.fetch(input, init));
  }

  async getAgentCapabilities(): Promise<AgentCapabilities> {
    await this.ensureSession();
    return this.requestJson(
      "/agent-capabilities",
      agentCapabilitiesSchema,
      { method: "GET" },
    );
  }

  // 显式 bootstrap 总是创建新会话；若已有并发 bootstrap 在途，先等待其结束，
  // 避免旧会话的迟到响应覆盖新会话 CSRF。失败的在途请求被忽略后重新创建。
  async createAgentSession(): Promise<AgentSession> {
    const pending = this.sessionPromise ?? this.sessionRecovery;
    if (pending !== null) {
      try {
        await pending;
      } catch {
        // 旧 bootstrap 失败不阻止显式重建；错误由调用方看到的本次结果决定。
      }
    }
    this.sessionPromise = null;
    this.session = null;
    const next = this.bootstrap();
    this.sessionPromise = next;
    try {
      return await next;
    } finally {
      if (this.sessionPromise === next) {
        this.sessionPromise = null;
      }
    }
  }

  async listStrategies(query: PageQuery): Promise<Page<StrategyVersion>> {
    await this.ensureSession();
    return this.requestJson(
      `/research-strategies?${pageQueryString(query)}`,
      agentPageSchema(strategyVersionSchema),
      { method: "GET" },
    );
  }

  async createStrategyDraft(
    input: StrategyDraftInput,
  ): Promise<StrategyDraft> {
    await this.ensureSession();
    return this.requestJson("/research-strategies", strategyDraftSchema, {
      method: "POST",
      body: input,
      write: true,
    });
  }

  async updateStrategyDraft(
    id: string,
    input: StrategyDraftInput & CommandMeta,
  ): Promise<StrategyDraft> {
    await this.ensureSession();
    // draftId 只用于创建/发布路径；更新路径由 URL 决定，正文必须省略 extra=forbid 的 draftId。
    const { draftId, requestId, expectedVersion, ...content } = input;
    void draftId;
    return this.requestJson(
      `/research-strategies/${encodePathId(id)}`,
      strategyDraftSchema,
      {
        method: "PUT",
        body: { ...content, requestId, expectedVersion },
        write: true,
      },
    );
  }

  async publishStrategy(
    id: string,
    meta: CommandMeta,
  ): Promise<StrategyVersion> {
    await this.ensureSession();
    return this.requestJson(
      `/research-strategies/${encodePathId(id)}/versions`,
      strategyVersionSchema,
      { method: "POST", body: meta, write: true },
    );
  }

  async archiveStrategy(id: string, meta: CommandMeta): Promise<void> {
    await this.ensureSession();
    await this.requestNoContent(
      `/research-strategies/${encodePathId(id)}/archive`,
      meta,
    );
  }

  async listKnowledge(query: PageQuery): Promise<Page<KnowledgeVersion>> {
    await this.ensureSession();
    return this.requestJson(
      `/research-knowledge?${pageQueryString(query)}`,
      agentPageSchema(knowledgeVersionSchema),
      { method: "GET" },
    );
  }

  async importKnowledge(
    input: KnowledgeImportInput,
  ): Promise<KnowledgeVersion> {
    await this.ensureSession();
    return this.requestJson("/research-knowledge", knowledgeVersionSchema, {
      method: "POST",
      body: knowledgeImportInputSchema.parse(input),
      write: true,
    });
  }

  // 服务端路径参数是文档 ID，正文 ref 才是精确版本；两者不能混用。
  async publishKnowledge(
    documentId: string,
    ref: VersionRef,
    meta: CommandMeta,
  ): Promise<KnowledgeVersion> {
    await this.ensureSession();
    return this.requestJson(
      `/research-knowledge/${encodePathId(documentId)}/versions`,
      knowledgeVersionSchema,
      { method: "POST", body: { ...meta, ref }, write: true },
    );
  }

  async archiveKnowledge(id: string, meta: CommandMeta): Promise<void> {
    await this.ensureSession();
    await this.requestNoContent(
      `/research-knowledge/${encodePathId(id)}/archive`,
      meta,
    );
  }

  async searchKnowledge(input: KnowledgeQuery): Promise<KnowledgeHit[]> {
    await this.ensureSession();
    return this.requestJson(
      "/research-knowledge/search",
      z.array(knowledgeHitSchema),
      { method: "POST", body: knowledgeQuerySchema.parse(input) },
    );
  }

  async getPlanningPool(): Promise<PlanningPool> {
    await this.ensureSession();
    return this.requestJson("/planning-pool", planningPoolSchema, {
      method: "GET",
    });
  }

  async getPlanningProfile(): Promise<PlanningProfileSnapshot | null> {
    await this.ensureSession();
    return this.requestJson(
      "/planning-profiles",
      planningProfileSnapshotSchema.nullable(),
      { method: "GET" },
    );
  }

  async getPlanningRiskPolicy(): Promise<PlanningRiskPolicy | null> {
    await this.ensureSession();
    return this.requestJson(
      "/planning-risk-policies",
      planningRiskPolicySchema.nullable(),
      { method: "GET" },
    );
  }

  // 公开接口沿用 CommandMeta.expectedVersion；服务端 C3 字段名为 expectedGeneration，
  // 因此只在网络边界转换，避免页面同时维护两套代次字段。
  async createPlanningProfile(
    input: PlanningProfileInput & CommandMeta,
  ): Promise<PlanningProfileSnapshot> {
    await this.ensureSession();
    const { requestId, expectedVersion, ...draft } = input;
    return this.requestJson(
      "/planning-profiles",
      planningProfileSnapshotSchema,
      {
        method: "POST",
        body: {
          ...planningProfileInputSchema.parse(draft),
          requestId,
          expectedGeneration: expectedVersion,
        },
        write: true,
      },
    );
  }

  async createPlanningRiskPolicy(
    input: PlanningRiskPolicyInput & CommandMeta,
  ): Promise<PlanningRiskPolicy> {
    await this.ensureSession();
    const { requestId, expectedVersion, ...draft } = input;
    return this.requestJson(
      "/planning-risk-policies",
      planningRiskPolicySchema,
      {
        method: "POST",
        body: {
          ...planningRiskPolicyInputSchema.parse(draft),
          requestId,
          expectedGeneration: expectedVersion,
        },
        write: true,
      },
    );
  }

  private ensureSession(): Promise<AgentSession> {
    if (this.session !== null) {
      return Promise.resolve(this.session);
    }
    if (this.sessionRecovery !== null) {
      return this.sessionRecovery.then(() => {
        if (this.session === null) {
          throw new WorkbenchResponseError(
            "Agent session recovery did not establish a session",
          );
        }
        return this.session;
      });
    }
    if (this.sessionPromise === null) {
      this.sessionPromise = this.bootstrap().finally(() => {
        this.sessionPromise = null;
      });
    }
    return this.sessionPromise;
  }

  private async bootstrap(): Promise<AgentSession> {
    // 迟到的 bootstrap 不能覆盖较新的会话令牌；调用方仍需使用当前 this.session
    // 发送请求，而不是把返回的旧会话直接写回。
    const epoch = ++this.bootstrapEpoch;
    const session = await this.requestJson(
      "/agent-session",
      agentSessionSchema,
      { method: "POST" },
    );
    if (epoch === this.bootstrapEpoch) {
      this.session = session;
    }
    return session;
  }

  private async requestJson<T>(
    path: string,
    schema: z.ZodType<T>,
    options: JsonRequestOptions,
  ): Promise<T> {
    const response =
      options.write === true
        ? await this.sendWriteWithCsrfRecovery(path, options)
        : await this.send(path, options);
    if (response.status === 204) {
      throw new WorkbenchResponseError(
        `Agent endpoint ${path} returned no content for a JSON response`,
      );
    }
    const body = await parseJsonResponse(response, path);
    if (!response.ok) {
      throw toHttpError(response.status, body, path);
    }
    const parsed = schema.safeParse(body);
    if (!parsed.success) {
      throw new WorkbenchResponseError(
        `Agent response from ${path} did not match the workbench contract`,
      );
    }
    return parsed.data;
  }

  private async requestNoContent(
    path: string,
    body: CommandMeta,
  ): Promise<void> {
    const response = await this.sendWriteWithCsrfRecovery(path, {
      method: "POST",
      body,
      write: true,
    });
    if (response.ok) {
      return;
    }
    const payload = await parseJsonResponse(response, path);
    throw toHttpError(response.status, payload, path);
  }

  // 两个同源标签页会共享 HttpOnly Cookie：后建立的会话会替换 Cookie，先打开的页面
  // 仍持有旧 CSRF。403 csrf_invalid 由会话依赖在业务处理器之前拒绝，因此可以用同一
  // requestId 安全重试一次。401/网络错误/其他 403 不重放，保留未知副作用保守语义。
  private async sendWriteWithCsrfRecovery(
    path: string,
    options: JsonRequestOptions,
  ): Promise<Response> {
    const sentToken = this.session?.csrfToken ?? null;
    let response = await this.send(path, options);
    if (response.status !== 403) {
      return response;
    }
    const rejectedBody = await parseJsonResponse(response.clone(), path);
    if (!isCsrfRejection(rejectedBody)) {
      return response;
    }
    // 同一标签页的多个写请求可能同时收到 403：若已有更新会话（例如另一个请求先完成
    // 恢复），直接使用当前会话重试；否则共享同一次 bootstrap，避免各自改 Cookie。
    if (this.session === null || this.session.csrfToken === sentToken) {
      await this.recoverSession();
    }
    response = await this.send(path, options);
    return response;
  }

  // 同一实例在途恢复只建一次会话；迟到 bootstrap 由 bootstrapEpoch 防止覆盖新令牌。
  private recoverSession(): Promise<void> {
    if (this.sessionRecovery !== null) {
      return this.sessionRecovery;
    }
    this.session = null;
    this.sessionPromise = null;
    const bootstrap = this.bootstrap().then(() => undefined);
    const recovery = bootstrap.finally(() => {
      if (this.sessionRecovery === recovery) {
        this.sessionRecovery = null;
      }
    });
    this.sessionRecovery = recovery;
    return recovery;
  }

  private send(path: string, options: JsonRequestOptions): Promise<Response> {
    const headers = new Headers({ Accept: "application/json" });
    const init: RequestInit = {
      method: options.method ?? "GET",
      credentials: "same-origin",
      headers,
    };
    if (options.body !== undefined) {
      headers.set("Content-Type", "application/json");
      init.body = JSON.stringify(options.body);
    }
    if (options.write === true) {
      if (this.session === null) {
        throw new WorkbenchResponseError(
          "Agent write request requires a bootstrapped CSRF token",
        );
      }
      headers.set("X-CSRF-Token", this.session.csrfToken);
    }
    return Promise.resolve(
      this.fetchImpl(`${API_PREFIX}${path}`, init),
    );
  }
}

function pageQueryString(query: PageQuery): string {
  const params = new URLSearchParams({
    page: String(query.page),
    pageSize: String(query.pageSize),
  });
  return params.toString();
}

function encodePathId(id: string): string {
  return encodeURIComponent(uuidSchema.parse(id));
}

async function parseJsonResponse(
  response: Response,
  path: string,
): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    throw new WorkbenchResponseError(
      `Agent response from ${path} was not valid JSON`,
    );
  }
}

function toHttpError(
  status: number,
  body: unknown,
  path: string,
): WorkbenchHttpError | WorkbenchResponseError {
  const envelope = errorEnvelopeSchema.safeParse(body);
  if (!envelope.success) {
    return new WorkbenchResponseError(
      `Agent error response from ${path} did not match the error envelope`,
    );
  }
  return new WorkbenchHttpError(
    status,
    envelope.data.code,
    envelope.data.message,
    envelope.data.details,
  );
}

function isCsrfRejection(body: unknown): boolean {
  const envelope = errorEnvelopeSchema.safeParse(body);
  return envelope.success && envelope.data.code === "csrf_invalid";
}
