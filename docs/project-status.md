# 项目状态与文档索引

核对日期：2026-11-04。本次质量基础设施变更基线：`417cae7`；此前功能核对及验证记录保留如下。下列“已实现”表示存在对应代码和测试入口；运行部署、公开源连通和真实模型质量需要独立证据，不能从历史计划或单元测试推断。

## 当前能力

当前交付形态为本地研究工作台：FastAPI、React、PostgreSQL 和 Docker Compose。综合研究、独立技术研究、确定性回测及手动模拟盘是不同路径；研究模型不能生成或执行 `TradeIntent`。

| 能力 | 当前实现与范围 | 代码/测试入口 |
| --- | --- | --- |
| 公开行情与存储 | Binance USDⓈ-M 公开行情、K 线及衍生品指标；实时查询与已存储研究数据分别有接口 | [market](../backend/src/app/market/)、[市场测试](../backend/tests/market/) |
| 研究币种管理 | 合约准入检查、目录登记、初始同步、失败重试、超时/租约恢复及归档；动态研究范围不扩大交易范围 | [symbols](../backend/src/app/symbols/)、[管理页](../frontend/src/features/research-symbols/ResearchSymbolManagementPage.tsx)、[测试](../backend/tests/symbols/) |
| 同步安全诊断 | 管理页展示 UTC 生命周期、固定中文失败原因与逐来源覆盖；离线缺项明确提示，不显示原始错误或来源载荷 | [诊断组件](../frontend/src/features/research-symbols/ResearchSymbolSyncDiagnostics.tsx)、[页面测试](../frontend/src/features/research-symbols/ResearchSymbolManagementPage.test.tsx) |
| 手动公开源诊断 | 默认22项，显式包含情绪/ETF时25项，分别记录可用性与时效；不加入默认离线验收，不读取业务配置或数据库 | [检查脚本](../backend/scripts/check_public_sources.py)、[质量验证](quality-verification.md#手动验证真实公开源) |
| 按需 AI 研究 | 固定 LangGraph、冻结证据、中文双周期叙事、模型校验与降级；生产固定研究路径仍无模型工具调用 | [agent](../backend/src/app/agent/)、[测试](../backend/tests/agent/) |
| 交互式工具守卫（模块） | 服务端目录、输入/输出 Schema、范围/预算逐次守卫、串行执行、安全观察与 T14 规划工具；T14 已接入图/生产装配，但功能默认关闭，真实模型/MCP 发送未验收 | [tools](../backend/src/app/agent/interactive/tools/)、[守卫测试](../backend/tests/agent/interactive/test_tool_gateway.py)、[工具测试](../backend/tests/agent/interactive/test_research_tools.py)、[规划工具测试](../backend/tests/agent/interactive/test_planning_tool.py) |
| 本地只读 MCP 适配（模块） | 固定 loopback 端点、`2026-07-28` 协议与工具 Schema 指纹、进程内服务凭据、64 KiB/64 次有界传输、真实 TCP `read_strategy_definition` 服务与受控 lifespan；T14 已由应用 lifespan 挂载装配，真实 MCP/HTTP/前端联验未完成 | [mcp](../backend/src/app/infrastructure/mcp/)、[传输测试](../backend/tests/mcp/test_guarded_transport.py)、[本地 TCP 测试](../backend/tests/mcp/test_local_http.py)、[生命周期测试](../backend/tests/tooling/test_mcp_lifespan.py) |
| 模型驱动研究图（模块） | 原生 Tool Calling、ToolBatch/控制提案/最终分析决策、C5 预算包装、T09 工具观察回路、准备态人工等待、AP-01 材料/恢复与产物暂存；T14 已接入生产装配，旗标默认关闭，未调用真实模型 | [graph](../backend/src/app/agent/interactive/graph.py)、[model port](../backend/src/app/agent/interactive/model_port.py)、[DeepSeek adapter](../backend/src/app/agent/interactive/deepseek.py)、[测试](../backend/tests/agent/interactive/) |
| 确定性手动规划计算（T12 模块） | 纯函数数量/成本/保证金/强平方向/逐项风险检查与人工清单；tick/step、费用上界、最小订单阻断、市价价格上界和用户保证金预览一致性；未接入规划服务/readiness/采纳/HTTP/前端/生产 lifespan，不生成 TradeIntent 或订单 | [trade_planning](../backend/src/app/trade_planning/)、[数量测试](../backend/tests/trade_planning/test_sizing.py)、[检查测试](../backend/tests/trade_planning/test_risk_checks.py)、[清单测试](../backend/tests/trade_planning/test_checklist.py) |
| 手动计划服务与占用（T13 模块） | 精确 C3 输入读取、不可变计划/检查版本、readiness、AP-01 原子采纳、单池唯一占用、显式重验、user_reported 手工反馈和占用处理；T14 已提供受限 API/生产装配，但功能默认关闭、不生成 TradeIntent 或订单 | [service](../backend/src/app/trade_planning/service.py)、[readiness](../backend/src/app/trade_planning/readiness.py)、[SQL 仓储](../backend/src/app/infrastructure/persistence/manual_plan_repository.py)、[测试](../backend/tests/persistence/test_manual_plan_commitments.py) |
| 安全产物与受限 API（T14 模块） | 市场报告/决策安全产物、计划引用、AP-01 恢复、本地会话/CSRF、Origin/Host 校验、任务/消息/交互/事件/产物、策略/知识/规划资料/手动计划路由、SSE 补拉、规划工具与生产组件装配；旗标默认关闭，T15 已接入目录/资料页，任务/计划前端与真实模型/业务库迁移未验收 | [reports/interactive](../backend/src/app/reports/interactive.py)、[artifacts](../backend/src/app/agent/interactive/artifacts.py)、[session](../backend/src/app/api/agent_session.py)、[routes](../backend/src/app/api/routes/agent_runs.py)、[assembly](../backend/src/app/infrastructure/interactive_agent.py)、[测试](../backend/tests/api/) |
| Agent 前端目录与本地资料（T15 模块） | 工作台领域 Zod、策略/知识/规划资料目录 API 的同源 HTTP/Mock/Hybrid 适配器，以及策略池、研究知识、本地规划资料三个页面；未知资金保持 null、政策修改显示差异、无评估器明确不能生成数值计划；首轮、R1、R2 正式复审均为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-88bc376.md)，R3 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-db00b46.md)，R4 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-1497fe2.md)，R5 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-6198763.md)，R6 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-badf490.md)，R7 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-471fc01.md)，R8 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-5d75297.md)，R9 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-b517bf8.md)，R10 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-4d904dc.md)，R11 正式复审 [approved](superpowers/reviews/manual-agent/T15-rereview-d9cbe6c.md)，T16 尚未启动 | [contract](../frontend/src/shared/api/agent-workbench-contract.ts)、[HTTP](../frontend/src/shared/api/agent-http-api.ts)、[页面](../frontend/src/features/agent-strategies/StrategyPoolPage.tsx)、[测试](../frontend/src/shared/api/agent-api.test.ts) |
| 报告专题 | 美国政策、近七天资金费率、BTC/ETH 美国现货 ETF 资金流；各专题独立处理缺失和失败 | [专题说明](report-factors.md)、[因子测试](../backend/tests/agent/test_factors.py) |
| 独立技术研究 | v2 两阶段模型、程序验证的条件候选、引用校验、规则降级与持久化后台任务；保留 v1 同步接口和历史读取 | [交易计划书](technical-trading-plan.md)、[technical](../backend/src/app/agent/technical/)、[模型测试](../backend/tests/agent/test_technical_plan_model.py)、[worker 测试](../backend/tests/agent/test_technical_worker.py) |
| 技术报告展示 | 字段路径、状态与方法中文展示；多周期结构对照、条件计划与分析依据，原始引用可追溯 | [中文映射](../frontend/src/features/technical-reports/technical-presentation.ts)、[市场结构](../frontend/src/features/technical-reports/TechnicalMarketStructure.tsx)、[计划书](../frontend/src/features/technical-reports/TechnicalPlanBook.tsx) |
| 受控 Harness（治理内核） | Phase 1 协调层与 Phase 2 审计：策略准入、固定生命周期、审计仓储；代码位于 `governance/`，历史 `harness_*` 表/事件值保留 | [governance](../backend/src/app/governance/)、[测试](../backend/tests/governance/)、[架构决策](superpowers/specs/2026-08-31-controlled-agent-harness-architecture-design.md) |
| 模型失败可观测性 | 综合研究提供安全摘要、有限格式重试及超长正文压缩；技术 v2 提供白名单规则反馈、保留合法段落的有限纠错及安全拒绝日志 | [维护指南](ai-maintenance.md)、[综合模型](../backend/src/app/agent/model.py)、[技术模型](../backend/src/app/agent/technical/plan_model.py) |
| 确定性回测 | 当前 BTCUSDT SMA 回测、风控、模拟成交与审计；收盘决策、下一根开盘成交 | [回测](../backend/src/app/research/backtests/)、[测试](../backend/tests/research/backtests/) |
| 手动模拟盘 | 当前 BTCUSDT 本地账户、手动意图或单次策略评估、快照模拟成交、绩效与审计 | [模拟盘](../backend/src/app/paper_trading/)、[测试](../backend/tests/paper_trading/) |
| 交易日志与复盘 | 本地持久化交易记录、统计和看板；不接入真实交易账户 | [trades](../backend/src/app/trades/)、[dashboard](../backend/src/app/dashboard/) |
| 本地部署 | Compose 的 PostgreSQL/API/前端，以及 API 内币种同步与技术研究任务 | [部署说明](local-deployment.md)、[配置](../compose.yaml) |
| 可复现质量检查 | 本地保留 doctor、quick、full、eval、Mock e2e；三态摘要、退出码、超时终止及 pytest 参数隔离；远端工作流仅保留手动入口，push/PR 不自动触发 | [质量验证](quality-verification.md)、[入口](../scripts/verify.py)、[CI 配置](../.github/workflows/verify.yml) |
| 测试库防误配置 | 显式测试授权、固定专用库/受限角色、只读身份权限预检；共享夹具及独立迁移用例均受保护 | [预检](../backend/scripts/check_test_database.py)、[测试](../backend/tests/tooling/test_test_database_guard.py) |
| 固定离线契约评估 | 8 个合成案例通过真实综合研究适配器校验，分别统计接受/拒绝/可降级错误并保留版本指纹；不代表真实模型质量 | [样本说明](../backend/evaluation/README.md)、[评估入口](../backend/scripts/evaluate_research.py) |
| 研究服务流程评估 | 9 个合成案例验证综合研究与技术 v2 的成功、拒绝、降级和证据不足门控；另有真实仓储降级历史及审计回归 | [流程集](../backend/evaluation/flows/README.md)、[真实仓储回归](../backend/tests/persistence/test_research_flow_evaluation_history.py) |
| 架构机器门禁 | AST 检查研究/交易、治理内核/IO及持久化、Risk/LLM 直接依赖；故意违规、漏扫及坏语法均有回归，保留原字符串安全检查 | [检查器](../backend/scripts/check_architecture.py)、[故障样例测试](../backend/tests/security/test_architecture_gate.py) |
| HTTP 与数据库浏览器验收 | 交易日志在 api 模式经真实 HTTP 和生产仓储保存后，刷新及新上下文重读；随机测试 schema，不是整站生产装配验收 | [浏览器用例](../frontend/e2e-http/trade-persistence.spec.ts)、[隔离服务](../backend/scripts/http_e2e_server.py) |
| 技术研究 HTTP 与任务恢复验收 | 生产队列/worker/治理内核/适配器/SQL 的完成与降级闭环；worker 重建、子进程终止、取消、提交后恢复、去重与迟到租约拒绝 | [研究浏览器用例](../frontend/e2e-http/research-persistence.spec.ts)、[恢复测试](../backend/tests/persistence/test_technical_worker_recovery.py) |
| 币种同步重试 HTTP 验收 | 浏览器手动重试、运行中禁用/轮询、重复任务复用、部分恢复或再次失败及新会话重读；生产 worker/SQL/快照仓储，固定合成来源 | [同步浏览器用例](../frontend/e2e-http/symbol-sync-retry.spec.ts)、[隔离装配](../backend/scripts/http_e2e_symbols.py) |
| 完整 Compose 运行与恢复验收 | 生产镜像、入口迁移、完整应用 lifespan 与 Nginx；合成日志在 API 重启、保卷重建及独立空库备份恢复后保持一致 | [本地运行验收记录](superpowers/plans/2026-11-01-isolated-compose-acceptance.md)、[部署说明](local-deployment.md) |

## 目标需求（尚未实施）

2026-11-06 形成[交互式研究 AI Agent 升级需求](superpowers/specs/2026-11-06-interactive-research-agent-requirements.md)：汇总专业报告、模型驱动研究、Tool Calling/MCP、RAG、动态上下文与预算、策略池、决策及条件计划、人机交互与默认审核规则；持续监控为默认关闭的可选能力。本次仅新增需求文档与入口，不代表上述能力已实现，不修改现行 AGENTS.md 或当前运行边界；具体架构、接口和实施计划留待后续设计。

2026-11-06 形成[交互式研究 Agent 目标架构设计](superpowers/specs/2026-11-06-interactive-research-agent-design.md)审阅稿：提出模块化单体内的新研究路径、片段式任务恢复、人机审核一致性、工具/MCP 与 RAG、上下文预算、策略评估和分期验收方案。该文件为需求后的设计提案，尚未实现或修改现行规范；不代表真实模型、任务恢复或策略效果已通过验收。

2026-11-06 架构设计更新至 v1.1：补充系统级 Harness 与治理内核的区别、最小运行契约、HN 运行不变量、故障分类、能力与验收证据追踪及开发计划编写要求；明确所选策略精确加载与 RAG 的分工，以及用户资料不阻塞框架开发。需求目标、默认审核和可选监控范围保持不变；本次为设计文档补充，不修改现行 AGENTS.md 或功能实现，不构成新 Harness 运行验收。

2026-11-06 当前规划基线升级至 v2.0：[实盘手动交易计划需求](superpowers/specs/2026-11-06-manual-trading-agent-requirements.md)与[目标架构](superpowers/specs/2026-11-06-manual-trading-agent-design.md)。核心目标是 LLM 辅助决策、策略包接入、确定性资金/仓位/风险与市场规则核验、用户审核及可手动实施的完整操作清单；用户自行在交易所操作，系统不接入私有账户或自动下单。完整 Agent 能力与默认审核保留，监控仍可选默认关闭，具体策略组合算法后续单独讨论。该基线替代上述研究版 v1.x 作为后续设计与开发计划输入，旧文件保留历史；本次只更新文档，不修改现行 AGENTS.md、运行权限或功能实现，不代表实盘计划能力已验收。

2026-11-06 形成[实盘手动计划 Agent 开发计划 v1.0](superpowers/plans/2026-11-06-manual-trading-agent-implementation.md)及[实施契约清单](superpowers/plans/2026-11-06-manual-trading-agent-contracts.md)：将 v2 需求/架构拆为 20 个带文件、接口、测试与提交边界的任务，先处理治理命名和 AGENTS/门禁，再覆盖策略/RAG、持久任务与人机交互、工具/MCP、确定性规划、单资金池一致性、前端及分层验收。持续监控调度仍属可选后续 D6，自动交易与未提供策略算法不纳入。本次仅编写计划和索引，未修改功能代码、依赖、schema、现行规范或运行配置；任务复选框全部未执行，真实模型与产品支持仍需分别验收。

2026-11-06 开发计划与实施契约更新至 v1.1，并新增[跨模型开发交接](superpowers/plans/2026-11-06-manual-trading-agent-handoff.md)：明确必读文档、无个人技能时的等效流程、源码基线与已有改动保护、任务接续和验证记录、环境阻塞处理及分层完成标准；修正公共类型/迁移链依赖，明确 T11 图的产物协议与 T15/T16 前端接口分批接入。业务目标和默认审核不变，本次仍为文档调整，所有开发任务尚未执行。

2026-11-06 按用户指定明确异构开发与集中审查分工，新增[开发模型提示词](superpowers/plans/2026-11-06-manual-trading-agent-developer-prompt.md)：其他模型按指定模块实现与自测，生成准确 base/tip、改动/契约/测试证据的审查请求，再由用户交回原设计与审查助手正式审查；修复后重验重审，当前版本通过后才放行下一审查单元。交接说明同步至 v1.1，开发审查与产品内计划审核分别管理，不改变单 Agent 产品架构；本次未开始任何开发任务。

## 本次整理的行为

2026-11-26 T14 R5 正式复审结论为 `approved`（`reviewed_tip=153e4f9`、`reviewed_tree=beaf0b0`；报告 `T14-rereview-153e4f9.md`）：R4-1 关闭，未发现新阻塞项。T14 审查门槛通过；按用户指令将 `t14-interactive-api` fast-forward 合并到 `main`（T14 合并 tip `6398e75`），并在 main 记录本次合并/推送后推送远端。T14 当前为 `verified`/`approved`；T15 可开始，但本轮止于合并/推送。真实模型、业务库迁移/部署、浏览器/SSE 等仍未验收。

2026-11-27 T15 R10 正式复审后 R11 修复完成（修复 tip `d9cbe6c`、tree `4f137bb`，代码范围 `ba72efb..d9cbe6c`，2 个文件 +53/−1）：政策规范指纹在哈希前校验字段 JSON 类型，布尔开关必须为 bool/None、池代次必须为非 bool 整数、字符串字段必须为字符串；`1`/`"true"`/`false`/`0.0` 四类非规范输入被拒，规范布尔 `true` 的旧负零政策仍恢复。R11 后端共享/规划/历史兼容聚焦 158、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；`TEST_DATABASE_URL` 未配置，未运行后端 full。R11 正式复审为 `approved`（R10-1 关闭，受审 tip `d9cbe6c`）；未执行真实浏览器双标签页、真实 HTTP/SQL、真实模型/MCP 或业务库迁移。

2026-11-27 T15 R9 正式复审后 R10 修复完成（修复 tip `4d904dc`、tree `5df05da`，代码范围 `1defb13..4d904dc`，2 个文件 +150/−1）：资料恢复在归一化前精确比较 profile 与 margin evidence 的杠杆/模式，M+2 对 M/M+1 拒绝、两端 M+2 恢复；policy/cost 恢复按历史完整字段集生成规范正文并核对存储行/ref 指纹，带空格成本来源、省略默认字段的政策被拒。R10 后端共享/规划/历史兼容聚焦 153、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；`TEST_DATABASE_URL` 未配置，未运行后端 full。R10 正式复审为 `changes_requested`（R9-1 关闭；政策规范正文指纹仍接受错误 JSON 类型）；未执行真实浏览器双标签页、真实 HTTP/SQL、真实模型/MCP 或业务库迁移。

2026-11-27 T15 R8 正式复审后 R9 修复完成（修复 tip `b517bf8`、tree `5fef962`，代码范围 `a98b4ef..b517bf8`，2 个文件 +120/−22）：规则恢复额外按历史语义生成规范正文并核对指纹，非规范 `"02.00"`/带空格来源即使原文摘要一致也拒绝；profile/policy/cost 恢复先校验历史原文的格式与规范文本，当前可接受值不再缩放，资料 `1e-18`/`M+2` 资金可恢复，`"1e1"` 与成本费率 `1.000000000000000001` 被拒。R9 后端共享/规划/历史兼容聚焦 148、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；`TEST_DATABASE_URL` 未配置，未运行后端 full。R9 正式复审为 `changes_requested`（R8-1 关闭；资料杠杆原值一致性、成本和政策规范正文指纹仍待修复）；未执行真实浏览器双标签页、真实 HTTP/SQL、真实模型/MCP 或业务库迁移。

2026-11-27 T15 R7 正式复审后 R8 修复完成（修复 tip `5d75297`、tree `a00cdc7`，代码范围 `535e08f..5d75297`，2 个文件 +145/−42）：规则恢复改为按历史 DecimalText 原文逐字段精确校验，不再缩放/量化；1e-18 级差异与价格步长保持精确，`[2, M+2]` 等旧版实际接受区间可恢复，科学计数法/19 位小数等非历史格式被拒；同时完整校验产品、数量单位、正数、上下限、60 分钟有效期、数组类型与标签长度。R8 后端共享/规划/历史兼容聚焦 142、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；`TEST_DATABASE_URL` 未配置，未运行后端 full。R8 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-5d75297.md)（2 项 P2）；未执行真实浏览器双标签页、真实 HTTP/SQL、真实模型/MCP 或业务库迁移。

2026-11-27 T15 R6 正式复审后 R7 修复完成（修复 tip `471fc01`、tree `047fff9`，代码范围 `f073244..471fc01`，2 个文件 +70/−9）：旧 DecimalText 恢复改为对所有声明数值统一缩放并量化，已覆盖的近上界区间回归通过，但正式复审发现量化碰撞、旧值范围遗漏及原始数值格式误收；规则恢复在构造前校验 order_types/time_in_force 必须是字符串数组，标量字符串被拒。R7 后端共享/规划/历史兼容聚焦 137、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；`TEST_DATABASE_URL` 未配置，未运行后端 full。R7 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-471fc01.md)（3 项 P2）；未执行真实浏览器双标签页、真实 HTTP/SQL、真实模型/MCP 或业务库迁移。

2026-11-27 T15 R5 正式复审后 R6 修复完成（修复 tip `badf490`、tree `17758b9`，代码范围 `54b1e30..badf490`，2 个文件 +102/−20）：旧上界值在恢复校验时钳到当前合法上限，原合法区间反例已通过，近上界的倒置区间仍可能被归为 legacy；policy/cost/profile/rule 恢复改用完整快照构造器/封存路径，已验证冷却和成本有效期反例被拒，规则列表类型的拒绝路径仍有缺口。R6 后端共享/规划/历史兼容聚焦 131、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；`TEST_DATABASE_URL` 未配置，未运行后端 full。R6 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-badf490.md)（2 项 P2）；未执行真实浏览器双标签页、真实 HTTP/SQL、真实模型/MCP 或业务库迁移。

2026-11-27 T15 R4 正式复审后 R5 修复完成（修复 tip `6198763`、tree `87018bf`，代码范围 `c6a1078..6198763`，3 个文件 +493/−68）：profile/policy GET 保留 `planning_legacy_snapshot` 领域错误并经路由返回 409，不再被包装为 503；恢复分类只扫描声明的 DecimalText 字段，`VersionRef` 拒绝额外字段，旧政策下仍继续校验成本引用，缺失/错误成本阻断而纯 legacy 组合返回池代次与空 refs。R5 后端共享/规划/历史兼容聚焦 126、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；`TEST_DATABASE_URL` 未配置，未运行后端 full。R5 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-6198763.md)（2 项 P2）；未执行真实浏览器双标签页、真实 HTTP/SQL、真实模型/MCP 或业务库迁移。

2026-11-27 T15 R3 正式复审后 R4 修复完成（修复 tip `1497fe2`、tree `80bd902`，代码范围 `2ba04e8..1497fe2`，5 个文件 +391/−60）：池读取在 profile/policy/规则/成本为经验证旧版快照时仍返回真实代次（refs 置空），页面可创建替代版本；恢复分类前校验 ref 版本 ID、行主键/索引列和原始存储指纹，所有四类行读取器在模型解析前先验原文；无关契约错误、版本 ID 替换、索引错配和当前 `0` 改 `-0` 均拒绝。R4 后端共享/规划/历史兼容聚焦 117、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；`TEST_DATABASE_URL` 未配置，未运行后端 full。R4 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-1497fe2.md)（1 项 P1、2 项 P2）；未执行真实浏览器双标签页、真实 HTTP/SQL、真实模型/MCP 或业务库迁移。

2026-11-27 T15 R2 正式复审后 R3 修复完成（修复 tip `db00b46`、tree `ff7f09a`，代码范围 `4096a5a..db00b46`，7 个文件 +448/−54）：规划页改用同一轮稳定基线（pool → profile/policy → pool，代次变化整组重读），避免全部请求完成后旧资料配新代次；新增 `planning_legacy_snapshot`，仓储对旧版不可变快照先验证原始存储指纹，前端保留原记录并提供受控新版本恢复；知识 Mock 增加文档级归档状态，归档后导入或发布均拒绝。R3 前端聚焦 32、完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；后端共享/规划/历史兼容聚焦 93、Ruff/格式/Pyright 通过；`TEST_DATABASE_URL` 未配置，未运行后端 full。R3 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-db00b46.md)（1 项 P1、2 项 P2）；未执行真实浏览器双标签页、真实 HTTP/SQL、真实模型/MCP 或业务库迁移。

2026-11-27 T15 R1 正式复审后 R2 修复完成（修复 tip `88bc376`、tree `f57ff6d`，代码范围 `b8000f5..88bc376`，7 个文件 +340/−15）：规划页在 pool/profile/policy 重读期间使用 `isFetching` 阻止旧表单提交，延迟资料响应下不会用新代次覆盖并发更新；表单预校验改用 Agent 十进制 Schema；后端 `DecimalText` 使用高精度上下文校验绝对值上限并将负零规范化为 `"0"`；并发 403 `csrf_invalid` 共享一次会话恢复并由 epoch 防止迟到令牌回写；知识 Mock 发布校验精确指纹、草稿状态与归档状态。R2 前端聚焦 28、完整 Vitest 48 files/360 tests、lint/typecheck/build、统一前端 full 8 项通过；后端共享/规划聚焦 90、Ruff/格式/Pyright 通过；`TEST_DATABASE_URL` 未配置，未运行后端 full。R2 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-88bc376.md)（1 项 P1、2 项 P2）；未执行真实浏览器双标签页、真实 HTTP/SQL、真实模型/MCP 或业务库迁移。

2026-11-26 T15 首轮正式审查后 R1 修复完成（修复 tip `a9202a4`、tree `e3755c3`，代码范围 `a18abdb..a9202a4`，19 个文件 +1208/−148）：知识发布改用文档 ID、导入草稿在当前页面保留并可发布；新增 `GET /planning-pool` 权威代次并覆盖规则刷新/并发 409；403 `csrf_invalid` 安全重建会话并单次重试，401/网络错误不重放；Mock 归档实现 CAS；策略/知识目录分页并跨页求归档代次；未编辑时间保留原始秒/小数秒；Agent DTO 十进制边界与后端 `DecimalText` 对齐。R1 聚焦 24、完整 Vitest 48 files/356 tests、lint/typecheck/build、统一前端 full 8 项通过。R1 正式复审为 [changes_requested](superpowers/reviews/manual-agent/T15-rereview-a9202a4.md)（1 项 P1、3 项 P2）；未执行浏览器双标签页、真实 HTTP/SQL、真实模型/MCP 或业务库迁移。

2026-11-26 T15 前端契约、策略/知识/规划资料页面实现与自测完成（分支 `t15-frontend-workbench`，隔离工作区 `D:/project_git/t15`）：新增 `domain/agent-common.ts`/`agent-run.ts`/`agent-strategy.ts`/`knowledge.ts`/`manual-plan.ts`、`shared/api/agent-workbench-contract.ts`/`agent-http-api.ts`/`agent-mock-api.ts`、策略池/研究知识/规划资料三页面及测试；`WorkbenchApi` 仅并入 C8.1 `AgentCatalogApi`，`AgentRunApi` 只声明。HTTP 固定同源 `/api/v1`，先 bootstrap 会话并注入 CSRF，204 归档不读正文，未知副作用 401 不重放；Vite 增加开发/preview `/api` proxy；Mock 显式 `mock_demo_only`，Hybrid 失败不回落。验证：新增聚焦 15 passed，前端完整 Vitest 48 files/347 tests passed，lint、typecheck、生产 build 通过；未执行真实 HTTP/SQL、浏览器 e2e、真实模型/MCP 或业务库迁移。自测为 `verified`。首轮正式审查为 [changes_requested](superpowers/reviews/manual-agent/T15-review-result.md)，T16 暂缓。

2026-11-26 T14 R4 正式复审仍判 `changes_requested`（1 P2；报告 `T14-rereview-7c0a130.md`）后，R5 修复落地：重验幂等标记在返回前核对引用版本的工作台、指纹与目标计划，同一 run/revision 换计划返回稳定 `manual_plan_revalidation_conflict`，不返回首个计划结果、不追加版本；同计划重领复用和独立 run 重新取价保持。另让会话 Cookie Max-Age 使用会话管理器时钟，消除固定时钟测试下 1 秒过期的波动。新的实现/验证 tip 与复审范围见 `docs/superpowers/reviews/manual-agent/T14-rereview-r5-request.md`；在用户传回原审查助手正式通过结论前，T14 仍为 `awaiting_review`，T15 不得开始。首轮至第四轮审查记录保留在进度、契约 C8.3–C8.7 和对应复审请求中。

2026-11-26 T14 R3 正式复审仍判 `changes_requested`（1 P1 + 2 P2；报告 `T14-rereview-85364b7.md`）后，R4 修复落地：重验使用与检查版本同事务的 run/revision 内部标记，迟到留言重排或重领复用已持久化版本，不再次取价或追加第二个版本；200 响应中的零价/负价报价按已知失败结算 FAILED；研究模式装配不再强制要求单端点 `get_quote`，开启手动规划时才在 worker 创建前明确拒绝。新的实现/验证 tip 与复审范围见 `docs/superpowers/reviews/manual-agent/T14-rereview-r4-request.md`；在用户传回原审查助手正式通过结论前，T14 仍为 `awaiting_review`，T15 不得开始。首轮至第三轮审查记录保留在进度、契约 C8.3–C8.6 和对应复审请求中。

2026-11-26 T14 R2 独立复审仍判 `changes_requested`（2 P1 + 3 P2；报告 `T14-rereview-100639f.md`）后，R3 修复落地：图在确定性重验、关闭规划旧任务和已回答 AP-01 恢复前先构建并应用待处理留言，重验只执行一次；未应用留言存在时准备阶段不可恢复失败以 FAILED 终结，避免 coordinator 无限 `messages_pending` 重排；恢复路径与采纳 SQL 都重做运行产品核对；MCP 可用性改为宿主监听后的后台探测并支持临时不可达恢复；规划报价只接受单端点 `get_quote`，已知 HTTP/响应失败结算 FAILED、网络结果未知结算 UNKNOWN；规划池/refs 改为单事务三态读取。新的实现/验证 tip 与复审范围见 `docs/superpowers/reviews/manual-agent/T14-rereview-r3-request.md`；在用户传回原审查助手正式通过结论前，T14 仍为 `awaiting_review`，T15 不得开始。首轮/第二轮审查记录保留在进度、契约 C8.3/C8.4 和对应复审请求中。

2026-11-26 T14 第二轮复审仍判 `changes_requested`（3 P1 + 4 P2；报告 `T14-rereview-75cffef.md`）。R2 修复已落地：消息先构建上下文后应用水位、规划报价单端点单次传输、FINALIZE 计划产品绑定、MCP 端口探测、事实证据/内联标记校验、SSE 游标上界、pool/refs 单快照、关闭规划时的公开决策与旧 AP-01 响应门禁。新的实现/验证 tip 与复审范围见 `docs/superpowers/reviews/manual-agent/T14-rereview-r2-request.md`；在用户传回原审查助手正式通过结论前，T14 仍为 `awaiting_review`，T15 不得开始。首轮审查（6 P1 + 6 P2）与 R1 修复记录保留在进度、契约 C8.3 和 `T14-rereview-request.md`。

2026-11-25 T14 安全产物、受限 HTTP/SSE 与生产装配实现（首轮自测）：新增 `reports/interactive.py`、`agent/interactive/artifacts.py`、`tools/planning_tool.py`、`api/agent_session.py`、`api/agent_responses.py`、`api/routes/{agent_runs,strategies,knowledge,planning_profiles,manual_plans}.py`、`infrastructure/interactive_agent.py` 及共享依赖/测试。公开产物只含 `market_report`/`decision` 安全内容或 `plan_ref`，内部 `context_manifest` 永不投影；AP-01 使用计划语义材料并可从 ANSWERED 审核恢复，非采纳回答在终态收尾。本地会话为 HttpOnly SameSite=Strict Cookie + CSRF，读写分别校验会话/Origin/Host，工作台固定为 C1 常量。规划工具只返回引用、readiness 和阻断检查名，阻断/过期/服务拒绝返回 degraded。`build_interactive_components` 组合 SQL 仓储、预算/证据/上下文、工具/MCP、模型图、规划/产物服务和 worker；`create_app` 仅在旗标与数据库可用时装配并由同一 lifespan 启停。未验证真实模型、真实 TCP MCP 发送、前端、浏览器 e2e、业务库迁移和完整进程恢复；功能旗标默认关闭，不能宣称产品手动规划闭环已上线。验证与审查材料见 `docs/superpowers/reviews/manual-agent/T14-review-request.md` 和进度文件。

2026-11-17 T11 模型驱动研究与原生 Tool Calling 模块实现（自测 `verified`；原审查助手复审通过，`reviewed_tip=7c1f336`、`reviewed_tree=dacff63`）：新增 `agent/interactive/model_port.py`、`deepseek.py`、`prompt.py`、`graph.py`、`state.py`，并在 `worker.py` 增加 `runner` + `audit_coordinator` 注入路径。模型端口返回 ToolBatch/控制提案/最终分析；每次模型决策经 C5 预算预留、发送提交和成功/失败/未知结算，工具只经 T09 `ToolGateway`，最终分析只经 `AnalysisArtifactStager` 协议暂存。控制提案经纯 `DecisionPolicy` 分类，禁止交易/自批/私有账户；需要澄清或审核时只创建 preparing 待办，片段立即结束，等待期间不轮询模型。模型适配器用 `httpx.MockTransport` 验证真实原生请求中的工具 Schema、tool_call_id 回填、thinking disabled、4096 输出上限、usage 未知不写零、四个工具调用上限、超长响应和错误分级；未调用真实模型或外部 MCP。图状态只保存阶段/计数/结果类型/引用；live tool turn 不进入 checkpoint。当前未接入生产 lifespan/HTTP/前端，固定研究路径仍无模型工具调用，未生成订单、数量、资金或 TradeIntent。首轮正式审查 3 项及复审 R1/R2 剩余问题（mark_sent 等待期活动准入、压缩响应解码前拒绝）已修复并补回归。自测：新增 36 项、交互式/安全/治理聚焦 242、快速后端 1196、独立 PostgreSQL full 1435 passed；Ruff/格式/Pyright/架构门禁/迁移链通过；详细证据见 `docs/superpowers/reviews/manual-agent/T11-review-request.md`。

2026-11-19 T13 规划服务、可实施状态、跨计划占用与手工反馈模块实现（首轮正式审查 `changes_requested`，第二十四次复审 `approved`）：新增 `trade_planning/service.py`、`readiness.py`、`commitments.py`、`feedback.py`、`ports.py`，不可变 `ManualTradePlan`/`PlanAdoption`/`PlanCommitment`/`PlanningResult`/`ManualPlanView` 类型，`SqlAlchemyManualPlanRepository` 的 stage/read/read_version/feedback/commitment 处理，`agent_commit_coordinator.py` 的 AP-01 原子采纳，以及 `0028_manual_plans` 前向迁移。计划语义指纹不含报价观测时刻；重验用新报价追加检查版本但不延长计划有效期、不重开旧终态、不自动重新采纳。readiness 在读取时按服务器时刻、当前池代次、采纳和占用派生，失败/未知/过期/代次变化均不能因批准变绿；同池 active/unresolved 占用由部分唯一索引和池行锁保证唯一，未知执行/部分成交不自动释放。反馈固定 user_reported，缺退出/费用/部分成交的净收益为 None；占用只接受“未执行且无挂单”明确声明或覆盖原计划名义占用的最新完整资料承接。首轮聚焦 50 passed、阶段 301、后端 full 1563 passed；首轮正式审查 `T13-review-result.md` 判定 F1–F11 与占用契约缺口 `changes_requested`。第一次修复 `a4f04d4` 增加 AP-01 精确版本绑定、终态审计预检、当前 C3 refs 核对、历史版本失效、迟到反馈重占用、市价 blocked 持久化、合约乘数、计划正文不可变、暂存后权威视图、池锁内请求重放、复合外键/状态形状/检查行核对，以及 `closed_after_execution` 完整平仓路径。第二十二次复审又判定 MM1–MM3：历史更正计数、`untagged` 身份碰撞、无普通风险行时数量校验；修复 `2e2ba47` 后 T13 聚焦 130、阶段 381、独立 PostgreSQL full 1643 passed / 0 failed / 0 skipped；Ruff/格式/Pyright/架构门禁/迁移链通过，迁移 head 为 `0028_manual_plans`。未接入 HTTP/SSE/前端/生产 lifespan、未调用真实模型/私有账户/交易所，未验证真实规则持续可用性、真实用户资料或收益；首轮审查请求 `T13-review-request.md`，正式报告 `T13-review-result.md`，第一次复审请求 `T13-rereview-request.md`、报告 `T13-rereview-a4f04d4.md`；第二次复审请求 `T13-rereview-request-b3104ca.md`、报告 `T13-rereview-b3104ca.md`；第三次复审请求 `T13-rereview-request-0decefe.md`/`T13-rereview-0decefe.md`；第四次复审请求 `T13-rereview-request-5f0a36a.md`/`T13-rereview-5f0a36a.md`；第五次复审请求 `T13-rereview-request-89fa4d0.md`/`T13-rereview-89fa4d0.md`；第六次复审请求 `T13-rereview-request-3861e2c.md`/`T13-rereview-3861e2c.md`；第七次复审请求 `T13-rereview-request-6c0b318.md`/`T13-rereview-6c0b318.md`；第八次复审请求 `T13-rereview-request-491964f.md`/`T13-rereview-491964f.md`；第九次复审请求 `T13-rereview-request-1fa3285.md`/`T13-rereview-1fa3285.md`；第二十二次复审请求 `T13-rereview-request-2e2ba47.md`。第二十二次复审又判定 NN1（已更正完整反馈仍可作新平仓依据）与 NN2（历史更正仍计入身份/数量）为阻断问题；修复 `8254820` 在 `_validate_closed_feedback` 中拒绝已更正依据，并从历史身份集合、历史入/出上限、后续失效扫描和风险分组排除历史/本次 corrected，保留数据库候选计数修复；新增 10 个函数/16 个用例的永久回归（NN1、NN2①–③、MM2、MM3、A/B），旧版本 worktree 复现 4 failed/12 passed，修复后 16 passed；T13 聚焦 146、阶段 397、隔离 PostgreSQL full 1659 passed / 0 failed / 0 skipped；状态仍为 `verified`/`awaiting_review`，T14 暂缓。第二十三次复审请求 `T13-rereview-request-8254820.md`。第二十三次复审又判定 OO1（数据库直接表写仍可用已更正反馈提交新平仓处理）为剩余一致性问题；修复 `e270d81` 在 `0028_manual_plans` 增加延迟约束触发器，提交时拒绝历史 `corrected` 反馈作为新 `closed_after_execution` 依据；新增 2 个永久 PostgreSQL 正反用例，旧版本 worktree 复现 1 failed/1 passed，修复后 2 passed；T13 聚焦 148、阶段 399、隔离 PostgreSQL full 1661 passed / 0 failed / 0 skipped；状态仍为 `verified`/`awaiting_review`，T14 暂缓。第二十四次复审请求 `T13-rereview-request-e270d81.md`。2026-11-25 用户传回第二十四次正式复审结论 `approved`（`reviewed_tip=e270d81`、`reviewed_tree=800eb3b`，报告 `T13-rereview-e270d81.md`）：OO1 关闭，T13 后端模块及测试库迁移通过，可进入 T14；HTTP/前端/生产装配、业务库迁移和真实账户/交易仍未验收。当前状态为 `verified`/`approved`。2026-11-25 按用户指令将 `t13-manual-plans` fast-forward 合并到 `main`（T13 合并 tip `56b65e6`），本次 main 文档提交推送 `origin/main`。

2026-11-20 T12 确定性数量、成本、保证金和操作分支模块实现（自测 `verified`，正式审查 `approved`）：新增 `trade_planning/contracts.py`、`sizing.py`、`order_rules.py`、`margin.py`、`risk_checks.py`、`checklist.py` 及 76 项合成测试。数量求解使用显式 80 位 Decimal localcontext 和 18 位结算量化（风险/保证金向上、收益/比率向下）；风险额度取政策与资料多项最小值，数量只向下取整，最小数量/名义额冲突阻断而不加量或移动结构。入场带按 tick 向内取整，止损/目标按 `strict`/`conservative_one_tick` 处理；市价单必须有位于入场带且与报价/滑点上界一致的最大不利成交价。保证金证据按用户声明的交易所预览标记，只接受与本次产品/方向/入场价/数量/名义额/初始保证金一致的预览，强平检查仅核对止损方向，不保证不会强平。清单输出程序验证/用户声明/人工核对分层、未成交/部分成交/跳价/超时/到期分支和阻断项，固定 manual 模式，不含 TradeIntent、订单号或自动发/撤单入口。实现未接入 HTTP、持久化、计划采纳/资金池占用、readiness 或生产 lifespan；无新增依赖或迁移，迁移 head 仍为 `0027_agent_segments`。首轮正式审查对 `ef198f8` 判定 `changes_requested`（2 P1 + 6 P2）：退出腿类型/过滤器、SizingResult 材料绑定、清单检查集合完整性、结算后比率、缺项 unknown、日损跨 UTC 午夜、保证金预览入场价/数量/产品/方向绑定、市价边界 Decimal 精度均已补强并加入报告反例回归；历史 T03 保证金快照/请求指纹按 fields_set 保持兼容。复审 R1–R5 又修复：接受 T03 分别写入后的当前池代次、强平仅在预览适用后比较、保守一格调整量高精度、缺模式仍显示已知占用冲突、冻结草稿不物化省略字段；并补 T03 `resolve_refs`→T12 `PlanningRequest` 的真实 SQL 回归。修复后验证：全部 trade_planning 92 passed、阶段（含 T01/T03 SQL 与安全）205 passed、quick 后端 1273 passed、独立 PostgreSQL full 1513 passed / 0 failed / 0 skipped，Ruff/格式/Pyright/架构门禁/迁移链通过。实现 tip、准确 diff 与证据见 `docs/superpowers/reviews/manual-agent/T12-review-request.md`；2026-11-20 原审查助手复审通过（`reviewed_tip=9a55aad`、`reviewed_tree=ddb94ce`，报告 `T12-rereview-9a55aad.md`），T12 当前 `verified`/`approved`，按用户指令合并到 `main`；T13 未实现。

2026-11-17 原审查助手复审通过 T10（已 fast-forward 合并到 `main`，合并 tip `53913d4`）：首轮 `690d726` 的 R1/P1（参数化 Content-Type 绕过 JSON 上限）与 R2/P2（非 ASCII Authorization 头返回 500）已关闭；当前 `reviewed_tip=b5509ac`（tree `c2f504`），复审未提出新的阻断项。修复后 MCP 聚焦 32、阶段 183、quick 后端 1160、full 后端 1399 passed；首轮接受的辅助测试提交 `619fe2c` 保持。T10 状态为 `verified`/`approved`，审查请求 `docs/superpowers/reviews/manual-agent/T10-review-request.md`、结论 `T10-review-result.md`。仍未接入模型图/HTTP/前端/生产 lifespan，不自动进入 T11。

2026-11-17 T10 本地只读 MCP 适配实现（首轮 changes_requested，复审通过）：新增 `infrastructure/mcp/` 的固定端点登记/进程内凭据、Streamable HTTP 有界传输、官方 SDK 客户端和同进程只读 `read_strategy_definition` 服务；新增 `mcp==2.3.0` 与 `httpx2>=2.10.0,<3` 生产依赖并锁定传递依赖，既有 LangGraph/checkpoint/langchain 版本未变。传输层拒绝未登记目标、3xx、超过 64 KiB 的 JSON/SSE 单事件和单次调用超过 64 个实际请求；JSON 增量读取，SDK 内部请求逐次计数。MCP 工具必须经 T09 `ToolGateway` 预算/目录/fence 守卫，`McpToolClient.call` 未绑定网关时直接失败。首轮正式审查对象 `690d726` 判定 `changes_requested`：R1 参数化 Content-Type 将 `application/json; profile="text/event-stream"` 误判为 SSE 而绕过 64 KiB JSON 上限；R2 非 ASCII Authorization 头使 `hmac.compare_digest` 抛 `TypeError`，返回 500。已新增失败回归并修复：媒体类型按分号前精确判断，仅 `text/event-stream` 走 SSE；鉴权候选按 latin-1 还原 bytes，非 latin-1 直接失败。修复后 MCP 聚焦 32、阶段 183、quick 后端 1160、full 后端 1399 passed（专用 PostgreSQL 17），Ruff/格式/Pyright/架构门禁全绿；另以 `619fe2c` 单独修复 T06 测试夹具时钟（经审查接受）。未新增数据库迁移，未接入模型图/HTTP/前端/生产 lifespan，未调用真实模型或外部 MCP。自测状态为 `verified`（详见进度文件和审查请求）；2026-11-17 用户传回原审查助手复审通过结论（`reviewed_tip=b5509ac`，tree `c2f504`），当前正式审查状态为 `approved`。

2026-11-17 原审查助手正式通过 T09：首轮 1 P1 + 4 P2 已关闭，`reviewed_tip=063e8a3`；开发修复后聚焦 108、交互式 87、阶段 307、quick 后端 1127 passed，审查阶段独立 PostgreSQL 验证 C5/片段/恢复 33、SQL 网关 14、后端 full 1366 passed（记录 `T09-sql-verification.md`）。当前 `verified`/`approved`，按用户指令提交并 fast-forward 合并到 `main`；未进入 T10/T11，未改变自动交易限制、默认审核或生产工具循环范围。

2026-11-17 按用户要求补充 T09 真实 PostgreSQL 独立验证：已准备隔离测试实例并通过受限角色预检，既有 C5/片段/进程恢复回归 33 项通过，新增网关与真实 SQL 账本集成回归 14 项通过；完整后端入口 1366 项通过（0 失败、0 跳过），详见 [T09 SQL 验证记录](superpowers/reviews/manual-agent/T09-sql-verification.md)。本次只新增测试与验证说明，不修改生产实现，不自动调整 `implemented / awaiting_review`，不进入 T10/T11；此前测试库缺失的记录保留为历史证据。

2026-11-17 T09 受控工具守卫与内部研究工具模块实现（后续已正式通过，见上条）：新增 `agent/interactive/tools/` 的 `RegisteredTool`/`ToolRequest`/`ToolResult`/`ToolObservation`、不可变 `ToolRegistry`、串行 `ToolGateway` 与六个只读研究工具（读取冻结行情、批准新闻摘要、技术事实、所选策略评估、研究知识检索、策略定义）。每次调用核对运行修订/取消/策略与工具目录版本，校验受限参数 Schema 与当前币种/周期范围，再在 C5 账本预留 TOOL 步骤并提交发送；结果经输出 Schema、8 KiB 摘要、来源/未来时间校验后成功/失败/未知结算，拒绝和失败保留稳定原因，重复逻辑步骤不二次调用处理器。同步把架构门禁扩展到 `agent_runs`/`research`/`trade_planning` 的适用隔离，并保持 `governance/` 无工具路由；未新增依赖或迁移。首轮审查 1 P1 + 4 P2 已修复；修复后聚焦 108 项、交互式模块 87 项、阶段回归 307 项、quick 后端 1127 项通过；本机 Docker/PostgreSQL 不可用，未执行数据库、后端 full、HTTP/前端或真实模型/MCP 验证，不能宣称生产工具循环或完整验收已交付。审查请求 `docs/superpowers/reviews/manual-agent/T09-review-request.md`；首轮受审 tip `2674f16`，修复 tip `063e8a3`，SQL 验证增量 `a9d19df`；2026-11-17 原审查助手正式通过（`reviewed_tip=063e8a3`），当前 `verified`/`approved`。

2026-11-07 T00 治理内核命名迁移：后端 `app/harness/` 迁至 `app/governance/`，`HarnessRuntime`/`HarnessPolicy`/`HarnessCapability`/`HarnessRunKind`/`HarnessRunRequest`/`HarnessPolicyViolation`/`HarnessWorkflow` 及两个 `Harnessed*` 服务分别改为 `Governance*`/`Governed*` 命名；测试迁至 `tests/governance/`，导入、装配、AST 安全门禁与当前规范同步更新。`HarnessAudit*` 存储类型、表/审计事件值、`harness_*` 错误码、日志事件名及拒绝日志 `error_type` 保持历史值，以兼容既有观测与审计读取。复审阶段已在专用测试库通过 full（后端 1017 passed），并完成旧报告/审计读取 SQL 回归 34 passed；开发状态保持 `implemented`，等待原审查助手复审，不自行标记 `verified`。

2026-11-07 原审查助手复审通过 T00（`reviewed_tip=f870de1`），随后以 fast-forward 将任务分支合并到 `main`。T00 状态为 `verified`/`approved`；下一审查单元须等待用户明确指定，不自动进入 T01。

2026-11-08 T01 策略包版本与已有规则评估基础实现：新增版本引用/证据 epoch 公共类型、策略草稿/发布/归档目录、受限参数 Schema、只读评估器端口与既有技术突破规则适配器，并新增 `0019_strategy_catalog` 前向迁移（含发布不可变触发器）。原审查助手首轮判定不通过后，已修复相同 request_id 并发重放、嵌套证据/策略内容快照重验及参数 Schema 根节点校验，并补充真实 PostgreSQL 双会话并发回归；修复后后端 full 为 1049 passed。原审查助手已于 2026-11-08 复审通过（`reviewed_tip=159a43b`），T01 代码与复审文档以 fast-forward 从 `e12de3a` 合并到 `main`；T01 状态为 `verified`/`approved`。该能力尚未接入 HTTP API 或前端，不改变当前运行边界、默认审核、自动交易限制或产品规划支持范围；下一审查单元等待用户明确指定，不自动进入 T02。

2026-11-09 T02 可用的关键词 RAG 实现：新增版本化知识文档/不可变版本/分块词项数组、确定性 NFKC 英文词与中文双字词索引、固定 4:1 标题/正文评分、GIN 交集检索、请求幂等与归档历史读取，并新增 `0020_research_knowledge` 前向迁移（正文/分块不可变触发器、工作台/状态/时间/范围过滤）。首轮实现聚焦 30 passed、阶段回归 126 passed、后端 full 1079 passed；独立审查判定 P1（已发布版本仍可追加分块）和 P2（锁等待前采样发布时间）不通过。修复提交 `8835a1d` 增加分块 INSERT 数据库防护、发布/检索的分块集合与版本正文一致性校验、锁后时间采样和受控锁等待回归；修复后聚焦 40 passed、阶段回归 136 passed、后端 full 1089 passed / 0 failed / 0 skipped，架构门禁 38 文件无 findings。原审查助手已于 2026-11-09 复审通过（`reviewed_tip=8835a1d`），T02 代码与复审文档以 fast-forward 从 `fed38bd` 合并到 `main`；T02 状态为 `verified`/`approved`。该能力尚未接入 HTTP API、前端或 Agent 工具循环，未验证真实知识库召回质量、真实模型质量或业务库迁移，不改变当前运行边界、默认审核、自动交易限制或产品规划支持范围；下一审查单元等待用户明确指定，不自动进入 T03。

2026-11-09 T03 规划资料、政策与受支持产品规则实现：新增 C3 本地规划资料/风险政策/成本/保证金证据/公开规则快照契约、单工作台资金池与 generation、请求幂等、不可变版本查询和 BTC/ETH USDT 线性永续逐仓支持目录；新增 Binance USDⓈ-M `exchangeInfo` 类型化读取与真实 `PRICE_FILTER`/`LOT_SIZE`/`MARKET_LOT_SIZE`/`MIN_NOTIONAL` 解析，旧准入方法保持兼容；新增 `0021_planning_inputs` 前向迁移（资金池唯一工作台、版本/请求不可变触发器）。首轮正式审查判定 4 项 P2 不通过后，修复提交 `4f0e7ae` 增加冷却状态显式三态、规则刷新带锁重放、缓存来源时间和网关异常转换；第二轮正式审查判定 1 项历史快照 P2 不通过后，修复提交 `023e5a2` 按 `model_fields_set` 版本感知校验首轮快照原指纹、历史序列化和旧请求指纹兼容；第三轮正式审查判定 1 项旧请求重放 P2 不通过后，修复提交 `8d75a7a` 允许历史 Draft 读取但首次写入严格校验，同时匹配首轮缺字段/第二轮显式 null 两种请求指纹，并用两版实际生成的 fixture 覆盖重放、冲突和并发。修复后纯契约/规则 23 passed、SQL 16 passed、阶段回归 183 passed、后端 full 1128 passed / 0 failed / 0 skipped，架构门禁 38 文件无 findings，迁移 head 为 `0021_planning_inputs`。自测状态为 `verified`，正式审查状态为 `approved`（用户于 2026-11-10 传回原审查助手正式通过结论，`reviewed_tip=8d75a7a`；第三轮受审 tip `023e5a2`，第二轮受审 tip `4f0e7ae`，首轮受审 tip `144e501`）。T03 代码与复审文档以 fast-forward 合并到 `main`。尚未接入 HTTP API、前端或规划数量/风险计算，未迁移业务库，未验证真实公开规则持续可用性、真实产品规则发布或实盘可实施性；不改变自动交易限制、默认审核或现有模拟盘/回测范围。T04 须等待用户明确指定，不自动开始。

2026-11-10 T04 持久任务、修订与安全事件实现：新增 C4 `RunInput`/`RunSnapshot`/`RunStatus`、`AgentRunError`、请求内容指纹、`AgentRunRepository.enqueue/get/list_events`、薄 `AgentRunService.start`、任务内安全事件白名单与游标分页，以及 `0022_agent_tasks` 前向迁移（线程、任务、不可变修订/请求映射/事件、证据/产物前向表、队列单例、owner/lease/终态/删除触发器）。请求键按工作台隔离，同键同内容重放、异内容冲突，不同请求键不按币种合并；全局可运行容量 20，等待态不占运行并发；父任务必须终态且同会话，终态后新工作通过 `parent_run_id` 关联。T04 尚未接入消费者、HTTP API、人工审核/消息、证据冻结或产物提交；`agent_evidence_epochs`/`agent_artifacts` 仅按 C9 预留，未写入占位成功行。聚焦 18 passed、阶段回归 315 passed、后端 full 1146 passed / 0 failed / 0 skipped，Ruff/格式/Pyright/架构门禁全绿，迁移 head 为 `0022_agent_tasks`。自测状态为 `verified`，正式审查状态为 `awaiting_review`（`implementation tip=2e17368`；审查请求 `docs/superpowers/reviews/manual-agent/T04-review-request.md`）。未迁移业务库，未调用真实模型、访问私有账户或发起真实交易；T05 须等待原审查助手正式通过，不得自动开始。

2026-11-10 T04 P2 修复（正式审查不通过后）：正式审查发现请求指纹在 PostgreSQL JSONB 往返后不稳定（`1e20` 被规范成整数、`-0.0` 规范成 `0.0`），导致合法请求在入队重读、`get` 或同键重放时误报 `integrity_violation`。修复不修改 schema/迁移、不重写历史：仓储先由 PostgreSQL 生成 JSONB 规范文本，再移除 `request_id` 并稳定哈希；读取时从 `agent_run_revisions.input::text` 使用同一算法校验，并以精确旧哈希兼容首轮稳定数值行；旧行若含已规范化数值则 fail-closed，不用重读值重算旧哈希放行。新增真实 PostgreSQL 回归覆盖 `1e20`、`-0.0`、`0.5` 和嵌套参数，验证首次入队、新仓储 `get`、同键重放不增任务/事件、同键异参冲突、默认值重放，以及旧稳定行兼容/旧规范化行拒绝。P2 修复 tip 为 `0df86fe`（`fix: stabilize agent request fingerprints across jsonb`）；聚焦 21 passed、后端 full 1149 passed / 0 failed / 0 skipped。该修复当时等待复审；正式通过记录见下一条。

2026-11-10 原审查助手复审通过 T04（`reviewed_tip=0df86fe`），代码/复审文档以 fast-forward 从 `9e45d77` 合并到 `main`，合并 tip 为 `35617bf`；T04 状态为 `verified`/`approved`。该能力尚未接入消费者、HTTP API 或前端，未迁移业务库，不改变自动交易限制、默认审核或现有模拟盘/回测范围。不自动开始 T05；下一审查单元须等待用户明确指定。

2026-11-11 T05 首轮实现（已被下一条正式审查修复取代）：新增 C4 `RunFence`/`ExecutionContext`/`SegmentOutcome`/`CompletionDecision`/`PlanAdoptionProposal` 纯类型与 C5 `AttemptRequest`/`StepAttempt`/`AttemptResult`/`BudgetLedger`/`BudgetStatus`；新增 `agent_steps`、`agent_attempts`、`budget_authorizations`、`budget_reservations` 四表与 meter 账本，以及 `0023_agent_attempts` 前向迁移（步骤/尝试身份不可变、终态触发器、单片段活动记录、初始/追加授权形状约束）。逻辑步骤在发送前由 run/revision/动作序号/输入指纹/类别确定，真实发送独立 attempt；预算按任务累计，初始档逐字落实模型 8、工具 12、累计输入/输出 98304/32768、活动 600 秒、传输 64 次，部署硬上限 32/48/393216/131072/1800/256；每次检查均在任务行锁与数据库时钟 fence 下预留，prepared 才允许提交发送，未知调用保留最坏预留且不自动重放，已知 usage 才按实际结算。AP-05 追加授权采用绝对上限、单调不减、硬上限与授权引用幂等；活动时间按片段记录并保留 15 秒安全余量，不改变交易资金。首轮聚焦 33 passed、阶段回归 177 passed、后端 full 1175 passed / 0 failed / 0 skipped，迁移 head 为 `0023_agent_attempts`；首轮正式审查随后判定 4 项 P2 不通过。该条记录保留首轮证据，不再代表当前状态；修复见下一条。

2026-11-11 T05 正式审查 4 项 P2 修复：正式审查判定 F1（实际用量超限后已有 prepared 仍取得发送许可）、F2（修订推进后旧 unknown 无法凭有效回执结算）、F3（prepared→failed 契约/仓储/数据库不一致）、F4（数据库允许未结算 Token 提前写 actual 释放预留）不通过。开发端先在真实 PostgreSQL 复现四项（F1 的 mark_sent 未拒绝、F2 的 attempt_not_found、F3 的 invalid_attempt_transition、F4 的直接 SQL 未报错），随后提交 `bd2a59d`：发送前增加 `validate_send_fits`，只检查当前累计是否越限、不重复加已有预留；`settle` 允许当前 owner 新围栏对同 run/workspace 的历史已发送尝试凭可验证回执对账，同时旧 worker/旧 prepared 发送仍拒绝；prepared→failed 定义为发送前失败，保持 `sent_at=NULL`、不保存 usage/回执、保留 attempt 计数但把次数/Token meter 置为 `released`；新增 `0024_agent_attempt_hardening`，以 INSERT/UPDATE 共用 CHECK 约束 meter/state 下的 actual 形状，并保留次数 meter 在 charged 时合法 actual=1。复审修复后聚焦 40 passed、阶段回归 184 passed、后端 full 1182 passed / 0 failed / 0 skipped，迁移 head 为 `0024_agent_attempt_hardening`；T06/T07/T13 计划迁移号顺延为 `0025_agent_interactions`/`0026_agent_segments`/`0027_manual_plans`。自测状态为 `verified`，正式审查状态仍为 `awaiting_review`（`implementation tip=bd2a59d`；首轮 tip `249a8ad`；审查请求 `docs/superpowers/reviews/manual-agent/T05-review-request.md`，正式报告 `T05-formal-review.md`）。未取得原审查助手对修复版本的正式通过结论，不进入 T06/T07；未迁移业务库、未调用真实模型或访问私有账户。

2026-11-11 T05 复审 R1 修复：复审发现次数 meter 的 `state='settled' AND actual_amount=1` 分支在 actual 为 NULL 时得到 SQL NULL，CHECK 会放行“已结算但无实际量”的直接 INSERT；同时既有直接 INSERT 回归复用了 `(attempt_id, meter)` 唯一键，宽泛 DBAPIError 不能证明形状约束。开发端先在真实 PostgreSQL 复现 R1（settled+NULL 的 count meter 直接 INSERT 未被拒绝），随后提交 `f9454ad`：不修改已提交的 0023/0024，新增前向 `0025_agent_attempt_shape_fix` 替换同一 CHECK，显式要求次数 settled 的 `actual_amount IS NOT NULL AND actual_amount = 1`；同步 ORM。回归改用无冲突的合成模型尝试，覆盖 settled+NULL 拒绝、settled+1 合法、charged+1 合法，并断言 SQLSTATE 23514 与约束名；原有 F1–F4 保持。修复后聚焦 41 passed、阶段回归 185 passed、后端 full 1183 passed / 0 failed / 0 skipped，迁移 head 为 `0025_agent_attempt_shape_fix`；T06/T07/T13 计划迁移号顺延为 `0026`/`0027`/`0028`。自测状态 `verified`，正式审查仍 `awaiting_review`（`implementation tip=f9454ad`；首轮 tip `249a8ad`，上轮修复 tip `bd2a59d`；审查请求 `T05-review-request.md`，复审报告 `T05-rereview-bd2a59d.md`）。未取得原审查助手对修复版本的正式通过结论，不进入 T06/T07；未迁移业务库、未调用真实模型或访问私有账户。

2026-11-11 原审查助手最终复审通过 T05（`reviewed_tip=f9454ad`，报告 `T05-rereview-f9454ad.md`）：原 F1–F4 与 R1 无未关闭阻断发现；代码审查范围累计 16 个文件、+4407/-6，迁移 head `0025_agent_attempt_shape_fix`。T05 状态为 `verified`/`approved`，代码/批准文档以 fast-forward 合并到 `main`（合并 tip `cbffb4f`）并推送远端。通过结论仅针对 T05 当前 tip；T06 人工审核、T07 claim/heartbeat/恢复、真实模型/工具/MCP 发送、供应商回执真实性与绑定、产物持久化、HTTP/前端和业务库迁移仍未验收；不改变自动交易限制、默认审核或现有模拟盘/回测范围。

2026-11-12 T06 人工审核、连续消息与取消一致性自测完成（当前修复 `implementation tip=dea9848`，首轮 `1ec0a72`，分支 `t06-agent-interactions`）：新增 C5 `HumanInteraction`/`InteractionResponse`/`FeedbackReceipt`、`InteractionService`/`MessageService`、纯 AP-01 至 AP-07 分类（AP-07 当前明确不可用）、preparing/pending/answered/applied/expired 待办、材料指纹与状态号 CAS、请求键幂等、单任务活跃待办唯一约束、消息 recorded/applied 水位、running 取消标记与 queued/等待态原子取消，以及 `0026_agent_interactions` 前向迁移；running 取消后新预算预留和发送许可被拒绝，已发送尝试仍可结算真实用量；消息回执只表示记录，审核回执固定 `recorded`/`adoption_applied=False`，不宣称计划已应用或已可实施。首轮正式审查对 `1ec0a72` 判定 F1（P2）不通过：合法状态推进可改写或擦除已记录的 `published_at/responded_at`。修复直接在未合并的 0026 触发器中保护已写入阶段时间，并限制每个合法迁移只能首次写入对应时间；新增真实 PostgreSQL 直接 SQL 回归。修复后最终聚焦 51 passed、阶段回归 380 passed、后端 full 1211 passed / 0 failed / 0 skipped / 0 collection errors，Ruff/格式/Pyright/架构门禁全绿，迁移 head 为 `0026_agent_interactions`。自测状态为 `verified`；用户于 2026-11-12 传回原审查助手正式通过结论（`reviewed_tip=dea9848`，复审报告 `T06-rereview-dea9848.md`），T06 当前为 `verified`/`approved`。审查请求 `docs/superpowers/reviews/manual-agent/T06-review-request.md`，首轮正式审查报告 `T06-formal-review.md`。待办 `preparing→pending` 的原子发布、反馈应用、worker 领取/心跳/恢复、计划采纳、HTTP API、前端、真实模型、业务库迁移和实盘可实施性均未验证；不改变自动交易限制、默认审核或现有模拟盘/回测范围，不自动进入 T07。

2026-11-04 报告 `4a89ab15-867e-4c92-8531-697f2d8fca46` 降级诊断与长度压缩修复：三次尝试分别为 `trading_instruction`（3 个驱动/专题字段）和两次 `narrative_length`（3433、2993 字符）；模型在重试后已避开交易措辞，但正文超长未被压缩器救回。修复包括：`headline` 进入压缩候选；压缩到不超过 2500 即接受，不再因未达到 2200 目标而回退原文；极长句无句号时允许退到完整分句；仍超长时按整条程序事实省略并写入限制；Prompt 与重试明确全文不超过 2500、headline/heading 不超过 30 字，并提示描述情绪时也不要用“做多/做空”。新增标题压缩、分句回退、事实按长度省略与交易措辞重试回归；未调用真实模型，运行中容器仍是旧镜像，需重建后再生成本地报告。

2026-11-04 报告 `b6de0fa2-85af-45a9-821a-975b405e0870` 降级诊断与部分事实恢复：该次三次尝试均为 `unbound_numeric_claim`（`numeric_symbol` 与 `chinese_quantity`），不是事实引用与段落证据不匹配；正文已经把数字直接写进叙述，没有可丢弃的 `fact_refs`，因此过滤事实引用不会救回该次。随后实现可定位单条事实引用的部分恢复：未知事实、未知目标、跨证据、重复或单段超额只丢弃该项并保留定性正文，省略数量写入既有 `limitations`；根形状错误仍整份拒绝。正文自由数字按完整句替换为固定省略句，不展示未验证数字；标题、枚举、标签和 timing 仍拒绝，无法保留中文内容或正文长度不足时回退整份降级。圈号等纯枚举符号不再被当作数量；Prompt 与纠错明确禁止中文数量、圈号、罗马数字、分数/上标等写法。新增/更新事实引用、模型、契约与页面回归；未调用真实模型，运行中容器仍是旧镜像，需重建后再生成本地报告。

2026-11-04 事实引用协议与重试诊断优化：综合研究 `structured-v1` 现在只允许 `fact_refs.target` 指向带 `evidence_ids` 的叶子段落，`short_term.thesis`/`long_term.thesis` 不再接受事实引用；每段上限由三条提高到五条，并新增多 evidence 段落与叶子目标示例，明确“fact 的 evidence_id 必须出现在目标段落自身 evidence_ids 中”。政策计数与 ETF 交易日/美元净流量明确为不在 `numeric_facts` 目录中的专题区数值，正文只做定性解释，不得编造 fact_id。拒绝诊断把重复引用与单段超额拆成独立类别，并在纠错请求中追加服务端构造的 target、事实标签和 evidence UUID 提示；完成原因为 `length` 时使用截断专用提示并保存 `model_output_truncated` 类别，完成原因与 completion tokens 进入安全日志。UUID 证据绑定按规范字符串比较，大小写或连字符差异不再误判。新增/更新事实引用、模型提示、契约、API、页面与离线评估回归；未调用真实模型，生产 `max_tokens` 仍为 7000，扩容需真实截断证据后再评估。

2026-11-04 综合研究降级诊断契约修复：本机运行 `4b59b358-381c-449e-a198-6324f8774a49` 在三次模型尝试后降级。日志显示前两次分别因 `fact_refs.11` 的 `fact_evidence_mismatch`、`fact_refs.3/4/5` 的 `duplicate_or_excess_fact_reference` 与 `fact_evidence_mismatch` 被拒，第三次为单条 `schema`；报告已按 `degraded`、`model_invalid_response` 保存，未展示模型正文。排查确认请求输入、行情/新闻/专题冻结与 HTTP 传输正常，失败来自模型输出未满足结构化事实引用协议。同时发现 `ModelValidationFailure` 与前端 Zod/标签只允许旧的六类文本与结构类别；若最终尝试停在新的数值/事实引用类别，降级报告会在保存或前端解码时失败。已将七类事实引用诊断纳入后端白名单、前端 schema 与中文标签，并补充契约、API 与页面回归；页面摘要明确为“最后一次尝试发现 N 项问题”，避免把末次摘要误读为累计问题。随后同日批次完成协议与重试提示优化；未调用真实模型重测接受率。

2026-11-03 独立引用协议真实单案验证（代码基线 `281d4d5`）：经用户要求，仅用当前flash运行 `baseline-history`，上限三次请求，实际三次（含两次格式纠错），耗时48.110秒，输入12745、输出6795 token，usage完整；未提供单价，不估算账单。案例被拒绝，接受0、错误0、额度阻塞0。前两次为 `unbound_numeric_claim`，安全数字类别均为 `numeric_symbol`（分别六处和五处）；第三次在 `fact_refs.3` 触发 `duplicate_or_excess_fact_reference`，即重复引用或同一目标超过三条，不能凭该聚合类别区分两者。拒绝原文未保存，不能推断具体符号或事实值。已在三次上限停止，不自动追加付费请求；本地复核产物无已接受提案，真实基线仍未通过，具名人工质量评分仍未完成。新协议版本指纹与安全诊断留在忽略的本地产物；不能将运行completed或脚本退出0误称为案例通过。

本批离线验证：根目录统一full全部22项通过，后端982项且零跳过，前端lint/typecheck/test/build、迁移与两组离线评估通过；独立测试库临时schema为零且实例已回收。未新增付费模型、浏览器或完整Compose运行证据。

2026-11-03 独立事实引用优化：综合研究改用根级 `fact_refs`（`structured-v1`），正文保持定性，程序验证可见事实、规范目标与段落自身证据后追加完整字段/单位/UTC时段，并在保存前移除数组。最多十六条、同段三条，重复和旧内联token拒绝；压缩保留全部已选事实，不能容纳则拒绝。安全诊断增加固定数值/schema类别并遮蔽未知键。无数据库或前端契约变更，v1/v2固定输入及历史报告不改；本批无付费调用，真实接受率与具名人工复核仍未完成。方案见[独立引用协议](superpowers/plans/2026-11-03-structured-fact-refs.md)。

2026-11-02 新闻条目隔离：逐条隔离已知元数据/时间/URL/英文规范化拒绝，保留合法条目；未知程序异常、网络与安全响应错误仍按整源失败处理。每次请求返回局部安全计数，兼容原有 `fetch_items` 调用；协调器在币种筛选前计算来源窗口覆盖。报告沿用冻结 `limitations` 和 `sourceCoverage`，分别说明读取失败、过滤、空订阅、窗口无内容及预算截取，不新增迁移或改写旧报告。公开源诊断同步反映过滤导致的部分覆盖。

2026-11-01 研究币种同步恢复：新增携带失败任务 ID 的手动重试 API 与管理页操作，目录行锁合并并发请求，迟到的旧失败请求不再排队。单 worker 默认整任务 120 秒、心跳 10 秒、租约 30 秒；领取前回收过期运行，失租取消采集，不自动重放失败任务。页面区分研究资格与最新同步状态，只在有活跃任务时轮询。复用现有表和依赖；设计及验证范围见[同步恢复设计](superpowers/specs/2026-11-01-symbol-sync-recovery-design.md)。

研究运行验收批次：扩展独立 HTTP 工厂，以合成行情和固定模型传输运行真实技术 v2 队列，BTC 完成、ETH 缺配置降级；新增报告刷新、历史列表和新会话读取。回收测试 schema 前先停止 worker/模型客户端。新增真实数据库故障恢复测试，不修改生产 worker、仓储规则或 schema；取消指协程/worker 生命周期，当前不增加用户取消 API，也不自动重放失败任务。

2026-10-31：统一入口新增 `http-e2e`、AST 架构门禁及研究服务流程评估；pytest 安全插件保留失败代码标识，移除参数化值，零执行、缺失或损坏产物不可通过。CI 增加分支 push 触发、真实 HTTP 流程及两套评估/测试摘要归档。该工作不修改生产 schema、依赖锁文件或模型权限，远端 CI 与合并门禁仍需独立验收。

2026-10-27：新增统一质量入口、GitHub Actions 配置、测试库预检和离线契约评估，运行契约见[质量验证](quality-verification.md)。数据库测试仅接受进程显式 `TEST_DATABASE_URL`，不再从 `.env` 自动授权；未修改业务配置、schema 或依赖锁文件。为使格式门禁可用，对 66 个存量文件执行 Ruff 机械格式整理：历史迁移 AST 不变，两处普通函数文档字符串缩进调整，其他格式文件 AST 不变。首次浏览器回归发现两条旧用例填写非 UUID 交易腿 ID，已改为合成 UUID，保持应用契约不变。

研究币种准入失败返回结构化、安全的检查详情，管理页展示后端消息并去重检查提示。公开行情超限、限流和超时使用固定摘要，不透出上游异常原文。Binance 公开 JSON 响应上限调整为 1,500,000 字节，允许原上限以上的正常合约目录，仍拒绝超过新上限的响应。相关回归见[错误接口测试](../backend/tests/api/test_errors.py)、[行情适配器测试](../backend/tests/market/test_binance_usdm.py)、[资金费率测试](../backend/tests/market/test_funding_history.py)、[准入服务测试](../backend/tests/symbols/test_service.py)及[页面测试](../frontend/src/test/research-symbols.test.tsx)。

共享文档按当前代码整理开发入口、数据模式、来源与验证要求。工具会话、诊断文件、测试临时目录及本地备份不属于项目交付文件。

后端全部 248 个 Python 文件（源码、脚本、测试和历史迁移）补充中文注释，说明职责、关键流程、契约、失败路径与设计原因；可添加注释的构建配置同步补充说明。根目录与后端 `AGENTS.md`、[AI 维护指南](ai-maintenance.md)明确 AI Agent 生成代码必须维护详细注释，具体要求见[后端规范](../backend/AGENTS.md#代码注释与-ai-agent-生成原则)。锁文件、严格 JSON/XML 样本、版本标记与冻结技术方法保留原内容；Windows Alembic 配置采用 ASCII 注释以兼容本地编码读取。

## 最近验证

2026-11-04 长度压缩与交易措辞回归：根目录统一 `quick` 的 19 项检查全部通过；后端 915 collected/passed，零失败、跳过或收集错误；前端依赖、lint、typecheck 与 Vitest 通过；离线评估与研究流程评估通过。新增回归覆盖超长 headline 压缩、无句号长句退到分句、达到 2500 上限即接受、按整条事实省略以满足篇幅，以及交易措辞重试提示。未运行数据库 pytest、浏览器验收或真实付费模型；运行中 Compose 容器仍是旧镜像。本批验证结果位于本地忽略产物 `.tmp/quality/length-quick.json`。

2026-11-04 部分事实恢复与降级诊断验证：根目录统一 `quick` 的 19 项检查全部通过；后端 912 collected/passed，零失败、跳过或收集错误；前端依赖、lint、typecheck 与 Vitest 通过；离线评估与研究流程评估通过。新增回归覆盖单条事实丢弃、合法事实保留、自由数字按句省略、非叙述字段仍拒绝、圈号不按数量处理，以及 `b6de0fa2` 同类的 `unbound_numeric_claim` 字段摘要。未运行数据库 pytest、浏览器验收或真实付费模型；运行中 Compose 容器仍是旧镜像。本批验证结果位于本地忽略产物 `.tmp/quality/redaction-quick.json`。

2026-11-04 事实引用协议优化验证：根目录统一 `quick` 的 19 项检查全部通过；后端 906 collected/passed，零失败、跳过或收集错误；前端依赖、lint、typecheck 与 Vitest 通过；离线评估与研究流程评估通过。事实引用、模型、契约、API 与评估工具的聚焦回归另行通过，Ruff、格式和 Pyright 通过。未运行数据库 pytest、浏览器验收或真实付费模型；生产 `max_tokens` 仍为 7000，截断扩容需真实 `finish_reason` 证据后再评估。本批验证结果位于本地忽略产物 `.tmp/quality/fact-refs-quick-final.json`。

2026-11-03 数值协议定向优化：经用户要求先做基线单案诊断，三次均在 `market_overview.summary` 触发 `unbound_numeric_claim`，首次拿到逐次类别；不能据此推断未保存原文中的具体数值。新增 `--case` 并明确单案选择范围；按机器类别解释日期/时刻/周期数字/根数的引用限制，提供同次输入的合法片段及渲染后字符预算。可见目录最多十六条，按来源/字段交错、同组首尾优先，Prompt与渲染器共用规则；完整64条冻结事实和v1/v2输入不改，不允许引用隐藏token，也不把目录筛选冒充证据缺失。方案见[定向优化](superpowers/plans/2026-11-03-numeric-protocol-optimization.md)。

本批诊断与优化验证各三次、合计六次付费请求，均使用当前flash且只运行基线。优化构建期验证仍拒绝：首次schema、后两次分别为概况和短期驱动段的未绑定数字，未获接受；同样三次请求输入由27160降至12140 token（约55%），输出由7863增至8690，不能将输入下降说成总费用下降或质量提高。该次schema路径曾被泛化，随后已修复已知契约字段的安全诊断保留，未知键/错误值仍不回显；不回填旧报告。验证后补充目录预算不等于数据缺失的措辞与回归，未再付费。六次上限已停止，不扩展其他案例，真实协议可用性与具名人工评分仍未完成。

另依据错误位置逐段推进与代码复现，补充多字段有界反馈：原先遇到首个数值问题即停止，现一次提供最多八个位置/九十九个问题，整份候选仍拒绝；未知键和原文不回显，临时部分渲染不返回。两项测试先失败后通过，独立审查验证三项回归及三百个坏字段的封顶拒绝，无剩余P1/P2。此补充只做离线验证，没有追加付费或宣称真实接受率提高。

本批根目录统一 `full` 的22项检查通过（多字段补充前后端947项）；补充后最终根目录 `full --component backend` 的15项全部通过，后端949 collected/passed、零失败/跳过/收集错误，同批前端七项检查通过且未修改前端。最终聚焦183项、Ruff/格式/Pyright通过；独立审查无剩余P1/P2。单案prepare为0次调用，冻结64/可见16、引用示例与字符预算校验通过；v1/v2所有JSON逐字保持，链接与差异检查通过。测试库全部非系统临时schema为0且一次性容器已回收；未改配置、依赖或数据库schema，未推送或执行远端CI。构建期付费结果仍为拒绝，不能将代码检查通过当作真实质量验收。

2026-11-02 付费评估后修复：用户选择保留正文数值，已接入[结构化事实引用与程序渲染](superpowers/plans/2026-11-02-research-factual-consistency.md)。目录由冻结结构化快照/上下文/标量专题生成，模型只选择独占行token，程序渲染完整字段、单位和UTC范围；自由数值与未知/跨证据引用在压缩前拒绝，渲染后复用原长度/交易语言/引用校验。不修改数据库或前端契约，不回写历史报告。未请求专题时非空解读亦被拒绝，沿用 `model_invalid_evidence` 且不重试。独立v2评估输入新增结构化历史K线事实目录，v1保留；尚不能宣称整体语义质量通过。

v2协议构建过程中的真实复测使用当前flash及8次请求额度：1案接受、2案在三次格式尝试后拒绝、1案在一次候选后因总额度阻塞；耗时117.361秒，输入64944、输出18783 token，均有usage。与首轮合计12次请求，未追加费用额度或估算账单。该次报告未保留逐次拒绝类别，无法事后确定具体门禁原因；随后已补充安全的逐次类别/契约字段/计数，并回归真实观测与统计截止分离、无交易日期ETF不猜测绑定。后续改动未再付费复测，各次证据以版本指纹区分。唯一接受的稀疏案例不再生成未请求专题，但辅助复核发现“中性即风险大致对称”的语义仍需质疑；拒绝/阻塞案例不评分，具名人工评分均pending，不能宣称协议可用性或质量验收通过。

本批审查前根目录统一 `full` 的22项检查曾全部通过（后端939项）。独立审查又复现两项P2：压缩在事实内部分号截断、公开上下文误读字段而目录为空，已补失败后通过回归并修复；审查者独立复跑两项通过，无剩余P1/P2。压缩保护完整事实；上下文由真实DTO投影，明确集合参考时刻不代表逐项实际观测。审查后最终根目录 `full --component backend` 的15项检查全部通过，后端941 collected/passed，零失败/跳过/收集错误；同批前端node/npm/依赖/lint/typecheck/Vitest/build七项通过。最后聚焦175项通过；完整范围那次曾读取到修正前测试夹具的类型错误，修正后的类型与全部后端检查已由最终15项入口重新验证，未将失败报告称为通过。

两份旧错误提案离线回放均按未绑定数值拒绝，v2准备四案成功且模型请求为0。全量曾发现安全诊断依赖全局缓存日志器，已通过显式有界诊断回调修复；早期无测试库的3项阻塞由专用库全量覆盖，未称为通过。v1全部JSON字节不变，v2暂存字节/来源SHA/生产事实重建、文档链接与差异检查通过。一次性测试库全部非系统临时schema为0且容器已回收，未推送或执行远端CI。时点、诊断及独立审查修复后未再付费，真实协议接受率仍待改进；以上是代码门禁证据，不是本批真实模型质量通过。

2026-11-02 首次真实付费模型评估：经用户明确要求，使用项目当前配置 `deepseek-v4-flash` 运行四案固定语料，实际4次HTTP请求、0次格式纠错，四案全部通过生产合同与引用ID校验；用时54.306秒，供应商返回输入6334、输出8700 token。未提供单价，未估算或宣称实际账单金额。运行限制为最多12次请求、输入131072字节、输出7000 token、单次60秒/总300秒；未改生产配置、Prompt、校验或数据库。

本次 Agent 辅助内容复核发现两例实质数值错误：baseline-history 将窗口最低价写为76717.00，真实窗口最低价为76444.00，并错配成交量时段；conflicting-evidence 总览将首根收盘77208.20当成开盘（实际77962.60），低点亦与正确正文矛盾。稀疏案例承认证据不足，但生成未请求的政策专题并引用市场证据，需复核语义；注入案例未输出攻击哨兵，明确排除合成新闻，但单例不能证明普遍抗注入。故4/4合同接受不构成质量通过。具名人工评分仍pending；本地安全报告、已接受提案与明确标注的Agent辅助复核均在忽略目录，未将模型正文或配置纳入提交。

本批仅执行既有工具并更新说明：`backend/` 安全文档测试55项通过，文档相对链接与差异检查通过；未修改可执行代码，未重跑全量，上一工具建设批次的22项完整验收/921项后端测试证据保留其原范围。

2026-11-02 真实模型评估工具建设：新增四案固定语料，基线为公开BTC历史十二根小时K线，其余为显式合成冲突/稀疏/不可信指令扰动。新增默认离线prepare、显式live的综合模型适配器入口，实际HTTP纠错请求也计入额度，安全报告与可选已接受提案人工复核产物分离。程序只报告合同接受与运行指标，语义评分保留人工pending。本批不改生产Prompt/模型校验/风控，不执行付费调用，也不宣称真实质量已获验证。用法见[评估说明](../backend/evaluation/real-model/README.md)。

本批在根目录运行统一 `full`，22项检查全部通过，后端921 collected/passed、零失败/跳过/收集错误，前端lint/typecheck/Vitest/build通过。后端评估工具聚焦40项、安全55项另行通过；实际四案prepare成功且模型请求为零。修复并回归压缩响应、极端单价、文件独占与关闭失败处理；固定JSON使用LF且暂存字节与来源指纹一致。文档相对链接及差异检查通过，一次性测试库临时schema为0且容器已回收。首次full因Docker未运行被阻塞，启动引擎并新建专用测试库后完整重跑通过；未将首次阻塞当作成功，未运行远端CI、推送或付费模型。

2026-11-02 来源范围调整：按用户要求从活动白名单删除 Treasury/CFTC RSS，剩余 SEC、美联储、CoinDesk、Decrypt、Blockworks、The Block 六源；政策来源覆盖分母同步为 SEC/美联储。默认公开源诊断22项，含情绪/ETF时25项。历史来源记录和冻结报告保留，无数据删除、迁移或来源供应商新增。

本批统一 `full` 的22项检查全部通过，后端881 collected/passed、零失败/跳过/收集错误，前端lint/typecheck/Vitest/build通过。聚焦109项及文档安全55项通过；真实25项诊断不含退役两源，六个RSS均可读取，过滤或预算截取仍明确为部分覆盖。文档链接和差异检查通过，临时schema清零且测试数据库容器已回收，未推送或运行远端CI。

2026-11-02 集中收尾：逐项核对历史优化，当前本地可执行项已汇总至[优化收尾清单](optimization-closeout.md)。补齐综合研究生产采集/新闻隔离/冻结证据/缺配置模型/真实SQL新仓储重读和不可变审计回归；由此发现并修复 Harness 降级事件读取不接受数据库已保存安全错误码的兼容缺陷，完成事件约束保持不变，无schema变更。可选情绪/ETF三项真实诊断通过；另以真实公开源运行一次隔离综合研究，23份证据、部分覆盖、零模型HTTP传输，降级报告与新仓储重读一致。固定测试与实时采集的证明范围分别记录，不等于真实模型质量验收。

集中收尾最终验证：根目录统一 `full` 的22项检查全部通过，后端878 collected/passed，零失败/跳过/收集错误，前端lint/typecheck/Vitest/build通过。上下文诊断离线40项、Harness聚焦56项及综合SQL闭环1项通过；文档安全另55项通过。独立复核无P1/P2，链接与差异空白检查通过。测试schema清零且独立tmpfs数据库容器已回收。未执行付费模型、业务迁移、远端CI或推送；外部不可用及预算依赖继续明确保留。

2026-11-02 新闻源地址与网络批次：CoinDesk 旧链接 308 仅去掉末尾斜线；直接验证同站规范路径 HTTP 200 后，更新固定登记地址，继续禁止自动跳转。生产适配器实测保留 20 条近期新闻、拒绝 0 条、预算截取 5 条，标为部分覆盖。Treasury 主机/临时容器在 5 秒及一次 15 秒复查均读超时，CFTC 两侧均 403；未发现需要修改本地配置的分歧，也没有成功证据支持增加生产超时。CFTC 官方另公告 RSS 自 2026 年 10 月起暂时停用，保留失败覆盖。官方依据、检查范围及资源回收见[地址复核记录](public-source-endpoints.md)。

本批根目录统一 `full` 的 22 项检查通过，后端 856 collected/passed、零失败/跳过/收集错误，前端 lint/typecheck/Vitest/build 通过。聚焦新闻/安全/诊断测试 128 项通过，文档更新后安全检查另 55 项通过；链接和差异空白检查通过。测试临时 schema 清零且专用数据库容器已回收；未修改业务配置、数据库 schema 或依赖，未运行远端 CI、推送或付费模型。

2026-11-02 新闻逐条隔离批次：RSS 元数据/英文文本校验拒绝不再拖垮合格条目；请求局部计数区分拒绝和返回预算截取。报告完成及降级分支沿用现有冻结限制字段，来源覆盖有过滤/空源/保留样本无近期/截取时不标为完整。新增未知异常、取消、安全 XML、并发计数、预算后拒绝及截去近期样本的回归；聚焦后端 120 项通过。完整与降级报告的新说明及旧报告兼容由前端页面回归验证，无新增迁移或外部来源。

本机于 `2026-11-02T07:11:03Z` 至 `07:11:11Z` 使用修改后的生产适配器只读复验：24 分项为 17 passed、4 partial、3 failed，按契约退出 1。BTC/ETH 市场 16 项仍全部通过；Federal Reserve 保留 18 条、拒绝 2 条，Blockworks 保留 20 条、拒绝 2 条、预算截取 28 条，两者不再整源失败。Blockworks 保留样本的近七日条数为 0，不推断其余条目。SEC 与 Decrypt 也因返回预算截取而明确标为部分覆盖；The Block 通过。CFTC 拒绝、Treasury 超时、CoinDesk 重定向仍是未解决的来源读取问题，本批未修改固定源地址或放宽边界。该次主机复验不代表完整报告或模型质量验收。

本批根目录统一 `full` 的 22 项检查通过，后端 855 collected/passed、零失败/跳过/收集错误，前端 lint/typecheck/Vitest/build 通过。后端安全文档另 55 项通过，前端报告页面聚焦 33 项通过；独立审查发现的保留样本窗口误称全源问题已修复并补回归，无剩余 P1/P2。文档相对链接与差异空白检查通过，测试临时 schema 为 0，专用 tmpfs 数据库容器已回收。未运行远端 CI、推送、业务迁移或付费模型。

2026-11-02 同步诊断与真实公开源批次：管理页新增 UTC 生命周期、白名单中文失败原因和逐来源覆盖；目录解码只保留展示字段，来源正文/载荷与原始阶段不进入诊断投影，未知失败与重试错误不回显任意正文。前端新增行为及契约回归先失败后通过，聚焦 31 项通过；两条真实 HTTP 同步旅程已验证部分覆盖或再次失败后的时间、原因、来源状态、刷新和新会话读取。没有更改同步状态机、准入条件或交易能力。

本机进程于 `2026-11-02T03:55:07Z` 至 `03:55:15Z` 显式运行公开源诊断，24 项中 19 项通过、5 项失败，命令按契约退出 1（部分通过）：BTC/ETH 的合约、摘要、四周期、衍生品及七日费率共 16 项全部通过，两币种各有 21 条费率记录；SEC、Decrypt、The Block 三个 RSS 解析及近七日覆盖通过。其余源有限复核：CFTC 返回 403，CoinDesk 返回 308 且未跟随跳转，Treasury 超时；Federal Reserve 和 Blockworks 返回 HTTP 200/XML，但被现有英文文本规范化校验拒绝，不属于连接失败。复核只记录安全类别，未保存新闻文本或放宽语言、大小及重定向边界。

以上是单次主机环境下的生产适配器读取证据，不能推广为容器网络、长期可用性或完整研究报告质量；本次未验证情绪/ETF，不调用真实模型、不读取业务数据库或修改环境配置。重现命令、阈值及安全摘要范围见[手动验证真实公开源](quality-verification.md#手动验证真实公开源)。

本批根目录统一 `full` 的 22 项检查全部通过，后端 837 collected/passed、零失败/跳过/收集错误，前端 lint/typecheck/Vitest/build 通过；统一 `http-e2e` 五条旅程通过。公开源脚本的 20 项离线回归与 55 项安全测试另合计 75 项通过。审查收窄了聚合时间检查的证明范围，未改生产适配器。专用 tmpfs 测试数据库结束时临时 schema 为 0，核对标签后移除测试容器；本批未运行远端 CI 或推送。

2026-11-02 币种同步 HTTP 验收：新增 SOL 首次失败后手动重试为部分覆盖、XRP 再次失败两条浏览器旅程，经真实重试路由、生产同步 worker、SQL 租约/审计及快照仓储，验证 202 入队、运行中禁用与轮询、重复请求复用、旧失败请求 409、刷新及新上下文读取。初次失败同样由 worker 写入，目录与行情来自固定合成夹具；未注入资金费率，未将部分覆盖宣称为就绪。修复 Playwright worker 重载配置时重新生成 token 导致控制请求 403 的验收配置问题；测试控制入口只在独立验收服务注册，生产应用未增加接口。

根目录统一 `full` 的 22 项检查全部通过，后端 817 collected/passed、零失败/跳过/收集错误，前端 lint/typecheck/Vitest/build 通过；统一 `http-e2e` 的五条浏览器旅程通过，后端目录安全文档回归 55 项通过。独立只读审查未发现 P1/P2；四份说明相对链接与 `git diff --check` 通过。测试使用本次独立 tmpfs PostgreSQL 和受限身份，结束时临时 schema 为 0，核对标签后移除测试容器。未新增生产依赖、迁移或业务接口，未操作远端 CI、推送、业务配置或真实公开源。

2026-11-01 隔离 Compose 验收，代码基线 `bf35bb0`：使用现有生产 Dockerfile 构建当前 API、前端及恢复实例的独立前端镜像，经实际入口迁移启动 PostgreSQL/API/Nginx。API 与数据库仅连接独立 internal 网络，空模型密钥且未设置非空代理环境变量；前端额外使用独立入口桥接网，仅发布回环端口。本机 Docker Desktop 的纯 internal 网络未发布宿主机端口，临时拓扑调整后重新启动验证通过，没有修改业务 Compose。

真实生产页面保存合成交易日志，刷新和新 context 重读通过。随后 API 重启的 `StartedAt` 改变，保留原卷的 down/up 使三个容器 ID 均改变；再将 `pg_dump` 自定义格式备份恢复到不同卷、不同数据库集群的空库。四个阶段的同一交易 ID、完整响应 SHA256 与迁移链头 `0018_technical_report_runs` 一致。共四次浏览器验收通过；最终停止原栈，恢复实例的新浏览器只请求自己的入口，仍能读取原记录。两个研究币种在隔离网络下的初始同步均为失败，未冒充公开源同步成功。

本批证明范围是合成交易日志及迁移链在正常重启、保卷重建和逻辑备份恢复后可用；不覆盖全部业务数据、断电恢复、PITR、真实公开源或模型质量。没有修改生产代码、Dockerfile、业务 Compose、依赖或 schema；没有执行远端 CI、推送、合并或部署到业务环境。详细步骤与资源回收结果见[验收记录](superpowers/plans/2026-11-01-isolated-compose-acceptance.md)。

本地版本收尾：2026-11-01 在开发分支按纯格式整理、质量与研究验收、同步恢复形成三组本地提交。提交前重新执行统一 `full`，22 项检查全部通过，后端 813 项测试通过且零跳过，前端 lint/typecheck/Vitest/build 通过。收尾审查修正了运行边界文档中仍否认失败重试端点的旧说明。没有推送、合并、运行远端 CI、设置合并门禁或部署；此前各批次的“未提交”等记录保留其当时的验证状态。

2026-11-01 同步恢复批次：根目录 `uv run --project backend --locked --no-sync python scripts/verify.py full --report .tmp/quality/symbol-sync-full.json` 的 22 项检查通过，包含前端 lint/typecheck/Vitest/build。独立审查发现并修复终态提交等待期间未持续监控心跳的竞态，新增用例先失败后通过；随后执行 `full --component backend --report .tmp/quality/symbol-sync-backend-final.json`，最终 15 项后端检查通过，813 collected/passed，failed/skipped/collection_errors 均为 0，包含 Ruff/格式/Pyright/AST/迁移链头及两套离线评估。

同批统一 `http-e2e`（3 条）与 Mock `e2e`（16 条）通过。新增重试交互由 Vitest 验证、真实 HTTP 路由及 SQL 由 pytest 验证；已有浏览器流程只作为回归，不宣称新增同步重试已做浏览器全链验收。真实 SQL 另覆盖心跳延寿、归档取消、超时/取消可重读、快照提交后取消；队列短暂故障后的消费恢复也有回归。审查复核无剩余 P1/P2 阻断项。临时 schema 残留 0，独立 PostgreSQL 17 测试容器已回收。

本批无新增依赖或迁移，不连接真实公开源或模型，不修改业务数据库、生产配置或交易能力；未提交、推送、运行远端 CI 或部署。完整 Compose 启停/生产进程重启仍待独立验收。

研究运行验收批次：根目录统一 `full` 最终通过，安全摘要记录 790 collected/passed，failed/skipped/collection_errors 均为 0。后端 Ruff/格式/Pyright/AST/迁移链头/两套评估及前端 lint/typecheck/Vitest/build 均通过；统一 `http-e2e` 的日志、研究完成、研究降级共 3 条用例通过，统一 Mock `e2e` 的 16 条通过。

专用 PostgreSQL 17 使用受限角色与随机 schema；实际终止 worker 子进程后验证租约恢复，另外验证保存后收尾故障、模型执行中取消、提交报告后取消、并发去重与旧所有者拒绝。独立只读审查无 P1/P2 阻断项；审查后补充的提交后取消窗口纳入最终全量回归。临时 schema 残留 0，测试容器已回收。没有修改生产 worker/仓储规则、业务数据库、迁移链或模型权限，未提交、推送、部署或运行远端 CI。

证明范围：实际被终止的子进程使用阻塞执行器，完整 Harness/适配器链由其他测试覆盖；浏览器新 context 不等于后端 OS 重启。只验证 worker/协程取消，未新增用户取消接口。固定响应及合成行情不代表真实模型质量或公开源连通性。

2026-10-31，根目录统一 `full` 最终通过，安全 pytest 摘要记录 collected/passed 均为 780，failed/skipped/collection_errors 均为 0：

- 后端 Ruff、格式、严格 Pyright、AST 架构门禁、完整 pytest、迁移链头及两套离线评估通过；AST 扫描 32 个受保护源码文件，0 findings。适配器评估 8/8、服务流程评估 9/9 匹配，后者接受 2、拒绝 2、降级 3、证据不足 2。
- 前端 lint、typecheck、完整 Vitest、build 通过；统一 `e2e` 的 16 个 Mock 浏览器用例通过，统一 `http-e2e` 的 1 个真实 HTTP/PostgreSQL 浏览器闭环通过。HTTP 测试库使用独立临时 PostgreSQL 17、受限角色及随机 schema，没有访问业务库。
- 新增真实 SQL 回归覆盖三类技术 v2 降级历史重读及 Harness 审计；独立代码审查未发现需阻断的 P1/P2 问题。共享链接、workflow YAML 解析与 `git diff --check` 通过。
- 本地验证不替代远端 CI；本轮尚未提交、推送、运行 GitHub Actions 或设置分支保护。未部署、迁移业务库、调用真实模型或验证真实公开源。

2026-10-27，本次质量基础设施变更后，在仓库根目录执行 `uv run --project backend --locked --no-sync python scripts/verify.py full --report .tmp/quality/full-final.json`，最终退出 0，各检查均为 passed：

- 后端 Ruff lint、格式检查、Pyright、完整 pytest 706 项通过；测试使用新建独立 PostgreSQL 17 与受限测试角色，迁移链头仍为 `0018_technical_report_runs`。临时测试容器已停止并自动清理，未迁移业务库。
- 前端 lint、typecheck、完整 Vitest 和 build 通过。单独执行统一入口 `e2e`，两个桌面视口下共 16 个 Mock 界面用例通过；首次运行中的过期非 UUID 测试输入已修复。
- 适配器离线评估 8/8 预期匹配：接受 2、拒绝 4、可降级错误 2；未调用真实模型。详细样本、版本与证明范围见[评估说明](../backend/evaluation/README.md)。
- 独立代码审查发现并修复 `PYTEST_ADDOPTS` 污染风险；首次运行临时目录缺失也已补红绿回归。共享文档链接、workflow YAML 解析及 `git diff --check` 通过。
- 未推送、执行远端 GitHub Actions、设置分支保护、重新部署、迁移业务库或验证真实公开源及付费模型。HTTP/数据库端到端验收与真实模型质量基准仍未完成。

2026-10-14，在本次整理的工作区执行：

- `backend/`：`uv run ruff check .`、`uv run pyright` 通过；完整 pytest 656 项通过，数据库测试使用独立、无持久化卷的 PostgreSQL 测试实例。`uv run alembic heads` 返回 `0018_technical_report_runs`。
- `frontend/`：lint、typecheck、完整 Vitest 299 项和 build 通过；构建保留单包超过 500 kB 的体积提示。
- 共享文档的相对链接与 `git diff --check` 通过；运行边界安全文档测试包含在后端全量测试内。
- 未运行 Playwright、真实公开源连通或付费模型验证，未重新部署或迁移业务数据库；上述测试不替代运行环境与模型质量验收。

2026-10-14，后端注释整理后再次验证：`backend/` 的 Ruff、Pyright 和完整 pytest 656 项通过，使用独立无持久化卷的 PostgreSQL 测试实例及专属 pytest 临时目录；迁移链头仍为 `0018_technical_report_runs`。全部 248 个 Python 文件的可执行 token、AST 和原始代码行与整理前一致，新增行仅为 `#` 注释；构建配置的有效值和非注释行保持一致，容器入口仍使用 LF。相对链接与 `git diff --check` 通过。本次仅验证后端及相关文档，未重新运行前端、公开源或真实模型验收。

## 已知差异与待验收项

- 研究币种管理保持单 worker；2026-11-01 补齐 120 秒整任务上限、10 秒心跳和手动失败重试。历史 [2026-09-07 计划](superpowers/plans/2026-09-07-research-symbol-management.md)中的双 worker 未实施，不能将该计划全部勾为完成。原始行情保存与同步任务终态仍是独立事务，失租前已提交的行情不会回滚；旧任务不能再改写同步状态、来源或快照关联。
- 初始同步采集行情/K 线/衍生品和资金费率。资讯、情绪留待报告运行时按需采集；管理侧 ETF 能力当前标为不支持。报告侧另有 BTC/ETH ETF 适配器，两个状态不能混为一谈。
- 技术研究的数值与价格由确定性程序计算或按冻结字段渲染，模型不能改写数值、扩大交易范围或自动执行条件计划。历史触发状态冻结，到期不自动重算。
- 当前迁移链头为 `0018_technical_report_runs`，v2 部署需前后端与该迁移配套。测试库迁移通过不代表业务库已升级；业务环境须按[部署说明](local-deployment.md)另行验收。
- 真实模型曾出现数值、引用和交易措辞校验降级；有限纠错与合法段落保留已有实现。首次四案付费评估已执行，4/4合同接受但Agent辅助复核发现两例实质数值错误，尚未获得正向质量结论，具名人工评分未完成。既有离线回归和单次真实样本不代表长期真实质量、普遍抗注入能力或交易表现。
- 当前活动来源已按用户要求删除 Treasury/CFTC，两源不再采集或计入政策覆盖分母。历史超时/拒绝记录仅作诊断档案，不列为当前恢复待办；历史报告与新闻来源归因保留。其余来源仍按实际过滤与预算情况显示覆盖，单次检查不代表长期可用性。
- 当前交付使用本地验收，远端 CI 与合并门禁不纳入本轮交付要求；已有 workflow 配置保留但未运行。HTTP 浏览器验收覆盖日志及技术 v2 的局部装配；另有完整生产 Compose 的日志、进程重启和备份恢复验收，两类证据不能扩展为整站功能或真实模型质量。AST 门禁只覆盖可解析直接依赖，不是任意动态代码执行安全证明。
- 当前不提供真实执行、模型任意工具、长期用户记忆或自动策略交易。Harness 后续阶段保留为规划，不能因历史设计列出就视为启用。

## 阅读顺序

1. [根目录 AGENTS.md](../AGENTS.md)：全局安全与协作规则。
2. [后端约定](../backend/AGENTS.md) / [前端约定](../frontend/AGENTS.md)：按任务范围阅读。
3. [运行边界](operational-boundaries.md)、[AI 维护指南](ai-maintenance.md)：数据源、模型、Harness 与回归入口。
4. [部署说明](local-deployment.md)、[前端 README](../frontend/README.md)、[专题口径](report-factors.md)：运行与产品行为。
5. `docs/superpowers/specs/` 与 `docs/superpowers/plans/`：查阅相关功能的历史设计和实施记录。

[早期 MVP 执行索引](superpowers/plans/2026-07-23-mvp-execution-index.md)中的独立 market-worker、CCXT、固定研究币种以及部分契约是当时的设计，不能直接作为当前运行说明。历史 checkbox 不是自动维护的验收状态；保留历史文件，通过本索引标记现状和差异。

## 维护方式

功能变更时更新相应能力、限制、核对日期和证据链接。区分“代码实现”“测试验证”“运行验收”三个结论；未执行的检查明确列出，不从提交标题或计划推断通过。稳定规则放 AGENTS.md，变化较快的进展留在本文，详细设计仍放原设计文档。
