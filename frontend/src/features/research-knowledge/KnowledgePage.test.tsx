// T15 研究知识页面回归：发布/草稿/停用状态、检索无命中与显式文本导入。
// 页面只调用 WorkbenchApi Mock 目录，不抓取 URL、不读取本地文件、不连接模型。
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import App from "../../app/App";
import { MockWorkbenchApi } from "../../shared/api/mock-workbench-api";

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

  it("imports explicit UTF-8 text and lists the new draft", async () => {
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

    expect(
      await screen.findByRole("article", { name: "合成方法资料" }),
    ).toBeVisible();
  });
});
