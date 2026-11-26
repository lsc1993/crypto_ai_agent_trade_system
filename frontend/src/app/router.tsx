import { Link, useRoutes } from "react-router-dom";

import { AnalyticsPage } from "../features/analytics/AnalyticsPage";
import { StrategyPoolPage } from "../features/agent-strategies/StrategyPoolPage";
import { BacktestDetailPage } from "../features/backtests/BacktestDetailPage";
import { BacktestListPage } from "../features/backtests/BacktestListPage";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { MarketPage } from "../features/market/MarketPage";
import { PlanningProfilePage } from "../features/planning/PlanningProfilePage";
import { KnowledgePage } from "../features/research-knowledge/KnowledgePage";
import { ResearchSymbolManagementPage } from "../features/research-symbols/ResearchSymbolManagementPage";
import { PaperAccountDetailPage } from "../features/paper-trading/PaperAccountDetailPage";
import { PaperAccountListPage } from "../features/paper-trading/PaperAccountListPage";
import { ReportDetailPage } from "../features/reports/ReportDetailPage";
import { ReportListPage } from "../features/reports/ReportListPage";
import { TechnicalReportListPage } from "../features/technical-reports/TechnicalReportListPage";
import { TechnicalReportDetailPage } from "../features/technical-reports/TechnicalReportDetailPage";
import { SettingsPage } from "../features/settings/SettingsPage";
import { TradeEditorPage } from "../features/trades/TradeEditorPage";
import { TradeListPage } from "../features/trades/TradeListPage";

function NotFoundPage() {
  return (
    <section className="route-page route-page--centered">
      <p className="route-page__kicker">404</p>
      <h1>页面未找到</h1>
      <p>请求的地址不存在，或页面尚未加入工作台。</p>
      <Link className="primary-link" to="/">
        返回研究工作台
      </Link>
    </section>
  );
}

export function AppRouter() {
  return useRoutes([
    {
      path: "/",
      element: <DashboardPage />,
    },
    { path: "/market/:symbol?", element: <MarketPage /> },
    { path: "/research-symbols", element: <ResearchSymbolManagementPage /> },
    { path: "/agent-strategies", element: <StrategyPoolPage /> },
    { path: "/research-knowledge", element: <KnowledgePage /> },
    { path: "/planning", element: <PlanningProfilePage /> },
    {
      path: "/reports",
      element: <ReportListPage />,
    },
    {
      path: "/reports/:reportId",
      element: <ReportDetailPage />,
    },
    { path: "/backtests", element: <BacktestListPage /> },
    { path: "/technical-reports", element: <TechnicalReportListPage /> },
    { path: "/technical-reports/:reportId", element: <TechnicalReportDetailPage /> },
    {
      path: "/backtests/:backtestId",
      element: <BacktestDetailPage />,
    },
    { path: "/paper-trading", element: <PaperAccountListPage /> },
    {
      path: "/paper-trading/:accountId",
      element: <PaperAccountDetailPage />,
    },
    { path: "/trades", element: <TradeListPage /> },
    { path: "/trades/new", element: <TradeEditorPage /> },
    {
      path: "/trades/:tradeId/edit",
      element: <TradeEditorPage />,
    },
    { path: "/analytics", element: <AnalyticsPage /> },
    {
      path: "/settings",
      element: <SettingsPage />,
    },
    { path: "*", element: <NotFoundPage /> },
  ]);
}
