// T15 Agent 工作台共享前端契约：版本/产物引用、产品键、命令元数据与驼峰分页。
// 该文件只描述服务端安全 DTO 的形状，不包含金额计算；金融值一律沿用 DecimalString。
// 其他新领域单向依赖本文件，避免 agent-run 与 manual-plan 相互导入运行时 Zod Schema。
import Decimal from "decimal.js";
import { z } from "zod";

import {
  paginationSchema,
  symbolSchema,
  uuidSchema,
} from "./primitives";

export type { Page } from "./primitives";

// 新 Agent DTO 对齐后端 DecimalText：整数最多 30 位、小数最多 18 位，并且绝对值
// 不超过 30 个 1；不能复用旧工作台“总位数 38”的规则，否则 21+18 位线格式会解码失败。
const AGENT_DECIMAL_PATTERN = /^-?(?:0|[1-9][0-9]{0,29})(?:\.[0-9]{1,18})?$/;
const MAX_AGENT_ABSOLUTE = new Decimal("1".repeat(30));

function withinAgentDecimalBounds(value: string): boolean {
  try {
    return new Decimal(value).abs().lessThanOrEqualTo(MAX_AGENT_ABSOLUTE);
  } catch {
    return false;
  }
}

export const agentDecimalStringSchema = z
  .string()
  .regex(
    AGENT_DECIMAL_PATTERN,
    "Expected an agent decimal string with at most 30 integer and 18 fraction digits",
  )
  .refine((value) => value !== "-0" && !/^-0\.0+$/.test(value), {
    message: "Negative zero is not canonical",
  })
  .refine(withinAgentDecimalBounds, {
    message: "Decimal exceeds the backend absolute value limit",
  });

export const agentPositiveDecimalStringSchema = agentDecimalStringSchema.refine(
  (value) => !value.startsWith("-") && !/^0(?:\.0+)?$/.test(value),
  { message: "Expected a value greater than zero" },
);

export const agentNonNegativeDecimalStringSchema =
  agentDecimalStringSchema.refine((value) => !value.startsWith("-"), {
    message: "Expected a non-negative decimal string",
  });

// 服务端 VersionRef/ArtifactRef 只允许 64 位小写十六进制指纹。
export const sha256Schema = z.string().regex(/^[0-9a-f]{64}$/);

export const versionRefSchema = z.object({
  versionId: uuidSchema,
  sha256: sha256Schema,
});

export const artifactRefSchema = z.object({
  artifactId: uuidSchema,
  sha256: sha256Schema,
});

export const productKeySchema = z.object({
  venue: z.literal("binance_usdm"),
  symbol: symbolSchema,
  settlement: z.literal("USDT"),
  kind: z.literal("linear_perpetual"),
});

export const commandMetaSchema = z.object({
  requestId: uuidSchema,
  expectedVersion: z.number().int().nonnegative(),
});

// 规划写入的公开命令仍使用 CommandMeta；HTTP 客户端把 expectedVersion 映射为
// 服务端 C3 的 expectedGeneration，避免在 UI 层复制两套“代次”概念。
export const planningRefsSchema = z.object({
  profile: versionRefSchema,
  policy: versionRefSchema,
  venueRules: versionRefSchema,
  costs: versionRefSchema,
  poolId: uuidSchema,
  poolGeneration: z.number().int().nonnegative(),
});

// 新 Agent API 的线协议已经是 camelCase pageSize；不能复用旧 page_size 解码器。
export const pageQuerySchema = paginationSchema;

export function agentPageSchema<T extends z.ZodType>(itemSchema: T) {
  return z.object({
    items: z.array(itemSchema),
    page: z.number().int().positive(),
    pageSize: z.number().int().min(1).max(100),
    total: z.number().int().nonnegative(),
  });
}

export type ArtifactRef = z.infer<typeof artifactRefSchema>;
export type CommandMeta = z.infer<typeof commandMetaSchema>;
export type PageQuery = z.infer<typeof pageQuerySchema>;
export type PlanningRefs = z.infer<typeof planningRefsSchema>;
export type ProductKey = z.infer<typeof productKeySchema>;
export type VersionRef = z.infer<typeof versionRefSchema>;
