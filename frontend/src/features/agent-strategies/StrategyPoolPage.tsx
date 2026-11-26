// T15 策略池页面：读取不可变策略版本，展示组合组成、能力与评估器边界。
// 页面只通过 WorkbenchApi 读取/停用目录；不执行策略代码、不生成候选、不把能力标记当作可实施结论。
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useWorkbenchApi } from "../../app/providers";
import { PageState } from "../../components/common/PageState";
import type {
  StrategyCapability,
  StrategyVersion,
} from "../../domain/agent-strategy";
import { readAllPages } from "../../shared/api/page-fetch";

const capabilityLabels: Record<StrategyCapability, string> = {
  research: "研究分析",
  price_candidate: "价位候选",
  manual_planning: "手动规划",
  backtest: "回测",
  paper: "模拟盘",
};

function planningBoundary(version: StrategyVersion): string {
  const canPlan = version.capabilities.includes("manual_planning");
  const canProducePrices = version.capabilities.includes("price_candidate");
  if (canPlan && canProducePrices) {
    return "可进入手动规划；具体计划仍需资金、规则与风险校验。";
  }
  if (canProducePrices) {
    return "可生成价位候选，但尚未接入手动规划；不能生成可实施计划。";
  }
  return "尚未接入评估器，仅可用于方法研究；不能生成数值计划。";
}

function shortDigest(value: string): string {
  return `${value.slice(0, 8)}…`;
}

export function StrategyPoolPage() {
  const api = useWorkbenchApi();
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const strategiesQuery = useQuery({
    queryKey: ["agent-strategies", page],
    queryFn: () => api.listStrategies({ page, pageSize: 100 }),
  });
  const totalPages = Math.max(
    1,
    Math.ceil((strategiesQuery.data?.total ?? 0) / 100),
  );
  const capabilitiesQuery = useQuery({
    queryKey: ["agent-capabilities"],
    queryFn: () => api.getAgentCapabilities(),
  });
  const archiveMutation = useMutation({
    mutationFn: async (version: StrategyVersion) => {
      // 服务端按策略目录定义的当前代次做 CAS；列表单页只暴露部分版本，
      // 归档前读取全部页取得同 strategyId 的最大已知代次，避免跨页旧值 409。
      const allVersions = await readAllPages((query) =>
        api.listStrategies(query),
      );
      const knownVersions = allVersions.filter(
        (item) => item.strategyId === version.strategyId,
      );
      const expectedVersion = Math.max(
        ...knownVersions.map((item) => item.stateVersion),
        version.stateVersion,
      );
      return api.archiveStrategy(version.strategyId, {
        requestId: crypto.randomUUID(),
        expectedVersion,
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["agent-strategies"] });
    },
  });
  const mockDemo =
    capabilitiesQuery.data?.unavailableReasons.includes("mock_demo_only") ??
    false;

  return (
    <section className="agent-page">
      <header className="agent-page__heading">
        <div>
          <p className="route-page__kicker">STRATEGY CATALOG</p>
          <h1>策略池</h1>
          <p>
            只展示已登记的不可变策略版本与能力。能力标记不等于某份具体计划可实施，
            缺少评估器时不能生成数值计划。
          </p>
        </div>
      </header>
      {mockDemo ? (
        <p className="agent-demo-note" role="note">
          Mock 演示数据：未连接真实后端、模型或评估器，不能作为策略质量或发布依据。
        </p>
      ) : null}

      {strategiesQuery.isPending ? <PageState state="loading" /> : null}
      {strategiesQuery.isError ? (
        <PageState
          state="error"
          message="无法读取策略目录，请确认本地后端与功能旗标可用。"
        />
      ) : null}
      {archiveMutation.isError ? (
        <p className="inline-error" role="alert">
          停用策略失败；请刷新目录后重试，不要据此认为策略已被停用。
        </p>
      ) : null}
      {strategiesQuery.isSuccess && strategiesQuery.data.items.length === 0 ? (
        <PageState state="empty" message="当前没有可展示的策略版本。" />
      ) : null}
      {strategiesQuery.isSuccess && strategiesQuery.data.items.length > 0 ? (
        <div className="agent-card-grid">
          {strategiesQuery.data.items.map((version) => {
            const archived = version.archived;
            return (
              <article
                aria-label={version.name}
                className="agent-card"
                key={`${version.strategyId}:${version.ref.versionId}`}
              >
                <header className="agent-card__header">
                  <div>
                    <h2>{version.name}</h2>
                    <p className="agent-card__meta">
                      {version.kind === "composite" ? "组合策略" : "单策略"}
                      <span aria-hidden="true"> · </span>
                      评估器：{version.evaluatorId}
                    </p>
                  </div>
                  <span
                    className={
                      archived
                        ? "agent-badge agent-badge--muted"
                        : "agent-badge"
                    }
                  >
                    {archived ? "已停用" : "已发布"}
                  </span>
                </header>

                <p>{version.methodText}</p>
                <p className="agent-card__meta">
                  版本 {shortDigest(version.ref.versionId)} · 指纹{" "}
                  {shortDigest(version.ref.sha256)} · 发布{" "}
                  {version.publishedAt}
                </p>

                <ul
                  aria-label={`${version.name} 能力`}
                  className="agent-chip-list"
                >
                  {version.capabilities.map((capability) => (
                    <li className="agent-chip" key={capability}>
                      {capabilityLabels[capability]}
                    </li>
                  ))}
                </ul>

                {version.kind === "composite" ? (
                  <div className="agent-card__section">
                    <h3>组合组成</h3>
                    <ul aria-label="组合组成" className="agent-component-list">
                      {version.components.map((component) => (
                        <li key={component.role}>
                          <strong>{component.role}</strong>
                          <span>
                            版本 {shortDigest(component.strategyRef.versionId)} ·
                            指纹 {shortDigest(component.strategyRef.sha256)}
                          </span>
                          <span>
                            参数 {JSON.stringify(component.parameters)}
                          </span>
                        </li>
                      ))}
                    </ul>
                    <p className="agent-card__meta">
                      组合规则：{version.compositionRules ?? "未声明"}
                    </p>
                  </div>
                ) : null}

                <p
                  className={
                    version.capabilities.includes("manual_planning")
                      ? "agent-boundary agent-boundary--available"
                      : "agent-boundary agent-boundary--blocked"
                  }
                >
                  {planningBoundary(version)}
                </p>
                <p className="agent-card__meta">风险说明：{version.riskNotes}</p>

                {!archived ? (
                  <button
                    className="secondary-action"
                    disabled={archiveMutation.isPending}
                    type="button"
                    onClick={() => archiveMutation.mutate(version)}
                  >
                    停用
                  </button>
                ) : null}
              </article>
            );
          })}
        </div>
      ) : null}
      {strategiesQuery.isSuccess && strategiesQuery.data.total > 100 ? (
        <nav aria-label="策略目录分页" className="agent-pagination">
          <button
            className="secondary-action"
            disabled={page <= 1}
            type="button"
            onClick={() => setPage((current) => Math.max(1, current - 1))}
          >
            上一页
          </button>
          <span>
            第 {page} / {totalPages} 页 · 共 {strategiesQuery.data.total} 个版本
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
  );
}
