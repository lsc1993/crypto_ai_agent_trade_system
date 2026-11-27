// T15 本地规划资料页面回归：未知不填 0、政策变更前后差异、候选绑定保证金字段可见。
// 表单只把数据交给 WorkbenchApi Mock；不写入聊天、URL、localStorage 或前端日志。
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import App from "../../app/App";
import type { CommandMeta } from "../../domain/agent-common";
import type {
  PlanningProfileInput,
  PlanningProfileSnapshot,
  PlanningRiskPolicyInput,
} from "../../domain/manual-plan";
import { WorkbenchHttpError } from "../../shared/api/http-transport";
import { MockWorkbenchApi } from "../../shared/api/mock-workbench-api";

const product = {
  venue: "binance_usdm" as const,
  symbol: "BTCUSDT",
  settlement: "USDT" as const,
  kind: "linear_perpetual" as const,
};

function profileInput(): PlanningProfileInput {
  return {
    product,
    planningCapital: null,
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

function policyInput(): PlanningRiskPolicyInput {
  return {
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
  };
}

class CapturingMockApi extends MockWorkbenchApi {
  readonly profiles: Array<PlanningProfileInput & CommandMeta> = [];

  override createPlanningProfile(
    input: PlanningProfileInput & CommandMeta,
  ): Promise<PlanningProfileSnapshot> {
    this.profiles.push(input);
    return super.createPlanningProfile(input);
  }
}

class DeferredProfileRefreshApi extends CapturingMockApi {
  private profileFetches = 0;
  private releaseRefresh: (() => void) | null = null;

  override getPlanningProfile(): Promise<PlanningProfileSnapshot | null> {
    this.profileFetches += 1;
    if (this.profileFetches === 2) {
      return new Promise((resolve) => {
        this.releaseRefresh = () => {
          void super.getPlanningProfile().then(resolve);
        };
      });
    }
    return super.getPlanningProfile();
  }

  releaseProfileRefresh(): void {
    this.releaseRefresh?.();
    this.releaseRefresh = null;
  }
}

class FirstLoadRaceApi extends CapturingMockApi {
  private poolFetches = 0;
  private profileFetches = 0;

  override getPlanningPool() {
    this.poolFetches += 1;
    if (this.poolFetches === 1) {
      return Promise.resolve({ poolId: null, generation: 0, refs: null });
    }
    return super.getPlanningPool();
  }

  override getPlanningProfile(): Promise<PlanningProfileSnapshot | null> {
    this.profileFetches += 1;
    if (this.profileFetches === 1) {
      return Promise.resolve(null);
    }
    return super.getPlanningProfile();
  }
}

class LegacyPolicyApi extends CapturingMockApi {
  override getPlanningRiskPolicy() {
    return Promise.reject(
      new WorkbenchHttpError(
        409,
        "planning_legacy_snapshot",
        "风险政策是旧版不可变快照",
      ),
    );
  }
}

class LegacyProfileApi extends CapturingMockApi {
  override getPlanningProfile() {
    return Promise.reject(
      new WorkbenchHttpError(
        409,
        "planning_legacy_snapshot",
        "规划资料是旧版不可变快照",
      ),
    );
  }
}

function renderPlanning(api: MockWorkbenchApi = new MockWorkbenchApi()) {
  window.history.replaceState({}, "", "/planning");
  render(<App api={api} dataMode="mock" />);
  return api;
}

describe("planning profile page", () => {
  it("submits blank financial fields as unknown instead of zero", async () => {
    const user = userEvent.setup();
    const api = new CapturingMockApi();
    renderPlanning(api);

    expect(
      await screen.findByRole("heading", { name: "本地规划资料" }),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "规划资料" })).toHaveAttribute(
      "href",
      "/planning",
    );
    expect(
      await screen.findByText(/尚未录入本地规划资料/),
    ).toBeVisible();

    await user.type(screen.getByLabelText("规划资金（USDT）"), "10000");
    const saveProfile = screen.getByRole("button", { name: "保存规划资料" });
    await waitFor(() => expect(saveProfile).toBeEnabled());
    await user.click(saveProfile);

    expect(await screen.findByText("规划资料已保存。")).toBeVisible();
    const submitted = api.profiles.at(-1);
    expect(submitted?.planningCapital).toBe("10000");
    expect(submitted?.availableMargin).toBeNull();
    expect(submitted?.remainingDailyLoss).toBeNull();

    const current = await screen.findByRole("region", {
      name: "当前规划资料",
    });
    expect(within(current).getAllByText("未知").length).toBeGreaterThan(0);
  });

  it("round-trips a legal 21+18 digit amount from an existing profile", async () => {
    const user = userEvent.setup();
    const api = new CapturingMockApi();
    const largeAmount = "123456789012345678901.123456789012345678";
    await api.createPlanningProfile({
      ...profileInput(),
      planningCapital: largeAmount,
      availableMargin: "50",
      requestId: crypto.randomUUID(),
      expectedVersion: 0,
    });

    renderPlanning(api);
    await screen.findByRole("region", { name: "当前规划资料" });
    expect(screen.getByLabelText("规划资金（USDT）")).toHaveValue(
      largeAmount,
    );
    const margin = screen.getByLabelText("可用保证金（USDT）");
    await user.clear(margin);
    await user.type(margin, "60");
    const save = screen.getByRole("button", { name: "保存规划资料" });
    await waitFor(() => expect(save).toBeEnabled());
    await user.click(save);

    expect(await screen.findByText("规划资料已保存。")).toBeVisible();
    expect(api.profiles.at(-1)?.planningCapital).toBe(largeAmount);
    expect(api.profiles.at(-1)?.availableMargin).toBe("60");
  });

  it("retries the whole baseline when profile and pool reads span a concurrent write", async () => {
    const user = userEvent.setup();
    const api = new FirstLoadRaceApi();
    await api.createPlanningProfile({
      ...profileInput(),
      availableMargin: "50",
      requestId: crypto.randomUUID(),
      expectedVersion: 0,
    });

    renderPlanning(api);
    expect(await screen.findByText("当前资金池代次：1")).toBeVisible();
    expect(screen.getByLabelText("可用保证金（USDT）")).toHaveValue("50");
    expect(screen.getByLabelText("规划资金（USDT）")).toHaveValue("");

    await user.type(screen.getByLabelText("规划资金（USDT）"), "10000");
    const save = screen.getByRole("button", { name: "保存规划资料" });
    await waitFor(() => expect(save).toBeEnabled());
    await user.click(save);

    expect(await screen.findByText("规划资料已保存。")).toBeVisible();
    expect(api.profiles.at(-1)?.expectedVersion).toBe(1);
    expect(api.profiles.at(-1)?.availableMargin).toBe("50");
  });

  it("blocks an old form from overwriting a concurrent update while profile refresh is pending", async () => {
    const user = userEvent.setup();
    const api = new DeferredProfileRefreshApi();
    renderPlanning(api);

    expect(
      await screen.findByText(/尚未录入本地规划资料/),
    ).toBeVisible();
    await user.type(screen.getByLabelText("规划资金（USDT）"), "10000");
    const save = screen.getByRole("button", { name: "保存规划资料" });
    await waitFor(() => expect(save).toBeEnabled());

    // 另一写入先创建资料并把可用保证金设为 50；页面缓存仍是空资料/代次 0。
    await api.createPlanningProfile({
      ...profileInput(),
      availableMargin: "50",
      requestId: crypto.randomUUID(),
      expectedVersion: 0,
    });
    await user.click(save);

    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "资金池代次已变化",
      ),
    );
    expect(api.profiles).toHaveLength(2);
    // 池代次在基线读取中先返回，但 profile 重读仍挂起：旧表单不能被再次提交。
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "保存规划资料" }),
      ).toBeDisabled(),
    );
    expect(api.profiles).toHaveLength(2);

    api.releaseProfileRefresh();
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "保存规划资料" }),
      ).toBeEnabled(),
    );
    expect(await screen.findByText("当前资金池代次：1")).toBeVisible();
    expect(screen.getByLabelText("可用保证金（USDT）")).toHaveValue("50");
    expect(screen.getByLabelText("规划资金（USDT）")).toHaveValue("");
    expect(api.profiles).toHaveLength(2);
  });

  it("allows creating a new policy when the current one is a legacy snapshot", async () => {
    const user = userEvent.setup();
    const api = new LegacyPolicyApi();
    renderPlanning(api);

    expect(
      await screen.findByText(/当前风险政策是旧版不可变快照/),
    ).toBeVisible();
    await user.type(screen.getByLabelText("单笔最大风险（USDT）"), "100");
    const save = screen.getByRole("button", { name: "保存风险政策" });
    await waitFor(() => expect(save).toBeEnabled());
    await user.click(save);

    expect(await screen.findByText("风险政策已保存。")).toBeVisible();
  });

  it("allows creating a new profile when the current one is a legacy snapshot", async () => {
    const user = userEvent.setup();
    const api = new LegacyProfileApi();
    renderPlanning(api);

    expect(
      await screen.findByText(/当前规划资料是旧版不可变快照/),
    ).toBeVisible();
    await user.type(screen.getByLabelText("规划资金（USDT）"), "10000");
    const save = screen.getByRole("button", { name: "保存规划资料" });
    await waitFor(() => expect(save).toBeEnabled());
    await user.click(save);

    expect(await screen.findByText("规划资料已保存。")).toBeVisible();
  });

  it("shows an explicit before/after diff when editing the risk policy", async () => {
    const user = userEvent.setup();
    const api = new MockWorkbenchApi();
    await api.createPlanningRiskPolicy({
      ...policyInput(),
      requestId: crypto.randomUUID(),
      expectedVersion: 0,
    });
    renderPlanning(api);

    const risk = await screen.findByLabelText("单笔最大风险（USDT）");
    expect(risk).toHaveValue("100");
    await user.clear(risk);
    await user.type(risk, "200");

    expect(await screen.findByText("变更预览")).toBeVisible();
    expect(
      screen.getByText("单笔最大风险（USDT）：100 → 200"),
    ).toBeVisible();
    const savePolicy = screen.getByRole("button", { name: "保存风险政策" });
    await waitFor(() => expect(savePolicy).toBeEnabled());
    await user.click(savePolicy);
    expect(await screen.findByText("风险政策已保存。")).toBeVisible();
  });

  it("uses the authoritative pool generation after a venue-rule refresh", async () => {
    const user = userEvent.setup();
    const api = new CapturingMockApi();
    // 模拟场所规则刷新只推进资金池代次；此时资料/政策快照仍为空（最大快照代次为 0）。
    api.simulateVenueRuleRefresh();
    renderPlanning(api);

    expect(
      await screen.findByText(/尚未录入本地规划资料/),
    ).toBeVisible();
    await user.type(screen.getByLabelText("规划资金（USDT）"), "10000");
    const saveProfile = screen.getByRole("button", { name: "保存规划资料" });
    await waitFor(() => expect(saveProfile).toBeEnabled());
    await user.click(saveProfile);

    expect(await screen.findByText("规划资料已保存。")).toBeVisible();
    expect(api.profiles.at(-1)?.expectedVersion).toBe(1);
  });

  it("rejects an edit made stale by a concurrent rule refresh, then retries after rereading", async () => {
    const user = userEvent.setup();
    const api = new CapturingMockApi();
    renderPlanning(api);

    expect(
      await screen.findByText(/尚未录入本地规划资料/),
    ).toBeVisible();
    await user.type(screen.getByLabelText("规划资金（USDT）"), "10000");
    const save = screen.getByRole("button", { name: "保存规划资料" });
    await waitFor(() => expect(save).toBeEnabled());

    // 编辑期间资金池代次被规则刷新推进；旧页面仍持有 0。
    api.simulateVenueRuleRefresh();
    await user.click(save);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "资金池代次已变化，请重新读取",
    );
    expect(api.profiles.at(-1)?.expectedVersion).toBe(0);
    expect(await screen.findByText("当前资金池代次：1")).toBeVisible();

    await user.click(save);
    expect(await screen.findByText("规划资料已保存。")).toBeVisible();
    expect(api.profiles.at(-1)?.expectedVersion).toBe(1);
  });

  it("preserves original UTC seconds for unchanged cooldown and margin validity", async () => {
    const user = userEvent.setup();
    const api = new CapturingMockApi();
    const cooldownUntil = "2030-01-02T03:04:05.123456Z";
    const marginValidUntil = "2030-01-02T03:04:05.654321Z";
    await api.createPlanningProfile({
      ...profileInput(),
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
      cooldownStatus: "active",
      cooldownUntil,
      circuitBreakerActive: false,
      leverage: "3",
      marginMode: "isolated",
      positionMode: "one_way",
      marginEvidence: {
        marginMode: "isolated",
        leverage: "3",
        applicableNotional: "1000",
        applicableEntryPrice: "100",
        applicableQuantity: "1",
        applicableProduct: product,
        applicableDirection: "long",
        maintenanceMarginRate: "0.005",
        maintenanceMarginAmount: "5",
        requiredMargin: "100",
        liquidationPriceReference: "80",
        triggerPriceBasis: "mark_price",
        source: "合成保证金资料",
        validUntil: marginValidUntil,
      },
      requestId: crypto.randomUUID(),
      expectedVersion: 0,
    });

    renderPlanning(api);
    await screen.findByRole("region", { name: "当前规划资料" });
    const capital = screen.getByLabelText("规划资金（USDT）");
    await user.clear(capital);
    await user.type(capital, "20000");
    const save = screen.getByRole("button", { name: "保存规划资料" });
    await waitFor(() => expect(save).toBeEnabled());
    await user.click(save);

    expect(await screen.findByText("规划资料已保存。")).toBeVisible();
    const saved = api.profiles.at(-1);
    expect(saved?.cooldownUntil).toBe(cooldownUntil);
    expect(saved?.marginEvidence?.validUntil).toBe(marginValidUntil);
  });

  it("requires cost re-entry when the profile already has an immutable cost version", async () => {
    const user = userEvent.setup();
    const api = new CapturingMockApi();
    await api.createPlanningProfile({
      ...profileInput(),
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
      circuitBreakerActive: false,
      leverage: "3",
      marginMode: "isolated",
      positionMode: "one_way",
      costs: {
        entryFeeRate: "0.001",
        stopExitFeeRate: "0.001",
        targetExitFeeRate: "0.001",
        slippageRate: "0.0005",
        spreadRate: "0.0001",
        holdingCostRate: "0",
        slippageUpperBound: "0.001",
        spreadUpperBound: "0.0005",
        holdingCostUpperBound: "0.0001",
        source: "合成成本资料",
        validUntil: "2030-01-02T03:04:05.000000Z",
      },
      requestId: crypto.randomUUID(),
      expectedVersion: 0,
    });

    renderPlanning(api);
    await screen.findByRole("region", { name: "当前规划资料" });
    const save = screen.getByRole("button", { name: "保存规划资料" });
    await waitFor(() => expect(save).toBeEnabled());

    await user.click(save);
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "当前资料已有成本版本",
      ),
    );
    expect(api.profiles).toHaveLength(1);

    await user.type(screen.getByLabelText("入场费率"), "0.001");
    await user.click(save);
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "成本假设必须填写来源和有效期",
      ),
    );
    expect(api.profiles).toHaveLength(1);

    for (const [label, value] of [
      ["止损退出费率", "0.001"],
      ["目标退出费率", "0.001"],
      ["滑点情景", "0.0005"],
      ["价差情景", "0.0001"],
      ["持有成本情景", "0"],
      ["滑点上界", "0.001"],
      ["价差上界", "0.0005"],
      ["持有成本上界", "0.0001"],
      ["成本资料来源", "合成成本资料"],
    ] as const) {
      await user.type(screen.getByLabelText(label), value);
    }
    await user.type(
      screen.getByLabelText("成本资料有效至"),
      "2030-01-02T03:04:05",
    );
    await user.click(save);

    expect(await screen.findByText("规划资料已保存。")).toBeVisible();
    expect(api.profiles).toHaveLength(2);
    expect(api.profiles.at(-1)?.costs).not.toBeNull();
  });

  it("exposes candidate-bound margin evidence fields inside the local form", async () => {
    const user = userEvent.setup();
    renderPlanning();

    await screen.findByRole("heading", { name: "本地规划资料" });
    await user.click(await screen.findByText("保证金证据（可选）"));

    expect(screen.getByLabelText("适用入场价（USDT）")).toBeVisible();
    expect(screen.getByLabelText("适用数量")).toBeVisible();
    expect(screen.getByLabelText("适用方向")).toBeVisible();
    expect(screen.getByLabelText("适用产品")).toBeVisible();
    expect(
      screen.getByText(/必须与本次计划的入场价、数量、方向和产品一致/),
    ).toBeVisible();
  });
});
