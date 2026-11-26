// T15 策略池页面回归：组合组成版本可读、未接入评估器的条目明确不能生成数值计划。
// 测试使用 Mock 目录，不连接真实模型、评估器、后端数据库或交易接口。
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import App from "../../app/App";
import type { CommandMeta } from "../../domain/agent-common";
import type {
  StrategyDraftInput,
  StrategyVersion,
} from "../../domain/agent-strategy";
import { MockWorkbenchApi } from "../../shared/api/mock-workbench-api";

class CapturingArchiveApi extends MockWorkbenchApi {
  readonly archiveCalls: CommandMeta[] = [];

  override archiveStrategy(id: string, meta: CommandMeta): Promise<void> {
    this.archiveCalls.push(meta);
    return super.archiveStrategy(id, meta);
  }
}

function draftInput(
  source: StrategyVersion,
  strategyId: string,
  name: string,
): StrategyDraftInput {
  return {
    requestId: crypto.randomUUID(),
    draftId: crypto.randomUUID(),
    strategyId,
    name,
    methodText: source.methodText,
    kind: source.kind,
    components: source.components,
    compositionRules: source.compositionRules,
    parameterSchema: source.parameterSchema,
    supportedSymbols: [...source.supportedSymbols],
    supportedTimeframes: [...source.supportedTimeframes],
    warmupCandles: source.warmupCandles,
    evaluatorId: source.evaluatorId,
    capabilities: [...source.capabilities],
    riskNotes: source.riskNotes,
  };
}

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

  it("paginates and archives a cross-page strategy using the latest known generation", async () => {
    const user = userEvent.setup();
    const api = new CapturingArchiveApi();
    const initial = await api.listStrategies({ page: 1, pageSize: 100 });
    const target = initial.items.find(
      (version) => version.name === "突破规则适配（演示）",
    );
    if (target === undefined) {
      throw new Error("missing breakout fixture");
    }
    // 99 个其他策略版本把目标旧版本推到第 2 页；随后发布目标新版本留在第 1 页。
    for (let index = 0; index < 99; index += 1) {
      const draft = await api.createStrategyDraft(
        draftInput(
          target,
          crypto.randomUUID(),
          `分页其他策略 ${index}`,
        ),
      );
      await api.publishStrategy(draft.draftId, {
        requestId: crypto.randomUUID(),
        expectedVersion: draft.stateVersion,
      });
    }
    await new Promise((resolve) => setTimeout(resolve, 5));
    const latestDraft = await api.createStrategyDraft(
      draftInput(target, target.strategyId, "突破规则适配（最新）"),
    );
    await api.publishStrategy(latestDraft.draftId, {
      requestId: crypto.randomUUID(),
      expectedVersion: latestDraft.stateVersion,
    });

    renderStrategyPool(api);
    await screen.findByRole("heading", { name: "策略池" });
    await user.click(await screen.findByRole("button", { name: "下一页" }));

    const oldCard = await screen.findByRole("article", {
      name: "突破规则适配（演示）",
    });
    await user.click(within(oldCard).getByRole("button", { name: "停用" }));

    await waitFor(() => expect(api.archiveCalls).toHaveLength(1));
    expect(api.archiveCalls[0]?.expectedVersion).toBe(
      target.stateVersion + 1,
    );
    await waitFor(() => {
      const archived = screen.getByRole("article", {
        name: "突破规则适配（演示）",
      });
      expect(within(archived).getByText("已停用")).toBeVisible();
    });
  });
});
