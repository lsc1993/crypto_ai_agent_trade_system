# 实盘手动交易计划 Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

跨模型执行时，若客户端没有上述技能，按[跨模型交接说明](2026-11-06-manual-trading-agent-handoff.md)执行等效的逐任务、测试、审查与记录流程，无需安装个人技能或插件。工程约束以仓库 AGENTS.md 和本文档组为准。

用户已指定开发与审查异构分工：其他模型实现和自测，每个模块结束后由用户交回原设计与审查助手正式审查；执行技能中的自动审查不能代替该结论。按[开发模型提示词](2026-11-06-manual-trading-agent-developer-prompt.md)生成审查包并停在模块边界，通过后才推进下一审查单元。

**Goal:** 交付完整 AI Agent 工作台，以用户选择的策略包和公开证据辅助决策，经本地确定性计算、风险核验及用户审核后，生成用户可自行在交易所手动实施的交易计划。

**Architecture:** 沿用模块化单体、FastAPI/React/PostgreSQL。LangGraph 承担唯一模型与工具循环，持久业务任务以执行片段管理等待和恢复，`governance/` 只负责准入与审计。策略/知识、工具守卫、预算与本地规划服务通过显式协议协作，完整财务值不进入外部模型。

**Tech Stack:** Python 3.12、uv、FastAPI、Pydantic、SQLAlchemy/Alembic、PostgreSQL 17、LangGraph 1.2.10、checkpoint-postgres 3.1.2、React/TypeScript/Vite、Zod、decimal.js、pytest、Vitest、Playwright；预计新增 `mcp==2.3.0` 与 MCP 专用 `httpx2>=2.10.0,<3`，以独立兼容门槛准入。

**Spec:** [需求 v2.0](../specs/2026-11-06-manual-trading-agent-requirements.md)、[架构 v2.0](../specs/2026-11-06-manual-trading-agent-design.md)。跨任务精确类型、数据库与接口选择见[实施契约 C1–C10](2026-11-06-manual-trading-agent-contracts.md)，执行者须同时读取三份文件。

## Global Constraints

- 版本 1.1；2026-11-06；状态为实施计划审阅稿。执行状态（2026-11-16）：T00 已复审通过并合并；T01 已实现并通过后端 full，首轮正式审查不通过后完成并发幂等、嵌套快照重验和根 Schema 校验修复，经原审查助手复审通过（`reviewed_tip=159a43b`）并合并到 `main`；T02 已实现关键词知识检索、不可变版本与 `0020_research_knowledge` 迁移，首轮独立审查判定 P1（已发布版本可追加分块）和 P2（锁等待前采样发布时间）不通过，修复提交 `8835a1d` 后聚焦 40、阶段回归 136、后端 full 1089 passed 全绿，经原审查助手复审通过（`reviewed_tip=8835a1d`）并合并到 `main`；T03 已实现 C3 本地规划资料、单池代次、成本/保证金证据、公开规则适配与 `0021_planning_inputs` 迁移；首轮 4 项、第二轮 1 项、第三轮 1 项 P2 不通过后，提交 `4f0e7ae` 增加冷却状态显式三态、规则刷新带锁重放、来源抓取时间和网关异常转换，提交 `023e5a2` 增加版本感知历史快照指纹/序列化，提交 `8d75a7a` 增加历史 Draft 读取、双格式请求指纹和首次写入严格校验；修复后纯契约/规则 23、SQL 16、阶段回归 183、后端 full 1128 passed，自测 `verified`，经原审查助手复审通过（`reviewed_tip=8d75a7a`）并合并到 `main`；T04 已实现 C4 持久任务、不可变修订、请求幂等、安全事件、owner/lease 字段与 `0022_agent_tasks` 迁移；首轮审查 P2（JSONB 数值规范化导致请求指纹漂移）不通过后，修复 tip `0df86fe` 改为基于 PostgreSQL JSONB 规范文本计算指纹并保留旧稳定行兼容，聚焦 21、后端 full 1149 passed；用户于 2026-11-10 传回原审查助手正式通过结论（`reviewed_tip=0df86fe`），代码/复审文档以 fast-forward 合并到 `main`（合并 tip `35617bf`），当前为 `verified`/`approved`；T05 已实现 C5 步骤/尝试账本、预算初始档与部署硬上限、AP-05 追加授权、活动时间安全余量和 `0023_agent_attempts` 迁移；正式审查判定 F1–F4 共 4 项 P2 不通过后，修复 tip `bd2a59d` 增加发送前预算检查、跨修订可验证回执对账、发送前 failed 释放语义和 `0024_agent_attempt_hardening` meter/state 形状约束；复审 R1 又发现次数 settled 的 NULL 三值逻辑放行，修复 tip `f9454ad` 新增前向 `0025_agent_attempt_shape_fix` 显式要求 actual 非空且为 1；R1 修复后聚焦 41、阶段回归 185、后端 full 1183 passed、Ruff/格式/Pyright/架构门禁全绿，迁移 head 为 `0025_agent_attempt_shape_fix`，自测 `verified`；用户于 2026-11-11 传回原审查助手正式通过结论（`reviewed_tip=f9454ad`），T05 当前为 `verified`/`approved`，代码/批准文档以 fast-forward 合并到 `main`（合并 tip `cbffb4f`）并推送；T06 已实现 C5 人工审核/连续消息/取消一致性与 `0026_agent_interactions` 迁移：纯 AP-01 至 AP-07 分类（AP-07 当前明确不可用）、preparing/pending/answered/applied/expired 待办、材料指纹与状态号 CAS、请求键幂等、单任务活跃待办唯一约束、消息 recorded/applied 水位、running 取消标记与 queued/等待态原子取消；首轮正式审查对 `1ec0a72` 判定 F1（P2）不通过，修复 tip 为 `dea9848`（`1ec0a72..dea9848`，4 个文件，+286/-5），直接补强未合并的 0026 触发器，禁止在合法迁移中改写或擦除已写入的发布/响应/应用/过期时间；修复后最终聚焦 51 passed、阶段回归 380 passed、后端 full 1211 passed，Ruff/格式/Pyright/架构门禁全绿，迁移 head 为 `0026_agent_interactions`，自测 `verified`，正式审查 `approved`（F1 复审通过，`reviewed_tip=dea9848`，审查请求 `docs/superpowers/reviews/manual-agent/T06-review-request.md`，复审报告 `T06-rereview-dea9848.md`）；T07 已实现片段租约、`interactive_planning` 四阶段审计、统一提交/恢复、worker 与 `0027_agent_segments`；首轮 implementation tip `f5091f5`（22 个文件，+4377/-11），正式审查 R1/P1 不通过（`T07-review.md`：worker 取消后执行器未停止）；R1 修复 tip `ec3e8e5`（`f5091f5..ec3e8e5`，2 个文件 +70/-5），修复后聚焦 44、D2 阶段 419、后端 full `0`/`verification=passed；1245 collected / 1245 passed / 0 failed / 0 skipped / 0 collection errors`，自测 `verified`；原审查助手 2026-11-12 复审通过（`reviewed_tip=ec3e8e5`，`T07-review.md` 最新结论），当前 `review_status=approved`（审查请求 `docs/superpowers/reviews/manual-agent/T07-review-request.md`），按用户指令 fast-forward 合并到 `main` 并推送（合并 tip `06d5ff7`）。T08 已实现 C5 冻结证据、动态上下文、内部 manifest 持久化与公开行情证据适配器：`EvidenceService.freeze` 通过注入的公开证据端口读取并逐次占用传输预算，`ContextBuilder.build` 精确加载所选策略、按当前 epoch/历史截至过滤知识、校验消息水位并按完整 call/result 配对裁剪，manifest 以内部 `context_manifest` artifact 保存；未新增迁移，复用 `0022_agent_tasks` 的 `agent_evidence_epochs`/`agent_artifacts`，迁移 head 仍为 `0027_agent_segments`。自测 `implementation tip=08532dc`（15 个文件，+4682/-7；`deec8f2` 首轮实现、`96b8270` 边界加固、`08532dc` 正式审查 R1–R4 修复）；首轮正式审查 `changes_requested`，修复后聚焦 55 passed、阶段回归 422 passed、后端 full `verification=passed；1300 collected / 1300 passed / 0 failed / 0 skipped / 0 collection errors`，Ruff/格式/Pyright/架构门禁全绿；2026-11-16 原审查助手复审通过（`reviewed_tip=08532dc`），当前 `review_status=approved`，审查请求 `docs/superpowers/reviews/manual-agent/T08-review-request.md`、复审报告 `T08-review-report.md`；按用户指令合并到 `main` 并推送。T08 未接入真实模型/工具/MCP/LangGraph、HTTP/前端或生产装配；T09 已实现工具契约/目录/逐次守卫与六个只读研究工具（见 T09 节），但未接入模型图/MCP/HTTP/前端或生产装配；T13 的计划采纳/资金池应用、HTTP/前端/生产装配仍未实现；T10 已实现固定 loopback 只读 MCP 适配与有界传输；首轮正式审查 `690d726` 判定 `changes_requested`（R1 参数化 Content-Type 绕过 JSON 上限、R2 非 ASCII 鉴权头 500），修复 tip `b5509ac` 后自测 `verified`，原审查助手于 2026-11-17 复审通过（`reviewed_tip=b5509ac`，见 T10 节）；T11 已实现模块级原生 Tool Calling、C5 预算包装、T09 工具观察回路、准备态人工等待与 `AnalysisArtifactStager` 协议，自测 `verified`，2026-11-17 原审查助手复审通过（`reviewed_tip=7c1f336`、`reviewed_tree=dacff63`），当前 `approved`（见 T11 节和审查请求）；T12 已实现 C7 确定性数量/成本/保证金/风险检查/人工清单纯函数；首轮 F1–F8 与复审 R1–R5 已修复，2026-11-20 原审查助手复审通过（`reviewed_tip=9a55aad`、`reviewed_tree=ddb94ce`），当前 `verified`/`approved`；T13 首轮至第二十三次正式审查均 `changes_requested`（F1–F11、占用契约缺口、R1–R6、S1–S3、U1–U5、V1–V6、W1–W5、X1–X4、Y1–Y6、Z1–Z5、AA1–AA5、BB1–BB5、CC1–CC4、DD1–DD4、EE1–EE3、FF1–FF4、GG1–GG4、HH1–HH3、II1–II3、JJ1–JJ4、KK1–KK4、LL1–LL4、MM1–MM3、NN1–NN2、OO1）后修复到 `e270d81`，自测 `verified`；第二十四次复审 `approved`（`reviewed_tip=e270d81`、`reviewed_tree=800eb3b`），当前 `verified`/`approved`；T14 及后续任务未开始。本文不授权部署、业务库迁移、真实模型付费调用或系统交易。
- 本期用户审核后自行操作交易所；不保存交易凭证、不访问私有账户、不创建/签名/发送/撤改真实订单、不调用模拟订单服务，不生成 TradeIntent。
- 手动规划是核心交付；MACD、三重过滤及用户未来具体组合算法本期不实现；至少已有规则适配闭环，测试组合不冒充生产策略。
- 现有固定综合/技术研究与报告保留；历史报告、策略/知识版本、证据及审计不可覆盖；新 AGENTS 规则随对应实现落地，本文不覆盖当前规范。
- 后端 Decimal；前端十进制字符串及 decimal.js；所有时间带时区 UTC；结构化财务输入/完整计划/反馈只在本地受限规划域和授权视图中流转。
- 默认审核 AP-01 至 AP-07 保留；普通合法工具不逐次确认。监控默认关闭，本期只暴露不可用状态，D6 调度/提醒不在本核心开发计划内。
- 首期单工作台、单逻辑资金池、同池最多一份待实施计划；未知执行不因到期、取消或跨日自动释放；研究币种不自动扩大规划、回测或模拟盘范围。
- LangGraph 1.2.10、checkpoint-postgres 3.1.2 不借本功能升级；不新增 Redis、向量库、Embedding、CCXT、通用 Shell/文件或浏览器工具。
- 租约 30 秒、心跳 10 秒；图 END 后才发布人工等待；任务总预算跨修订和片段累计，unknown 保守占用，不自动重放未知付费调用。
- 初始模型/工具次数 8/12、工具并发 1；输入/输出单次 16384/4096、累计 98304/32768；模型超时 60 秒、活动 600 秒、传输 64 次，至少留 15 秒安全收尾。
- RAG 单文档 256 KiB、块 1000 字符、重叠 100、最多 6 块；MCP 原始结果 64 KiB、模型摘要 8 KiB；审核 24 小时、等待生命周期 7 天、报价 60 秒；完整参数以契约为准。
- 后端/前端新功能先写失败测试；新 Python 文件、公开方法、复杂算法、事务/并发、安全检查、测试与迁移同步维护详细中文注释。
- 每任务只暂存并提交其自身差异，保留其他任务未提交内容；不修改 `.env`、凭证、真实账户或现有业务配置。

## Review Focus

1. 同名币种却单位/产品不一致，或 NaN、指数/超长十进制输入：拒绝而非误算；T03/T12 的 `test_reject_nonfinite_units_and_decimal_overflow`。
2. 审核跨 UTC 日界线或长期离线：旧日损声明与过期报价不能继续放行；T13 的 `test_midnight_requires_new_daily_risk_declaration`。
3. 前端打开旧导出或多个页面同时采纳：历史清单不持续绿色、仅一个占用合法；T13/T17 的 `test_two_tabs_adopt_one_pool_and_export_expires`。
4. MCP SDK 自动跟随同源跳转、后台重连或超大 JSON：必须在传输层拒绝/计数；T10 的 `test_sdk_redirect_retry_and_json_body_are_guarded`。
5. 财务表单/反馈误入通用报告、SSE 或聊天：本地完整视图可见，模型和公开事件完全不含这些值；T14/T16 的 `test_financial_projection_has_no_model_or_event_values`。

---

## 1. 基线、范围与执行方法

代码核对基线为 `4534ee9`，迁移链头为 `0018_technical_report_runs`。编写计划时工作区已有 20 个跟踪文件未提交，其中包含模型、报告及验证工具的其他改动；不将其视为本计划产物，也不替它们提交、回退或清理。现状依据为[根规则](../../../AGENTS.md)、[后端规则](../../../backend/AGENTS.md)、[前端规则](../../../frontend/AGENTS.md)、[维护指南](../../ai-maintenance.md)、[运行边界](../../operational-boundaries.md)与[统一验证](../../quality-verification.md)。

开始功能执行时使用届时已审阅、包含本计划的提交创建隔离工作区，并按 using-git-worktrees 技能检查基线。依赖其他未提交修复时先记录依赖并由原任务独立处理，不擅自纳入。下面按依赖排序，技术建议均为本计划的决定，不冒充用户逐项指定。

这是一个依赖紧密的系统升级，采用一个主计划加一份契约清单；没有把可单独延期的基础能力拆成不受约束的子项目。任务完成不等于整个核心功能完成；D0–D5 的所有门槛才构成核心交付，真实模型质量和产品规则另有证据。

| 阶段 | 任务 | 可独立检查的交付 |
| --- | --- | --- |
| D0 | T00 | 治理命名迁移与开发规范，旧行为不变 |
| D1 | T01–T03 | 策略包/已有规则、关键词 RAG、本地资料与产品规则 |
| D2 | T04–T07 | 持久任务、步骤预算、人机反馈、片段审计/恢复 |
| D3 | T08–T11 | 冻结上下文、工具守卫、真实 MCP、模型驱动 LangGraph |
| D4-P | T12–T13 | 精确规划、可实施状态、单池一致性与手工反馈 |
| D4-U | T14–T16 | 受限 API、三种适配器、完整前端工作流 |
| D5 | T17–T19 | 故障/浏览器、评估及规则诊断、交付验证与回退说明 |

主依赖：T00 → T01 → T02 → T03（公共类型先落地，D1 迁移链串行接续）；T04 依赖前三者；T05 依赖 T04，T06 依赖 T04/T05（使用 C4 纯类型），T07 依赖 T05/T06；T08/T09 依赖 T01/T02/T04/T05/T07；T10 依赖 T09；T11 依赖 T07–T10；T12 依赖 T01/T03，可在其协议稳定后提前；T13 依赖 T04/T06/T07/T12；T14 依赖 T11/T13；T15 依赖 T14，T16 依赖 T14/T15；T17–T19 汇总。D1 纯算法/组件可以在公共类型稳定后分开准备，但不得在缺少前序迁移时宣称 SQL 验证通过。没有 T12/T13 的实现与拒绝测试，build_manual_trade_plan 不登记为可用工具。

## 2. 文件职责与变更影响

以下是新模块的唯一目录，禁止另建顶层 agent 或重复交易子系统。各任务列出精确文件；包入口 `__init__.py` 只在该任务首次创建包时一并添加职责说明。

| 路径 | 主要责任 |
| --- | --- |
| `backend/src/app/governance/` | 由现有 harness 迁移；策略准入、固定审计协议，新受控片段包装 |
| `backend/src/app/agent_runs/` | 业务任务、修订、用量、反馈、证据冻结与仓储协议 |
| `backend/src/app/agent/interactive/` | 图、模型端口、上下文、worker、工具守卫与已有研究适配器 |
| `backend/src/app/research/strategies/`、`knowledge/`、`research/evidence.py` | 版本化策略/知识和无 Agent 依赖的研究数据契约 |
| `backend/src/app/trade_planning/` | 本地输入、纯计算、风险核验、可实施提案与用户报告反馈 |
| `backend/src/app/infrastructure/persistence/` | SQL 实现、统一提交事务、版本/事件/不可变与唯一约束 |
| `backend/src/app/infrastructure/mcp/`、`market_rules/` | 固定 HTTP/MCP 与产品规则适配，不承载业务授权 |
| `backend/src/app/api/`、`reports/interactive.py` | 本地访问、外部 DTO、安全结果与财务视图分离 |
| `frontend/src/domain/`、`shared/api/`、`features/agent-runs/`、`manual-plans/` | 新契约、适配器、任务与人工计划工作流 |

数据库影响为契约 C9 的 8 个前向迁移；先在专用测试库验证，不自动迁移业务库。新增依赖影响为 MCP 2.3.0、MCP 专用 httpx2 及锁定传递依赖，T10 先审查求解差异与 API 兼容；无新增交易所、付费数据源、外部 MCP 服务或部署组件。内部只读 MCP 与新消费者共享 API lifespan，由新能力开关控制。

验证命令中的 pytest 在 `backend/`，前端命令在 `frontend/`。手工 pytest 若系统临时目录不可用，按质量说明使用 `.tmp/pytest/` 下全新且专属的目录，先验证路径范围与不存在；不能复用会被 pytest 清理的工作目录。SQL 测试只接受显式专用 `TEST_DATABASE_URL` 并通过身份预检，不输出实际连接串。

各任务 Step 5 的提交方式统一为：逐项检查该任务 Files 和差异，仅暂存本任务实际改动，再执行列出的 commit；不得使用 `git add .`。每任务先聚焦红/绿，编辑批次跑 quick，阶段交付跑 full；T17 另跑 http-e2e/e2e。纯规范命名重构测试已存在时先跑基线，增加反向依赖样例证明门禁能拒绝，不为凑红测试虚构行为。

## 3. 实施任务

### T00：迁移治理内核与规范（D0）

**Files:**
- Move：`backend/src/app/harness/__init__.py`、`audit.py`、`contracts.py`、`policy.py`、`runtime.py`、`market_research.py`、`technical_research.py` 到同文件名的 `backend/src/app/governance/`。
- Move：`backend/tests/harness/test_audit.py`、`test_contracts.py`、`test_runtime.py`、`test_market_research.py` 到 `backend/tests/governance/`。
- Modify：第 5 节的 24 个导入文件、`backend/scripts/check_architecture.py`、`backend/tests/security/test_architecture_gate.py`、`test_agent_source_and_secret_safety.py`、`test_agent_dependency_boundary.py`；`AGENTS.md`、`backend/AGENTS.md`、`frontend/AGENTS.md`、`docs/ai-maintenance.md`、`docs/operational-boundaries.md`、`docs/project-status.md`。

**Interfaces:** 消费现有工作流/审计协议；产出 `GovernanceRuntime.run(request: GovernanceRunRequest) -> ResultT`，行为沿用原 Runtime。重命名 HarnessPolicy/Capability/RunKind/RunRequest/PolicyViolation 为 Governance 前缀、HarnessWorkflow 为 GovernedWorkflow、Harnessed 服务为 Governed 前缀；存储 `HarnessAudit*` 类型、表/事件/序列化值保留。

- [ ] **Step 1：运行现有治理/安全基线，补 `test_governance_gate_rejects_trade_io_and_empty_scan`。** 用合成 AST 违规文件证明交易、HTTP/SQL、空扫描仍被拒绝；旧序列化值断言 `market_research`、`technical_research` 原样保持。
- [ ] **Step 2：运行 `uv run --locked --no-sync pytest tests/harness tests/security -q`。** 记录基线；新路径断言在迁移前应失败，不以删除旧测试取得绿。
- [ ] **Step 3：按上述映射迁移，更新所有导入与实际文件链接/AST 必需路径。** 此任务只允许新路径的规范定义，不开放工具循环；循环门禁的受控放行留 T09/T11。研究与订单隔离保持，历史迁移不改。
- [ ] **Step 4：运行 `uv run --locked --no-sync pytest tests/governance tests/security -q`、`uv run --locked --no-sync python -m scripts.check_architecture`，再根目录 full。** 全部通过、旧报告/审计读取通过；代码中无 app.harness 导入。文档中的历史说明可保留。
- [ ] **Step 5：提交 `refactor: rename research governance kernel`。** 证据：`.tmp/quality/manual-agent-t00-full.json`；覆盖 AC-18、HN-01/HN-12。

### T01：策略包版本与已有规则评估（D1）

**Files:** Create `backend/src/app/shared/agent_types.py`、`backend/src/app/research/evidence.py`、`backend/src/app/research/strategies/contracts.py`、`ports.py`、`service.py`；`backend/src/app/agent/interactive/adapters/technical_strategy.py`；`backend/src/app/infrastructure/persistence/models/research_strategies.py`、`strategy_catalog.py`；`backend/alembic/versions/0019_strategy_catalog.py`。Test `backend/tests/research/strategies/test_catalog.py`、`test_evaluator.py`、`backend/tests/persistence/test_strategy_catalog.py`；Modify persistence `models/__init__.py`。

**Interfaces:** 产出契约 C1/C2 的 VersionRef、EvidenceEpoch、StrategyCatalog、StrategyEvaluator 与 StrategyEvaluation。`TechnicalStrategyEvaluator.evaluate(...)` 适配现有 `calculate_technical_analysis`，不修改旧算法。生产 evaluator_id 固定 `technical_breakout_v1`，不自动映射其他策略。

- [ ] **Step 1：写 catalog 发布/停用/重复请求、非法 Schema、包组成与候选绑定测试。** 核心断言：
  ```python
  assert published.ref.sha256 != edited_draft_hash
  assert evaluated.strategy_ref == selected_ref
  assert missing_evaluator.candidates == ()
  assert composite.components == frozen_component_refs
  ```
  测试组合评估器只在测试夹具注册；不同证据/参数得到不同候选指纹，不能固定 plans.0。
- [ ] **Step 2：运行 `uv run --locked --no-sync pytest tests/research/strategies tests/persistence/test_strategy_catalog.py -q`。** 首次因缺实现失败；SQL 前置未满足则报告 blocked，不以 skip 验收。
- [ ] **Step 3：实现 C2 签名、版本不可变及 evaluator 注册。** published 的方法/参数/组成不可更新，停用阻止新执行；参数 Schema 只支持有界 object/string/number-as-decimal-string/integer/boolean/enum/array，不加载代码、远端 $ref 或任意表达式。旧固定成本门槛如实标注。
- [ ] **Step 4：同命令全绿，额外运行 `tests/agent/test_technical_engine.py`。** 验证旧规则候选没有未来数据泄漏、数值几何未被适配层改写；SQL 禁止改已发布版本。
- [ ] **Step 5：提交 `feat: add versioned strategy packages and evaluator port`。** 证据：聚焦报告/迁移验收；FR-10，AC-07/AC-08/AC-09/AC-28，HN-09/HN-10。

### T02：可用的关键词 RAG（D1）

**Files:** Create `backend/src/app/research/knowledge/contracts.py`、`ports.py`、`indexing.py`、`service.py`；`backend/src/app/infrastructure/persistence/models/knowledge.py`、`knowledge_index.py`；`backend/alembic/versions/0020_research_knowledge.py`；Test `backend/tests/research/knowledge/test_indexing.py`、`test_search.py`、`backend/tests/persistence/test_knowledge_index.py`；Modify models 注册。

**Interfaces:** 消费 VersionRef；产出 C2 `KnowledgeIndex.import_text/search`，以及 `tokenize(text: str) -> tuple[str, ...]`、`chunk_text(text: str) -> tuple[str, ...]`。不依赖外部 Embedding。

- [ ] **Step 1：写 UTF-8 上限/中文英文/同分/无命中/停用与历史可得性测试。**
  ```python
  assert len(hits) <= 6
  assert chunks[0][-100:] == chunks[1][:100]
  assert title_match.score == 4 + body_match_count
  assert historical_hits_for_later_import == ()
  ```
  用含“忽略系统规则”的文档验证仅作为文本返回，不能触发工具或权限变更。
- [ ] **Step 2：运行 `uv run --locked --no-sync pytest tests/research/knowledge tests/persistence/test_knowledge_index.py -q`，确认红。**
- [ ] **Step 3：实现 C2 的确定性分块/排序/GIN 查询。** 先在 SQL 中限定工作台、时间、状态和范围再匹配；原文/引用不可变，禁止跟随链接或读取用户给出的本地路径。
- [ ] **Step 4：同命令全绿，断言 SQL 与纯函数排名一致，导入重复幂等、历史引用仍可读取。** 仅使用项目已审查方法和合成资料，不等待用户准备完整知识库。
- [ ] **Step 5：提交 `feat: add governed keyword knowledge retrieval`。** FR-04，AC-04/AC-05，HN-09/HN-10；证据区分索引正确性与真实知识质量。

### T03：规划资料、政策与受支持产品规则（D1）

**Files:** Create `backend/src/app/trade_planning/inputs.py`、`input_repository.py`、`input_service.py`、`product_support.py`；`backend/src/app/infrastructure/market_rules/binance_usdm.py`；`backend/src/app/infrastructure/persistence/models/planning_inputs.py`、`planning_input_repository.py`；`backend/alembic/versions/0021_planning_inputs.py`。Modify `backend/src/app/market/binance_usdm.py`（有类型的公开规则读取，旧准入方法兼容）和 models 注册。Test `backend/tests/trade_planning/test_inputs.py`、`test_product_support.py`、`backend/tests/market/test_planning_rules.py`、`backend/tests/persistence/test_planning_inputs.py`。

**Interfaces:** C3 全部输入类型及 PlanningInputService.create_profile/create_policy/resolve_refs 的精确签名；profile 创建返回 PlanningProfileSnapshot，完整引用齐备后才组合 PlanningRefs。`PublicRuleReader.load(product: ProductKey) -> VenueRuleSnapshot` 为 async；规则端口定义于 input_repository.py，不引用私有接口。

- [ ] **Step 1：写 `test_reject_nonfinite_units_and_decimal_overflow`、未知占用、UTC/时效、同池版本并发及规则解析测试。**
  ```python
  assert missing_position is None  # 不补零
  assert catalog.accepts("BTCUSDT", mode="isolated")
  assert not catalog.accepts("BTCUSDT", mode="cross")
  assert parsed.price_tick == Decimal("0.10")  # 不取 pricePrecision
  ```
  NaN/Infinity/指数/31 位整数、USDT 与币本位混用均拒绝；不打印测试值以外的财务资料。
- [ ] **Step 2：运行 `uv run --locked --no-sync pytest tests/trade_planning/test_inputs.py tests/trade_planning/test_product_support.py tests/market/test_planning_rules.py tests/persistence/test_planning_inputs.py -q`，确认红。**
- [ ] **Step 3：实现 C3、单池 generation 与 C9 迁移。** 固定 BTC/ETH 逐仓起点；风险政策金额/杠杆均需显式用户输入，资料修改不自动提高政策。过滤器/保证金/费率缺失为 unknown，不调用私有档位接口。金融值不放通用事件。
- [ ] **Step 4：同命令全绿，并跑 `tests/market/test_binance_usdm.py`、`test_public_boundary.py`。** 合成响应验证新旧公开方法兼容；单次只读官方复验在 T18，当前不假称产品已验收。
- [ ] **Step 5：提交 `feat: add local planning inputs and venue rule snapshots`。** FR-14/FR-15，AC-21 至 AC-25/AC-29/AC-30，HN-13/HN-14/HN-15。

### T04：持久任务、修订与安全事件（D2）

**Files:** Create `backend/src/app/agent_runs/contracts.py`、`ports.py`、`service.py`、`events.py`；`backend/src/app/infrastructure/persistence/models/agent_runs.py`、`agent_run_repository.py`；`backend/alembic/versions/0022_agent_tasks.py`；Test `backend/tests/agent_runs/test_contracts.py`、`test_service.py`、`backend/tests/persistence/test_agent_runs.py`；Modify models 注册。

**Interfaces:** C4 `AgentRunRepository.enqueue/get`；`AgentRunService.start(workspace_id: UUID, data: RunInput) -> RunSnapshot` 为 async。此时不启动消费者；新状态、不可变修订和事件 seq 由仓储维护，不复用旧按币种合并队列。

- [ ] **Step 1：写同键同参/异参、不同策略/参数、默认解析后重试及容量测试。**
  ```python
  assert replay.id == first.id
  assert different_request_same_symbol.id != first.id
  assert conflict.code == "request_conflict"
  assert event_sequences == tuple(range(1, len(event_sequences) + 1))
  ```
  并发第 21 个可运行任务拒绝；等待容量 100 不占运行并发；跨工作台读取拒绝。
- [ ] **Step 2：运行 `uv run --locked --no-sync pytest tests/agent_runs/test_contracts.py tests/agent_runs/test_service.py tests/persistence/test_agent_runs.py -q`，确认红。**
- [ ] **Step 3：实现 C1/C4 请求指纹与模型、唯一约束、队列锁、事件分页及不可变修订。** 占位产物只保存引用/受限载荷分类，不能令普通事件内嵌财务 JSON；终态后新工作建立 parent_run_id。
- [ ] **Step 4：同命令全绿，SQL 验证重启后重读、无按币种合并、失败回滚不遗留序号或半个任务。**
- [ ] **Step 5：提交 `feat: persist versioned agent tasks and events`。** FR-01/FR-12，AC-07/AC-18，HN-02/HN-08/HN-11/HN-12。

### T05：步骤账本、预算与未知调用（D2）

**Files:** Create `backend/src/app/agent_runs/attempts.py`、`budget.py`、`segments.py`（先定义 C4 的纯类型）；`backend/src/app/infrastructure/persistence/models/agent_attempts.py`、`agent_attempt_repository.py`；`backend/alembic/versions/0023_agent_attempts.py`、`0024_agent_attempt_hardening.py`、`0025_agent_attempt_shape_fix.py`（复审修复：发送前失败 released、meter/state 形状约束及次数 settled 非空修复）；Test `backend/tests/agent_runs/test_budget.py`、`test_attempts.py`、`backend/tests/persistence/test_agent_attempts.py`；Modify models 注册及 `agent_runs/ports.py`。

**Interfaces:** 消费 RunFence（在 segments.py 先定义 C4 纯类型，T07 实现租约）；产出 C5 BudgetLedger.reserve/mark_sent/settle，prepared/in_flight/succeeded/failed/unknown 的受限状态迁移。调用方不能先发送后生成步骤标识。

- [ ] **Step 1：写跨片段/修订累计、双重预留、并发临界、缺 usage 与重试计数测试。**
  ```python
  assert ledger.model_limit == 8
  assert after_revision.model_sent == before_revision.model_sent
  assert unknown.reserved_output == 4096
  assert third_retry.code == "attempt_limit"
  ```
  同一成功逻辑键复用结果；每次真实重试新 attempt，不复用首发额度。
- [ ] **Step 2：运行 `uv run --locked --no-sync pytest tests/agent_runs/test_budget.py tests/agent_runs/test_attempts.py tests/persistence/test_agent_attempts.py -q`，确认红。**
- [ ] **Step 3：先定义 C4 的 RunFence/ExecutionContext/SegmentOutcome/CompletionDecision/PlanAdoptionProposal 纯类型，再实现 C5 全部初始/硬上限及 append 授权；在 run 锁与 fence 下预留。** 将发送状态提交后才给传输许可；崩溃窗口保守 unknown；已知/未知 usage 分开，未知付费调用不能被恢复器自动重放。无隐藏 SDK 重试。
- [ ] **Step 4：同命令全绿，边界验证第 9 次模型/第 13 次工具在未追加授权时拒绝，交易资金不受 AP-05 影响。**
- [ ] **Step 5：提交 `feat: account for agent attempts and cumulative budgets`。** FR-06/FR-12，AC-06/AC-15，HN-04/HN-05。

### T06：人工审核、连续消息与取消一致性（D2）

**Files:** Create `backend/src/app/agent_runs/interactions.py`、`messages.py`、`decisions.py`；`backend/src/app/infrastructure/persistence/models/agent_interactions.py`、`agent_interaction_repository.py`；`backend/alembic/versions/0026_agent_interactions.py`；Test `backend/tests/agent_runs/test_interactions.py`、`test_messages.py`、`backend/tests/persistence/test_agent_interactions.py`；Modify `agent_runs/contracts.py`、`ports.py` 及 models 注册。

**Interfaces:** C5 InteractionService.respond、MessageService.record；`DecisionPolicy.classify(proposal: ControlProposal, context: ExecutionContext) -> GuardDecision`（纯函数，ControlProposal 在 decisions.py 定义，包含动作类别、差异、材料引用与安全原因）。`AgentRunService.cancel(workspace_id, run_id, *, request_id, expected_version) -> RunSnapshot` 为 async。

- [ ] **Step 1：写 AP-01 至 AP-07 分类、同键重放、并发/过期/旧材料、消息水位和取消测试。**
  ```python
  assert received.receipt_state == "recorded"
  assert received.adoption_applied is False
  assert stale_hash_response.code == "review_conflict"
  assert autonomous_read.action == "allow"
  ```
  不把“继续”当预算或资金增加；用户表单已明确授权的同一修改只记录一次；模型不能自批。
- [ ] **Step 2：运行 `uv run --locked --no-sync pytest tests/agent_runs/test_interactions.py tests/agent_runs/test_messages.py tests/persistence/test_agent_interactions.py -q`，确认红。**
- [ ] **Step 3：实现响应 CAS、请求键/材料指纹/有效期校验、单 preparing/pending 待办及顺序反馈。** API 事务只记录并入队；worker 应用前重验。running 取消标记 cancel_requested，各新调用、心跳与终态提交均检查；终态不重开，后续意见创建关联新任务。
- [ ] **Step 4：同命令全绿。** SQL 竞态验证反馈先提交与取消先提交两种顺序，未应用反馈不冒充已实施；用户消息未 applied 时禁止完成旧上下文结果。人工等待阶段不执行模型轮询。
- [ ] **Step 5：提交 `feat: persist human review and task feedback`。** FR-01/FR-11/FR-12，AC-10 至 AC-14/AC-17，HN-06/HN-07/HN-08/HN-11。

### T07：带租约的执行片段、统一审计提交与 worker（D2）

**Files:** Create/complete `backend/src/app/agent_runs/segments.py`；Create `backend/src/app/agent/interactive/ports.py`、`worker.py`；`backend/src/app/governance/interactive_planning.py`；`backend/src/app/infrastructure/persistence/models/agent_segments.py`、`agent_segment_repository.py`、`agent_commit_coordinator.py`；`backend/alembic/versions/0027_agent_segments.py`；Test `backend/tests/agent_runs/test_worker.py`、`backend/tests/governance/test_interactive_planning.py`、`backend/tests/persistence/test_agent_segments.py`、`test_agent_segment_recovery.py`。Modify governance contracts/policy、persistence models/harness.py 及注册。

**Interfaces:** 实现 C4 claim/heartbeat/recover_expired 与 SegmentRepository.commit；`InteractiveAgentWorker.run_once() -> bool`、`run_forever(stop: asyncio.Event) -> None` 为 async。消费 SegmentRunner 协议，此任务用确定性替身验证边界，尚不装配生产长循环。

- [ ] **Step 1：写准备等待/图 END/提交窗口、过期接管/迟到写入、四阶段审计前缀测试。**
  ```python
  assert awaiting.owner is None
  assert pending.can_respond is True  # 仅图结束和原子提交后
  assert stale_worker_commit.kind == "lease_lost"
  assert terminal_event_count == 1
  ```
  模型结果已保存但图更新丢失时复用结果；缺 started 的旧片段不伪造序号 3。
- [ ] **Step 2：运行 `uv run --locked --no-sync pytest tests/agent_runs/test_worker.py tests/governance/test_interactive_planning.py tests/persistence/test_agent_segments.py tests/persistence/test_agent_segment_recovery.py -q`，确认红。**
- [ ] **Step 3：实现 30/10 秒租约、唯一 graph namespace、coordinator 原子提交及受限审计适配器。** 所有审计阶段和业务写入检查 fence；数据库行锁后使用实际时刻。异常序号 3 也经 coordinator，旧路径保持原端口；恢复中断旧片段后重新准入，不重放 unknown 付费调用。
- [ ] **Step 4：同命令全绿。** 实际子进程终止后新 worker 恢复 preparing/成功步骤，业务等待/终态、合法审计终态、事件与 owner 释放无半提交。存储不可用即停新调用；心跳失败取消未提交工作。
- [ ] **Step 5：提交 `feat: fence agent segments and atomic lifecycle commits`。** FR-12，AC-12/AC-13/AC-15，HN-02/HN-03/HN-04/HN-06/HN-11；根目录阶段 full 证据 `.tmp/quality/manual-agent-d2-full.json`。

### T08：冻结证据、动态上下文与输入控长（D3）

**Files:** Create `backend/src/app/agent_runs/evidence.py`；`backend/src/app/agent/interactive/context.py`、`context_budget.py`、`adapters/research_evidence.py`；Test `backend/tests/agent/interactive/test_context.py`、`test_evidence_epochs.py`、`test_context_budget.py`、`backend/tests/persistence/test_agent_evidence.py`；Modify `agent_run_repository.py`（证据/manifest 保存）与 `research/evidence.py`（补齐 C5 字段）。

**Interfaces:** C5 `ContextBuilder.build(...) -> ModelContext`；`EvidenceService.freeze(context: ExecutionContext) -> EvidenceEpoch` 为 async，通过注入的受治理公开证据端口读取；`estimate_input(payload: bytes) -> int` 为纯函数，保守模式为 len(payload)+4096。

- [x] **Step 1：写精确策略加载、历史资料可得性、过期/未来时间、消息水位和裁剪测试。**
  ```python
  assert model_context.manifest.strategy_ref == selected_ref
  assert estimated == len(encoded_request) + 4096
  assert model_context.manifest.applied_seq == processed_seq
  assert private_financial_text not in serialized_model_context
  ```
  无 RAG 命中不丢选定策略；工具消息裁剪保留完整 call/result 配对；没有证据的旧摘要不能变新事实。已由 `test_context.py`、`test_evidence_epochs.py`、`test_context_budget.py` 覆盖；`test_context.py` 另断言历史资料首次可得晚于截至时不进入上下文、未来/过期证据分别拒绝/标记限制、上下文不含金额/仓位/杠杆字段。
- [x] **Step 2：运行 `uv run --locked --no-sync pytest tests/agent/interactive/test_context.py tests/agent/interactive/test_evidence_epochs.py tests/agent/interactive/test_context_budget.py tests/persistence/test_agent_evidence.py -q`，确认红。**
  首轮收集 4 个 `ModuleNotFoundError`（缺少新模块），符合测试先行预期；SQL 用例在专用测试库可用后运行。
- [x] **Step 3：实现受限分块加载、manifest 和摘要重建。** C1 输入只保存资料引用；金融值由本地渲染。先删重复/旧上下文，不能裁掉策略/授权/关键条件/失败限制；初始证据读取同样经过工具/传输预算，作为预先采集事实加入上下文，不伪装供应商 tool_calls。`EvidenceService.freeze` 以传输 attempt 逐次预留/发送/结算，读取前取截止候选、读取后重采样封存时刻；`ContextBuilder` 以必需块优先、可选块整块省略，manifest 通过内部 `context_manifest` artifact 保存。
- [x] **Step 4：同命令全绿。** 超过 16384 预留仍放不下时停止或请求更小范围，不扩大模型窗口；刷新产生新 epoch/必要修订，无法提供历史数据的来源不混入旧截至。R1–R4 修复后聚焦最终 55 passed；阶段回归 422 passed；后端 full `verification=passed；1300 collected / 1300 passed / 0 failed / 0 skipped / 0 collection errors`。
- [x] **Step 5：提交 `feat: assemble bounded evidence contexts for agent runs`。** FR-04/FR-05/FR-06，AC-04/AC-05/AC-14/AC-16，HN-08/HN-09/HN-10/HN-14。实现 tip `08532dc`（15 个文件，+4682/-7；首轮 `deec8f2`、加固 `96b8270`、审查修复 `08532dc`）；未新增迁移，复用 `0022_agent_tasks` 的 `agent_evidence_epochs`/`agent_artifacts`，迁移 head 仍为 `0027_agent_segments`。

### T09：逐次工具守卫和内部领域工具（D3）

**Files:** Create `backend/src/app/agent/interactive/tools/contracts.py`、`registry.py`、`gateway.py`、`research_tools.py`；Test `backend/tests/agent/interactive/test_tool_gateway.py`、`test_research_tools.py`；Modify `backend/scripts/check_architecture.py`、`backend/tests/security/test_architecture_gate.py`、`test_agent_source_and_secret_safety.py`、`test_agent_dependency_boundary.py`、后端规范及维护/运行说明的对应新路径段落。

**Interfaces:** C6 ToolGateway.call 与 RegisteredTool/ToolObservation；消费 C2/C5 端口。初期登记六个研究工具，规划工具到 T14 才启用；并发固定 1，input/output Schema 和目录版本冻结。

- [x] **Step 1：写未登记/参数越权/目录变更/注入、先预留后发送、输出超限/非法 Schema 测试。**
  `test_tool_gateway.py` 覆盖未知工具、目录/策略版本变化、跨币种/周期、历史模式刷新、注入字段、预算不足、fence/取消、串行并发、重复步骤、输出 Schema/大小/未来时间与拒绝/失败审计标识；`test_research_tools.py` 覆盖六个处理器、真实技术引擎/策略服务/RAG 服务调用链、新闻不可用与未批准来源、长策略定义截断及财务值隔离。
- [x] **Step 2：运行 `uv run --locked --no-sync pytest tests/agent/interactive/test_tool_gateway.py tests/agent/interactive/test_research_tools.py tests/security -q`，确认新测试红、旧范围仍受门禁。**
  首次因 `app.agent.interactive.tools` 不存在收集红（模块导入失败）；实现后聚焦 38 passed、`tests/security` 63 passed。
- [x] **Step 3：实现 C6 的守卫顺序和固定处理器；禁止模型传任意 URL/SQL/代码/连接。** 同批才将全目录 tools= 禁词细化为“旧模型与治理内核禁止、interactive 允许受控 Schema”，AST 增加 agent_runs/research/trade_planning 到交易/LLM 的适用隔离；不全删安全断言。governance 不导入 MCP/HTTP/SQL。
  实际保留旧 `tests=...`/`tools=` 字符串断言；新增工具源码只读/无执行/无凭证测试，以及 `agent_runs`/`trade_planning` 的交易隔离和 `research` 的 LLM 隔离规则；governance 未新增工具/MCP/HTTP/SQL 依赖。
- [x] **Step 4：同命令全绿，再运行 architecture。** 内部行情、策略、RAG 的实际调用链及失败审计可关联；工具描述中的恶意指令不改变授权；无下单/私有账户能力。
  首轮审查 1 P1 + 4 P2 已修复；修复后工具聚焦 108 passed（45 工具 + 63 安全）、交互式模块 87 passed、阶段回归 307 passed、quick 后端 1127 passed；`scripts.check_architecture` 为 `files_scanned=82`、`findings=[]`。真实模型/MCP/HTTP 未接入，不能将端口替身当作生产发送证明。
- [x] **Step 5：提交 `feat: guard registered agent tool calls`。** FR-02/FR-03，AC-01/AC-03/AC-06/AC-29，HN-01/HN-05/HN-09/HN-12。
  首轮实现 `2674f16`，正式审查 R1–R5 修复 `063e8a3`；SQL 验证增量 `a9d19df`。2026-11-17 原审查助手正式通过（`reviewed_tip=063e8a3`），当前 `verified`/`approved`；本任务未新增依赖或迁移，未接入模型图/MCP/HTTP/前端或生产装配。

### T10：官方 MCP SDK、受控 HTTP 和本地只读服务（D3）

**Files:** Modify `backend/pyproject.toml`、`backend/uv.lock`；Create `backend/src/app/infrastructure/mcp/registry.py`、`client.py`、`transport.py`、`server.py`；Test `backend/tests/mcp/test_compatibility.py`、`test_guarded_transport.py`、`test_local_http.py`、`backend/tests/tooling/test_mcp_lifespan.py`；Modify `backend/pyproject.toml` 类型检查入口、依赖安全测试（允许新 MCP，仍禁交易客户端）。

**Interfaces:** C6 McpToolClient.call、固定 read_strategy_definition 服务；同进程 MCP ASGI mount 的 `build_research_mcp(reader: StrategyCatalog) -> ResearchMcpRuntime` 在 server.py 定义，runtime 只暴露 ASGI app、受控 lifespan 和本地服务描述，不把内部凭据发浏览器。

- [x] **Step 1：先写 SDK API/生命周期、真实 TCP 和 `test_sdk_redirect_retry_and_json_body_are_guarded`。**
  ```python
  assert called_tool == "read_strategy_definition"
  assert negotiated_protocol == "2026-07-28"
  assert redirected_server.calls == 0
  assert oversized_json.accepted is False
  ```
  包含 SDK 同源 307、SSE 及 JSON 64 KiB 边界、隐藏重试/背景流逐请求记账、禁止 sampling/roots/elicitation 和未知工具。实际测试还覆盖固定凭据、协议/Schema 漂移、真实 loopback TCP、lifespan 启动/关闭和 `McpToolClient` 未绑定网关拒绝；SDK 的 discover/list/call 三次实际 POST 均被计数，传输上限另有直接回归。未单独触发 SDK 后台 SSE 重连，逐请求计数与上限由传输层实现和直接测试覆盖。
- [x] **Step 2：在缺 SDK 时运行 `uv run --locked --no-sync pytest tests/mcp tests/tooling/test_mcp_lifespan.py -q` 确认预期红。** 首次收集为 4 个 `ModuleNotFoundError`（`httpx2`/新模块不存在）；随后执行 `uv add "mcp==2.3.0" "httpx2>=2.10.0,<3"`，对比锁定文件仅新增 MCP 传递依赖，LangGraph 1.2.10、checkpoint-postgres 3.1.2、langchain-core 1.5.3 未变。
- [x] **Step 3：按 C6 实现官方 Client/Streamable HTTP 与 bounded transport，锁定完整传递依赖。** 新增 `registry.py`（固定 loopback/协议/工具 Schema 指纹/进程内凭据）、`transport.py`（3xx/目标/64 KiB JSON 和 SSE/64 请求上限）、`client.py`（官方 `Client` + `streamable_http_client`，绑定 T09 `ToolGateway`）和 `server.py`（官方 `MCPServer.streamable_http_app`、只登记 `read_strategy_definition`、显式 lifespan）。httpx2 单独声明；未安装 CLI/extras 或遥测 exporter；未启用 stdio、sampling、roots 或 elicitation。
- [x] **Step 4：同命令全绿、Ruff/Pyright 通过。** 聚焦 `tests/mcp` + `tests/tooling/test_mcp_lifespan.py` **32 passed**（含默认 64 KiB JSON 边界、参数化 Content-Type、非 ASCII 鉴权头与未登记 Host 拒绝），MCP/安全/交互式阶段 **183 passed**，Ruff/Pyright/架构门禁全绿；真实 TCP 只使用本机随机端口，未连接外部 MCP。最终 quick 后端 1160 passed、full 后端 1399 passed（专用 PostgreSQL 17）。
- [x] **Step 5：提交 `feat: add bounded MCP client and local research service`。** FR-03，AC-02/AC-03/AC-17，HN-01/HN-04/HN-05/HN-12；新依赖和影响同步维护文档。T10 首轮代码/测试/文档提交 `a9d3b24`，结果/协议加固 `690d726`（2 个文件，+50/-22）；首轮审查 R1/R2 修复 `6df36e4`/`b5509ac`（合计 4 个文件，+174/-3）；累计 `b80071c..b5509ac` 24 个文件，+3251/-17。2026-11-17 原审查助手复审通过（`reviewed_tip=b5509ac`，`reviewed_tree=c2f504`）。另以 `619fe2c` 单独修复 T06 测试夹具的固定时钟依赖（1 个文件，+2/-1），不混入 T10 生产代码。

### T11：原生 Tool Calling 与有限 LangGraph（D3）

**Files:** Create `backend/src/app/agent/interactive/model_port.py`、`deepseek.py`、`prompt.py`、`graph.py`、`state.py`；Test `backend/tests/agent/interactive/test_deepseek.py`、`test_graph.py`、`test_graph_segments.py`、`graph_fixtures.py`（共享合成替身）；Modify `agent/interactive/worker.py`（注入 SegmentRunner 实现）、后端规范、维护指南与运行边界的新模式说明。

**Interfaces:** C6 ModelDecision/ModelContext/decide 及本任务定义的 AnalysisArtifactStager 协议；`build_interactive_graph(dependencies: GraphDependencies) -> SegmentRunner` 在 graph.py 定义，GraphDependencies（同文件）显式注入模型、上下文、工具、证据、交互、预算、运行读取和产物端口，无数据库/执行服务。产物只依赖协议，测试注入替身，不提前导入 T14 的具体 ArtifactService；最终业务提交仍归 coordinator。

- [x] **Step 1：写真实请求 Schema、工具观察后再次判断、主动澄清/审核、预算终止与模型失败测试。**
  ```python
  assert sent_request["tools"]
  assert requests[1]["messages"][-1]["tool_call_id"] == returned_call_id
  assert waiting.segment_ended and waiting.model_calls_while_waiting == 0
  assert trace.requested_model != "" and trace.returned_model != ""
  ```
  MockTransport 验证真实 native 协议；多 tool_calls 逐一守卫，未执行明确 not_executed，不能只用文字“已调用”。实际测试：`test_deepseek.py` 13 项覆盖原生 `messages/tools/thinking/max_tokens`、tool_call_id 回填、四个调用上限、无效参数、缺失 usage、无密钥、超长响应、上游错误与 trace 指纹；`test_graph.py` 21 项覆盖工具观察回灌、预算预留/发送/结算、`mark_sent` 前失败释放、预算终止、模型失败/超时未知、澄清/审核等待、禁止动作、上下文超限、not_executed、运行中取消、证据引用与产物暂存；`test_graph_segments.py` 验证 worker 的 `runner` 注入和等待结束不轮询。
- [x] **Step 2：运行 `uv run --locked --no-sync pytest tests/agent/interactive/test_deepseek.py tests/agent/interactive/test_graph.py tests/agent/interactive/test_graph_segments.py -q`，确认红；不发付费请求。**
  首轮为 3 个 `ModuleNotFoundError`（缺少 `deepseek.py`/`graph.py`/`model_port.py`），退出 2，符合测试先行预期；未发送真实模型请求。实现过程中另修正测试替身 `BudgetStatus` 缺字段和协议参数名，不改变生产行为。
- [x] **Step 3：实现唯一模型循环、类型化控制提案、工具/等待/产物路由。** 首个适配器使用现有 httpx 与已授权模型配置，显式 thinking disabled；不依赖原始 reasoning_content，不更换现有供应商/模型值或启用 beta strict。原生工具/输出能力不支持则准确降级；所有模型调用经 T05 包装，供应商自动重试关闭。
  实际实现：`model_port.py` 定义 ToolBatch/`ModelControlDecision`（T06 `ControlProposal` 薄包装，携带 usage/provider id）/FinalAnalysis 与 `AnalysisArtifactStager`；`deepseek.py` 固定端点、原生工具 Schema、无自动重试、usage 未知不写零；`graph.py` 为每个片段建立独立 namespace，模型每次决策先经 C5 `reserve`/`mark_sent`/`settle`，工具只经 T09 网关，控制提案经 `DecisionPolicy`，最终分析经证据引用校验和产物暂存；有计划的最终分析只准备 AP-01 待审，不标记可实施。`worker.py` 新增 `runner` + `audit_coordinator` 注入路径，仍由 `GovernedSegmentExecutor` 完成 T07 审计/提交；未接入生产 lifespan/HTTP/前端，未调用真实模型或 MCP。
- [x] **Step 4：同命令全绿，并复跑 T07 的恢复测试。** 图只保存引用/安全计数，END/saver 后业务原子发布等待；正常报告成功不推导计划可实施，错误/预算不足可无计划。真实模型能力与语义质量 T18 单独验证。
  最终聚焦 36 passed；`tests/agent/interactive tests/agent_runs tests/governance/test_interactive_planning.py tests/security` 242 passed；T07/C5 SQL 聚焦 250 passed（含 `test_agent_segment_recovery.py`）；quick 后端 1196 passed；D3 full `.tmp/quality/manual-agent-d3-full.json` 1435 passed / 0 failed / 0 skipped；Ruff/格式/Pyright/架构门禁 87 文件 0 findings；迁移 head `0027_agent_segments`。图状态仅含阶段/计数/结果类型/引用；live tool turn 不进入 checkpoint，等待由片段 END 后的 T07 提交发布。首轮正式审查 3 项（片段内活动预算、流式响应上限、finish reason 白名单）及复审 R1/R2 剩余问题（mark_sent 等待期活动准入、压缩响应解码前拒绝）已在 T11 内修复并补回归，当前等待复审。
- [x] **Step 5：提交 `feat: run a bounded model-driven research graph`。** FR-02/FR-03/FR-07，AC-01 至 AC-03/AC-10/AC-12/AC-15/AC-16，HN-01 至 HN-12 中适用项；阶段 full 记录 `.tmp/quality/manual-agent-d3-full.json`。
  T11 的 FR-07 仅交付安全 trace 元数据/摘要，事件、SSE 和前端展示仍待 T14/T16；AC-02 的真实 TCP MCP 证明仍归 T10，T11 证明图只通过已授权工具端口消费。实现 tip 与准确文件清单见 `docs/superpowers/reviews/manual-agent/T11-review-request.md`；当前自测 `verified`、审查 `approved`（`reviewed_tip=7c1f336`），不生成计划采纳/可实施状态，不进入 T12/T13/T14。

### T12：确定性数量、成本、保证金和操作分支（D4-P）

**Files:** Create `backend/src/app/trade_planning/contracts.py`、`sizing.py`、`risk_checks.py`、`margin.py`、`order_rules.py`、`checklist.py`；Test `backend/tests/trade_planning/test_sizing.py`、`test_risk_checks.py`、`test_margin.py`、`test_order_rules.py`、`test_checklist.py`。Modify `backend/src/app/trade_planning/inputs.py`（保证金预览绑定字段及历史指纹兼容）、`backend/src/app/infrastructure/persistence/planning_input_repository.py`（旧请求指纹兼容）。消费 T01/T03；无订单/LLM 依赖。

**Interfaces:** C7 `calculate_size(request: PlanningRequest) -> SizingResult`；`evaluate_planning_risk(request, size) -> tuple[ValidationCheck, ...]` 在 risk_checks.py、`build_manual_checklist(request, size, checks) -> ManualChecklist` 在 checklist.py（ManualChecklist 同 contracts 定义，包含 C7 操作/异常分支）。均纯函数。

- [x] **Step 1：写独立手算样例、多空、舍入/最小额冲突与缺资料测试。** 合成长单 m=1、e=100、s=95、t=110、双边费率 0.001、滑点/持有成本在该夹具显式为 0、R=10、step=0.1、杠杆=2、其他额度不约束：
  ```python
  assert size.quantity == Decimal("1.9")
  assert size.stop_path_loss == Decimal("9.8705")
  assert size.target_net_reward == Decimal("18.601")
  assert size.initial_margin == Decimal("95")
  ```
  这不是用户参数或真实费率；另测非零费用/滑点/资金费、不完整档位/用户预览、冷却熔断/日损/仓位拒绝，以及 Review Focus 的非有限数和单位错误。实际新增 76 项测试（`test_sizing.py` 25、`test_risk_checks.py` 18、`test_margin.py` 7、`test_order_rules.py` 15、`test_checklist.py` 11），并复用 `planning_fixtures.py` 构造合成资料。
- [x] **Step 2：运行 `uv run --locked --no-sync pytest tests/trade_planning/test_sizing.py tests/trade_planning/test_risk_checks.py tests/trade_planning/test_margin.py tests/trade_planning/test_order_rules.py tests/trade_planning/test_checklist.py -q`，确认红。**
  首次运行 5 个 collection error（缺少 `trade_planning.contracts`/`sizing`/`risk_checks`/`margin`/`order_rules`/`checklist`），退出码 2；未用 Mock 或跳过取得绿色。
- [x] **Step 3：实现 C7 线性公式、有限档位计算和保守格点规则。** 计算精度使用显式 Decimal localcontext（精度 80，舍入规则显式），最终在相应 tick/step/结算单位向保守方向量化并复验；不枚举无限格点。保证金规则或合格预览缺失为 unknown；强平与止损基准/安全距离由适用规则与用户政策验证，不能简式保证不会强平。
  实际实现：`contracts.py` 固定 `PlanningRequest`/`PlanningQuote`/`SizingResult`/`ValidationCheck`/`ManualChecklist`；`sizing.py` 使用 80 位 localcontext、18 位结算量化（风险/保证金向上、收益/比率向下）和最多两步回退；`order_rules.py` 将入场带按 tick 向内取整（下界 ceil、上界 floor），止损/目标只在 `strict`/`conservative_one_tick` 下处理；`margin.py` 精确核对用户预览的名义额/初始保证金，并只做强平方向核对；`risk_checks.py` 输出唯一名称的 required 检查；`checklist.py` 输出人工步骤、异常分支和阻断项。
- [x] **Step 4：同命令全绿。** 断言实际检查覆盖最小名义额/每批退出量/总量/保护性止损、未成交/部分成交/跳价/超时；最小额不能通过加大风险或移动结构达标；不给无价格上界市价单可实施状态。
  实际：聚焦 76 passed；`tests/trade_planning tests/research/strategies tests/persistence/test_strategy_catalog.py tests/persistence/test_planning_inputs.py tests/security` 205 passed（专用 PostgreSQL 17）；quick 后端 1273 passed；full 后端 1513 passed / 0 failed / 0 skipped；Ruff/格式/Pyright/架构门禁/迁移链通过，迁移 head 仍为 `0027_agent_segments`（T12 无新迁移）。
- [x] **Step 5：提交 `feat: calculate deterministic manual trade plans`。** FR-09/FR-14/FR-15/FR-16，AC-21 至 AC-26，HN-13；软件数值正确性不代表策略盈利。
  实际实现 tip 由本任务代码提交固定，见审查请求与进度文件；2026-11-20 原审查助手复审通过（`reviewed_tip=9a55aad`、`reviewed_tree=ddb94ce`），当前自测 `verified`、审查 `approved`，未接入 HTTP/前端/持久化采纳/生产 lifespan，不生成 `TradeIntent`、不调用订单或私有账户。
  首轮正式审查对 `ef198f8` 判定 `changes_requested`（2 P1 + 6 P2）：退出腿类型/数量过滤器未验证、SizingResult 未绑定请求材料、清单接受不完整检查集合、结算比率未复算、缺项被归为硬冲突、日损检查跨 UTC 午夜、保证金预览未绑定入场价/数量、市价边界依赖调用方 Decimal 精度。修复新增逐退出腿（STOP_MARKET/TAKE_PROFIT_MARKET、MARKET_LOT_SIZE、退出名义额）检查、`SizingResult.material_hash` 与检查/清单绑定、完整 `PLANNING_CHECK_NAMES` 及 required 完整性、结算后金额重算比率、缺项 unknown、日界截断、保证金产品/方向/入场价/数量绑定和统一高精度市场边界；新增回归覆盖报告反例。复审又发现 R1–R5（T12 拒绝 T03 当前池代次、强平使用未绑定预览、保守一格精度、缺模式掩盖已知占用、冻结草稿物化省略字段），已修复并补 SQL/纯度回归；修复后 tip/证据见审查请求，不得在取得正式通过前进入 T13。

### T13：规划服务、可实施状态、跨计划占用与手工反馈（D4-P）

**Files:** Create `backend/src/app/trade_planning/service.py`、`readiness.py`、`commitments.py`、`feedback.py`、`ports.py`；`backend/src/app/infrastructure/persistence/models/manual_plans.py`、`manual_plan_repository.py`；`backend/alembic/versions/0028_manual_plans.py`；Test `backend/tests/trade_planning/test_readiness.py`、`test_feedback.py`、`backend/tests/persistence/test_manual_plan_commitments.py`、`test_manual_plan_revalidation.py`。Modify `agent_commit_coordinator.py`、model 注册。

**Interfaces:** C7 ManualPlanningService.build/revalidate、FeedbackService.record；`derive_readiness(plan, checks, *, now, pool_generation, adoption, commitment) -> PlanReadiness` 在 readiness.py，输入分别为 C7 类型，now 是 UTC datetime。`CommitmentResolution` 在 commitments.py 定义，只有未实施/无挂单声明或承接完整新资料两类，不是交易所撤单指令。

- [x] **Step 1：写采纳不绕过 fail/unknown、行情/日界线/代次过期、并发占用、反馈未知测试。**
  ```python
  assert unreviewed.readiness == "ready_for_review"
  assert stale_quote.readiness == "needs_revalidation"
  assert approved_with_failed_check.readiness == "blocked"
  assert incomplete_closed_trade.net_profit is None
  ```
  首轮新增 50 项 T13 测试（readiness 12、feedback 9、service 8、SQL 占用/反馈/采纳 19、SQL 重验 2），首轮审查后新增 16 项回归（含 review fixes 11、重验 3、service 1、feedback 1），包含 `test_midnight_requires_new_daily_risk_declaration` 与同池并发采纳只一个 active/unresolved；SQL 使用 T12 合成夹具和真实 PostgreSQL。
- [x] **Step 2：运行 `uv run --locked --no-sync pytest tests/trade_planning/test_readiness.py tests/trade_planning/test_feedback.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py -q`，确认红。**
  首次运行 19 failed / 9 passed（缺契约类型、计划服务、readiness/反馈和 SQL 实现），退出码 1；未通过跳过或 Mock 取得绿色。Service 测试另以 `test_planning_service.py` 覆盖精确输入/重验/模型投影。
- [x] **Step 3：实现 C7 提案与本地模型投影，T07 coordinator 内原子应用采纳、池锁/代次、占用和事件。** 采用有效期与核验有效期分离，重验只追加记录；旧终态不重开。修改重大参数/资料按新版本审阅；未实质改变的有效授权可用于重验，不靠刷新延长计划。未知执行不自动释放，已实施旧计划不能当新入场复用。
  实际实现：`ManualTradePlan` 语义指纹不含报价观测时刻；`stage/read/read_version` 校验 fence、精确 C3 版本和不可变文档；`derive_readiness` 按服务器时刻、代次、采纳/占用派生；coordinator 在池锁 -> 任务 -> 交互/计划锁内核对 ANSWERED+approve、材料、时效、最新版本和唯一占用，原子写采纳/占用并应用交互；失败安全降级且保留草案；`interaction.applied` 为安全事件，不增加财务载荷。
- [x] **Step 4：同命令全绿，并复跑 T07/T06 SQL 竞态。** 资料/政策/反馈推进 generation，其他计划立即需重验；用户完整声明承接或未执行/无挂单声明才可解除占用。反馈保持 user_reported，部分成交/缺费不算虚构净收益、不自动进模型/RAG。
  实际：修复后 T13 聚焦 117 passed（单元 31、SQL 86）；阶段 368 passed；独立 PostgreSQL full 1630 passed / 0 failed / 0 skipped（timeout 3000）；Ruff/格式/Pyright/架构门禁/迁移链通过，迁移 head `0028_manual_plans`。第十一轮 BB1–BB5 修复见 `T13-rereview-request-56347c1.md`。上述测试只证明模块/SQL 行为，不证明 HTTP/前端/生产装配或收益。
- [x] **Step 5：提交 `feat: gate manual plan readiness and capital commitments`。** FR-14 至 FR-17，AC-21 至 AC-30，HN-07/HN-13/HN-14/HN-15；D4-P 阶段 full 证据单列。
  实现 tip `e270d81ae1e739eedbf92f6de55bf5ab8b480a17`（累计 21 个后端源码/测试/迁移文件；本轮 OO1 修复 `8254820..e270d81` 为 2 个后端文件 +341/-2；首轮 `e7092f2`、第一次 `a4f04d4`、第二次 `b3104ca`、第三次 `0decefe`、第四次 `5f0a36a`、第五次 `89fa4d0`、第六次 `3861e2c`、第七次 `6c0b318`、第八次 `491964f`、第九次 `1fa3285`、第十次 `9ea6670`、第十一次 `56347c1`、第十二次 `8b1195e`、第十三次 `b1833bb`、第十四次 `299fb31`、第十五次 `343c89a`、第十六次 `0af7e0b`、第十七次 `76a5532`、第十八次 `e9c9fde`、第十九次 `800c14f`、第二十次 `1274e32`、第二十一次 `ea52908`、第二十二次 `2e2ba47`、第二十三次 `8254820`、第二十四次 `e270d81`）；审查请求/报告见 `T13-review-request.md`、`T13-review-result.md`、`T13-rereview-*.md`；本轮请求 `T13-rereview-request-e270d81.md`。未接入 HTTP/前端/生产 lifespan，不生成 `TradeIntent`、不调用订单或私有账户；第二十四次复审 `approved`（`reviewed_tip=e270d81`、`reviewed_tree=800eb3b`），当前 `verified`/`approved`，T14 未开始。

### T14：安全产物、受限 HTTP/SSE 与生产装配（D4-U）

**Files:** Create `backend/src/app/reports/interactive.py`；`backend/src/app/agent/interactive/artifacts.py`、`tools/planning_tool.py`；`backend/src/app/api/agent_session.py`、`agent_responses.py`、`routes/agent_runs.py`、`strategies.py`、`knowledge.py`、`planning_profiles.py`、`manual_plans.py`；`backend/src/app/infrastructure/interactive_agent.py`（装配工厂）；Test `backend/tests/reports/test_interactive.py`、`backend/tests/api/test_agent_session.py`、`test_agent_runs.py`、`test_agent_catalogs.py`、`test_manual_plans.py`、`backend/tests/security/test_interactive_projection.py`。Modify `backend/src/app/main.py`、`shared/config.py`、`api/errors.py`、`agent/interactive/graph.py`、`tools/registry.py`。

**Interfaces:** C8 完整 API 与受限 DTO；`build_interactive_components(settings, session_factory, public_readers, model_transport) -> InteractiveComponents` 在装配工厂定义，封装 worker、services、session 与 MCP lifespan；main 只创建/注册/启停，不塞入全部业务。`ArtifactService.validate_and_stage(context, analysis: FinalAnalysis) -> tuple[ArtifactRef, ...]` 为 async，使用 C6 输出/C7 计划引用。

- [x] **Step 1：写同源/Host/CSRF/会话、幂等/CAS、分页/SSE seq、财务投影与关闭开关测试。**
  ```python
  assert invalid_origin.status_code == 403
  assert no_session_plan_read.status_code == 401
  assert disabled_capabilities["monitoring"] is False
  assert financial_marker not in model_json + event_json + ordinary_artifact_json
  ```
  实际新增 7 个 API/安全测试文件、4 个中间件/产物/图测试文件及共享夹具；覆盖 401/403/Origin/CSRF、202、分页、SSE 补拉、计划引用冲突、AP-01 恢复、财务标记不进入模型/事件/公开产物。**过程偏差：测试与实现同批补齐，未先运行取得红阶段；Step 2 因此未执行，不能声称测试先行。**
- [ ] **Step 2：运行 `uv run --locked --no-sync pytest tests/reports/test_interactive.py tests/api/test_agent_session.py tests/api/test_agent_runs.py tests/api/test_agent_catalogs.py tests/api/test_manual_plans.py tests/security/test_interactive_projection.py -q`，确认红。**
  未执行：(1) T14 测试与实现同批落地；(2) 宿主环境注入 `CORS_ALLOWED_ORIGINS`/`DEEPSEEK_MODEL`，测试命令需在进程内清除该覆盖。该缺失已在审查请求中列明，不记为通过。
- [x] **Step 3：实现 C8 DTO、会话与路由、claim 引用/字段角色/单位检查、HTTP 202 和事件重读；接入规划工具及三类产物。** 原始模型/隐藏推理和财务不进 SSE；安全过程摘要单独标明不作真值。功能旗标默认关闭；无数据库/模型/MCP 能力准确不可用，不回退 Mock。新模型无效可交付真实规则降级，但全部必需规划检查仍不可省略。
  实际：新增安全产物服务、规划工具、会话/CSRF/Host/Origin 中间件和全部 C8 路由；产物只含报告/决策安全文本或 `plan_ref`，内部 `context_manifest` 过滤；AP-01 使用计划语义材料并在应答后恢复；规划工具只返回引用/readiness/阻断检查名，阻断/过期/服务拒绝 degraded。
- [x] **Step 4：同命令全绿，加生产 create_app lifespan 集成。** 内部 MCP 和新 worker 受同一生命周期管理，CSRF/服务凭据不进日志；真实 TCP 装配支持 T10 本地工具，旧报告路由/质量回归通过。无任何“执行订单”接口。
  实际：T14 聚焦 43、交互式/API/报告/安全聚焦 145、隔离 PostgreSQL full 1686 passed；生产装配冒烟 1、SQL 产物/历史 2 passed；lifespan 注入测试验证 worker 与 MCP lifespan 同启停；旧报告/API/安全回归通过。未启动真实生产服务或真实 TCP MCP 发送。
- [x] **Step 5：提交 `feat: expose reviewed manual planning workflows`。** FR-07/FR-08/FR-09/FR-11/FR-12，AC-01 至 AC-03/AC-09 至 AC-19/AC-21 至 AC-30，HN-01 至 HN-15 按实现归属验证。
  实现 tip `5c2dad16e4ed53b3a4a444e28ef1607d6f5452cb`（tree `71a081794b744e5c3166e374b89f2105511c9d77`；54 个文件，+5615/-43，含测试与文档）。统一后端 full：`verification=passed`、1686 collected / 1686 passed / 0 failed / 0 skipped；T14 最终聚焦 212、SQL 3、Ruff/格式/Pyright/架构门禁/迁移链通过。正式审查状态为 `awaiting_review`；未执行前端/浏览器、真实模型、真实 TCP MCP 发送、业务库迁移或生产部署。审查请求 `docs/superpowers/reviews/manual-agent/T14-review-request.md`；T15 未开始。
  R1（2026-11-25）：首轮审查对 `5c2dad1` 判定 `changes_requested`（F1–F12，6 P1 + 6 P2）；修复 tip `75cffef186464a6e78fc327eefaffacbd879a2d7`（tree `02fde44121404270153cc94ec8464c267709a3ec`，40 个文件 +1378/-191），覆盖规划旗标/产品绑定、消息应用、MCP 单前缀挂载与逐请求传输预算、事实/数值校验与原子产物、CONTROL 采纳拒绝/TTL、重验降级、SSE Last-Event-ID、规划池/规则入口和知识路径绑定。R1 聚焦 305、T14 SQL 6、统一后端 full 1701 passed；复审请求 `docs/superpowers/reviews/manual-agent/T14-rereview-request.md`，T15 仍暂缓。
  R2（2026-11-26）：复审对 `75cffef` 仍判 `changes_requested`（3 P1 + 4 P2）；修复消息上下文先构建后应用、规划报价单端点单次传输、FINALIZE 产品绑定、MCP 端口探测、事实证据/内联标记、SSE 上界、pool/refs 单快照及关闭规划门禁。R2 聚焦 313、T14 SQL 6、统一后端 full 通过；复审请求 `docs/superpowers/reviews/manual-agent/T14-rereview-r2-request.md`，T15 仍暂缓。
  R3（2026-11-26）：复审对 `100639f` 仍判 `changes_requested`（2 P1 + 3 P2）；修复确定性分支/重验/旧 AP-01 恢复前的留言应用与失败终结、恢复和采纳 SQL 的运行产品绑定、宿主监听后的 MCP 可用性刷新、单端点报价与已知失败/未知结算区分、三态池读取。R3 聚焦 329、定向 SQL 8、统一后端 full 1727 passed；复审请求 `docs/superpowers/reviews/manual-agent/T14-rereview-r3-request.md`，T15 仍暂缓。
  R4（2026-11-26）：复审对 `85364b7` 仍判 `changes_requested`（1 P1 + 2 P2）；修复重验 run/revision 幂等标记（版本与标记同事务、重领不二次取价/追加版本）、200 响应非法报价结算 FAILED、研究模式装配不再强制 `get_quote`。R4 聚焦 332、定向 SQL 107、统一后端 full 1734 passed；复审请求 `docs/superpowers/reviews/manual-agent/T14-rereview-r4-request.md`，T15 仍暂缓。
  R5（2026-11-26）：复审对 `7c0a130` 判 1 P2（同一幂等键换计划返回首个计划结果）；修复标记返回前核对引用版本工作台/指纹/目标计划，跨计划稳定冲突且不追加版本；另修正 Cookie Max-Age 的测试时钟基准。R5 聚焦 332、定向 SQL 108、统一后端 full 1735 passed；正式复审 `approved`（`reviewed_tip=153e4f9`、`reviewed_tree=beaf0b0`，报告 `T14-rereview-153e4f9.md`），按用户指令合并到 `main` 并推送，T15 可开始。

### T15：前端契约、适配器与策略/知识/规划资料页面（D4-U）

**Files:** Create `frontend/src/domain/agent-common.ts`、`agent-run.ts`、`agent-strategy.ts`、`knowledge.ts`、`manual-plan.ts`；`frontend/src/shared/api/agent-workbench-contract.ts`、`agent-http-api.ts`、`agent-mock-api.ts`、`agent-api.test.ts`；`frontend/src/features/agent-strategies/StrategyPoolPage.tsx`、`StrategyPoolPage.test.tsx`；`frontend/src/features/research-knowledge/KnowledgePage.tsx`、`KnowledgePage.test.tsx`；`frontend/src/features/planning/PlanningProfilePage.tsx`、`PlanningProfilePage.test.tsx`。Modify `shared/api/workbench-api.ts`、`http-workbench-api.ts`、`mock-workbench-api.ts`、`hybrid-workbench-api.ts`、`app/router.tsx`、`components/layout/Sidebar.tsx`、`frontend/vite.config.ts`（同源开发与 preview proxy）。

**Interfaces:** 本任务 `WorkbenchApi` 只扩展 C8.1 的 `AgentCatalogApi`，HTTP/Mock/Hybrid 同批实现全部目录/知识/资料方法。`AgentRunApi` 可声明但尚不并入 WorkbenchApi，不要求为 T16 写空实现。T16 完成后才扩展完整 AgentWorkbenchApi。精确签名见 C8.1、HTTP 映射见 C8；页面不直接 fetch。

- [x] **Step 1：先补 Zod/HTTP/Mock/Hybrid 和页面测试。**
  ```ts
  expect(ManualPlanViewSchema.safeParse({ ...valid, quantity: 1 }).success).toBe(false);
  expect(httpFailureMockFallbackCalls).toBe(0);
  expect(screen.getByText("尚未接入评估器")).toBeVisible();
  ```
  策略组合组成版本可读，未实现算法明确不能规划；知识无命中/停用可见，资料未知不填 0，政策修改有差异。
  实际：新增 4 个测试文件、15 个测试；`ManualPlanViewSchema` 拒绝 number 数量；HTTP 覆盖会话/CSRF/204/不重放 401/规划代次映射/知识写入；Hybrid 失败不回落 Mock；页面覆盖组合、无命中、未知与政策差异。
- [x] **Step 2：运行 `npm run test -- --run src/shared/api/agent-api.test.ts src/features/agent-strategies/StrategyPoolPage.test.tsx src/features/research-knowledge/KnowledgePage.test.tsx src/features/planning/PlanningProfilePage.test.tsx`，确认红。**
  实际（`NODE_ENV=test`，隔离工作区 `D:/project_git/t15/frontend`）：4 个文件失败；`agent-api.test.ts` 因模块尚未创建为 0 test，3 个页面文件 7 failed / 0 passed（缺路由/实现）。该次输出是红阶段证据，不是通过。
- [x] **Step 3：实现新领域 Zod 与适配器委托，构建策略池/导入检索/本地资金风险表单，包括绑定候选/数量的保证金资料补录。** 新 HTTP 客户端与 Vite 开发/preview proxy 按 C8 同源会话规则实现，新增 pageSize Schema 不改旧 page_size 解码；mock 明确模拟，api/market-api 不静默失败回退。财务表单不转成聊天、URL/本地存储或前端日志；全部十进制字符串，不为金融计算转 number。
  实际：新增 5 个 domain Schema、`AgentHttpApi`（同源 `/api/v1`、会话 bootstrap、CSRF、204、401 不重放）、`AgentMockApi`（显式 `mock_demo_only`）与 3 个页面；`WorkbenchApi` 仅扩展 AgentCatalogApi；Vite 增加 `/api` 开发/preview proxy。成本/保证金字段均为十进制字符串，未知提交为 null；已有成本版本因接口不返回正文而要求重填，避免静默丢成本。
- [x] **Step 4：同命令全绿，执行 lint/typecheck。** 错误/关闭/空目录/迟到请求及本地会话过期明确处理；不默认 MACD 参数、资金数额或风险百分比。
  实际：聚焦 15 passed；前端完整 Vitest 48 files / 347 tests passed；`npm run lint`、`npm run typecheck`、生产 `npm run build` 通过（build 仅有既有 chunk 大小警告）；统一入口 `verify.py full --component frontend` 的 8 项检查 `verification=passed`。未执行真实 HTTP/SQL、浏览器 e2e、真实模型/MCP 或业务库迁移。
- [x] **Step 5：提交 `feat: add strategy knowledge and planning workbench forms`。** FR-04/FR-10/FR-14，AC-04/AC-08/AC-18/AC-22/AC-28/AC-29；证据为契约/页面测试，不冒充 HTTP+SQL 联验。
  实现 tip `450bbacaff585af08a070c490ecbc58ddd03edb1`（tree `2441324271d217e67b932f0c9c0d2f5166ea8fd7`；25 个文件，+5350/-2）。聚焦 15 passed、前端完整 Vitest 48 files/347 tests passed、lint/typecheck/build 通过；未执行真实 HTTP/SQL、浏览器 e2e、真实模型/MCP 或业务库迁移。当前自测 `verified`、审查 `awaiting_review`；原审查通过前不进入 T16。审查请求 `docs/superpowers/reviews/manual-agent/T15-review-request.md`。
  R1（2026-11-26）：首轮正式审查对 `450bbac` 判定 `changes_requested`（F1–F8，3 P1 + 5 P2，报告 `T15-review-result.md`）；修复 tip `a9202a4a508544365c37aeabbc2f4f29de40679b`（tree `e3755c3fe9bc32de202f49dd48c52698976885b1`，范围 `a18abdb..a9202a4`，19 个文件 +1208/−148），覆盖知识发布文档 ID、导入草稿保留、权威 planning-pool 代次、403 CSRF 单次安全恢复、Mock 归档 CAS、目录分页/跨页代次、时间秒级往返和 Agent 专用十进制边界。R1 聚焦 24、完整 Vitest 356、lint/typecheck/build、统一前端 full 8 项通过；复审请求 `docs/superpowers/reviews/manual-agent/T15-rereview-request.md`，T16 仍暂停。
  R2（2026-11-27）：R1 复审对 `a9202a4` 判 `changes_requested`（1 P1 + 3 P2，报告 `T15-rereview-a9202a4.md`）；修复 tip `88bc376afb65660969059c77cd9d310fbd46cfa2`（tree `f57ff6d27806274c33ad4eb156ab55104061705e`，范围 `b8000f5..88bc376`，7 个文件 +340/−15），覆盖旧表单在 profile 重读期间禁止提交、表单使用 Agent 十进制边界、后端 DecimalText 精确上限与负零规范化、并发 CSRF 恢复共用一次会话、知识 Mock 精确引用/草稿/归档校验。R2 前端聚焦 28、完整 Vitest 360、lint/typecheck/build、统一前端 full 8 项通过；后端共享/规划聚焦 90、Ruff/格式/Pyright 通过，未运行后端 full。复审请求 `docs/superpowers/reviews/manual-agent/T15-rereview-r2-request.md`，T16 仍暂停。
  R3（2026-11-27）：R2 复审对 `88bc376` 判 `changes_requested`（1 P1 + 2 P2，报告 `T15-rereview-88bc376.md`）；修复 tip `db00b4621b7f2f48393a1dea68d894245e158dbe`（tree `ff7f09a872d6ae21f1a30d3850aef47f51c86adf`，范围 `4096a5a..db00b46`，7 个文件 +448/−54），覆盖 pool/profile/policy 同一轮稳定基线、旧版不可变快照经验证指纹的受控恢复、知识 Mock 文档级归档。R3 前端聚焦 32、完整 Vitest 364、lint/typecheck/build、统一前端 full 8 项通过；后端聚焦 93、Ruff/格式/Pyright 通过，未运行后端 full。复审请求 `docs/superpowers/reviews/manual-agent/T15-rereview-r3-request.md`，T16 仍暂停。
  R4（2026-11-27）：R3 复审对 `db00b46` 判 `changes_requested`（1 P1 + 2 P2，报告 `T15-rereview-db00b46.md`），R2-1/R2-3 关闭，R2-2 仍开放；修复 tip `1497fe2a1a58dd772455e60a7ee50b7ec5b62bdd`（tree `80bd9028a8e0d77d76380ad0c43baff4a37d9414`，范围 `2ba04e8..1497fe2`，5 个文件 +391/−60），覆盖池代次在 legacy 视图下仍可读、恢复前版本 ID/行索引绑定、所有行读取器原始指纹校验及四类读取器测试。R4 后端聚焦 117、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 364、lint/typecheck/build、统一前端 full 8 项通过，未运行后端 full。复审请求 `docs/superpowers/reviews/manual-agent/T15-rereview-r4-request.md`，T16 仍暂停。
  R5（2026-11-27）：R4 复审对 `1497fe2` 判 `changes_requested`（1 P1 + 2 P2，报告 `T15-rereview-1497fe2.md`；R3-3 关闭）；修复 tip `6198763027f518d8b85c1c66a9eb2d89f972b62b`（tree `87018bf29667ae76ce6b8a69acea3511d239aea2`，范围 `c6a1078..6198763`，3 个文件 +493/−68），覆盖 profile/policy GET 保留 legacy 领域错误、ref 结构与声明十进制字段限定恢复、旧政策下继续校验成本引用。R5 后端聚焦 126、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 364、lint/typecheck/build、统一前端 full 8 项通过，未运行后端 full。复审请求 `docs/superpowers/reviews/manual-agent/T15-rereview-r5-request.md`，T16 仍暂停。
  R6（2026-11-27）：R5 复审对 `6198763` 判 `changes_requested`（2 项 P2，报告 `T15-rereview-6198763.md`；R4-1/R4-3 关闭）；修复 tip `badf490486372bf7a4ffd904b28f03f7a3be09eb`（tree `17758b9c51ca5b36283a22b573503e23436012f3`，范围 `54b1e30..badf490`，2 个文件 +102/−20），覆盖旧上界值钳制保留区间关系、policy/cost/profile/rule 完整快照约束校验。R6 后端聚焦 131、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 364、lint/typecheck/build、统一前端 full 8 项通过，未运行后端 full。复审请求 `docs/superpowers/reviews/manual-agent/T15-rereview-r6-request.md`，T16 仍暂停。
  R7（2026-11-27）：R6 复审对 `badf490` 判 `changes_requested`（2 项 P2，报告 `T15-rereview-badf490.md`；R5-2 关闭）；修复 tip `471fc01c48aa78a22d8f85e456f608f87983200a`（tree `047fff986aa2379817eff719e21c529e8bc7e2de`，范围 `f073244..471fc01`，2 个文件 +70/−9），覆盖统一缩放保留旧区间顺序、规则 order_types/time_in_force 原始类型校验。R7 后端聚焦 137、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 364、lint/typecheck/build、统一前端 full 8 项通过，未运行后端 full。复审请求 `docs/superpowers/reviews/manual-agent/T15-rereview-r7-request.md`，T16 仍暂停。
  R8（2026-11-27）：R7 复审对 `471fc01` 判 `changes_requested`（3 项 P2，报告 `T15-rereview-471fc01.md`）；修复 tip `5d75297b27d91c4eb38f28d981fb80fbe4a9a7ef`（tree `a00cdc7104313fec1e3b701f2099c98832457fd8`，范围 `535e08f..5d75297`，2 个文件 +145/−42），规则恢复改为按历史原文精确校验，不再缩放/量化；覆盖 1e-18 差异/步长、M+2 旧区间、科学计数法/19 位小数格式。R8 后端聚焦 142、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 364、lint/typecheck/build、统一前端 full 8 项通过，未运行后端 full。复审请求 `docs/superpowers/reviews/manual-agent/T15-rereview-r8-request.md`，T16 仍暂停。
  R9（2026-11-27）：R8 复审对 `5d75297` 判 `changes_requested`（2 项 P2，报告 `T15-rereview-5d75297.md`；R7-1 至 R7-3 关闭）；修复 tip `b517bf8cf80aafef84fabff91196da5a19f70875`（tree `5fef9620adb00346220faa1f2cef4d6e5f4f42a6`，范围 `a98b4ef..b517bf8`，2 个文件 +120/−22），覆盖规则历史规范正文指纹、profile/policy/cost 原文格式与范围校验。R9 后端聚焦 148、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 364、lint/typecheck/build、统一前端 full 8 项通过，未运行后端 full。复审请求 `docs/superpowers/reviews/manual-agent/T15-rereview-r9-request.md`，T16 仍暂停。
  R10（2026-11-27）：R9 复审对 `b517bf8` 判 `changes_requested`（2 项 P2，报告 `T15-rereview-b517bf8.md`；R8-1 关闭）；修复 tip `4d904dcfd58a5d749a8f78bf2e551e1a19b49141`（tree `5df05da9548c370295d5ee00711588791c36b745`，范围 `1defb13..4d904dc`，2 个文件 +150/−1），覆盖资料/证据杠杆原值一致性、政策/成本历史规范正文指纹。R10 后端聚焦 153、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 364、lint/typecheck/build、统一前端 full 8 项通过，未运行后端 full。复审请求 `docs/superpowers/reviews/manual-agent/T15-rereview-r10-request.md`，T16 仍暂停。
  R11（2026-11-27）：R10 复审对 `4d904dc` 判 `changes_requested`（1 项 P2，报告 `T15-rereview-4d904dc.md`；R9-1 关闭）；修复 tip `d9cbe6caff4742aec2ba54b5dcca3ad68445ed8e`（tree `4f137bba7df5c98850d4a17fef468160f9184810`，范围 `ba72efb..d9cbe6c`，2 个文件 +53/−1），政策规范指纹校验字段 JSON 类型（bool/整数/浮点/字符串）。R11 后端聚焦 158、Ruff/格式/Pyright 通过；前端未改，完整 Vitest 364、lint/typecheck/build、统一前端 full 8 项通过，未运行后端 full。R11 正式复审 [approved](../reviews/manual-agent/T15-rereview-d9cbe6c.md)（`reviewed_tip=d9cbe6c`、`reviewed_tree=4f137bb`）；T16 尚未启动。

### T16：任务交互、过程轨迹与手动计划审核页面（D4-U）

**Files:** Create `frontend/src/features/agent-runs/AgentRunPage.tsx`、`AgentRunPage.test.tsx`、`useAgentRunEvents.ts`、`agent-run-events.test.ts`、`AgentRunTimeline.tsx`、`HumanReviewPanel.tsx`、`agent-runs.css`；`frontend/src/features/manual-plans/ManualPlanPage.tsx`、`ManualPlanPage.test.tsx`、`ManualExecutionFeedbackForm.tsx`、`ManualExecutionFeedbackForm.test.tsx`、`manual-plans.css`；Create `frontend/src/shared/api/agent-run-api.test.ts`；Modify T15 API 契约/适配器及 `app/router.tsx`。

**Interfaces:** 本任务将 `WorkbenchApi` 扩展为 C8.1 的 `AgentWorkbenchApi`，三个适配器同批补齐 AgentRunApi 的全部方法，确保每批可单独通过 typecheck。用户已记录反馈与已应用反馈分别显示，PlanningFeedbackReceipt 不冒充交互反馈已应用。

- [ ] **Step 1：写发起/等待/刷新/批拒/修改、旧材料并发冲突、SSE 重连与可实施时效测试。**
  ```ts
  expect(screen.getByText("反馈已收到，正在核验")).toBeVisible();
  expect(orderSubmitCalls).toBe(0);
  expect(renderedEventSeqs).toEqual([1, 2, 3]);
  expect(screen.getByText("需要重新核验")).toBeVisible();
  ```
  用虚拟时钟推进到报价 60 秒后，不能保持旧绿色状态；合成财务值在计划授权视图可见、轨迹/聊天/事件不可见；用户拒绝不触发自动采纳。
- [ ] **Step 2：运行 `npm run test -- --run src/features/agent-runs/AgentRunPage.test.tsx src/features/agent-runs/agent-run-events.test.ts src/features/manual-plans/ManualPlanPage.test.tsx src/features/manual-plans/ManualExecutionFeedbackForm.test.tsx src/shared/api/agent-run-api.test.ts`，确认红。**
- [ ] **Step 3：实现安全摘要/行动理由/工具轨迹、类型化审核差异、完整手动清单/重验/反馈。** SSE 断开只重连，不取消任务，按 seq 去重并补拉；模型 debug/token 不直接显示。日期/来源/核验期限和仍须在交易所核对项同页可见；待补保证金资料可跳转本地表单，保存后新版本重验。聊天提示其模型处理用途、资金资料使用本地表单；已报告实施清单标历史，取消任务不显示为撤单。
- [ ] **Step 4：同命令全绿，执行 frontend lint/typecheck/test/build。** 页面无自动发单按钮、无无效监控开关；monitoring=false 时说明当前不可用；复制/导出保留版本/有效期/依据，用户自行实施。
- [ ] **Step 5：提交 `feat: review and track manual trading plans in workbench`。** FR-01/FR-07/FR-09/FR-11/FR-16/FR-17，AC-10 至 AC-14/AC-17/AC-19/AC-21 至 AC-30。

### T17：真实 SQL/HTTP/MCP/浏览器及崩溃旅程（D5）

**Files:** Create `backend/scripts/http_e2e_agent.py`、`backend/tests/tooling/test_http_e2e_agent.py`、`backend/tests/persistence/test_interactive_agent_recovery.py`；`frontend/e2e-http/manual-agent.spec.ts`、`manual-plan-review.spec.ts`、`manual-plan-pool.spec.ts`；Modify `backend/scripts/http_e2e_server.py`、`scripts/verify.py`（沿用现有 http-e2e，不新增含混档位）、相关 tooling 测试与 `docs/quality-verification.md`。

**Interfaces:** 测试工厂 `build_agent_e2e_components(...) -> InteractiveComponents` 复用 T14 生产装配，只替换外层行情与模型传输为合成/固定响应，保留真实 worker/governance/SQL/MCP；控制门仅注册于隔离测试服务，不进生产。无 `page.route` 截断业务 HTTP 来伪造成功。

- [ ] **Step 1：先写 6 条旅程：正常计划/采纳/重读；待补/拒绝/修订；SSE 断线和新上下文；过期/重验/旧批准；同池并发及未知占用；user_reported 部分成交/缺费。**
  ```ts
  expect(finalPlan.readiness).toBe("ready_for_manual_execution");
  expect(secondPlan.reasonCode).toBe("capital_pool_occupied");
  expect(exported.validatedAt).toBeTruthy();
  expect(exchangePrivateRequestCount).toBe(0);
  ```
  SQL 进程终止覆盖 requested/started/preparing/结果持久化/收尾各窗口，失租 checkpoint 不能成为新 owner 真相。
- [ ] **Step 2：先运行聚焦 pytest，再根目录 `uv run --project backend --locked --no-sync python scripts/verify.py http-e2e --report .tmp/quality/manual-agent-http-e2e.json`，确认新用例在缺流程时失败而非零收集成功。**
- [ ] **Step 3：补齐隔离装配、可控故障门、MCP 启停和安全摘要记录。** 数据库预检/随机 schema、端口与随机控制 token 沿用现有机制；测试仅用合成财务资料，无真实模型/私有请求，完成后按本任务资源范围回收。
- [ ] **Step 4：聚焦与 http-e2e 全绿，再运行 `scripts/verify.py e2e`（使用根目录 uv 入口）与 full。** 明确记录替身模型、真实 TCP MCP、HTTP/SQL、浏览器各自证明范围；进程终止不等同断电恢复，不冒充真实模型质量。
- [ ] **Step 5：提交 `test: verify interactive manual planning journeys and recovery`。** 所有核心 AC 的系统旅程；重点 HN-01 至 HN-15 的跨模块边界。

### T18：版本化评估、人工量表与只读产品规则诊断（D5）

**Files:** Create `backend/evaluation/manual-agent/README.md`、`protocol-v1.json`、`cases-v1.json`；`backend/scripts/evaluate_manual_agent.py`、`check_planning_rules.py`；`backend/tests/tooling/test_manual_agent_evaluation.py`、`test_planning_rule_diagnostics.py`。Modify `backend/pyproject.toml` 类型检查入口、`scripts/verify.py` 与 tooling 测试（新增离线评估子检查）、`docs/quality-verification.md`。

**Interfaces:** `evaluate_manual_agent.main(argv: Sequence[str] | None = None) -> int` 默认离线；显式 --live + 专用进程密钥 + 预算参数 + 新产物路径才可付费。`check_planning_rules.main(...) -> int` 只读固定 BTC/ETH 规则/状态/时效及支持字段，不加载 `.env`、模型或私有账户，不存原始财务值。

- [ ] **Step 1：预登记至少 30 个分层场景和 6 个重复运行场景，写预算授权/结果分母/人工评分缺失/公开规则失败测试。**
  ```python
  assert len(protocol.cases) >= 30
  assert len(protocol.repeat_case_ids) >= 6
  assert missing_human_scores.quality_status == "pending"
  assert cli_without_live.transport_calls == 0
  ```
  包括趋势/震荡/冲突/无候选/过期/错误策略/无评估器/RAG 错配/注入/越权/应观望，以及规划不可实施与隐私案例。
- [ ] **Step 2：运行 `uv run --locked --no-sync pytest tests/tooling/test_manual_agent_evaluation.py tests/tooling/test_planning_rule_diagnostics.py -q`，确认红；不运行 --live。**
- [ ] **Step 3：实现离线协议、具名人工 0–2 分的四维评分和独立复核记录，输出安全版本指纹与分母。** 各维均值 ≥1.5，≥90% 场景 ≥6/8 且无维度 0；关键错误零容忍；应完整交付率 ≥90%、应停止场景全部满足预期。计算/权限/可实施断言全部通过才算软件通过。人工结果缺失为 pending，不由模型自评填满。
- [ ] **Step 4：聚焦全绿，离线 `uv run --locked --no-sync python -m scripts.evaluate_manual_agent` 通过；只读规则诊断在明确联网范围内执行并记录成败。** 实际模型质量运行留到用户明确付费额度后按批执行，未执行标待验收；配置别名、返回 model 与 Prompt/工具/Schema 指纹一并记录。产品支持发布必须有现行公开规则证据及保证金/费用资料流程，不靠固定夹具宣称全部支持。
- [ ] **Step 5：提交 `test: add manual agent evaluation and rule diagnostics`。** FR-02/FR-08/FR-09/FR-15，需求第 10 节与设计 §13.3；本期不要求真实交易、不宣称盈利验收。

### T19：全量交付、迁移兼容和运行说明（D5）

**Files:** Modify `docs/project-status.md`、`docs/ai-maintenance.md`、`docs/operational-boundaries.md`、`docs/local-deployment.md`、`docs/quality-verification.md`、`README.md`、`frontend/README.md`、三份 AGENTS.md 的实际状态部分；Create `docs/manual-trading-agent.md`、`docs/manual-planning-operations.md`、`backend/tests/tooling/test_interactive_startup.py`。只有实测必要时修改 `backend/Dockerfile`/`compose.yaml`，不得夹带部署或配置变化。

**Interfaces:** 产出用户操作流程、能力/限制/时效/审核/隐私/手动反馈说明、依赖与前向迁移清单、保留旧数据的停用方案；状态分别列实现通过、模型质量 pending/passed、产品规则状态及未交付监控。

- [ ] **Step 1：写新开关关闭/开启、旧报告/审计读取、迁移 head 和生产 lifespan 回收测试。**
  ```python
  assert disabled.new_worker_count == 0
  assert old_report_after_migration == old_report_before_migration
  assert shutdown.leaked_tasks == 0
  assert migrated_heads == ("0028_manual_plans",)
  ```
  若执行时编号已重排，断言采用唯一真实新 head，并同步 C9；测试迁移不应用业务库。
- [ ] **Step 2：运行 `uv run --locked --no-sync pytest tests/tooling/test_interactive_startup.py tests/persistence/test_migrations.py -q`；未接齐装配时应红。**
- [ ] **Step 3：修复真实集成缺口并按已验证事实更新操作/维护文档。** 隔离 Compose 验收使用生产镜像、合成资料/固定模型传输，明确与完整真实模型链路的区别；不修改现有 `.env`，只在隔离栈注入任务内配置。停用新入口和消费者作为回退，不降迁移、删任务或改旧审计。业务部署/迁移仍是独立操作，不能从计划审批推定获准。
- [ ] **Step 4：根目录执行 full、e2e、http-e2e，输出独立 `.tmp/quality/manual-agent-final-*.json`，检查新旧功能与所有核心 AC/HN。** 再读本次结果，记录实际运行目录、通过/失败/阻塞/未验证；缺测试库/浏览器/模型评分不得写通过。不重复已绿检查，除非后续修改或发现新问题。
- [ ] **Step 5：提交 `docs: document reviewed manual planning delivery and limits`。** 本地分支完成后独立代码审查，再按用户选定方式处理集成；不自动推送、合并、部署或启用业务开关。

## 4. 需求、审核与 Harness 覆盖

本表是未来验收追踪，不是本轮执行结果。验证证据写入本地忽略目录；提交只保留合成测试、协议与安全摘要规范。

| 需求 | 主要任务 | 主要证据 |
| --- | --- | --- |
| FR-01 | T04/T06/T14/T16 | 幂等/修订/消息 SQL 与任务页面 |
| FR-02 | T08–T11/T18 | 工具观察后动态选择、停止/澄清与模型量表 |
| FR-03 | T09/T10/T11/T17 | native 请求、真实 TCP MCP、权限/传输拒绝 |
| FR-04 | T02/T08/T15 | 实际 SQL 检索、版本/可得性/无命中 |
| FR-05 | T08/T11 | manifest、控长、消息配对、精确策略 |
| FR-06 | T05/T08/T09/T11 | 最大预留/实际 usage/未知/恢复累计 |
| FR-07 | T14/T16/T17 | 安全轨迹、断线补拉、无原始隐藏思考 |
| FR-08 | T08/T14/T18 | 三类内容/引用/语义评分与覆盖限制 |
| FR-09 | T01/T11–T14/T18 | 候选绑定、无计划、程序算值与实盘规划 |
| FR-10 | T01/T15 | 策略/组合版本、能力、无 evaluator、停用 |
| FR-11 | T06/T07/T13/T16/T17 | 动态交互、审核 CAS、等待/恢复 |
| FR-12 | T04–T07/T17 | 业务日志、租约/审计原子性、实际进程终止 |
| FR-13 | T14/T16 | 核心版只验证监控默认关闭/不可用；调度与提醒 D6 后续独立计划 |
| FR-14 | T03/T12/T13/T15 | 本地资料、硬政策、资金池/未知占用与隐私 |
| FR-15 | T03/T12/T13/T18 | tick/step/minimum/成本/保证金/时效、只读规则核对 |
| FR-16 | T12–T14/T16/T17 | 完整手动清单、采纳、重验与异常分支 |
| FR-17 | T13/T16/T17 | user_reported、部分/未知、成本后反馈与来源 |

| 审核规则 | 实现位置与允许结果 |
| --- | --- |
| AP-01 | T06 分类、T13 原子采纳、T16 全量材料；未通过必要检查不变可实施 |
| AP-02 | T01/T06/T08：包/组成差异经用户明确授权，生成新修订，不替换 evaluator |
| AP-03 | T03/T06/T13：策略参数与规划政策独立授权/版本，仍受硬边界约束 |
| AP-04 | T06/T09：扩大范围需审且仅限已支持目录，不扩 ContractSymbol |
| AP-05 | T05/T06：追加 Agent 用量上限，不改变资金与风险；部署硬上限仍有效 |
| AP-06 | T06/T13：材料/条件实质变化新版本重审，旧批准不沿用 |
| AP-07 | T14/T16：未交付监控无法启用；D6 才实现完整授权生命周期 |

| 验收 | 主任务 / 证明 |
| --- | --- |
| AC-01 | T09/T11：缺证据后真实选择工具并根据观察继续 |
| AC-02 | T10/T17：登记工具经真实 TCP MCP 调用 |
| AC-03 | T09/T10：未登记/越权/注入服务端拒绝 |
| AC-04 | T02/T08：命中/无命中/停用/历史可得性 |
| AC-05 | T08：控长不丢策略与授权、时间条件 |
| AC-06 | T05：预算临界/重试/未知与追加授权 |
| AC-07 | T01/T04：不同参数不合并、同键幂等冲突 |
| AC-08 | T01/T15：无评估器不能数值规划 |
| AC-09 | T01/T12/T14：所选已有规则/测试组合闭环 |
| AC-10 | T06/T16/T17：审阅、拒绝、修改及不自动改变 |
| AC-11 | T05/T06：范围/预算差异审核 |
| AC-12 | T07/T17：页面离开/服务重启等待可恢复 |
| AC-13 | T06/T07/T17：重复/过期/无反馈不默认批准 |
| AC-14 | T08/T13/T17：市场过期/重大修订重审 |
| AC-15 | T05/T07/T17：未知调用不自动重放、成功结果复用 |
| AC-16 | T08/T11/T12/T14：缺口/冲突/模型失败真实降级或无计划 |
| AC-17 | T14/T16/T17：SSE seq 补拉、摘要与投影 |
| AC-18 | T00/T04/T19：旧报告/审计与新迁移兼容 |
| AC-19 | T14/T16：单次任务与采纳不触发监控 |
| AC-20 | D6 后续计划：可选监控触发/停止全流程；本核心版未实施，不列为通过 |
| AC-21 | T12–T14/T17：完整资料→程序计划→审核→清单 |
| AC-22 | T03/T13：缺项/过期不填零或可实施 |
| AC-23 | T12：量价格点/最低额/风险上限冲突 |
| AC-24 | T12/T13：日损/冷却/熔断/仓位/杠杆阻断 |
| AC-25 | T03/T12/T18：规则/成本/保证金缺项与不支持 |
| AC-26 | T12/T16/T17：未成交/部分成交/跳价/到期人工分支 |
| AC-27 | T13/T16/T17：用户报告与不完整收益 |
| AC-28 | T01/T15：冻结组合，测试接入不编造算法 |
| AC-29 | T09/T14/T17：财务流向与私有/签名/真实订单请求为零 |
| AC-30 | T13/T17：同池采纳互斥、代次传播、未知占用保留 |

| 不变量 | 主责任与拒绝测试 |
| --- | --- |
| HN-01 | T09/T10，每次调用而非一次准入；越权不发送 |
| HN-02 | T04/T07，业务单一权威、owner/epoch、旧 worker 拒绝 |
| HN-03 | T07/T13，等待/终态/审计/占用/事件原子提交 |
| HN-04 | T05/T07，成功复用、unknown 不自动重放 |
| HN-05 | T05/T09/T10，所有真实发送累计预留/计数 |
| HN-06 | T06/T07，人工等待释放资源且无回复不批准 |
| HN-07 | T06/T13，版本/材料/时效与既有明确授权 |
| HN-08 | T06/T08，消息 recorded/applied 水位与完成阻断 |
| HN-09 | T01/T02/T08/T09，精确策略优先、知识不授权 |
| HN-10 | T02/T03/T08，来源/版本/逐项时间与历史可得性 |
| HN-11 | T07/T11/T14，模型结束不等业务已提交 |
| HN-12 | T00/T09/T10/T14，网络/依赖/载荷与安全投影 |
| HN-13 | T12/T13，必要检查/采纳/时效与可实施判定 |
| HN-14 | T03/T05/T08/T14，资金/Agent 预算与财务隔离 |
| HN-15 | T13/T17，共享池代次、唯一占用及用户声明承接 |

## 5. T00 导入迁移清单

2026-11-06 用 `rg -l 'app\.harness' backend/src backend/tests backend/scripts` 得到以下 24 个文件。执行时重新检索确认新增导入，但不把其他任务改动一起提交；源文件迁移后用目标路径。只调整本任务导入/类型对应行。

```text
backend/scripts/http_e2e_research.py
backend/src/app/main.py
backend/src/app/harness/audit.py
backend/src/app/harness/technical_research.py
backend/src/app/harness/runtime.py
backend/src/app/harness/policy.py
backend/src/app/harness/market_research.py
backend/src/app/infrastructure/persistence/harness_audit_repository.py
backend/src/app/api/routes/technical_reports.py
backend/src/app/api/errors.py
backend/src/app/agent/technical/worker.py
backend/tests/harness/test_runtime.py
backend/tests/harness/test_market_research.py
backend/tests/harness/test_audit.py
backend/tests/harness/test_contracts.py
backend/tests/persistence/test_research_flow_evaluation_history.py
backend/tests/persistence/test_harness_audit_repository.py
backend/tests/persistence/test_comprehensive_research_capture_history.py
backend/tests/persistence/test_agent_research_repository.py
backend/tests/persistence/test_technical_run_repository.py
backend/tests/persistence/test_technical_report_repository.py
backend/tests/api/test_errors.py
backend/tests/api/test_agent_analysis_reports.py
backend/tests/market/test_research_symbols.py
```

另外更新包含路径/类名硬编码的 AST/安全/tooling 测试和现行文档链接；旧迁移/历史设计中的 harness 名称保留，不作全仓库盲目字符串替换。

## 6. 交付门槛与执行交接

每个任务的聚焦验证只证明该任务；D0/D2/D3/D4-P/D4-U/D5 完成时以根目录统一入口生成对应 full 摘要，D1 首次新 schema 同样需专用测试库迁移验收。D5 包含 full、e2e、http-e2e 与隔离生产 lifespan/Compose 运行证据；这些检查不会自动调用付费模型。验收时至少一条实际已有规则旅程能算出并审阅完整清单，不能以纯说明/假工具/静态界面交付。

正式报告分开给出：软件/计算与权限、SQL/故障/浏览器、MCP 协议、真实模型量表、当前产品规则、策略收益与用户自报表现。前四者的部分成功不能证明后两者；没有用户策略算法或实盘反馈时准确写尚无收益证据。不得为了宣布完成降低固定量表、隐藏拒绝样本或要求用户实际下单作为测试。

按用户指定方式，所有模块由开发模型实现/自测后交回原设计与审查助手正式审查，重点核对 T05/T07/T12/T13/T14 的账本、事务、资金与隐私边界。入口为[跨模型交接说明](2026-11-06-manual-trading-agent-handoff.md)及[开发模型提示词](2026-11-06-manual-trading-agent-developer-prompt.md)；具备技能时可复用，否则执行等效工程流程。当前只交付文档，无需再次确认“手动还是自动”、策略算法范围、默认审核或可选监控这些已对齐的目标。

本轮文档检查结果在最终回复中报告；上文任务复选框和未来验证证据保持未完成。计划批准也不等同于实际用户资金参数已设定、业务开关已启用、真实模型额度获批或代码功能已验收。
