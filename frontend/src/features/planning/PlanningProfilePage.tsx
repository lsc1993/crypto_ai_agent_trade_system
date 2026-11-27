// T15 本地规划资料页面：受限资金/风险资料、风险政策与候选绑定保证金证据录入。
// 未知值保持空字符串并在提交时转为 null；页面不提供 0/百分比/杠杆默认值，也不把财务值
// 写入聊天、URL、localStorage 或前端日志。保存只通过 WorkbenchApi 写入本地规划域。
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useWorkbenchApi } from "../../app/providers";
import { PageState } from "../../components/common/PageState";
import type { ProductKey } from "../../domain/agent-common";
import {
  agentNonNegativeDecimalStringSchema,
  agentPositiveDecimalStringSchema,
} from "../../domain/agent-common";
import {
  costAssumptionsDraftSchema,
  marginEvidenceDraftSchema,
  planningProfileInputSchema,
  planningRiskPolicyInputSchema,
  type PlanningProfileInput,
  type PlanningProfileSnapshot,
  type PlanningPool,
  type PlanningRiskPolicy,
  type PlanningRiskPolicyInput,
} from "../../domain/manual-plan";
import { WorkbenchHttpError } from "../../shared/api/http-transport";
import type { WorkbenchApi } from "../../shared/api/workbench-api";

interface ProfileFormValues {
  planningCapital: string;
  availableMargin: string;
  remainingSingleTradeRisk: string;
  remainingDailyLoss: string;
  remainingPortfolioRisk: string;
  existingPositionNotional: string;
  existingPositionMargin: string;
  existingPositionRisk: string;
  openOrderNotional: string;
  openOrderMargin: string;
  openOrderRisk: string;
  dailyRiskAsOf: string;
  cooldownStatus: "" | "none" | "active";
  cooldownUntil: string;
  circuitBreakerActive: "" | "true" | "false";
  leverage: string;
  marginMode: "" | "isolated";
  positionMode: "" | "one_way";
  entryFeeRate: string;
  stopExitFeeRate: string;
  targetExitFeeRate: string;
  slippageRate: string;
  spreadRate: string;
  holdingCostRate: string;
  slippageUpperBound: string;
  spreadUpperBound: string;
  holdingCostUpperBound: string;
  costsSource: string;
  costsValidUntil: string;
  applicableNotional: string;
  applicableEntryPrice: string;
  applicableQuantity: string;
  applicableProductSymbol: string;
  applicableDirection: "" | "long" | "short";
  maintenanceMarginRate: string;
  maintenanceMarginAmount: string;
  requiredMargin: string;
  liquidationPriceReference: string;
  triggerPriceBasis: "" | "mark_price" | "last_price";
  marginSource: string;
  marginValidUntil: string;
}

interface PolicyFormValues {
  maxRiskPerTrade: string;
  maxNotional: string;
  maxQuantity: string;
  maxLeverage: string;
  minRewardRiskRatio: string;
  maxDailyLoss: string;
  maxPortfolioRisk: string;
}

const emptyProfileForm: ProfileFormValues = {
  planningCapital: "",
  availableMargin: "",
  remainingSingleTradeRisk: "",
  remainingDailyLoss: "",
  remainingPortfolioRisk: "",
  existingPositionNotional: "",
  existingPositionMargin: "",
  existingPositionRisk: "",
  openOrderNotional: "",
  openOrderMargin: "",
  openOrderRisk: "",
  dailyRiskAsOf: "",
  cooldownStatus: "",
  cooldownUntil: "",
  circuitBreakerActive: "",
  leverage: "",
  marginMode: "",
  positionMode: "",
  entryFeeRate: "",
  stopExitFeeRate: "",
  targetExitFeeRate: "",
  slippageRate: "",
  spreadRate: "",
  holdingCostRate: "",
  slippageUpperBound: "",
  spreadUpperBound: "",
  holdingCostUpperBound: "",
  costsSource: "",
  costsValidUntil: "",
  applicableNotional: "",
  applicableEntryPrice: "",
  applicableQuantity: "",
  applicableProductSymbol: "",
  applicableDirection: "",
  maintenanceMarginRate: "",
  maintenanceMarginAmount: "",
  requiredMargin: "",
  liquidationPriceReference: "",
  triggerPriceBasis: "",
  marginSource: "",
  marginValidUntil: "",
};

const emptyPolicyForm: PolicyFormValues = {
  maxRiskPerTrade: "",
  maxNotional: "",
  maxQuantity: "",
  maxLeverage: "",
  minRewardRiskRatio: "",
  maxDailyLoss: "",
  maxPortfolioRisk: "",
};

const profileDecimalFields: ReadonlyArray<{
  key: keyof ProfileFormValues;
  label: string;
  positive?: boolean;
}> = [
  { key: "planningCapital", label: "规划资金（USDT）", positive: true },
  { key: "availableMargin", label: "可用保证金（USDT）" },
  { key: "remainingSingleTradeRisk", label: "剩余单笔风险（USDT）" },
  { key: "remainingDailyLoss", label: "当日剩余亏损额度（USDT）" },
  { key: "remainingPortfolioRisk", label: "剩余组合风险（USDT）" },
  { key: "existingPositionNotional", label: "已有仓位名义额（USDT）" },
  { key: "existingPositionMargin", label: "已有仓位保证金（USDT）" },
  { key: "existingPositionRisk", label: "已有仓位风险（USDT）" },
  { key: "openOrderNotional", label: "已有挂单名义额（USDT）" },
  { key: "openOrderMargin", label: "已有挂单保证金（USDT）" },
  { key: "openOrderRisk", label: "已有挂单风险（USDT）" },
  { key: "leverage", label: "声明杠杆", positive: true },
];

const costFields: ReadonlyArray<{
  key: keyof ProfileFormValues;
  label: string;
}> = [
  { key: "entryFeeRate", label: "入场费率" },
  { key: "stopExitFeeRate", label: "止损退出费率" },
  { key: "targetExitFeeRate", label: "目标退出费率" },
  { key: "slippageRate", label: "滑点情景" },
  { key: "spreadRate", label: "价差情景" },
  { key: "holdingCostRate", label: "持有成本情景" },
  { key: "slippageUpperBound", label: "滑点上界" },
  { key: "spreadUpperBound", label: "价差上界" },
  { key: "holdingCostUpperBound", label: "持有成本上界" },
];

const policyFields: ReadonlyArray<{
  key: keyof PolicyFormValues;
  label: string;
  positive?: boolean;
}> = [
  { key: "maxRiskPerTrade", label: "单笔最大风险（USDT）", positive: true },
  { key: "maxNotional", label: "最大名义额（USDT）", positive: true },
  { key: "maxQuantity", label: "最大数量", positive: true },
  { key: "maxLeverage", label: "最大杠杆", positive: true },
  { key: "minRewardRiskRatio", label: "最小净盈亏比", positive: true },
  { key: "maxDailyLoss", label: "最大日损（USDT）" },
  { key: "maxPortfolioRisk", label: "最大组合风险（USDT）" },
];

function profileFormFromSnapshot(
  profile: PlanningProfileSnapshot | null,
): ProfileFormValues {
  if (profile === null) {
    return { ...emptyProfileForm };
  }
  const evidence = profile.marginEvidence;
  return {
    ...emptyProfileForm,
    planningCapital: profile.planningCapital ?? "",
    availableMargin: profile.availableMargin ?? "",
    remainingSingleTradeRisk: profile.remainingSingleTradeRisk ?? "",
    remainingDailyLoss: profile.remainingDailyLoss ?? "",
    remainingPortfolioRisk: profile.remainingPortfolioRisk ?? "",
    existingPositionNotional: profile.existingPositionNotional ?? "",
    existingPositionMargin: profile.existingPositionMargin ?? "",
    existingPositionRisk: profile.existingPositionRisk ?? "",
    openOrderNotional: profile.openOrderNotional ?? "",
    openOrderMargin: profile.openOrderMargin ?? "",
    openOrderRisk: profile.openOrderRisk ?? "",
    dailyRiskAsOf: profile.dailyRiskAsOf ?? "",
    cooldownStatus: profile.cooldownStatus ?? "",
    cooldownUntil: toLocalDateTime(profile.cooldownUntil),
    circuitBreakerActive:
      profile.circuitBreakerActive === null
        ? ""
        : profile.circuitBreakerActive
          ? "true"
          : "false",
    leverage: profile.leverage ?? "",
    marginMode: profile.marginMode === "isolated" ? "isolated" : "",
    positionMode: profile.positionMode === "one_way" ? "one_way" : "",
    applicableProductSymbol: evidence?.applicableProduct?.symbol ?? "",
    applicableEntryPrice: evidence?.applicableEntryPrice ?? "",
    applicableQuantity: evidence?.applicableQuantity ?? "",
    applicableDirection: evidence?.applicableDirection ?? "",
    maintenanceMarginRate: evidence?.maintenanceMarginRate ?? "",
    maintenanceMarginAmount: evidence?.maintenanceMarginAmount ?? "",
    requiredMargin: evidence?.requiredMargin ?? "",
    liquidationPriceReference: evidence?.liquidationPriceReference ?? "",
    triggerPriceBasis: evidence?.triggerPriceBasis ?? "",
    marginSource: evidence?.source ?? "",
    marginValidUntil: toLocalDateTime(evidence?.validUntil ?? null),
    applicableNotional: evidence?.applicableNotional ?? "",
  };
}

function policyFormFromSnapshot(
  policy: PlanningRiskPolicy | null,
): PolicyFormValues {
  if (policy === null) {
    return { ...emptyPolicyForm };
  }
  return {
    maxRiskPerTrade: policy.maxRiskPerTrade ?? "",
    maxNotional: policy.maxNotional ?? "",
    maxQuantity: policy.maxQuantity ?? "",
    maxLeverage: policy.maxLeverage ?? "",
    minRewardRiskRatio: policy.minRewardRiskRatio ?? "",
    maxDailyLoss: policy.maxDailyLoss ?? "",
    maxPortfolioRisk: policy.maxPortfolioRisk ?? "",
  };
}

function parseOptionalDecimal(
  value: string,
  label: string,
  positive = false,
): string | null {
  const trimmed = value.trim();
  if (trimmed === "") {
    return null;
  }
  const parsed = (positive
    ? agentPositiveDecimalStringSchema
    : agentNonNegativeDecimalStringSchema
  ).safeParse(trimmed);
  if (!parsed.success) {
    throw new Error(`${label} 必须是规范的${positive ? "正" : "非负"}十进制字符串。`);
  }
  return trimmed;
}

function parseRequiredDecimal(
  value: string,
  label: string,
  positive = false,
): string {
  const parsed = parseOptionalDecimal(value, label, positive);
  if (parsed === null) {
    throw new Error(`${label} 是必填字段。`);
  }
  return parsed;
}

function parseOptionalBoolean(
  value: string,
  label: string,
): boolean | null {
  if (value === "") {
    return null;
  }
  if (value === "true") {
    return true;
  }
  if (value === "false") {
    return false;
  }
  throw new Error(`${label} 只能是未声明、是或否。`);
}

function toUtcDateTime(value: string, label: string): string | null {
  if (value === "") {
    return null;
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    throw new Error(`${label} 不是有效时间。`);
  }
  return parsed.toISOString();
}

function toLocalDateTime(value: string | null): string {
  if (value === null) {
    return "";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

// 未编辑的时间直接复用原始 UTC 字符串，避免 datetime-local 只能到秒/浏览器精度时
// 把冷却截止或保证金有效期提前；只有用户实际改动才重新解析。
function resolveUtcDateTime(
  value: string,
  original: string | null,
  label: string,
): string | null {
  if (value === "") {
    return null;
  }
  if (original !== null && value === toLocalDateTime(original)) {
    return original;
  }
  return toUtcDateTime(value, label);
}

function productForSymbol(
  products: readonly ProductKey[],
  symbol: string,
): ProductKey {
  const product = products.find((candidate) => candidate.symbol === symbol);
  if (product === undefined) {
    throw new Error("请选择已支持的规划产品。");
  }
  return product;
}

function hasAnyValue(
  values: ProfileFormValues,
  keys: ReadonlyArray<keyof ProfileFormValues>,
): boolean {
  return keys.some((key) => values[key].trim() !== "");
}

const costFieldKeys = costFields.map((field) => field.key);

function buildMarginEvidence(
  values: ProfileFormValues,
  products: readonly ProductKey[],
  originalValidUntil: string | null,
) {
  const marginKeys: Array<keyof ProfileFormValues> = [
    "applicableNotional",
    "applicableEntryPrice",
    "applicableQuantity",
    "maintenanceMarginRate",
    "maintenanceMarginAmount",
    "requiredMargin",
    "liquidationPriceReference",
    "marginSource",
    "marginValidUntil",
  ];
  if (!hasAnyValue(values, marginKeys)) {
    return null;
  }
  if (values.marginMode === "") {
    throw new Error("保证金证据需要先声明逐仓保证金模式。");
  }
  const requiredMargin = parseRequiredDecimal(
    values.requiredMargin,
    "所需保证金（USDT）",
  );
  const source = values.marginSource.trim();
  const validUntil = resolveUtcDateTime(
    values.marginValidUntil,
    originalValidUntil,
    "保证金资料有效期",
  );
  if (source === "" || validUntil === null) {
    throw new Error("保证金证据必须填写来源和有效期。");
  }
  return marginEvidenceDraftSchema.parse({
    marginMode: values.marginMode,
    leverage: parseRequiredDecimal(values.leverage, "声明杠杆", true),
    applicableNotional: parseRequiredDecimal(
      values.applicableNotional,
      "适用名义额（USDT）",
      true,
    ),
    applicableEntryPrice: parseOptionalDecimal(
      values.applicableEntryPrice,
      "适用入场价（USDT）",
      true,
    ),
    applicableQuantity: parseOptionalDecimal(
      values.applicableQuantity,
      "适用数量",
      true,
    ),
    applicableProduct:
      values.applicableProductSymbol === ""
        ? null
        : productForSymbol(products, values.applicableProductSymbol),
    applicableDirection:
      values.applicableDirection === "" ? null : values.applicableDirection,
    maintenanceMarginRate: parseOptionalDecimal(
      values.maintenanceMarginRate,
      "维持保证金率",
    ),
    maintenanceMarginAmount: parseOptionalDecimal(
      values.maintenanceMarginAmount,
      "维持保证金额",
    ),
    requiredMargin,
    liquidationPriceReference: parseOptionalDecimal(
      values.liquidationPriceReference,
      "强平参考价",
      true,
    ),
    triggerPriceBasis:
      values.triggerPriceBasis === "" ? null : values.triggerPriceBasis,
    source,
    validUntil,
  });
}

function buildCosts(values: ProfileFormValues) {
  if (!hasAnyValue(values, [...costFieldKeys, "costsSource", "costsValidUntil"])) {
    return null;
  }
  const source = values.costsSource.trim();
  const validUntil = toUtcDateTime(values.costsValidUntil, "成本资料有效期");
  if (source === "" || validUntil === null) {
    throw new Error("成本假设必须填写来源和有效期。");
  }
  return costAssumptionsDraftSchema.parse({
    entryFeeRate: parseRequiredDecimal(values.entryFeeRate, "入场费率"),
    stopExitFeeRate: parseRequiredDecimal(values.stopExitFeeRate, "止损退出费率"),
    targetExitFeeRate: parseRequiredDecimal(values.targetExitFeeRate, "目标退出费率"),
    slippageRate: parseRequiredDecimal(values.slippageRate, "滑点情景"),
    spreadRate: parseRequiredDecimal(values.spreadRate, "价差情景"),
    holdingCostRate: parseRequiredDecimal(values.holdingCostRate, "持有成本情景"),
    slippageUpperBound: parseRequiredDecimal(values.slippageUpperBound, "滑点上界"),
    spreadUpperBound: parseRequiredDecimal(values.spreadUpperBound, "价差上界"),
    holdingCostUpperBound: parseRequiredDecimal(
      values.holdingCostUpperBound,
      "持有成本上界",
    ),
    source,
    validUntil,
  });
}

function buildProfileInput(
  values: ProfileFormValues,
  products: readonly ProductKey[],
  symbol: string,
  initial: PlanningProfileSnapshot | null,
): PlanningProfileInput {
  if (values.cooldownStatus !== "active" && values.cooldownUntil !== "") {
    throw new Error("只有存在冷却时才能填写冷却截止时间。");
  }
  const cooldownUntil =
    values.cooldownStatus === "active"
      ? resolveUtcDateTime(
          values.cooldownUntil,
          initial?.cooldownUntil ?? null,
          "冷却截止时间",
        )
      : null;
  if (values.cooldownStatus === "active" && cooldownUntil === null) {
    throw new Error("存在冷却时必须填写冷却截止时间。");
  }
  const dailyRiskAsOf =
    values.dailyRiskAsOf.trim() === "" ? null : values.dailyRiskAsOf.trim();
  if (dailyRiskAsOf !== null && !/^\d{4}-\d{2}-\d{2}$/.test(dailyRiskAsOf)) {
    throw new Error("当日损益资料日期必须是 YYYY-MM-DD。");
  }
  return planningProfileInputSchema.parse({
    product: productForSymbol(products, symbol),
    planningCapital: parseOptionalDecimal(
      values.planningCapital,
      "规划资金（USDT）",
      true,
    ),
    availableMargin: parseOptionalDecimal(
      values.availableMargin,
      "可用保证金（USDT）",
    ),
    remainingSingleTradeRisk: parseOptionalDecimal(
      values.remainingSingleTradeRisk,
      "剩余单笔风险（USDT）",
    ),
    remainingDailyLoss: parseOptionalDecimal(
      values.remainingDailyLoss,
      "当日剩余亏损额度（USDT）",
    ),
    remainingPortfolioRisk: parseOptionalDecimal(
      values.remainingPortfolioRisk,
      "剩余组合风险（USDT）",
    ),
    existingPositionNotional: parseOptionalDecimal(
      values.existingPositionNotional,
      "已有仓位名义额（USDT）",
    ),
    existingPositionMargin: parseOptionalDecimal(
      values.existingPositionMargin,
      "已有仓位保证金（USDT）",
    ),
    existingPositionRisk: parseOptionalDecimal(
      values.existingPositionRisk,
      "已有仓位风险（USDT）",
    ),
    openOrderNotional: parseOptionalDecimal(
      values.openOrderNotional,
      "已有挂单名义额（USDT）",
    ),
    openOrderMargin: parseOptionalDecimal(
      values.openOrderMargin,
      "已有挂单保证金（USDT）",
    ),
    openOrderRisk: parseOptionalDecimal(
      values.openOrderRisk,
      "已有挂单风险（USDT）",
    ),
    dailyRiskAsOf,
    cooldownStatus:
      values.cooldownStatus === "" ? null : values.cooldownStatus,
    cooldownUntil,
    circuitBreakerActive: parseOptionalBoolean(
      values.circuitBreakerActive,
      "熔断状态",
    ),
    leverage: parseOptionalDecimal(values.leverage, "声明杠杆", true),
    marginMode: values.marginMode === "" ? null : values.marginMode,
    positionMode: values.positionMode === "" ? null : values.positionMode,
    marginEvidence: buildMarginEvidence(
      values,
      products,
      initial?.marginEvidence?.validUntil ?? null,
    ),
    costs: buildCosts(values),
  });
}

function buildPolicyInput(values: PolicyFormValues): PlanningRiskPolicyInput {
  return planningRiskPolicyInputSchema.parse({
    maxRiskPerTrade: parseOptionalDecimal(
      values.maxRiskPerTrade,
      "单笔最大风险（USDT）",
      true,
    ),
    maxNotional: parseOptionalDecimal(
      values.maxNotional,
      "最大名义额（USDT）",
      true,
    ),
    maxQuantity: parseOptionalDecimal(values.maxQuantity, "最大数量", true),
    maxLeverage: parseOptionalDecimal(values.maxLeverage, "最大杠杆", true),
    minRewardRiskRatio: parseOptionalDecimal(
      values.minRewardRiskRatio,
      "最小净盈亏比",
      true,
    ),
    maxDailyLoss: parseOptionalDecimal(
      values.maxDailyLoss,
      "最大日损（USDT）",
    ),
    maxPortfolioRisk: parseOptionalDecimal(
      values.maxPortfolioRisk,
      "最大组合风险（USDT）",
    ),
    stopLossRequired: true,
    enforceCooldown: true,
    enforceCircuitBreaker: true,
  });
}

function displayValue(value: string | null): string {
  return value ?? "未知";
}

function safeErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof WorkbenchHttpError && error.message.trim()) {
    return error.message;
  }
  if (error instanceof Error && error.message.trim()) {
    return error.message;
  }
  return fallback;
}

function isPlanningGenerationConflict(error: unknown): boolean {
  return (
    error instanceof WorkbenchHttpError &&
    error.code === "planning_generation_conflict"
  );
}

function isLegacySnapshotError(error: unknown): boolean {
  return (
    error instanceof WorkbenchHttpError &&
    error.code === "planning_legacy_snapshot"
  );
}

interface PlanningBaseline {
  pool: PlanningPool;
  profile: PlanningProfileSnapshot | null;
  policy: PlanningRiskPolicy | null;
  profileLegacy: boolean;
  policyLegacy: boolean;
}

// 资料、政策与资金池不能由三个独立查询推断同代次。先读 pool，再顺序读取
// profile/policy，最后再读 pool；前后代次一致才把这一组作为编辑基线。
// 若资料/政策是旧版不可变快照，保留原记录并标记 legacy，页面允许创建新版本。
async function readPlanningBaseline(
  api: WorkbenchApi,
): Promise<PlanningBaseline> {
  for (let attempt = 0; attempt < 3; attempt += 1) {
    const before = await api.getPlanningPool();
    const [profileResult, policyResult] = await Promise.all([
      readProfileBaseline(api),
      readPolicyBaseline(api),
    ]);
    const after = await api.getPlanningPool();
    if (before.generation === after.generation) {
      return {
        pool: after,
        profile: profileResult.value,
        policy: policyResult.value,
        profileLegacy: profileResult.legacy,
        policyLegacy: policyResult.legacy,
      };
    }
  }
  throw new WorkbenchHttpError(
    409,
    "planning_baseline_conflict",
    "资金池在读取期间发生变化，请重试",
  );
}

async function readProfileBaseline(api: WorkbenchApi): Promise<{
  value: PlanningProfileSnapshot | null;
  legacy: boolean;
}> {
  try {
    return { value: await api.getPlanningProfile(), legacy: false };
  } catch (error) {
    if (isLegacySnapshotError(error)) {
      return { value: null, legacy: true };
    }
    throw error;
  }
}

async function readPolicyBaseline(api: WorkbenchApi): Promise<{
  value: PlanningRiskPolicy | null;
  legacy: boolean;
}> {
  try {
    return { value: await api.getPlanningRiskPolicy(), legacy: false };
  } catch (error) {
    if (isLegacySnapshotError(error)) {
      return { value: null, legacy: true };
    }
    throw error;
  }
}

export function PlanningProfilePage() {
  const api = useWorkbenchApi();
  const queryClient = useQueryClient();
  const capabilitiesQuery = useQuery({
    queryKey: ["agent-capabilities"],
    queryFn: () => api.getAgentCapabilities(),
  });
  const baselineQuery = useQuery({
    queryKey: ["agent-planning-baseline"],
    queryFn: () => readPlanningBaseline(api),
  });
  const products = capabilitiesQuery.data?.planningProducts ?? [];
  const baseline = baselineQuery.data;
  const profile = baseline?.profile ?? null;
  const policy = baseline?.policy ?? null;
  const profileLegacy = baseline?.profileLegacy ?? false;
  const policyLegacy = baseline?.policyLegacy ?? false;
  // 写入代次必须取与 profile/policy 同一轮稳定读取的权威池代次；
  // 规则刷新或资料写入会推进 pool，409 后整组基线重读。
  const generation = baseline?.pool.generation ?? 0;
  const productKey = products.map((product) => product.symbol).join(",");
  const profileFormKey = `${profile?.ref.versionId ?? (profileLegacy ? "legacy" : "new")}:${productKey}`;
  const policyFormKey =
    policy?.ref.versionId ?? (policyLegacy ? "legacy" : "new");
  const mockDemo =
    capabilitiesQuery.data?.unavailableReasons.includes("mock_demo_only") ??
    false;
  // 基线读取代次稳定后按钮才可用；legacy 是已确认的历史快照，不是读取失败，
  // 允许用户创建新版本，但不得读取/重放旧十进制正文。
  const readBlocked =
    baselineQuery.isPending ||
    baselineQuery.isFetching ||
    baselineQuery.isError;

  const invalidatePlanning = () => {
    void queryClient.invalidateQueries({
      queryKey: ["agent-planning-baseline"],
    });
  };
  const handleSaveError = (error: unknown) => {
    // 409 表示权威代次或当前快照已变化；重新读取后再由用户确认保存。
    // 页面不会用旧代次自动重放已经到达业务层的写入。
    if (isPlanningGenerationConflict(error)) {
      invalidatePlanning();
    }
  };

  const saveProfile = useMutation({
    mutationFn: (input: PlanningProfileInput) =>
      api.createPlanningProfile({
        ...input,
        requestId: crypto.randomUUID(),
        expectedVersion: generation,
      }),
    onSuccess: invalidatePlanning,
    onError: handleSaveError,
  });
  const savePolicy = useMutation({
    mutationFn: (input: PlanningRiskPolicyInput) =>
      api.createPlanningRiskPolicy({
        ...input,
        requestId: crypto.randomUUID(),
        expectedVersion: generation,
      }),
    onSuccess: invalidatePlanning,
    onError: handleSaveError,
  });

  return (
    <section className="agent-page">
      <header className="agent-page__heading">
        <div>
          <p className="route-page__kicker">LOCAL PLANNING INPUTS</p>
          <h1>本地规划资料</h1>
          <p>
            这些结构化资料只用于本地确定性数量、费用、保证金与风险检查，不会自动进入聊天、
            模型上下文、RAG 或公开事件。未知值保持未声明，不会按 0 计算。
          </p>
        </div>
      </header>
      {mockDemo ? (
        <p className="agent-demo-note" role="note">
          Mock 演示数据：表单写入仅保存在前端内存，未连接真实后端或数据库。
        </p>
      ) : null}
      {baselineQuery.isSuccess ? (
        <p className="agent-card__meta">
          当前资金池代次：{baseline?.pool.generation ?? 0}
        </p>
      ) : null}

      {capabilitiesQuery.isPending ? <PageState state="loading" /> : null}
      {capabilitiesQuery.isError ? (
        <PageState
          state="error"
          message="无法读取 Agent 能力，请确认本地会话与后端装配可用。"
        />
      ) : null}
      {baselineQuery.isError ? (
        <p className="inline-error" role="alert">
          {safeErrorMessage(
            baselineQuery.error,
            "无法读取规划编辑基线；为防止用旧代次覆盖，资料与政策保存已禁用。",
          )}
        </p>
      ) : null}
      {profileLegacy ? (
        <p className="agent-demo-note" role="alert">
          当前规划资料是旧版不可变快照，原记录和指纹保留，但无法按新规范解码；
          保存将创建新版本，请重新填写资料。
        </p>
      ) : null}
      {policyLegacy ? (
        <p className="agent-demo-note" role="alert">
          当前风险政策是旧版不可变快照，原记录和指纹保留，但无法按新规范解码；
          保存将创建新政策版本，请重新填写政策。
        </p>
      ) : null}
      {capabilitiesQuery.isSuccess && products.length === 0 ? (
        <PageState
          state="unavailable"
          message="手动规划未启用；不会显示默认资金、风险百分比或伪造资料。"
        />
      ) : null}

      {baselineQuery.isSuccess && profile !== null ? (
        <section className="agent-panel" aria-label="当前规划资料">
          <h2>当前规划资料</h2>
          <dl className="agent-summary-list">
            <div>
              <dt>规划资金（USDT）</dt>
              <dd>{displayValue(profile.planningCapital)}</dd>
            </div>
            <div>
              <dt>可用保证金（USDT）</dt>
              <dd>{displayValue(profile.availableMargin)}</dd>
            </div>
            <div>
              <dt>当日剩余亏损额度（USDT）</dt>
              <dd>{displayValue(profile.remainingDailyLoss)}</dd>
            </div>
            <div>
              <dt>声明杠杆</dt>
              <dd>{displayValue(profile.leverage)}</dd>
            </div>
            <div>
              <dt>保证金模式</dt>
              <dd>{displayValue(profile.marginMode)}</dd>
            </div>
            <div>
              <dt>持仓模式</dt>
              <dd>{displayValue(profile.positionMode)}</dd>
            </div>
            <div>
              <dt>冷却状态</dt>
              <dd>{displayValue(profile.cooldownStatus)}</dd>
            </div>
            <div>
              <dt>熔断状态</dt>
              <dd>
                {profile.circuitBreakerActive === null
                  ? "未知"
                  : profile.circuitBreakerActive
                    ? "生效"
                    : "未生效"}
              </dd>
            </div>
          </dl>
          <p className="agent-card__meta">
            资料 {profile.ref.versionId.slice(0, 8)}… · 代次{" "}
            {profile.poolGeneration} · 声明 {profile.declaredAt} · 有效至{" "}
            {profile.expiresAt}
          </p>
        </section>
      ) : null}

      {capabilitiesQuery.isSuccess && products.length > 0 ? (
        <div className="agent-two-column">
          <section className="agent-panel" aria-label="规划资料表单">
            <h2>资金与风险资料</h2>
            {baselineQuery.isSuccess &&
            profile === null &&
            !profileLegacy ? (
              <p className="agent-empty-note">
                尚未录入本地规划资料；未知值保持未声明，不会按 0 计算。
              </p>
            ) : null}
            <ProfileForm
              key={profileFormKey}
              initial={profile}
              products={products}
              pending={saveProfile.isPending}
              disabled={readBlocked}
              onSubmit={(input) => saveProfile.mutate(input)}
            />
            {saveProfile.isSuccess ? (
              <p className="agent-success-note" role="status">
                规划资料已保存。
              </p>
            ) : null}
            {saveProfile.isError ? (
              <p className="inline-error" role="alert">
                {safeErrorMessage(
                  saveProfile.error,
                  "保存规划资料失败；请检查字段或刷新资金池代次后重试。",
                )}
              </p>
            ) : null}
          </section>

          <section className="agent-panel" aria-label="风险政策表单">
            <h2>风险政策</h2>
            <p className="agent-card__meta">
              首期手动规划强制止损、冷却和熔断；政策不会修改现有模拟盘配置。
            </p>
            <PolicyForm
              key={policyFormKey}
              initial={policy}
              pending={savePolicy.isPending}
              disabled={readBlocked}
              onSubmit={(input) => savePolicy.mutate(input)}
            />
            {savePolicy.isSuccess ? (
              <p className="agent-success-note" role="status">
                风险政策已保存。
              </p>
            ) : null}
            {savePolicy.isError ? (
              <p className="inline-error" role="alert">
                {safeErrorMessage(
                  savePolicy.error,
                  "保存风险政策失败；请检查字段或刷新资金池代次后重试。",
                )}
              </p>
            ) : null}
          </section>
        </div>
      ) : null}
    </section>
  );
}

interface ProfileFormProps {
  initial: PlanningProfileSnapshot | null;
  products: readonly ProductKey[];
  pending: boolean;
  disabled: boolean;
  onSubmit: (input: PlanningProfileInput) => void;
}

function ProfileForm({
  initial,
  products,
  pending,
  disabled,
  onSubmit,
}: ProfileFormProps) {
  const [values, setValues] = useState<ProfileFormValues>(() =>
    profileFormFromSnapshot(initial),
  );
  const [symbol, setSymbol] = useState(
    initial?.product.symbol ?? products[0]?.symbol ?? "",
  );
  const [error, setError] = useState<string | null>(null);
  const update = (key: keyof ProfileFormValues, value: string) => {
    setValues((current) => ({ ...current, [key]: value }));
  };

  return (
    <form
      className="agent-form"
      onSubmit={(event) => {
        event.preventDefault();
        try {
          setError(null);
          const input = buildProfileInput(values, products, symbol, initial);
          if (initial?.costsRef != null && input.costs === null) {
            throw new Error(
              "当前资料已有成本版本；本接口不返回成本正文，保存新资料前请重新填写成本假设。",
            );
          }
          onSubmit(input);
        } catch (submitError) {
          setError(
            submitError instanceof Error
              ? submitError.message
              : "规划资料字段格式不正确。",
          );
        }
      }}
    >
      <div className="agent-form-grid">
        <label>
          规划产品
          <select
            value={symbol}
            onChange={(event) => setSymbol(event.target.value)}
          >
            {products.map((product) => (
              <option key={product.symbol} value={product.symbol}>
                {product.symbol} · {product.kind}
              </option>
            ))}
          </select>
        </label>
        {profileDecimalFields.map((field) => (
          <label key={field.key}>
            {field.label}
            <input
              inputMode="decimal"
              value={String(values[field.key])}
              onChange={(event) => update(field.key, event.target.value)}
            />
          </label>
        ))}
        <label>
          当日损益资料日期（UTC 日期）
          <input
            type="date"
            value={values.dailyRiskAsOf}
            onChange={(event) => update("dailyRiskAsOf", event.target.value)}
          />
        </label>
        <label>
          冷却状态
          <select
            value={values.cooldownStatus}
            onChange={(event) =>
              update("cooldownStatus", event.target.value)
            }
          >
            <option value="">未声明</option>
            <option value="none">无冷却</option>
            <option value="active">冷却中</option>
          </select>
        </label>
        <label>
          冷却截止时间
          <input
            type="datetime-local" step="1"
            value={values.cooldownUntil}
            onChange={(event) => update("cooldownUntil", event.target.value)}
          />
        </label>
        <label>
          熔断状态
          <select
            value={values.circuitBreakerActive}
            onChange={(event) =>
              update("circuitBreakerActive", event.target.value)
            }
          >
            <option value="">未声明</option>
            <option value="false">未生效</option>
            <option value="true">生效</option>
          </select>
        </label>
        <label>
          保证金模式
          <select
            value={values.marginMode}
            onChange={(event) => update("marginMode", event.target.value)}
          >
            <option value="">未声明</option>
            <option value="isolated">逐仓（isolated）</option>
          </select>
        </label>
        <label>
          持仓模式
          <select
            value={values.positionMode}
            onChange={(event) => update("positionMode", event.target.value)}
          >
            <option value="">未声明</option>
            <option value="one_way">单向（one_way）</option>
          </select>
        </label>
      </div>

      <details className="agent-details">
        <summary>成本假设（可选）</summary>
        <p className="agent-card__meta">
          费率使用十进制小数而非百分数；未知成本不会按零处理。
        </p>
        <div className="agent-form-grid">
          {costFields.map((field) => (
            <label key={field.key}>
              {field.label}
              <input
                inputMode="decimal"
                value={String(values[field.key])}
                onChange={(event) => update(field.key, event.target.value)}
              />
            </label>
          ))}
          <label>
            成本资料来源
            <input
              value={values.costsSource}
              onChange={(event) => update("costsSource", event.target.value)}
            />
          </label>
          <label>
            成本资料有效至
            <input
              type="datetime-local" step="1"
              value={values.costsValidUntil}
              onChange={(event) => update("costsValidUntil", event.target.value)}
            />
          </label>
        </div>
      </details>

      <details className="agent-details">
        <summary>保证金证据（可选）</summary>
        <p className="agent-card__meta">
          必须与本次计划的入场价、数量、方向和产品一致；用户声明不等于交易所账户核实。
        </p>
        <div className="agent-form-grid">
          <label>
            适用名义额（USDT）
            <input
              inputMode="decimal"
              value={values.applicableNotional}
              onChange={(event) => update("applicableNotional", event.target.value)}
            />
          </label>
          <label>
            适用入场价（USDT）
            <input
              inputMode="decimal"
              value={values.applicableEntryPrice}
              onChange={(event) =>
                update("applicableEntryPrice", event.target.value)
              }
            />
          </label>
          <label>
            适用数量
            <input
              inputMode="decimal"
              value={values.applicableQuantity}
              onChange={(event) =>
                update("applicableQuantity", event.target.value)
              }
            />
          </label>
          <label>
            适用产品
            <select
              value={values.applicableProductSymbol}
              onChange={(event) =>
                update("applicableProductSymbol", event.target.value)
              }
            >
              <option value="">未声明</option>
              {products.map((product) => (
                <option key={product.symbol} value={product.symbol}>
                  {product.symbol}
                </option>
              ))}
            </select>
          </label>
          <label>
            适用方向
            <select
              value={values.applicableDirection}
              onChange={(event) =>
                update("applicableDirection", event.target.value)
              }
            >
              <option value="">未声明</option>
              <option value="long">多头</option>
              <option value="short">空头</option>
            </select>
          </label>
          <label>
            维持保证金率
            <input
              inputMode="decimal"
              value={values.maintenanceMarginRate}
              onChange={(event) =>
                update("maintenanceMarginRate", event.target.value)
              }
            />
          </label>
          <label>
            维持保证金额（USDT）
            <input
              inputMode="decimal"
              value={values.maintenanceMarginAmount}
              onChange={(event) =>
                update("maintenanceMarginAmount", event.target.value)
              }
            />
          </label>
          <label>
            所需保证金（USDT）
            <input
              inputMode="decimal"
              value={values.requiredMargin}
              onChange={(event) => update("requiredMargin", event.target.value)}
            />
          </label>
          <label>
            强平参考价
            <input
              inputMode="decimal"
              value={values.liquidationPriceReference}
              onChange={(event) =>
                update("liquidationPriceReference", event.target.value)
              }
            />
          </label>
          <label>
            触发价基准
            <select
              value={values.triggerPriceBasis}
              onChange={(event) =>
                update("triggerPriceBasis", event.target.value)
              }
            >
              <option value="">未声明</option>
              <option value="mark_price">标记价格</option>
              <option value="last_price">最新价格</option>
            </select>
          </label>
          <label>
            保证金资料来源
            <input
              value={values.marginSource}
              onChange={(event) => update("marginSource", event.target.value)}
            />
          </label>
          <label>
            保证金资料有效至
            <input
              type="datetime-local" step="1"
              value={values.marginValidUntil}
              onChange={(event) =>
                update("marginValidUntil", event.target.value)
              }
            />
          </label>
        </div>
      </details>

      {error === null ? null : (
        <p className="inline-error" role="alert">
          {error}
        </p>
      )}
      <button
        className="primary-action"
        type="submit"
        disabled={pending || disabled}
      >
        保存规划资料
      </button>
    </form>
  );
}

interface PolicyFormProps {
  initial: PlanningRiskPolicy | null;
  pending: boolean;
  disabled: boolean;
  onSubmit: (input: PlanningRiskPolicyInput) => void;
}

function PolicyForm({
  initial,
  pending,
  disabled,
  onSubmit,
}: PolicyFormProps) {
  const [values, setValues] = useState<PolicyFormValues>(() =>
    policyFormFromSnapshot(initial),
  );
  const [error, setError] = useState<string | null>(null);
  const update = (key: keyof PolicyFormValues, value: string) => {
    setValues((current) => ({ ...current, [key]: value }));
  };
  const differences =
    initial === null
      ? []
      : policyFields.flatMap((field) => {
          const current = initial[field.key] ?? "";
          const next = values[field.key].trim();
          if (current === next) {
            return [];
          }
          return [
            `${field.label}：${current === "" ? "未声明" : current} → ${
              next === "" ? "未声明" : next
            }`,
          ];
        });

  return (
    <form
      className="agent-form"
      onSubmit={(event) => {
        event.preventDefault();
        try {
          setError(null);
          onSubmit(buildPolicyInput(values));
        } catch (submitError) {
          setError(
            submitError instanceof Error
              ? submitError.message
              : "风险政策字段格式不正确。",
          );
        }
      }}
    >
      <div className="agent-form-grid">
        {policyFields.map((field) => (
          <label key={field.key}>
            {field.label}
            <input
              inputMode="decimal"
              value={values[field.key]}
              onChange={(event) => update(field.key, event.target.value)}
            />
          </label>
        ))}
      </div>
      <p className="agent-card__meta">
        强制止损、冷却与熔断由服务端固定执行；不会提供关闭开关。
      </p>
      {differences.length > 0 ? (
        <section className="agent-diff" aria-label="风险政策变更预览">
          <h3>变更预览</h3>
          <ul>
            {differences.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </section>
      ) : null}
      {error === null ? null : (
        <p className="inline-error" role="alert">
          {error}
        </p>
      )}
      <button
        className="primary-action"
        type="submit"
        disabled={pending || disabled}
      >
        保存风险政策
      </button>
    </form>
  );
}
