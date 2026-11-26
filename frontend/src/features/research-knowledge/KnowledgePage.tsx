// T15 研究知识页面：显式文本导入、版本状态、检索预览与无命中提示。
// 正文/命中文本按不可信数据展示；页面不接受 URL/文件路径、不执行 Markdown 或脚本。
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useWorkbenchApi } from "../../app/providers";
import { PageState } from "../../components/common/PageState";
import type {
  KnowledgeHit,
  KnowledgeVersion,
} from "../../domain/knowledge";
import { WorkbenchHttpError } from "../../shared/api/http-transport";

function statusLabel(version: KnowledgeVersion): string {
  if (version.archived) {
    return "已停用";
  }
  return version.status === "published" ? "已发布" : "草稿";
}

function safeErrorMessage(error: Error | null, fallback: string): string {
  if (error instanceof WorkbenchHttpError && error.message.trim()) {
    return error.message;
  }
  return fallback;
}

export function KnowledgePage() {
  const api = useWorkbenchApi();
  const queryClient = useQueryClient();
  const knowledgeQuery = useQuery({
    queryKey: ["agent-knowledge"],
    queryFn: () => api.listKnowledge({ page: 1, pageSize: 100 }),
  });
  const capabilitiesQuery = useQuery({
    queryKey: ["agent-capabilities"],
    queryFn: () => api.getAgentCapabilities(),
  });
  const [searchText, setSearchText] = useState("");
  const [searchScope, setSearchScope] = useState("");
  const [title, setTitle] = useState("");
  const [source, setSource] = useState("");
  const [scope, setScope] = useState("strategy");
  const [text, setText] = useState("");
  const [hits, setHits] = useState<KnowledgeHit[] | null>(null);

  const searchMutation = useMutation({
    mutationFn: (input: { text: string; scope: string }) =>
      api.searchKnowledge({
        text: input.text,
        scope: input.scope === "" ? undefined : input.scope,
      }),
    onSuccess: (items) => {
      setHits(items);
    },
  });
  const importMutation = useMutation({
    mutationFn: () =>
      api.importKnowledge({
        title,
        source,
        scope,
        text,
        requestId: crypto.randomUUID(),
      }),
    onSuccess: () => {
      setTitle("");
      setSource("");
      setText("");
      void queryClient.invalidateQueries({ queryKey: ["agent-knowledge"] });
    },
  });
  const publishMutation = useMutation({
    mutationFn: (version: KnowledgeVersion) =>
      api.publishKnowledge(version.ref, {
        requestId: crypto.randomUUID(),
        expectedVersion: version.stateVersion,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["agent-knowledge"] });
    },
  });
  const archiveMutation = useMutation({
    mutationFn: (version: KnowledgeVersion) => {
      // 归档按文档级代次 CAS；列表只暴露版本代次，取同文档最大已知值。
      const knownVersions =
        knowledgeQuery.data?.items.filter(
          (item) => item.documentId === version.documentId,
        ) ?? [];
      const expectedVersion = Math.max(
        ...knownVersions.map((item) => item.stateVersion),
        version.stateVersion,
      );
      return api.archiveKnowledge(version.documentId, {
        requestId: crypto.randomUUID(),
        expectedVersion,
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["agent-knowledge"] });
    },
  });
  const mockDemo =
    capabilitiesQuery.data?.unavailableReasons.includes("mock_demo_only") ??
    false;

  return (
    <section className="agent-page">
      <header className="agent-page__heading">
        <div>
          <p className="route-page__kicker">RESEARCH KNOWLEDGE</p>
          <h1>研究知识</h1>
          <p>
            导入显式 UTF-8 纯文本或 Markdown，发布前不可检索。知识只提供方法与历史观点，
            不能替代当前行情事实或系统权限。
          </p>
        </div>
      </header>
      {mockDemo ? (
        <p className="agent-demo-note" role="note">
          Mock 演示数据：检索与发布均未连接真实后端或数据库，不能作为检索质量证据。
        </p>
      ) : null}

      <div className="agent-two-column">
        <section className="agent-panel" aria-label="知识检索">
          <h2>检索预览</h2>
          <form
            className="agent-form-grid"
            onSubmit={(event) => {
              event.preventDefault();
              if (searchText.trim()) {
                searchMutation.mutate({
                  text: searchText,
                  scope: searchScope,
                });
              }
            }}
          >
            <label>
              检索知识
              <input
                value={searchText}
                onChange={(event) => setSearchText(event.target.value)}
              />
            </label>
            <label>
              检索范围（可选）
              <input
                value={searchScope}
                placeholder="例如 strategy"
                onChange={(event) => setSearchScope(event.target.value)}
              />
            </label>
            <button
              className="primary-action"
              type="submit"
              disabled={!searchText.trim() || searchMutation.isPending}
            >
              检索
            </button>
          </form>
          {searchMutation.isError ? (
            <p className="inline-error" role="alert">
              {safeErrorMessage(
                searchMutation.error,
                "检索失败，请确认本地会话与知识目录可用。",
              )}
            </p>
          ) : null}
          {hits !== null ? (
            hits.length === 0 ? (
              <p className="agent-empty-note">没有可引用的知识命中。</p>
            ) : (
              <ul className="agent-hit-list" aria-label="知识命中">
                {hits.map((hit) => (
                  <li key={`${hit.documentId}:${hit.chunkId}`}>
                    <strong>{hit.title}</strong>
                    <span>
                      来源：{hit.source} · 发布：{hit.publishedAt}
                    </span>
                    <p>{hit.text}</p>
                  </li>
                ))}
              </ul>
            )
          ) : null}
        </section>

        <section className="agent-panel" aria-label="导入知识">
          <h2>导入纯文本/Markdown</h2>
          <form
            className="agent-form-grid"
            onSubmit={(event) => {
              event.preventDefault();
              importMutation.mutate();
            }}
          >
            <label>
              标题
              <input
                value={title}
                onChange={(event) => setTitle(event.target.value)}
              />
            </label>
            <label>
              来源
              <input
                value={source}
                onChange={(event) => setSource(event.target.value)}
              />
            </label>
            <label>
              适用范围
              <input
                value={scope}
                onChange={(event) => setScope(event.target.value)}
              />
            </label>
            <label>
              正文（UTF-8 纯文本或 Markdown）
              <textarea
                value={text}
                onChange={(event) => setText(event.target.value)}
              />
            </label>
            <button
              className="primary-action"
              type="submit"
              disabled={
                importMutation.isPending ||
                !title.trim() ||
                !source.trim() ||
                !text.trim()
              }
            >
              导入知识
            </button>
          </form>
          {importMutation.isError ? (
            <p className="inline-error" role="alert">
              {safeErrorMessage(
                importMutation.error,
                "导入失败；请检查字段格式，不要提交 URL 或本地文件路径。",
              )}
            </p>
          ) : null}
        </section>
      </div>

      <section className="agent-panel" aria-label="知识版本目录">
        <h2>版本目录</h2>
        {knowledgeQuery.isPending ? <PageState state="loading" /> : null}
        {knowledgeQuery.isError ? (
          <PageState
            state="error"
            message="无法读取知识目录，请确认本地会话与数据库可用。"
          />
        ) : null}
        {publishMutation.isError || archiveMutation.isError ? (
          <p className="inline-error" role="alert">
            知识状态更新失败；请刷新目录后重试，不要据此认为发布或停用已生效。
          </p>
        ) : null}
        {knowledgeQuery.isSuccess && knowledgeQuery.data.items.length === 0 ? (
          <PageState state="empty" message="尚未导入知识文档。" />
        ) : null}
        {knowledgeQuery.isSuccess && knowledgeQuery.data.items.length > 0 ? (
          <div className="agent-card-grid">
            {knowledgeQuery.data.items.map((version) => (
              <article
                aria-label={version.title}
                className="agent-card"
                key={`${version.documentId}:${version.ref.versionId}`}
              >
                <header className="agent-card__header">
                  <div>
                    <h3>{version.title}</h3>
                    <p className="agent-card__meta">
                      来源：{version.source} · 范围：{version.scope}
                    </p>
                  </div>
                  <span
                    className={
                      version.archived
                        ? "agent-badge agent-badge--muted"
                        : "agent-badge"
                    }
                  >
                    {statusLabel(version)}
                  </span>
                </header>
                <p className="agent-card__meta">
                  版本 {version.ref.versionId.slice(0, 8)}… · 首次可得{" "}
                  {version.firstAvailableAt}
                </p>
                <p className="agent-card__meta">
                  发布时间：{version.publishedAt ?? "未发布"} · 分块{" "}
                  {version.chunkCount}
                </p>
                <div className="agent-card__actions">
                  {!version.archived && version.status === "draft" ? (
                    <button
                      className="secondary-action"
                      disabled={publishMutation.isPending}
                      type="button"
                      onClick={() => publishMutation.mutate(version)}
                    >
                      发布
                    </button>
                  ) : null}
                  {!version.archived ? (
                    <button
                      className="secondary-action"
                      disabled={archiveMutation.isPending}
                      type="button"
                      onClick={() => archiveMutation.mutate(version)}
                    >
                      停用
                    </button>
                  ) : null}
                </div>
              </article>
            ))}
          </div>
        ) : null}
      </section>
    </section>
  );
}
