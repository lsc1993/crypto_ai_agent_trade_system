// T15 Agent 工作台 API 形状：本批只把 AgentCatalogApi 并入 WorkbenchApi。
// AgentRunApi 先声明，三个适配器在 T16 补齐后再并入 AgentWorkbenchApi，避免假任务/空计划占位。
// 写操作统一携带 requestId 与 expectedVersion；规划写入由 HTTP 适配器映射到 expectedGeneration。
import type {
  AgentArtifact,
  AgentCapabilities,
  AgentRun,
  AgentSession,
  FeedbackReceipt,
  HumanInteraction,
  InteractionResponse,
  MessageReceipt,
  RecordedUserMessage,
  RunEvent,
  RunInput,
  UserMessage,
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
import type {
  CommitmentResolutionInput,
  ExecutionFeedback,
  ExecutionFeedbackInput,
  ManualChecklist,
  ManualPlanView,
  PlanningCommitmentReceipt,
  PlanningFeedbackReceipt,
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

export interface AgentCatalogApi {
  getAgentCapabilities(): Promise<AgentCapabilities>;
  createAgentSession(): Promise<AgentSession>;
  listStrategies(query: PageQuery): Promise<Page<StrategyVersion>>;
  createStrategyDraft(input: StrategyDraftInput): Promise<StrategyDraft>;
  updateStrategyDraft(
    id: string,
    input: StrategyDraftInput & CommandMeta,
  ): Promise<StrategyDraft>;
  publishStrategy(id: string, meta: CommandMeta): Promise<StrategyVersion>;
  archiveStrategy(id: string, meta: CommandMeta): Promise<void>;
  listKnowledge(query: PageQuery): Promise<Page<KnowledgeVersion>>;
  importKnowledge(input: KnowledgeImportInput): Promise<KnowledgeVersion>;
  publishKnowledge(
    documentId: string,
    ref: VersionRef,
    meta: CommandMeta,
  ): Promise<KnowledgeVersion>;
  archiveKnowledge(id: string, meta: CommandMeta): Promise<void>;
  searchKnowledge(input: KnowledgeQuery): Promise<KnowledgeHit[]>;
  getPlanningPool(): Promise<PlanningPool>;
  getPlanningProfile(): Promise<PlanningProfileSnapshot | null>;
  getPlanningRiskPolicy(): Promise<PlanningRiskPolicy | null>;
  createPlanningProfile(
    input: PlanningProfileInput & CommandMeta,
  ): Promise<PlanningProfileSnapshot>;
  createPlanningRiskPolicy(
    input: PlanningRiskPolicyInput & CommandMeta,
  ): Promise<PlanningRiskPolicy>;
}

// T16 的完整任务接口。T15 只声明类型，不在 WorkbenchApi 中暴露占位实现。
export interface AgentRunApi {
  startAgentRun(input: RunInput): Promise<AgentRun>;
  getAgentRun(id: string): Promise<AgentRun>;
  listAgentRuns(query: PageQuery): Promise<Page<AgentRun>>;
  getAgentMessages(
    id: string,
    query: PageQuery,
  ): Promise<Page<RecordedUserMessage>>;
  getAgentInteractions(id: string): Promise<HumanInteraction[]>;
  sendAgentMessage(id: string, input: UserMessage): Promise<MessageReceipt>;
  respondAgentInteraction(
    id: string,
    itemId: string,
    input: InteractionResponse,
  ): Promise<FeedbackReceipt>;
  cancelAgentRun(id: string, meta: CommandMeta): Promise<AgentRun>;
  subscribeAgentEvents(
    id: string,
    afterSeq: number,
    onEvent: (event: RunEvent) => void,
  ): () => void;
  getAgentArtifacts(id: string): Promise<AgentArtifact[]>;
  getManualPlan(id: string): Promise<ManualPlanView>;
  revalidateManualPlan(id: string, meta: CommandMeta): Promise<AgentRun>;
  getManualChecklist(id: string): Promise<ManualChecklist>;
  recordExecutionFeedback(
    id: string,
    input: ExecutionFeedbackInput & CommandMeta,
  ): Promise<PlanningFeedbackReceipt>;
  listExecutionFeedback(
    id: string,
    query: PageQuery,
  ): Promise<Page<ExecutionFeedback>>;
  resolvePlanCommitment(
    id: string,
    input: CommitmentResolutionInput & CommandMeta,
  ): Promise<PlanningCommitmentReceipt>;
}

export interface AgentWorkbenchApi extends AgentCatalogApi, AgentRunApi {}
