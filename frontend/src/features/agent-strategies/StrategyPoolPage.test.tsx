// T15 策略池页面回归：组合组成版本可读、未接入评估器的条目明确不能生成数值计划。
// 测试使用 Mock 目录，不连接真实模型、评估器、后端数据库或交易接口。
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import App from "../../app/App";
import { MockWorkbenchApi } from "../../shared/api/mock-workbench-api";

function renderStrategyPool(api: MockWorkbenchApi = new MockWorkbenchApi()) {
  window.history.replaceState({}, "", "/agent-strategies");
  render(<App api={api} dataMode="mock" />);
  return api;
}

describe("strategy pool page", () => {
  it("shows the catalog navigation, composite components and planning capability limits", async () => {
    renderStrategyPool();

    expect(
      await screen.findByRole("heading", { name: "策略池" }),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "策略池" })).toHaveAttribute(
      "href",
      "/agent-strategies",
    );

    const composite = await screen.findByRole("article", {
      name: "趋势组合（演示）",
    });
    expect(within(composite).getByText(/组合策略/)).toBeVisible();
    expect(within(composite).getByText("trend")).toBeVisible();
    expect(within(composite).getByText("filter")).toBeVisible();
    expect(within(composite).getByText(/尚未接入评估器/)).toBeVisible();

    const breakout = screen.getByRole("article", {
      name: "突破规则适配（演示）",
    });
    expect(within(breakout).getByText(/可进入手动规划/)).toBeVisible();
    expect(
      within(breakout).getByText(/具体计划仍需资金、规则与风险校验/),
    ).toBeVisible();
  });

  it("archives a published strategy after the explicit action", async () => {
    const user = userEvent.setup();
    const api = new MockWorkbenchApi();
    renderStrategyPool(api);

    const breakout = await screen.findByRole("article", {
      name: "突破规则适配（演示）",
    });
    await user.click(within(breakout).getByRole("button", { name: "停用" }));

    expect(await within(breakout).findByText("已停用")).toBeVisible();
    expect(
      within(breakout).queryByRole("button", { name: "停用" }),
    ).not.toBeInTheDocument();
  });
});
