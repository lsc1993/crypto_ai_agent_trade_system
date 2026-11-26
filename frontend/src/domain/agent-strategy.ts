// T15 策略目录前端契约：不可变版本、可编辑草稿、组合组成与能力集合。
// 能力标记只表示目录已声明的实现范围；缺少 price_candidate/manual_planning 时页面必须
// 明确“未接入评估器/不能生成数值计划”，不能根据方法文本推断可用。
import { z } from "zod";

import { versionRefSchema } from "./agent-common";
import {
  symbolSchema,
  timeframeSchema,
  utcIsoStringSchema,
  uuidSchema,
} from "./primitives";

const decimalParametersSchema = z.record(z.string(), z.unknown());

export const strategyKindSchema = z.enum(["single", "composite"]);
export const strategyCapabilitySchema = z.enum([
  "research",
  "price_candidate",
  "manual_planning",
  "backtest",
  "paper",
]);

export const strategyComponentSchema = z.object({
  role: z.string().regex(/^[a-z][a-z0-9_]{0,63}$/),
  strategyRef: versionRefSchema,
  parameters: decimalParametersSchema,
});

const strategyContentSchema = z.object({
  strategyId: uuidSchema,
  name: z.string().trim().min(1).max(200),
  methodText: z.string().trim().min(1).max(20_000),
  kind: strategyKindSchema,
  components: z.array(strategyComponentSchema).max(32),
  compositionRules: z.string().trim().max(5_000).nullable(),
  parameterSchema: decimalParametersSchema,
  supportedSymbols: z.array(symbolSchema).min(1).max(50),
  supportedTimeframes: z.array(timeframeSchema).min(1).max(4),
  warmupCandles: z.number().int().min(0).max(10_000),
  evaluatorId: z.string().regex(/^[a-z][a-z0-9_]{2,63}$/),
  capabilities: z.array(strategyCapabilitySchema).min(1),
  riskNotes: z.string().trim().min(1).max(5_000),
});

export const strategyDraftSchema = strategyContentSchema.extend({
  draftId: uuidSchema,
  stateVersion: z.number().int().nonnegative(),
});

export const strategyDraftInputSchema = strategyContentSchema.extend({
  requestId: uuidSchema,
  draftId: uuidSchema,
});

export const strategyVersionSchema = strategyContentSchema.extend({
  ref: versionRefSchema,
  publishedAt: utcIsoStringSchema,
  stateVersion: z.number().int().positive(),
  archived: z.boolean(),
  archivedAt: utcIsoStringSchema.nullable(),
});

export type StrategyCapability = z.infer<typeof strategyCapabilitySchema>;
export type StrategyComponent = z.infer<typeof strategyComponentSchema>;
export type StrategyDraft = z.infer<typeof strategyDraftSchema>;
export type StrategyDraftInput = z.infer<typeof strategyDraftInputSchema>;
export type StrategyKind = z.infer<typeof strategyKindSchema>;
export type StrategyVersion = z.infer<typeof strategyVersionSchema>;
