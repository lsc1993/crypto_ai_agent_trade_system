// T15 研究知识前端契约：显式文本导入、不可变版本、状态与确定性检索命中。
// 正文与命中片段始终是不可信数据；前端只展示来源/版本/时间，不执行 Markdown 链接抓取。
import { z } from "zod";

import { utcIsoStringSchema, uuidSchema } from "./primitives";

const sha256 = z.string().regex(/^[0-9a-f]{64}$/);
const scopeSchema = z.string().regex(/^[a-z][a-z0-9_.-]{0,63}$/);

export const knowledgeAccessSchema = z.literal("workspace");
export const knowledgeStatusSchema = z.enum(["draft", "published"]);

const knowledgeContentSchema = z.object({
  title: z.string().trim().min(1).max(200),
  text: z.string().min(1),
  source: z.string().trim().min(1).max(500),
  scope: scopeSchema,
});

export const knowledgeImportInputSchema = knowledgeContentSchema.extend({
  documentId: uuidSchema.nullable().optional(),
  access: knowledgeAccessSchema.optional(),
  declaredPublishedAt: utcIsoStringSchema.nullable().optional(),
  requestId: uuidSchema,
});

export const knowledgeVersionSchema = knowledgeContentSchema.extend({
  ref: z.object({ versionId: uuidSchema, sha256 }),
  documentId: uuidSchema,
  access: knowledgeAccessSchema,
  textSha256: sha256,
  chunkCount: z.number().int().positive(),
  firstAvailableAt: utcIsoStringSchema,
  declaredPublishedAt: utcIsoStringSchema.nullable(),
  status: knowledgeStatusSchema,
  stateVersion: z.number().int().nonnegative(),
  publishedAt: utcIsoStringSchema.nullable(),
  archived: z.boolean(),
  archivedAt: utcIsoStringSchema.nullable(),
});

export const knowledgeQuerySchema = z.object({
  text: z.string().trim().min(1).max(2_000),
  scope: scopeSchema.nullable().optional(),
  asOf: utcIsoStringSchema.nullable().optional(),
  access: knowledgeAccessSchema.optional(),
});

export const knowledgeHitSchema = z.object({
  documentId: uuidSchema,
  versionRef: z.object({ versionId: uuidSchema, sha256 }),
  chunkId: uuidSchema,
  chunkIndex: z.number().int().nonnegative(),
  title: z.string().trim().min(1).max(200),
  text: z.string().min(1),
  source: z.string().trim().min(1).max(500),
  scope: scopeSchema,
  firstAvailableAt: utcIsoStringSchema,
  declaredPublishedAt: utcIsoStringSchema.nullable(),
  publishedAt: utcIsoStringSchema,
  chunkSha256: sha256,
  score: z.number().int().positive(),
});

export type KnowledgeHit = z.infer<typeof knowledgeHitSchema>;
export type KnowledgeImportInput = z.infer<typeof knowledgeImportInputSchema>;
export type KnowledgeQuery = z.infer<typeof knowledgeQuerySchema>;
export type KnowledgeStatus = z.infer<typeof knowledgeStatusSchema>;
export type KnowledgeVersion = z.infer<typeof knowledgeVersionSchema>;
