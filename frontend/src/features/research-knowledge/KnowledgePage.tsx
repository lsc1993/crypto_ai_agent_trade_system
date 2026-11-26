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
import { readAllPages } from "../../shared/api/page-fetch";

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
  const [page, setPage] = useState(1);
  const knowledgeQuery = useQuery({
    queryKey: ["agent-knowledge", page],
    queryFn: () => api.listKnowledge({ page, pageSize: 100 }),
  });
  const totalPages = Math.max(
    1,
    Math.ceil((knowledgeQuery.data?.total ?? 0) / 100),
  );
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
  // 生产公开目录只返回已发布版本，导入响应是当前页面唯一能拿到草稿版本的来源。
  // 保留到发布成功或页面刷新；刷新后需重新导入（当前 C8.1 无草稿列表端点）。
  const [localDrafts, setLocalDrafts] = useState<KnowledgeVersion[]>([]);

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
    onSuccess: (draft) => {
      setLocalDrafts((current) => [
        draft,
        ...current.filter(
          (version) => version.ref.versionId !== draft.ref.versionId,
        ),
      ]);
      setTitle("");
      setSource("");
      setText("");
      void queryClient.invalidateQueries({ queryKey: ["agent-knowledge"] });
    },
  });
  const publishMutation = useMutation({
    mutationFn: (version: KnowledgeVersion) =>
      api.publishKnowledge(version.documentId, version.ref, {
        requestId: crypto.randomUUID(),
        expectedVersion: version.stateVersion,
      }),
    onSuccess: (published) => {
      setLocalDrafts((current) =>
        current.filter(
          (version) => version.ref.versionId !== published.ref.versionId,
        ),
      );
      void queryClient.invalidateQueries({ queryKey: ["agent-knowledge"] });
    },
  });
  const archiveMutation = useMutation({
    mutationFn: async (version: KnowledgeVersion) => {
      // 归档按文档级代次 CAS；单页可能缺少同文档其他版本，归档前读取全部页。
      const allVersions = await readAllPages((query) =>
        api.listKnowledge(query),
      );
      const knownVersions = allVersions.filter(
        (item) => item.documentId === version.documentId,
      );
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

      {localDrafts.length > 0 ? (
        <section className="agent-panel" aria-label="待发布草稿">
          <h2>待发布草稿（本页导入）</h2>
          <p className="agent-card__meta">
            公开目录只返回已发布版本；本次导入的草稿仅保留在当前页面会话，
            刷新后需重新导入或使用后续后端草稿入口。发布后才会进入公开目录和检索。
          </p>
          <div className="agent-card-grid">
            {localDrafts.map((version) => (
              <KnowledgeCard
                key={`${version.documentId}:${version.ref.versionId}`}
                version={version}
                canPublish
                canArchive={false}
                publishPending={publishMutation.isPending}
                onPublish={() => publishMutation.mutate(version)}
                onArchive={() => undefined}
              />
            ))}
          </div>
        </section>
      ) : null}

      <section className="agent-panel" aria-label="知识版本目录">
        <h2>公开版本目录</h2>
        <p className="agent-card__meta">
          只显示已发布版本；草稿不会出现在公开目录或检索结果中。
        </p>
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
          <PageState
            state="empty"
            message="尚未发布任何知识版本；本页导入的草稿可在上方发布。"
          />
        ) : null}
        {knowledgeQuery.isSuccess && knowledgeQuery.data.items.length > 0 ? (
          <div className="agent-card-grid">
            {knowledgeQuery.data.items.map((version) => (
              <KnowledgeCard
                key={`${version.documentId}:${version.ref.versionId}`}
                version={version}
                canPublish={false}
                canArchive={!version.archived}
                publishPending={publishMutation.isPending}
                onPublish={() => undefined}
                onArchive={() => archiveMutation.mutate(version)}
              />
            ))}
          </div>
        ) : null}
        {knowledgeQuery.isSuccess && knowledgeQuery.data.total > 100 ? (
          <nav aria-label="知识目录分页" className="agent-pagination">
            <button
              className="secondary-action"
              disabled={page <= 1}
              type="button"
              onClick={() => setPage((current) => Math.max(1, current - 1))}
            >
              上一页
            </button>
            <span>
              第 {page} / {totalPages} 页 · 共 {knowledgeQuery.data.total}{" "}
              个已发布版本
            </span>
            <button
              className="secondary-action"
              disabled={page >= totalPages}
              type="button"
              onClick={() =>
                setPage((current) => Math.min(totalPages, current + 1))
              }
            >
              下一页
            </button>
          </nav>
        ) : null}
      </section>
    </section>
  );
}

interface KnowledgeCardProps {
  version: KnowledgeVersion;
  canPublish: boolean;
  canArchive: boolean;
  publishPending: boolean;
  onPublish: () => void;
  onArchive: () => void;
}

function KnowledgeCard({
  version,
  canPublish,
  canArchive,
  publishPending,
  onPublish,
  onArchive,
}: KnowledgeCardProps) {
  return (
    <article aria-label={version.title} className="agent-card">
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
        {canPublish && !version.archived && version.status === "draft" ? (
          <button
            className="secondary-action"
            disabled={publishPending}
            type="button"
            onClick={onPublish}
          >
            发布
          </button>
        ) : null}
        {canArchive && !version.archived ? (
          <button
            className="secondary-action"
            type="button"
            onClick={onArchive}
          >
            停用
          </button>
        ) : null}
      </div>
    </article>
  );
}
