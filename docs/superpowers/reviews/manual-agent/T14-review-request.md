# T14 审查请求：安全产物、受限 HTTP/SSE 与生产装配

- 任务/审查单元：T14（D4-U）
- 开发日期：2026-11-25
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 文档版本：交接说明 v1.1、需求 v2.0、架构 v2.0、实施计划 v1.1、实施契约 v1.1（新增 C8.2）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（未预填通过；T15 未开始）
- 审查请求：本文件；代码/测试/文档已在实现 tip 固定，本文件作为独立审查包提交

## 1. 工作区、分支与提交范围

- 隔离工作区：`D:/project_git/t14`
- 分支：`t14-interactive-api`
- base：`main` 的 `ed7d6262565be47991a027c0ada3994e79c9d911`
- implementation tip：`5c2dad16e4ed53b3a4a444e28ef1607d6f5452cb`
- implementation tree：`71a081794b744e5c3166e374b89f2105511c9d77`
- 提交：`feat: expose reviewed manual planning workflows`（54 个文件，+5615/-43）
- 提交后工作区：干净；本审查请求及配套进度/计划文档为后续文档提交，不改变 implementation tip。
- 未合并、未推送、未部署；未修改 `.env`、凭证、业务库或真实资金配置。
- 审查范围命令：`git diff ed7d6262565be47991a027c0ada3994e79c9d911 5c2dad16e4ed53b3a4a444e28ef1607d6f5452cb`

关键文件 SHA256（提交内容；完整范围以 commit/tree 为准）：

| 文件 | SHA256 |
| --- | --- |
| `backend/src/app/reports/interactive.py` | `e1b978a527fb0e6a7f6eed0e51926fd3060f1269bdad0ad9f6f932ae028ae82f` |
| `backend/src/app/agent/interactive/artifacts.py` | `b83309df6742860a1c19b64def1c83cb4dce7a5803f3bf9a05ca44b765b06e5e` |
| `backend/src/app/agent/interactive/components.py` | `6eb6b964044230281709614cf2f841a28598bb304c8e96fee7fb4c4f8f4ee6f5` |
| `backend/src/app/agent/interactive/tools/planning_tool.py` | `cd49a23a7bd44b19d28ef9a5ca2e59832a67024a3fd13fae4659e02851063344` |
| `backend/src/app/api/agent_session.py` | `d752ade439e374caf577a3aaddb60a00394bc299e14ea8a2579ac7380677847b` |
| `backend/src/app/api/routes/agent_runs.py` | `2ea0da22dfccf8ca4518c4453b71ee9b89430b7da7aa45c39d5fa2134122e194` |
| `backend/src/app/infrastructure/interactive_agent.py` | `94e1a12b9c20d2fd62cac522799427e68b8228d223ab402806b207a41cd744c7` |
| `backend/src/app/agent/interactive/graph.py` | `ad4d21342e636a005a0196be16dae17f6fa144a1916f95afa0f9d09e1f6193a4` |
| `backend/src/app/infrastructure/persistence/agent_run_repository.py` | `37e4577ca4ff09a5e9b393431c0871e67c3b51b5d93d7c9a0d32f1884b0a64b5` |
| `backend/tests/security/test_interactive_projection.py` | `67adc8b386cb7ff32b9ad48acbbce6c8d467df4d0b0e66bdd445ba762f3e699a` |

## 2. 任务范围与 FR/AC/HN 映射

本轮交付 T14 的后端安全产物、受限 HTTP/SSE、规划工具和生产组件装配；不交付 T15/T16 前端、T17 真实 SQL/HTTP/MCP/浏览器旅程、T18 真实模型质量或任何自动交易/私有账户能力。功能旗标默认关闭，未启动生产服务。

| 需求/不变量 | 本轮实现 | 证据 |
| --- | --- | --- |
| FR-07 过程可视化/安全轨迹 | 事件分页 + SSE `id=seq` 补拉；事件仍按既有白名单投影；不返回 Prompt/隐藏推理/财务值 | `api/routes/agent_runs.py`、`tests/api/test_agent_runs.py`、`tests/security/test_interactive_projection.py` |
| FR-08 专业报告/产物历史 | `market_report`/`decision` 不可变产物，证据/事实引用与限制；内部 `context_manifest` 永不公开 | `reports/interactive.py`、`agent/interactive/artifacts.py`、`reports/test_interactive.py`、`persistence/test_interactive_artifacts.py` |
| FR-09 决策辅助/手动计划 | 规划工具只调用确定性 T13 服务；返回计划引用/readiness/阻断检查名，不复制数量/金额 | `tools/planning_tool.py`、`tests/agent/interactive/test_planning_tool.py`、`test_artifacts.py` |
| FR-11 人机交互/审核 | 会话、CSRF、Origin/Host；交互/响应路由；AP-01 从 ANSWERED 恢复并只生成采纳提案 | `api/agent_session.py`、`api/routes/agent_runs.py`、`graph.py`、`test_graph.py`、`test_agent_session.py` |
| FR-12 Harness/恢复/审计 | 会话/错误映射；审核回答恢复；coordinator 终态收尾未采纳 ANSWERED；旧 worker 审计/提交路径保持 | `agent_commit_coordinator.py`、`agent_interaction_repository.py`、`test_graph.py` |
| FR-14 手动资金/风险资料 | 受限规划资料/政策 GET/POST；财务值只在授权视图；创建用 requestId + expectedGeneration | `api/routes/planning_profiles.py`、`test_agent_catalogs.py` |
| FR-15 市场规则/可实施校验 | 计划视图/清单读取；重验建立关联 run 并调用 T13 `revalidate`，不重新调用模型 | `api/routes/manual_plans.py`、`infrastructure/interactive_agent.py`、`test_manual_plans.py` |
| FR-16 手动清单/状态 | `/manual-plans/{id}`、`/checklist` 授权读取；不提供可提交订单接口 | `api/routes/manual_plans.py`、`ManualPlanView`/`ManualChecklist` 现有类型 |
| FR-17 手工反馈/占用 | 反馈/占用历史与写入路由；固定 `user_reported`，无交易所请求 | `api/routes/manual_plans.py`、`trade_planning/feedback.py`、`commitments.py` |
| AC-01/02/03/09–19/21–30（限定范围） | 受控 API/产物/审核/规划/财务隔离的模块证据；不外推到前端、真实模型、真实 MCP、业务库 | 见第 5 节测试矩阵 |
| HN-01/HN-05/HN-07/HN-11/HN-12/HN-13/HN-14/HN-15 | 服务端工具守卫/计划材料/审核恢复/安全事件/财务隔离/readiness/占用读取按实现归属；完整跨模块旅程仍归 T17 | 单元/API/SQL/安全测试 |

## 3. 改动清单

新增源码（14）：

- `backend/src/app/reports/interactive.py`
- `backend/src/app/agent/interactive/artifacts.py`
- `backend/src/app/agent/interactive/components.py`
- `backend/src/app/agent/interactive/adapters/planning_ports.py`
- `backend/src/app/agent/interactive/tools/planning_tool.py`
- `backend/src/app/api/agent_session.py`
- `backend/src/app/api/agent_responses.py`
- `backend/src/app/api/agent_dependencies.py`
- `backend/src/app/api/routes/agent_runs.py`
- `backend/src/app/api/routes/strategies.py`
- `backend/src/app/api/routes/knowledge.py`
- `backend/src/app/api/routes/planning_profiles.py`
- `backend/src/app/api/routes/manual_plans.py`
- `backend/src/app/infrastructure/interactive_agent.py`

修改源码（12）：

- `agent/interactive/graph.py`、`model_port.py`、`state.py`、`tools/contracts.py`
- `agent_runs/contracts.py`、`messages.py`、`ports.py`
- `api/errors.py`、`api/router.py`
- `infrastructure/persistence/agent_commit_coordinator.py`、`agent_interaction_repository.py`、`agent_run_repository.py`、`manual_plan_repository.py`
- `main.py`、`shared/config.py`、`trade_planning/commitments.py`

新增测试/夹具（15）：

- `backend/tests/reports/test_interactive.py`
- `backend/tests/api/agent_fixtures.py`、`test_agent_session.py`、`test_agent_runs.py`、`test_agent_catalogs.py`、`test_manual_plans.py`
- `backend/tests/agent/interactive/test_artifacts.py`、`test_planning_tool.py`
- `backend/tests/persistence/test_interactive_artifacts.py`、`test_interactive_assembly.py`
- `backend/tests/security/test_interactive_projection.py`
- `backend/tests/tooling/test_interactive_agent_lifespan.py`
- 修改 `backend/tests/agent/interactive/graph_fixtures.py`、`test_graph.py`

文档：根/后端 AGENTS、`docs/ai-maintenance.md`、`docs/operational-boundaries.md`、`docs/project-status.md`、`docs/quality-verification.md`、契约 C8.2、交接/实施计划、进度文件。

## 4. 关键实现与取舍

### 4.1 产物与财务隔离

- `reports/interactive.py` 只定义 `market_report`/`decision` 安全正文和 `manual_plan` 引用视图。报告/决策只含定性文本、证据 UUID、事实引用、限制和安全摘要；计划只以 `ArtifactRef` 出现。
- `agent/interactive/artifacts.py` 在暂存前复核：证据 ID 属于本片段冻结 epoch、计划策略/候选一致、计划语义指纹一致、未过期、未已采纳、readiness 为 `ready_for_review`。报告/决策先写为不可变产物；计划失败不会放行 AP-01。
- `agent_run_repository.save_business_artifact` 只允许公开业务类型，ID 由 run/revision/type/正文 SHA 稳定派生；`list_business_artifacts` 过滤 `context_manifest`。测试同时断言财务值不出现在模型投影/事件/公开产物。

### 4.2 AP-01 材料与恢复

- AP-01 交互材料使用计划语义 `material_hash`，由 `PlanReviewPort.material_for` 从 `ManualPlanView` 复核；不再使用 T11 的“分析+产物”临时哈希。带 `plan_ref` 的最终分析在没有计划审核端口时降级 `plan_review_unavailable`。
- 用户响应后任务重排，图在 prepare 阶段读取当前修订的 ANSWERED 审核：approve 生成 `PlanAdoptionProposal` 由 coordinator 在池锁/任务锁内原子采纳；reject/request_changes 以 COMPLETED 结束且不采纳；非采纳 ANSWERED 在任务终态由 coordinator 标记 applied 并追加安全事件，避免永久占用活动待办槽。
- 图在冻结证据后把 `evidence_epoch` 写回片段 `ExecutionContext`，否则工具指纹/产物服务会看到 None。该接线有图测试断言。

### 4.3 会话与 HTTP

- 会话 Cookie 为随机 HttpOnly、SameSite=Strict、8 小时；HTTPS 才 Secure；CSRF 与会话绑定，仅内存和响应体出现。读取只验 Cookie；写入再验精确 Origin、Host 和 `X-CSRF-Token`。Host 只允许回环或配置来源 netloc；缺 Origin 的写入 403。
- 工作台固定为 C1 的 `uuid5(NAMESPACE_URL, "crypto-ai-agent/local-workspace/v1")`，不接受客户端 workspace。未提供密码登录/多用户隔离。
- 任务创建 202；列表/详情/产物/消息/交互/取消/事件均走同一会话；分页 `{items,page,pageSize,total}`；错误统一 `{code,message,details}`。
- SSE 当前按 `after` 补拉全部当前事件后关闭，浏览器重连；未实现长连接推送/心跳。断开不取消 worker。

### 4.4 规划工具与重验

- `build_manual_trade_plan` 能力 `manual_plan_draft`，输入仅 `candidate_id`/`order_operation`；处理器调用 T13 `ManualPlanningService.build`，返回 `result_ref`、readiness、阻断检查名和安全摘要。阻断/过期/资料缺失/服务拒绝返回 degraded；不带金额/数量。
- 市价单 `max_adverse_price` 目前由公开报价价格填入，可能被 T12 市场边界检查阻断；这是保守失败，不放宽规则。
- `POST /manual-plans/{id}/revalidations` 要求已采纳且持有当前采纳任务，`expectedVersion == poolGeneration`；建立同线程、parent 为采纳任务的新 run，携带 `RunInput.revalidate_plan_id`。图 prepare 直接调用 `ManualPlanningService.revalidate`，不调用模型；计划语义材料变化安全降级。`revalidate_plan_id` 为 None 时从规范指纹排除，保持旧请求兼容。

### 4.5 生产装配

- `build_interactive_components` 组合 SQL 仓储、预算/证据/上下文、工具网关、模型、规划/反馈/占用服务、产物服务、图 runner、worker 与 MCP 客户端。`main.create_app` 只在旗标与数据库可用时构造；内部 MCP 固定 loopback 端口并由同一 lifespan 进入/退出；worker 同 lifespan 启停。
- MCP 不可用/模型密钥缺失时能力接口明确原因，不回退 Mock；没有数据库时组件为 None，路由返回 503，能力接口报告不可用。
- 无新增依赖；无新迁移；head 仍 `0028_manual_plans`。

## 5. 测试执行与证据

执行目录：`D:/project_git/t14/backend`（统一入口为 `D:/project_git/t14`）。测试库为隔离临时 PostgreSQL 17 容器 `t14-test-postgres`，固定测试库 `crypto_research_test` / 受限角色 `crypto_research_test_runner`，经 `scripts.check_test_database` 只读身份预检；`TEST_DATABASE_URL` 只注入测试进程，未指向业务库。宿主环境注入了 `CORS_ALLOWED_ORIGINS`/`DEEPSEEK_MODEL`，命令在进程内清除以验证默认值；未修改 `.env`。

| 检查 | 完整命令 | 退出码 | 实际结果 |
| --- | --- | --- | --- |
| T14 最终聚焦 | `uv run --locked --no-sync pytest tests/agent/interactive tests/api/test_agent_session.py tests/api/test_agent_runs.py tests/api/test_agent_catalogs.py tests/api/test_manual_plans.py tests/api/test_errors.py tests/reports/test_interactive.py tests/security tests/tooling/test_interactive_agent_lifespan.py -q --basetemp=../.tmp/pytest/t14-focused-final` | 0 | 212 passed / 0 failed / 0 skipped |
| T14 SQL | `TEST_DATABASE_URL` 进程注入；`uv run --locked --no-sync pytest tests/persistence/test_interactive_artifacts.py tests/persistence/test_interactive_assembly.py -q --basetemp=../.tmp/pytest/t14-sql-final` | 0 | 3 passed / 0 failed / 0 skipped |
| 统一后端 full | `D:/project_git/t14`：`TEST_DATABASE_URL` 进程注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --timeout 3000 --report .tmp/quality/t14-full-backend.json` | 0 | `verification=passed`；1686 collected / 1686 passed / 0 failed / 0 skipped / 0 collection errors；含 Ruff/格式/Pyright/架构/迁移链/离线评估 |
| 格式/lint | `uv run --locked --no-sync ruff check .`；`uv run --locked --no-sync ruff format --check .` | 0 | 全通过；415 files formatted |
| 类型 | `uv run --locked --no-sync pyright` | 0 | 0 errors / 0 warnings |
| 架构门禁 | `uv run --locked --no-sync python -m scripts.check_architecture` | 0 | `status=passed`；`files_scanned=102`；`findings=[]` |
| 迁移链 | `uv run --locked --no-sync alembic heads` | 0 | `0028_manual_plans (head)` |

证据路径：`.tmp/pytest/t14-focused-final`、`.tmp/pytest/t14-sql-final`、`.tmp/quality/t14-full-backend.json`。

过程偏差：T14 测试与实现同批落地，未先运行取得红阶段；实施计划 Step 2 保持未执行。该偏差不能记为通过，请审查时按实际测试范围评估。

## 6. 未验证项、已知风险与重点审查位置

### 未验证

- 前端 lint/typecheck/Vitest/build、浏览器/HTTP e2e、真实 Nginx/Compose 或生产服务启动。
- 真实模型调用与语义质量、真实供应商 usage/回执；未发起付费模型请求。
- 真实 TCP MCP 发送与生产端口/Origin 行为；T14 装配冒烟使用无 MCP 运行时，MCP lifespan 测试使用注入替身。
- 业务库迁移、部署、进程重启/断电恢复、跨进程 assistant/tool 历史重建。
- SSE 长连接实时推送、心跳、断线重连浏览器旅程和代理无缓冲。
- 策略/知识写入 HTTP 路径的完整 SQL 旅程（测试主要覆盖空列表/停用/关闭开关）。

### 已知风险与审查重点

1. **SSE 只补拉后关闭**：不是实时订阅；T16/T17 需验证重连去重、`after` 游标、代理缓冲和断线不取消任务。
2. **工具历史未持久化**：`load_context_history` 只返回已应用用户消息，assistant/tool 轮次和摘要表缺失；跨进程恢复可能丢失工具对话轨迹，T17 处理。请确认这不会被误认为生产完整恢复。
3. **AP-01 SQL 端到端未验证**：图/coordinator 单元与 T13 SQL 分别证明，T14 未用真实 worker+SQL 跑“审核 approve → 采纳”完整旅程；请重点检查 `AnsweredPlanReview`、材料哈希、coordinator 收尾和 `PlanAdoptionProposal.pool_generation`。
4. **重验契约**：新增 `RunInput.revalidate_plan_id` 是公共契约变化；普通启动拒绝非 None，None 时从指纹排除。请检查旧请求指纹兼容、重验 run 的 parent/thread/planning 绑定、模型不重跑和失败降级。
5. **会话安全**：Origin/Host/CSRF/Cookie 的组合是否满足 C8；Host 允许任意 loopback 端口、Cookie path `/`、进程内会话不持久化；请检查是否有跨工作台/跨站绕过或带财务值的能力泄漏。
6. **产物投影**：报告/决策只存定性文本/引用，计划只存 ref；请检查 `list_business_artifacts` 是否可能返回 `context_manifest`、计划正文是否意外进入 artifact/SSE/模型，以及 API 响应模型是否会绕过受限 DTO。
7. **财务/计划数据边界**：`GET /manual-plans` 全视图只应在本地会话下返回；请检查错误路径/分页/404 是否泄漏金额、计划存在性或跨工作区数据。
8. **规划工具**：市价 `max_adverse_price` 暂用报价价格，可能造成保守阻断；阻断计划是否可能通过模型 `plan_ref` 进入 AP-01（ArtifactService 有 readiness 检查，请验证）。
9. **装配可运行性**：`build_interactive_components` 使用真实 SQL/MCP 构造，但未启用完整生产服务；请检查 main lifespan 的 MCP 挂载/端口/关闭顺序、失败回滚、worker 任务取消和资源泄漏。
10. **规则刷新入口缺失**：规划资料/政策有 HTTP 读写，但没有独立的公开规则刷新路由；生产首次规划可能因无当前规则快照而无法组合 refs。请确认这是否属于 T14 缺口或 T15/T18 范围。

## 7. 结论边界

- 本轮开发自测为 `verified`：实现、聚焦/SQL/静态/统一后端 full 已完成；这不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；未进入 T15，未合并/推送/部署，未修改 `.env`、凭证或业务库，未调用真实模型/私有账户/交易执行。
- 请原审查助手以 `ed7d626..5c2dad1` 为准确代码范围独立审查；审查材料中的测试结论不替代该正式结论。
