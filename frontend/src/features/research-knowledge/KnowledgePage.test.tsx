// T15 研究知识页面回归：发布/草稿/停用状态、检索无命中与显式文本导入。
// 页面只调用 WorkbenchApi Mock 目录，不抓取 URL、不读取本地文件、不连接模型。
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import App from "../../app/App";
import type { CommandMeta } from "../../domain/agent-common";
import { MockWorkbenchApi } from "../../shared/api/mock-workbench-api";

class CapturingKnowledgeArchiveApi extends MockWorkbenchApi {
  readonly archiveCalls: CommandMeta[] = [];

  override archiveKnowledge(id: string, meta: CommandMeta): Promise<void> {
    this.archiveCalls.push(meta);
    return super.archiveKnowledge(id, meta);
  }
}

function renderKnowledge(api: MockWorkbenchApi = new MockWorkbenchApi()) {
  window.history.replaceState({}, "", "/research-knowledge");
  render(<App api={api} dataMode="mock" />);
  return api;
}

describe("research knowledge page", () => {
  it("shows archived history and an explicit no-hit result", async () => {
    const user = userEvent.setup();
    renderKnowledge();

    expect(
      await screen.findByRole("heading", { name: "研究知识" }),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "研究知识" })).toHaveAttribute(
      "href",
      "/research-knowledge",
    );
    const archived = await screen.findByRole("article", {
      name: "停用方法说明（演示）",
    });
    expect(within(archived).getByText("已停用")).toBeVisible();

    await user.type(
      screen.getByLabelText("检索知识"),
      "完全不存在的合成术语",
    );
    await user.click(screen.getByRole("button", { name: "检索" }));

    expect(
      await screen.findByText("没有可引用的知识命中。"),
    ).toBeVisible();
  });

  it("keeps an imported draft visible, publishes it, and finds it by search", async () => {
    const user = userEvent.setup();
    renderKnowledge();

    await screen.findByRole("heading", { name: "研究知识" });
    await user.type(screen.getByLabelText("标题"), "合成方法资料");
    await user.type(screen.getByLabelText("来源"), "用户提供的合成资料");
    await user.type(screen.getByLabelText("适用范围"), "strategy");
    await user.type(
      screen.getByLabelText("正文（UTF-8 纯文本或 Markdown）"),
      "这是只用于前端测试的合成知识正文。",
    );
    await user.click(screen.getByRole("button", { name: "导入知识" }));

    const draft = await screen.findByRole("article", {
      name: "合成方法资料",
    });
    expect(within(draft).getByText("草稿")).toBeVisible();
    await user.click(within(draft).getByRole("button", { name: "发布" }));

    await waitFor(() => {
      const card = screen.getByRole("article", { name: "合成方法资料" });
      expect(within(card).getByText("已发布")).toBeVisible();
    });

    await user.type(screen.getByLabelText("检索知识"), "合成方法资料");
    await user.click(screen.getByRole("button", { name: "检索" }));

    const hits = await screen.findByRole("list", { name: "知识命中" });
    expect(within(hits).getByText("合成方法资料")).toBeVisible();
  });

  it("paginates and archives a cross-page knowledge document with its latest generation", async () => {
    const user = userEvent.setup();
    const api = new CapturingKnowledgeArchiveApi();
    const initial = await api.listKnowledge({ page: 1, pageSize: 100 });
    const target = initial.items.find(
      (version) => version.title === "突破方法说明（演示）",
    );
    if (target === undefined) {
      throw new Error("missing knowledge fixture");
    }
    for (let index = 0; index < 99; index += 1) {
      const imported = await api.importKnowledge({
        title: `分页知识 ${index}`,
        source: "合成分页资料",
        scope: "strategy",
        text: `分页知识正文 ${index}。`,
        requestId: crypto.randomUUID(),
      });
      await api.publishKnowledge(imported.documentId, imported.ref, {
        requestId: crypto.randomUUID(),
        expectedVersion: imported.stateVersion,
      });
    }
    await new Promise((resolve) => setTimeout(resolve, 5));
    const newVersion = await api.importKnowledge({
      documentId: target.documentId,
      title: "突破方法说明（新版本）",
      source: "合成分页资料",
      scope: "strategy",
      text: "同文档新版本正文，用于跨页归档代次验证。",
      requestId: crypto.randomUUID(),
    });
    await api.publishKnowledge(newVersion.documentId, newVersion.ref, {
      requestId: crypto.randomUUID(),
      expectedVersion: newVersion.stateVersion,
    });

    renderKnowledge(api);
    await screen.findByRole("heading", { name: "研究知识" });
    await user.click(await screen.findByRole("button", { name: "下一页" }));

    const oldCard = await screen.findByRole("article", {
      name: "突破方法说明（演示）",
    });
    await user.click(within(oldCard).getByRole("button", { name: "停用" }));

    await waitFor(() => expect(api.archiveCalls).toHaveLength(1));
    expect(api.archiveCalls[0]?.expectedVersion).toBe(
      target.stateVersion + 1,
    );
    await waitFor(() => {
      const archived = screen.getByRole("article", {
        name: "突破方法说明（演示）",
      });
      expect(within(archived).getByText("已停用")).toBeVisible();
    });
  });
});
