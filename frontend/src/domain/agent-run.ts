// T15 Agent 任务/交互安全 DTO：只描述浏览器可见投影，不含 Prompt、原始模型载荷或财务值。
// T15 只声明 AgentRunApi 形状，不把它并入 WorkbenchApi；T16 三个适配器补齐后再扩展。
import { z } from "zod";

import {
  artifactRefSchema,
  planningRefsSchema,
  productKeySchema,
  versionRefSchema,
  type PlanningRefs,
} from "./agent-common";
import {
  timeframeSchema,
  utcIsoStringSchema,
  uuidSchema,
} from "./primitives";

const parameterMapSchema = z.record(z.string(), z.unknown());
const nullableUtc = utcIsoStringSchema.nullable();
const sha256Schema = z.string().regex(/^[0-9a-f]{64}$/);

export const agentCapabilitiesSchema = z.object({
  enabled: z.boolean(),
  modelAvailable: z.boolean(),
  mcpAvailable: z.boolean(),
  planningProducts: z.array(productKeySchema),
  monitoring: z.boolean(),
  unavailableReasons: z.array(z.string()),
});

export const agentSessionSchema = z.object({
  csrfToken: z.string().min(16).max(512),
  expiresAt: utcIsoStringSchema,
});

export const runStatusSchema = z.enum([
  "queued",
  "running",
  "waiting_input",
  "waiting_approval",
  "completed",
  "degraded",
  "failed",
  "cancelled",
  "expired",
]);

export const runQualitySchema = z.enum(["complete", "degraded", "unknown"]);

export const runInputSchema = z.object({
  requestId: uuidSchema,
  threadId: uuidSchema.nullable().optional(),
  parentRunId: uuidSchema.nullable().optional(),
  product: productKeySchema,
  timeframes: z.array(timeframeSchema).min(1),
  goal: z.string().trim().min(1).max(2_000),
  strategy: versionRefSchema,
  parameters: parameterMapSchema,
  planning: planningRefsSchema.nullable(),
  analysisMode: z.enum(["current", "historical"]),
  asOf: nullableUtc.optional(),
  budgetProfile: z.literal("standard"),
  revalidatePlanId: uuidSchema.nullable().optional(),
});

export const runSnapshotSchema = z.object({
  runId: uuidSchema,
  workspaceId: uuidSchema,
  threadId: uuidSchema,
  parentRunId: uuidSchema.nullable(),
  revision: z.number().int().positive(),
  status: runStatusSchema,
  stateVersion: z.number().int().nonnegative(),
  input: runInputSchema,
  receivedMessageSeq: z.number().int().nonnegative(),
  appliedMessageSeq: z.number().int().nonnegative(),
  currentInteractionId: uuidSchema.nullable(),
  resultRefs: z.array(artifactRefSchema),
  resultQuality: runQualitySchema.nullable(),
  createdAt: utcIsoStringSchema,
  updatedAt: utcIsoStringSchema,
  startedAt: nullableUtc,
  finishedAt: nullableUtc,
  cancelRequestedAt: nullableUtc,
});

export const runEventTypeSchema = z.enum([
  "run.queued",
  "revision.created",
  "message.recorded",
  "message.applied",
  "interaction.prepared",
  "interaction.pending",
  "interaction.responded",
  "interaction.applied",
  "interaction.expired",
  "run.cancellation_requested",
  "run.cancelled",
  "run.started",
  "run.waiting",
  "run.terminated",
  "run.requeued",
]);

export const runEventSchema = z.object({
  runId: uuidSchema,
  revision: z.number().int().positive(),
  sequence: z.number().int().positive(),
  eventType: runEventTypeSchema,
  occurredAt: utcIsoStringSchema,
  payload: z.record(z.string(), z.unknown()),
  projectionVersion: z.number().int().positive(),
});

export const agentRunPageSchema = z.object({
  items: z.array(runSnapshotSchema),
  page: z.number().int().positive(),
  pageSize: z.number().int().min(1).max(100),
  total: z.number().int().nonnegative(),
});

export const messageKindSchema = z.enum(["text", "planning_ref"]);

export const userMessageSchema = z.object({
  requestId: uuidSchema,
  kind: messageKindSchema,
  text: z.string().max(4_000).nullable(),
  planningRef: versionRefSchema.nullable(),
});

export const messageReceiptSchema = z.object({
  requestId: uuidSchema,
  messageId: uuidSchema,
  runId: uuidSchema,
  sequence: z.number().int().positive(),
  receiptState: z.literal("recorded"),
  receivedMessageSeq: z.number().int().nonnegative(),
  appliedMessageSeq: z.number().int().nonnegative(),
  recordedAt: utcIsoStringSchema,
});

export const recordedUserMessageSchema = z.object({
  requestId: uuidSchema,
  messageId: uuidSchema,
  runId: uuidSchema,
  sequence: z.number().int().positive(),
  kind: messageKindSchema,
  text: z.string().max(4_000).nullable(),
  planningRef: versionRefSchema.nullable(),
  receivedAt: utcIsoStringSchema,
  appliedAt: nullableUtc,
  state: z.enum(["recorded", "applied"]),
});

export const messagePageSchema = z.object({
  items: z.array(recordedUserMessageSchema),
  page: z.number().int().positive(),
  pageSize: z.number().int().min(1).max(100),
  total: z.number().int().nonnegative(),
});

export const controlActionSchema = z.enum([
  "read_only_research",
  "clarify",
  "adopt_manual_plan",
  "change_strategy",
  "change_parameters",
  "expand_scope",
  "increase_budget",
  "adopt_revised_plan",
  "enable_monitoring",
  "self_approve",
  "execute_trade",
  "access_private_account",
]);

export const interactionStatusSchema = z.enum([
  "preparing",
  "pending",
  "answered",
  "applied",
  "expired",
]);

export const interactionDecisionSchema = z.enum([
  "approve",
  "reject",
  "request_changes",
  "provide_input",
]);

export const proposalDiffSchema = z.object({
  field: z.string().regex(/^[a-z][a-z0-9_.]{0,63}$/),
  beforeRef: artifactRefSchema.nullable(),
  afterRef: artifactRefSchema.nullable(),
  reasonCode: z.string().regex(/^[a-z][a-z0-9_]{0,63}$/),
});

export const interactionChangeSchema = z.object({
  field: z.string().regex(/^[a-z][a-z0-9_.]{0,63}$/),
  beforeRef: artifactRefSchema.nullable(),
  afterRef: artifactRefSchema,
});

export const humanInteractionSchema = z.object({
  interactionId: uuidSchema,
  workspaceId: uuidSchema,
  runId: uuidSchema,
  revision: z.number().int().positive(),
  action: controlActionSchema,
  status: interactionStatusSchema,
  materialHash: sha256Schema,
  stateVersion: z.number().int().nonnegative(),
  expiresAt: utcIsoStringSchema,
  diffs: z.array(proposalDiffSchema).max(16),
  materialRefs: z.array(artifactRefSchema).max(32),
  safeReason: z.string().regex(/^[a-z][a-z0-9_]{0,63}$/),
  createdAt: utcIsoStringSchema,
  publishedAt: nullableUtc,
  respondedAt: nullableUtc,
  appliedAt: nullableUtc,
  expiredAt: nullableUtc,
});

export const interactionResponseSchema = z.object({
  requestId: uuidSchema,
  interactionId: uuidSchema,
  expectedStateVersion: z.number().int().nonnegative(),
  reviewedPayloadHash: sha256Schema,
  decision: interactionDecisionSchema,
  message: z.string().max(4_000).nullable(),
  changes: z.array(interactionChangeSchema).max(16),
});

export const feedbackReceiptSchema = z.object({
  requestId: uuidSchema,
  interactionId: uuidSchema,
  runId: uuidSchema,
  decision: interactionDecisionSchema,
  receiptState: z.literal("recorded"),
  adoptionApplied: z.literal(false),
  runStatus: runStatusSchema,
  interactionStatus: interactionStatusSchema,
  stateVersion: z.number().int().nonnegative(),
  recordedAt: utcIsoStringSchema,
});

const artifactBlockSchema = z.object({
  text: z.string().trim().min(1).max(4_000),
  evidenceIds: z.array(uuidSchema).max(32),
  factRefs: z
    .array(
      z.object({
        target: z.string().regex(/^[a-z][a-z0-9_.:-]{0,63}$/),
        factId: z.string().regex(/^[A-Za-z0-9._:-]{1,128}$/),
      }),
    )
    .max(16),
});

const marketReportArtifactSchema = z.object({
  contractVersion: z.literal("interactive_market_report_v1"),
  blocks: z.array(artifactBlockSchema).max(12),
  limitations: z.array(z.string()).max(16),
});

const decisionArtifactSchema = z.object({
  contractVersion: z.literal("interactive_decision_v1"),
  blocks: z.array(artifactBlockSchema).max(8),
  selectedCandidateId: z.string().max(128).nullable(),
  planRef: artifactRefSchema.nullable(),
  noPlanReasons: z.array(z.string()).max(8),
  limitations: z.array(z.string()).max(16),
  safeSummary: z.string().trim().min(1).max(2_000),
});

export const interactiveArtifactSchema = z.object({
  artifactId: uuidSchema,
  artifactType: z.enum(["market_report", "decision", "manual_plan"]),
  sha256: sha256Schema,
  quality: z.string().max(16).nullable(),
  createdAt: utcIsoStringSchema,
  marketReport: marketReportArtifactSchema.nullable(),
  decision: decisionArtifactSchema.nullable(),
  planRef: artifactRefSchema.nullable(),
});

export type AgentArtifact = z.infer<typeof interactiveArtifactSchema>;
export type AgentCapabilities = z.infer<typeof agentCapabilitiesSchema>;
export type AgentRun = z.infer<typeof runSnapshotSchema>;
export type AgentSession = z.infer<typeof agentSessionSchema>;
export type FeedbackReceipt = z.infer<typeof feedbackReceiptSchema>;
export type HumanInteraction = z.infer<typeof humanInteractionSchema>;
export type InteractionResponse = z.infer<typeof interactionResponseSchema>;
export type MessageReceipt = z.infer<typeof messageReceiptSchema>;
export type RecordedUserMessage = z.infer<typeof recordedUserMessageSchema>;
export type RunEvent = z.infer<typeof runEventSchema>;
export type RunInput = z.infer<typeof runInputSchema>;
export type RunSnapshot = z.infer<typeof runSnapshotSchema>;
export type RunStatus = z.infer<typeof runStatusSchema>;
export type UserMessage = z.infer<typeof userMessageSchema>;

// 仅供调用方显式标注规划引用类型；运行输入中的 planning 字段仍由共享 Schema 校验。
export type PlanningInputRefs = PlanningRefs;
