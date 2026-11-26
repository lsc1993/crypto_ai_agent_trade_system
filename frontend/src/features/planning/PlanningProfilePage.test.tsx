// T15 本地规划资料页面回归：未知不填 0、政策变更前后差异、候选绑定保证金字段可见。
// 表单只把数据交给 WorkbenchApi Mock；不写入聊天、URL、localStorage 或前端日志。
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import App from "../../app/App";
import type { CommandMeta } from "../../domain/agent-common";
import type {
  PlanningProfileInput,
  PlanningProfileSnapshot,
  PlanningRiskPolicyInput,
} from "../../domain/manual-plan";
import { MockWorkbenchApi } from "../../shared/api/mock-workbench-api";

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
    await user.click(screen.getByRole("button", { name: "保存规划资料" }));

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
    await user.click(screen.getByRole("button", { name: "保存风险政策" }));
    expect(await screen.findByText("风险政策已保存。")).toBeVisible();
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
