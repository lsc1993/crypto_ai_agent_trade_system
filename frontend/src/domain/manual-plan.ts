// T15 手动规划前端契约：本地资料/硬政策、不可变计划与可实施视图、逐项检查及人工反馈。
// 金额/数量/价格继续使用 DecimalString；未知资料显式保持 null，页面不得填 0。
// 本文件不实现规划算法，也不把 ManualPlanView 转成聊天、事件或任何可提交的交易所请求。
import { z } from "zod";

import {
  agentDecimalStringSchema as decimalStringSchema,
  agentNonNegativeDecimalStringSchema as nonNegativeDecimalStringSchema,
  agentPositiveDecimalStringSchema as positiveDecimalStringSchema,
  artifactRefSchema,
  planningRefsSchema,
  productKeySchema,
  versionRefSchema,
} from "./agent-common";
import {
  utcIsoStringSchema,
  uuidSchema,
} from "./primitives";

const reasonCodeSchema = z.string().regex(/^[a-z][a-z0-9_]{0,63}$/);
const optionalDecimal = decimalStringSchema.nullable();
const optionalPositiveDecimal = positiveDecimalStringSchema.nullable();
const optionalNonNegativeDecimal = nonNegativeDecimalStringSchema.nullable();
const nullableUtc = utcIsoStringSchema.nullable();

export const marginModeSchema = z.enum(["isolated", "cross"]);
export const positionModeSchema = z.enum(["one_way", "hedge"]);
export const quantityUnitSchema = z.enum(["base_asset", "contract"]);
export const cooldownStatusSchema = z.enum(["none", "active"]);
export const strategyDirectionSchema = z.enum(["long", "short"]);
export const orderOperationSchema = z.enum(["limit", "market"]);
export const checkStatusSchema = z.enum(["pass", "fail", "unknown"]);
export const checkBasisSchema = z.enum([
  "deterministic_calculation",
  "public_source",
  "user_declared",
]);
export const checklistVerificationSchema = z.enum([
  "program_verified",
  "user_declared",
  "manual_confirmation_required",
]);
export const planReadinessSchema = z.enum([
  "draft",
  "needs_inputs",
  "blocked",
  "ready_for_review",
  "ready_for_manual_execution",
  "needs_revalidation",
  "expired",
]);
export const planCommitmentStateSchema = z.enum([
  "active",
  "unresolved",
  "resolved_to_declaration",
  "released_unexecuted",
  "resolved_after_execution",
]);

export const marginEvidenceDraftSchema = z.object({
  marginMode: marginModeSchema,
  leverage: positiveDecimalStringSchema,
  applicableNotional: positiveDecimalStringSchema,
  applicableEntryPrice: optionalPositiveDecimal,
  applicableQuantity: optionalPositiveDecimal,
  applicableProduct: productKeySchema.nullable(),
  applicableDirection: strategyDirectionSchema.nullable(),
  maintenanceMarginRate: optionalNonNegativeDecimal,
  maintenanceMarginAmount: optionalNonNegativeDecimal,
  requiredMargin: nonNegativeDecimalStringSchema,
  liquidationPriceReference: optionalPositiveDecimal,
  triggerPriceBasis: z.enum(["mark_price", "last_price"]).nullable(),
  source: z.string().trim().min(1).max(200),
  validUntil: utcIsoStringSchema,
});

export const marginEvidenceSchema = marginEvidenceDraftSchema
  .omit({ validUntil: true })
  .extend({
    validUntil: utcIsoStringSchema,
    declaredAt: utcIsoStringSchema,
    expiresAt: utcIsoStringSchema,
    sourceType: z.literal("user_declared"),
  });

export const costAssumptionsDraftSchema = z.object({
  entryFeeRate: nonNegativeDecimalStringSchema,
  stopExitFeeRate: nonNegativeDecimalStringSchema,
  targetExitFeeRate: nonNegativeDecimalStringSchema,
  slippageRate: nonNegativeDecimalStringSchema,
  spreadRate: nonNegativeDecimalStringSchema,
  holdingCostRate: nonNegativeDecimalStringSchema,
  slippageUpperBound: nonNegativeDecimalStringSchema,
  spreadUpperBound: nonNegativeDecimalStringSchema,
  holdingCostUpperBound: nonNegativeDecimalStringSchema,
  source: z.string().trim().min(1).max(200),
  validUntil: utcIsoStringSchema,
});

export const costAssumptionsSchema = costAssumptionsDraftSchema.extend({
  ref: versionRefSchema,
  declaredAt: utcIsoStringSchema,
  expiresAt: utcIsoStringSchema,
});

const planningProfileFieldsSchema = z.object({
  product: productKeySchema,
  planningCapital: optionalPositiveDecimal,
  availableMargin: optionalNonNegativeDecimal,
  remainingSingleTradeRisk: optionalNonNegativeDecimal,
  remainingDailyLoss: optionalNonNegativeDecimal,
  remainingPortfolioRisk: optionalNonNegativeDecimal,
  existingPositionNotional: optionalNonNegativeDecimal,
  existingPositionMargin: optionalNonNegativeDecimal,
  existingPositionRisk: optionalNonNegativeDecimal,
  openOrderNotional: optionalNonNegativeDecimal,
  openOrderMargin: optionalNonNegativeDecimal,
  openOrderRisk: optionalNonNegativeDecimal,
  dailyRiskAsOf: z.string().regex(/^\d{4}-\d{2}-\d{2}$/).nullable(),
  cooldownStatus: cooldownStatusSchema.nullable().default(null),
  cooldownUntil: nullableUtc,
  circuitBreakerActive: z.boolean().nullable(),
  leverage: optionalPositiveDecimal,
  marginMode: marginModeSchema.nullable(),
  positionMode: positionModeSchema.nullable(),
});

export const planningProfileInputSchema = planningProfileFieldsSchema.extend({
  marginEvidence: marginEvidenceDraftSchema.nullable(),
  costs: costAssumptionsDraftSchema.nullable(),
});

export const planningProfileSnapshotSchema = planningProfileFieldsSchema.extend({
  ref: versionRefSchema,
  poolId: uuidSchema,
  poolGeneration: z.number().int().nonnegative(),
  marginEvidence: marginEvidenceSchema.nullable(),
  costsRef: versionRefSchema.nullable(),
  declaredAt: utcIsoStringSchema,
  expiresAt: utcIsoStringSchema,
  source: z.literal("user_declared"),
});

const planningRiskPolicyFieldsSchema = z.object({
  maxRiskPerTrade: optionalPositiveDecimal,
  maxNotional: optionalPositiveDecimal,
  maxQuantity: optionalPositiveDecimal,
  maxLeverage: optionalPositiveDecimal,
  minRewardRiskRatio: optionalPositiveDecimal,
  maxDailyLoss: optionalNonNegativeDecimal,
  maxPortfolioRisk: optionalNonNegativeDecimal,
  stopLossRequired: z.boolean().nullable(),
  enforceCooldown: z.boolean().nullable(),
  enforceCircuitBreaker: z.boolean().nullable(),
});

export const planningRiskPolicyInputSchema = planningRiskPolicyFieldsSchema;

export const planningRiskPolicySchema = planningRiskPolicyFieldsSchema.extend({
  ref: versionRefSchema,
  poolId: uuidSchema,
  poolGeneration: z.number().int().nonnegative(),
  declaredAt: utcIsoStringSchema,
  source: z.literal("user_declared"),
});

// T14 的权威资金池视图：空工作台 poolId 为 null、generation=0；refs 可能为 null。
// 规划写入必须使用这里的 generation，而不是从不可变资料/政策快照推断。
export const planningPoolSchema = z.object({
  poolId: uuidSchema.nullable(),
  generation: z.number().int().nonnegative(),
  refs: planningRefsSchema.nullable(),
});

export const priceCandidateSchema = z.object({
  candidateId: uuidSchema,
  strategyRef: versionRefSchema,
  componentRefs: z.array(versionRefSchema).max(32),
  parametersSha256: z.string().regex(/^[0-9a-f]{64}$/),
  evaluatorId: z.string().regex(/^[a-z][a-z0-9_]{2,63}$/),
  evaluatorVersion: z.string().regex(/^[a-z0-9][a-z0-9_.-]{0,31}$/),
  evidenceSha256: z.string().regex(/^[0-9a-f]{64}$/),
  evidenceAsOf: utcIsoStringSchema,
  direction: strategyDirectionSchema,
  entryLower: positiveDecimalStringSchema,
  trigger: positiveDecimalStringSchema,
  entryUpper: positiveDecimalStringSchema,
  stopLoss: positiveDecimalStringSchema,
  target: positiveDecimalStringSchema,
  validUntil: utcIsoStringSchema,
  state: z.enum(["triggered", "awaiting_confirmation"]),
  priceRounding: z.enum(["strict", "conservative_one_tick"]),
  applicabilityConditions: z.array(z.string()).max(20),
});

export const validationCheckSchema = z.object({
  name: z.string().regex(/^[a-z][a-z0-9_]{0,63}$/),
  required: z.boolean(),
  status: checkStatusSchema,
  basis: checkBasisSchema,
  source: z.string().trim().min(1).max(120),
  time: nullableUtc,
  materialHash: z.string().regex(/^[0-9a-f]{64}$/),
  expiresAt: nullableUtc,
  reasonCode: reasonCodeSchema.nullable(),
});

export const manualChecklistItemSchema = z.object({
  code: z.string().regex(/^[a-z][a-z0-9_]{0,63}$/),
  verification: checklistVerificationSchema,
  required: z.boolean(),
});

export const manualExceptionBranchSchema = z.object({
  code: z.string().regex(/^[a-z][a-z0-9_]{0,63}$/),
  requiresUserAction: z.boolean(),
  automaticOrderAction: z.literal(false),
  recalculateRequired: z.boolean(),
});

export const manualChecklistSchema = z.object({
  materialHash: z.string().regex(/^[0-9a-f]{64}$/),
  executionMode: z.literal("manual"),
  direction: strategyDirectionSchema,
  orderOperation: orderOperationSchema,
  orderType: z.string().regex(/^[A-Z][A-Z_]{1,31}$/),
  timeInForce: z.string().regex(/^[A-Z][A-Z_]{1,15}$/).nullable(),
  quantityUnit: quantityUnitSchema,
  quantity: nonNegativeDecimalStringSchema,
  notional: nonNegativeDecimalStringSchema,
  initialMargin: nonNegativeDecimalStringSchema,
  stopPathLoss: nonNegativeDecimalStringSchema,
  targetNetReward: nonNegativeDecimalStringSchema,
  entryLower: nonNegativeDecimalStringSchema,
  trigger: nonNegativeDecimalStringSchema,
  entryUpper: nonNegativeDecimalStringSchema,
  plannedEntry: nonNegativeDecimalStringSchema,
  stopLoss: nonNegativeDecimalStringSchema,
  target: nonNegativeDecimalStringSchema,
  expiresAt: utcIsoStringSchema,
  items: z.array(manualChecklistItemSchema).min(1),
  exceptionBranches: z.array(manualExceptionBranchSchema).min(1),
  blockingChecks: z.array(z.string()),
  checks: z.array(validationCheckSchema).min(1),
});

export const manualTradePlanSchema = z.object({
  planId: uuidSchema,
  poolId: uuidSchema,
  poolGeneration: z.number().int().nonnegative(),
  product: productKeySchema,
  strategyRef: versionRefSchema,
  candidate: priceCandidateSchema,
  refs: planningRefsSchema,
  materialHash: z.string().regex(/^[0-9a-f]{64}$/),
  orderOperation: orderOperationSchema,
  orderType: z.string().regex(/^[A-Z][A-Z_]{1,31}$/),
  timeInForce: z.string().regex(/^[A-Z][A-Z_]{1,15}$/).nullable(),
  quantityUnit: quantityUnitSchema,
  contractMultiplier: positiveDecimalStringSchema,
  quantity: nonNegativeDecimalStringSchema,
  notional: nonNegativeDecimalStringSchema,
  initialMargin: nonNegativeDecimalStringSchema,
  stopPathLoss: nonNegativeDecimalStringSchema,
  targetNetReward: nonNegativeDecimalStringSchema,
  netRewardRiskRatio: optionalNonNegativeDecimal,
  entryPrice: optionalNonNegativeDecimal,
  stopPrice: optionalNonNegativeDecimal,
  targetPrice: optionalNonNegativeDecimal,
  entryLower: nonNegativeDecimalStringSchema,
  trigger: nonNegativeDecimalStringSchema,
  entryUpper: nonNegativeDecimalStringSchema,
  stopExitQuantity: nonNegativeDecimalStringSchema,
  targetExitQuantity: nonNegativeDecimalStringSchema,
  quantityStep: nonNegativeDecimalStringSchema,
  priceTick: nonNegativeDecimalStringSchema,
  maxAdversePrice: optionalNonNegativeDecimal,
  calculationVersion: z.literal("manual_sizing_v1"),
  evaluatedAt: utcIsoStringSchema,
  expiresAt: utcIsoStringSchema,
});

export const planAdoptionSchema = z.object({
  planId: uuidSchema,
  planRef: artifactRefSchema,
  materialHash: z.string().regex(/^[0-9a-f]{64}$/),
  poolId: uuidSchema,
  poolGeneration: z.number().int().nonnegative(),
  interactionId: uuidSchema,
  runId: uuidSchema,
  revision: z.number().int().positive(),
  adoptedAt: utcIsoStringSchema,
});

export const planCommitmentSchema = z.object({
  commitmentId: uuidSchema,
  planId: uuidSchema,
  planRef: artifactRefSchema,
  poolId: uuidSchema,
  poolGeneration: z.number().int().nonnegative(),
  state: planCommitmentStateSchema,
  basis: reasonCodeSchema,
  createdAt: utcIsoStringSchema,
  updatedAt: utcIsoStringSchema,
  resolvedAt: nullableUtc,
  riskHold: z.boolean(),
});

// 受限完整计划视图：只有所属工作台可读取；readiness 由服务端按当前时刻/代次派生。
export const ManualPlanViewSchema = z.object({
  plan: manualTradePlanSchema,
  planRef: artifactRefSchema,
  checklist: manualChecklistSchema,
  checks: z.array(validationCheckSchema).min(1),
  adoption: planAdoptionSchema.nullable(),
  commitment: planCommitmentSchema.nullable(),
  readiness: planReadinessSchema,
  serverNow: utcIsoStringSchema,
  poolGeneration: z.number().int().nonnegative(),
  checkedAt: nullableUtc,
  expiresAt: utcIsoStringSchema,
});

export const feedbackDeviationSchema = z.object({
  field: z.string().regex(/^[a-z][a-z0-9_.]{0,63}$/),
  plannedValue: z.string().max(120).nullable(),
  actualValue: z.string().max(120).nullable(),
});

export const executionFeedbackSchema = z.object({
  requestId: uuidSchema,
  planRef: artifactRefSchema,
  expectedPoolGeneration: z.number().int().nonnegative(),
  executed: z.boolean().nullable(),
  entryQuantity: optionalPositiveDecimal,
  entryPrice: optionalPositiveDecimal,
  entryFee: optionalNonNegativeDecimal,
  exitQuantity: optionalPositiveDecimal,
  exitPrice: optionalPositiveDecimal,
  exitFee: optionalNonNegativeDecimal,
  fundingFee: optionalNonNegativeDecimal,
  otherFee: optionalNonNegativeDecimal,
  entryAt: nullableUtc,
  exitAt: nullableUtc,
  tradeRef: z.string().min(1).max(64).nullable(),
  deviations: z.array(feedbackDeviationSchema).max(16),
  sourceType: z.literal("user_reported"),
});

export const planningFeedbackReceiptSchema = z.object({
  requestId: uuidSchema,
  feedbackId: uuidSchema,
  planId: uuidSchema,
  planRef: artifactRefSchema,
  sourceType: z.literal("user_reported"),
  executed: z.boolean().nullable(),
  netProfit: optionalDecimal,
  partialFill: z.boolean(),
  remainingRiskRetained: z.boolean(),
  poolGeneration: z.number().int().nonnegative(),
  recordedAt: utcIsoStringSchema,
});

export const commitmentResolutionKindSchema = z.enum([
  "unexecuted_no_orders",
  "carried_by_declared_exposure",
  "closed_after_execution",
]);

export const commitmentResolutionSchema = z.object({
  requestId: uuidSchema,
  planRef: artifactRefSchema,
  expectedPoolGeneration: z.number().int().nonnegative(),
  kind: commitmentResolutionKindSchema,
  userStatement: z.string().trim().min(1).max(2_000),
  reportedUnexecuted: z.boolean().nullable(),
  reportedFullyClosed: z.boolean().nullable(),
  reportedNoOpenOrders: z.boolean().nullable(),
  checkedExchangeState: z.boolean().nullable(),
  newProfileRef: versionRefSchema.nullable(),
  executionFeedbackId: uuidSchema.nullable(),
  clarifiedFeedbackId: uuidSchema.nullable(),
  clarifiedFeedbackIds: z.array(uuidSchema),
  correctedFeedbackIds: z.array(uuidSchema),
});

export const planningCommitmentReceiptSchema = z.object({
  requestId: uuidSchema,
  planId: uuidSchema,
  commitmentId: uuidSchema,
  kind: commitmentResolutionKindSchema,
  state: planCommitmentStateSchema,
  poolGeneration: z.number().int().nonnegative(),
  remainingRisk: z.boolean(),
  recordedAt: utcIsoStringSchema,
});

export type CommitmentResolution = z.infer<typeof commitmentResolutionSchema>;
export type CommitmentResolutionInput = Omit<
  CommitmentResolution,
  "requestId" | "expectedPoolGeneration"
>;
export type CostAssumptionsDraft = z.infer<typeof costAssumptionsDraftSchema>;
export type ExecutionFeedback = z.infer<typeof executionFeedbackSchema>;
export type ExecutionFeedbackInput = Omit<
  ExecutionFeedback,
  "requestId" | "expectedPoolGeneration"
>;
export type ManualChecklist = z.infer<typeof manualChecklistSchema>;
export type ManualPlanView = z.infer<typeof ManualPlanViewSchema>;
export type ManualTradePlan = z.infer<typeof manualTradePlanSchema>;
export type MarginEvidenceDraft = z.infer<typeof marginEvidenceDraftSchema>;
export type PlanReadiness = z.infer<typeof planReadinessSchema>;
export type PlanningFeedbackReceipt = z.infer<
  typeof planningFeedbackReceiptSchema
>;
export type PlanningPool = z.infer<typeof planningPoolSchema>;
export type PlanningCommitmentReceipt = z.infer<
  typeof planningCommitmentReceiptSchema
>;
export type PlanningProfileInput = z.infer<typeof planningProfileInputSchema>;
export type PlanningProfileSnapshot = z.infer<
  typeof planningProfileSnapshotSchema
>;
export type PlanningRiskPolicy = z.infer<typeof planningRiskPolicySchema>;
export type PlanningRiskPolicyInput = z.infer<
  typeof planningRiskPolicyInputSchema
>;
export type ValidationCheck = z.infer<typeof validationCheckSchema>;
