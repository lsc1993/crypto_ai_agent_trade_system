# T13 审查请求：规划服务、可实施状态、跨计划占用与手工反馈

- 审查单元：T13（D4-P）
- 请求状态：开发自测 `verified`；首轮正式审查 `changes_requested`（报告 `T13-review-result.md`）；修复后复审请求见 `T13-rereview-request.md`（`implementation tip=a4f04d4`）
- 日期：2026-11-19
- 执行模型：环境提供 `PI_PROVIDER=deepseek`、`PI_MODEL=deepseek-flash`、`PI_REASONING_LEVEL=max`；模型自评不构成产品/质量验收。
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、实施契约 v1.1、跨模型交接 v1.1、开发模型提示词 v1.0；项目状态 `docs/project-status.md` 已同步 T13 自测状态。
- 本轮不依赖此前聊天记录；以当前代码、契约和真实测试结果为准。

## 1. 工作区、分支与提交范围

| 项目 | 值 |
| --- | --- |
| 主工作区 | `D:/project_git/crypto_ai_agent_trade_system`（`main`，保持干净，未合并/推送/部署） |
| 隔离工作区 | `D:/project_git/t13` |
| 分支 | `t13-manual-plans` |
| base | `e23528bd99bc99411968af616eef686b56b117fa`（`main`，`docs: record T12 merge into main`） |
| implementation tip | `e7092f218d5b65dd76fddcafc2c1aa249d8265df`（`feat: gate manual plan readiness and capital commitments`） |
| code diff | `e23528b..e7092f2`：18 个文件，+5890/-7 |
| docs 提交 | 本审查包及进度/状态/计划/契约同步为后续文档提交；不把审查包自身提交号写入 implementation tip |
| 迁移 head | `0028_manual_plans` |
| 未提交内容 | 审查时工作区仅包含文档修改；代码/测试/迁移已在 implementation tip 提交 |

实现文件（18）：

```text
backend/alembic/versions/0028_manual_plans.py
backend/src/app/infrastructure/persistence/agent_commit_coordinator.py
backend/src/app/infrastructure/persistence/manual_plan_repository.py
backend/src/app/infrastructure/persistence/models/__init__.py
backend/src/app/infrastructure/persistence/models/manual_plans.py
backend/src/app/trade_planning/commitments.py
backend/src/app/trade_planning/contracts.py
backend/src/app/trade_planning/feedback.py
backend/src/app/trade_planning/ports.py
backend/src/app/trade_planning/readiness.py
backend/src/app/trade_planning/service.py
backend/tests/persistence/manual_plan_support.py
backend/tests/persistence/test_manual_plan_commitments.py
backend/tests/persistence/test_manual_plan_revalidation.py
backend/tests/trade_planning/planning_fixtures.py
backend/tests/trade_planning/test_feedback.py
backend/tests/trade_planning/test_planning_service.py
backend/tests/trade_planning/test_readiness.py
```

## 2. 任务范围与 FR/AC/HN 映射

本轮只交付后端规划服务、可实施状态、采纳/单池占用、重验和手工反馈；不接入 HTTP/SSE、前端、生产 lifespan/worker/MCP 装配，不生成 `TradeIntent`，不访问私有账户或真实资金。

| 需求 | 本轮实现 | 证据 |
| --- | --- | --- |
| FR-14 手动资金/风险资料 | 精确 C3 refs 读取；计划资料/政策/成本/规则绑定；池代次、未知/缺项不补零；反馈/资料推进 generation | `service._load_inputs/_current_generation`；`ManualTradePlan` 校验；SQL 代次测试 |
| FR-15 市场规则与可实施校验 | 复用 T12 检查；readiness 要求必需 pass、未过期、代次当前、采纳+占用；重验不延长计划 | `readiness.derive_readiness`；`test_stale_quote_*`、`test_midnight_*`、`test_pool_generation_*` |
| FR-16 手动清单与状态 | `ManualPlanView` 受限完整视图、`PlanReadiness` 七态；计划/检查版本不可变；人工清单仍来自 T12 | `ManualPlanView`；SQL stage/read；清单测试沿用 T12 |
| FR-17 手工反馈与复盘 | `ExecutionFeedback`/`PlanningFeedbackReceipt`；user_reported；缺退出/费用/部分成交 `net_profit=None`；未知/部分成交保留占用；不自动进模型/RAG | `feedback.py`；`test_feedback.py`；SQL 反馈测试 |
| AC-21 正常候选与完整资料 | build 产生数量/成本/风险/清单，采纳前 `ready_for_review` | service/readiness 测试 |
| AC-22 缺项/过期 | readiness `needs_inputs`/`needs_revalidation`；不标可实施 | readiness 测试 |
| AC-23 舍入/最小订单冲突 | 继承 T12 blocked/check 结果；readiness 不因采纳变绿 | T12 + readiness fail/unknown 测试 |
| AC-24 日损/冷却/熔断/仓位/杠杆 | T12 检查；T13 只派生状态，不绕过 | readiness/phase 回归 |
| AC-25 费率/规则/保证金不明 | T12 unknown/fail；T13 不把 unknown 当 pass | readiness 测试 |
| AC-26 部分成交/未成交/跳价/到期 | T12 人工分支；T13 反馈/占用不自动释放 | SQL 部分成交/未知/到期测试 |
| AC-27 反馈不完整 | 净收益 None；不伪造成交/利润；source_type 固定 user_reported | feedback 单元/SQL |
| AC-28 用户策略组合 | 仍由 T01 策略/候选输入；T13 不实现组合算法 | service 精确 refs/候选绑定 |
| AC-29 财务隔离/只读工具 | 模型投影不含数量/金额/保证金；SQL 完整视图只在本地仓储；无订单/账户调用 | `ModelPlanProjection` 测试 |
| AC-30 多任务共用资金池/并发采纳 | 池行锁 + active/unresolved 部分唯一索引；同池只一个占用；反馈/资料推进代次；未知执行不自动释放；声明承接/未执行才释放 | 并发采纳、部分唯一索引、占用处理 SQL 测试 |
| HN-07 | 采纳只接受当前 ANSWERED+approve、材料/时效/版本匹配；旧批准不能用于新版本 | `test_adoption_requires_*`、`test_adoption_rejects_plan_ref_superseded_*` |
| HN-13 | readiness 仅在资料、规则、风险、时效、采纳+占用均成立时 `ready_for_manual_execution`；模型/报告不能直接声明 | readiness 全组测试 |
| HN-14 | 模型投影只含引用/状态/原因；计划财务值不进入事件/投影 | `test_build_stages_*hides_financial_values` |
| HN-15 | 同池唯一占用；未知/部分/已解决占用不自动释放；计划到期不证明外部未执行 | SQL 占用/反馈/处理测试 |

## 3. 关键实现与取舍

### 3.1 两类材料指纹

- `ManualTradePlan.material_hash` 是**计划语义指纹**：候选全文、策略版本、C3 精确 refs、订单操作、市价最大不利价、计算版本；不含报价观测/失效时刻，因此限价计划重验可换新报价而不改变已审计划。
- T12 的 `PlanningRequest.material_sha256()` 继续作为**版本核验材料**，绑定报价引用/时刻/价格和操作；`checklist`/`ValidationCheck` 使用它。两个指纹刻意不同。
- AP-01 交互材料指纹使用计划语义指纹；`apply_plan_adoption` 同时核对 `interaction.material_hash == proposal.material_hash == plan.material_hash`。T14 必须以计划语义指纹创建 AP-01 交互，不能把 T12 含报价的验证材料当作计划材料。

### 3.2 readiness 派生

固定顺序：

1. 计划 `expires_at <= now` -> `expired`；
2. 无检查 -> `draft`；检查集合缺项/未知名称 -> `needs_inputs`/`blocked`；
3. 必需 `fail` -> `blocked`；必需 `unknown` -> `needs_inputs`；
4. 已采纳但占用非 `active`（unresolved/已解决） -> `expired`；采纳材料/池/计划不一致 -> `blocked`；
5. 必需检查过期 -> `needs_revalidation`；池代次不等于计划代次 -> `needs_revalidation`（当前代次更小视为 blocked）；
6. 未采纳 -> `ready_for_review`；已采纳+active+全部有效 -> `ready_for_manual_execution`。

用户批准不改变 fail/unknown；检查过期或资料/反馈推进代次后旧绿色标记立即失效。

### 3.3 采纳事务

- coordinator 在任务行锁前取得资金池行锁，保持池 -> 任务 -> 交互/计划顺序。
- `apply_plan_adoption` 核对：计划版本/文档 SHA、计划行身份、精确语义材料、当前池代次、交互 `answered`+`approve`、交互材料/有效期、最新版本、无既有采纳、同池无其他 active/unresolved 占用、预采纳 readiness 为 `ready_for_review`。
- 成功时同一事务写 `manual_plan_adoptions`、`manual_plan_commitments(active)`、交互 `applied`，并发 `interaction.applied` 安全事件；coordinator 再写业务终态/审计。
- 失败（过时/冲突/材料不符/未批准/已替代）不写部分采纳；过期交互、片段降级、计划草案保留，返回稳定安全原因。没有新增财务字段到安全事件。
- 采纳不增加 generation；否则新采纳计划会立即因自身代次前进而失效。新资料/政策/反馈/占用处理推进 generation。

### 3.4 占用与反馈

- `active`/`unresolved` 占用唯一槽；数据库部分唯一索引 + 池行锁，不依赖 UI。
- 用户报告执行/未知/部分成交 -> 占用 `unresolved`（继续占用）；未执行但未确认无挂单 -> 保持 `active`。
- `resolve_commitment` 仅允许：
  - `unexecuted_no_orders`：明确声明未执行、无挂单、已核对交易所状态；
  - `carried_by_declared_exposure`：引用最新完整资料，且现有仓位+挂单名义占用覆盖原计划名义额，资料未过期、当日损益为当前 UTC 日；
  两类都不能由计划到期、任务取消或时间推断。
- 反馈净收益仅对完整闭合、所有费用字段明确的样本计算；费用假设同一结算币种，不做汇率换算；部分成交/缺费/未知执行返回 None。

### 3.5 持久化与不变量

- `0028_manual_plans` 新增计划/版本/检查/采纳/占用/反馈/处理表；计划/版本/检查/采纳/反馈/处理不可变；占用只允许 active/unresolved 单向解决。
- `manual_plans` 保存稳定 `material_hash`，同一 `plan_id` 不可换成另一计划语义；重验只追加检查版本。
- 计划校验集合固定 `PLANNING_CHECK_NAMES`；检查行与文档双重绑定，读取/采纳拒绝顺序/数量/材料不一致。
- `stage` 在合法 fence 内校验 run/segment/owner/epoch/lease 和精确 C3 版本；不信任客户端时间或 refs。

## 4. 接口、依赖与迁移影响

- 新增公共类型：`PlanReadiness`、`ManualTradePlan`、`PlanAdoption`、`PlanCommitmentState`/`PlanCommitment`、`ModelCheckProjection`/`ModelPlanProjection`、`PlanningResult`、`ManualPlanView`。
- 新增服务/端口：`ManualPlanningService.build/revalidate`、`derive_readiness`、`FeedbackService.record/list`、`CommitmentService.resolve`、`ManualPlanRepository.stage/read/read_version`、`PlanningCandidateSource`/`PlanningQuoteSource`/`PlanningInputReader`；`apply_plan_adoption` 供 coordinator 内部使用。
- `ManualPlanningService.build` 增加可选 `order_operation=OrderOperation.LIMIT`，默认限价；市价必须显式传入并携带最大不利价。T14 规划工具需传递用户选择。
- 迁移：`0028_manual_plans` 接 `0027_agent_segments`，无旧迁移改写；未迁移业务库/生产部署。
- 依赖：无新增生产依赖、无新增外部服务；未修改 `.env`、凭证、业务配置或资金权限。
- 事件：采纳只发既有 `interaction.applied`，载荷仍为 `interactionId`/`revision`，不含财务值。T14 读取计划采纳/占用应读手工计划受限接口/仓储，不从通用事件推断金额。

## 5. 验证证据

执行目录除特别说明外为 `D:/project_git/t13/backend`；`TEST_DATABASE_URL` 只在测试进程注入，未输出连接串。

| 检查 | 完整命令 | 退出码 | 实际结果 |
| --- | --- | --- | --- |
| 预期红 | `uv run --locked --no-sync pytest tests/trade_planning/test_readiness.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py -q --basetemp=../.tmp/pytest/t13-red-1` | 1 | 19 failed / 9 passed；缺实现，符合先红预期 |
| T13 单元 | `uv run --locked --no-sync pytest tests/trade_planning/test_readiness.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py -q --basetemp=../.tmp/pytest/t13-review-unit` | 0 | 29 passed / 0 failed / 0 skipped |
| T13 SQL | `TEST_DATABASE_URL` 进程注入；`uv run --locked --no-sync pytest tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py -q --basetemp=../.tmp/pytest/t13-review-sql` | 0 | 21 passed / 0 failed / 0 skipped |
| 阶段回归 | `TEST_DATABASE_URL` 进程注入；`uv run --locked --no-sync pytest tests/trade_planning tests/research/strategies tests/persistence/test_strategy_catalog.py tests/persistence/test_planning_inputs.py tests/persistence/test_agent_segments.py tests/persistence/test_agent_interactions.py tests/persistence/test_agent_segment_recovery.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_migrations.py tests/security -q --basetemp=../.tmp/pytest/t13-review-stage` | 0 | 301 passed / 0 failed / 0 skipped |
| 后端 full | 根目录 `D:/project_git/t13`：`TEST_DATABASE_URL` 进程注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --report .tmp/quality/t13-review-full-backend.json` | 0 | `verification=passed`；1563 collected / 1563 passed / 0 failed / 0 skipped / 0 collection errors |
| 格式/lint | `uv run --locked --no-sync ruff check .`；`uv run --locked --no-sync ruff format --check .` | 0 | 全通过；430 files formatted |
| 类型 | `uv run --locked --no-sync pyright` | 0 | 0 errors / 0 warnings |
| 架构门禁 | `uv run --locked --no-sync python -m scripts.check_architecture` | 0 | `status=passed`；`files_scanned=98`；`findings=[]` |
| 迁移链 | `uv run --locked --no-sync alembic heads` | 0 | `0028_manual_plans (head)` |

证据路径：`.tmp/quality/t13-review-full-backend.json`、`.tmp/pytest/t13-red-1`、`.tmp/pytest/t13-review-unit`、`.tmp/pytest/t13-review-sql`、`.tmp/pytest/t13-review-stage`。

测试库：临时 PostgreSQL 17 容器 `t13-test-postgres`，本机回环端口、固定测试库 `crypto_research_test` / 受限角色 `crypto_research_test_runner`，先通过 `scripts.check_test_database` 只读身份/预检；未指向或迁移业务库；验证后回收容器。

## 6. 未验证项、已知风险与重点审查位置

### 未验证

- 未执行前端 lint/typecheck/Vitest/build、浏览器 e2e、HTTP/SSE、生产 lifespan/worker/MCP 装配；T13 未接入这些层。
- 未调用真实模型、真实 MCP、私有账户或交易执行；无真实规则持续可用性、真实用户财务资料、实盘成交或收益证据。
- 未执行根目录 `full`（含前端）；本轮为后端模块，后端 full 已通过。该差异不等同前端/联调验收。
- 未用真实时钟跨 UTC 午夜/长期离线集成；readiness/feedback 的午夜逻辑由固定时钟单元/SQL 夹具证明。
- 未证明用户策略组合评估器真实可用；T13 消费 T01 候选，不实现组合算法。

### 已知风险与审查重点

1. **AP-01 材料约定**：T14 必须用计划语义 `material_hash` 创建交互，并携带正确 `plan_ref`；若用 T12 含报价的 verification hash，coordinator 会拒绝。请重点审查这一跨任务契约。
2. **重验语义**：限价计划可换报价重验；市价计划最大不利价改变即拒绝。请检查 `ManualPlanningService.revalidate` 与 `apply_plan_adoption` 的版本/材料绑定。
3. **占用唯一性**：请检查 coordinator 池锁、部分唯一索引、采纳失败降级和 `record_feedback`/`resolve_commitment` 的代次推进是否存在竞态或绕过路径。
4. **readiness 优先级**：fail 先于 unknown/过期、unresolved 占用先于检查过期；请确认不会把已执行/未知执行旧计划重新显示为可实施。
5. **反馈净收益**：费用假设同一结算币种；缺费/部分成交返回 None；不自动进入模型/RAG。请确认未把 user_reported 当交易所回执或收益。
6. **迁移约束**：请检查 0028 的不可变/单向占用触发器、部分唯一索引、外键和 `material_hash` 列是否与 ORM 一致，尤其占用 `active -> unresolved` 与 `unresolved -> resolved`。
7. **模型投影**：`ModelPlanProjection` 不含数量/金额/保证金；请检查是否仍有财务值可通过计划引用、事件或通用 DTO 泄漏。
8. **生产时钟**：SQL 仓储 `read` 使用注入的服务端时钟派生 readiness；生产装配必须注入 UTC 服务器时钟，不能用客户端时间。

本轮自测状态：`verified`（后端模块与 SQL）。正式审查状态：`awaiting_review`；未取得原审查助手对 `e7092f2` 的通过结论前，不进入 T14，也不宣称产品手动计划闭环已上线。
