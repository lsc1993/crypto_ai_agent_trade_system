# T14 R1 复审请求：首轮审查 F1–F12 修复

- 任务/审查单元：T14（D4-U）
- 原审查报告：`docs/superpowers/reviews/manual-agent/T14-review-result.md`（对 `5c2dad1`/tree `71a0817` 判定 `changes_requested`，6 P1 + 6 P2）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 文档版本：交接 v1.1、需求 v2.0、架构 v2.0、实施计划 v1.1、契约 v1.1（新增 C8.3）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（未预填通过；T15 仍暂缓）

## 1. 范围与提交

- 工作区：`D:/project_git/t14`；分支 `t14-interactive-api`
- base：`ed7d6262565be47991a027c0ada3994e79c9d911`（main）
- 首轮实现：`5c2dad16e4ed53b3a4a444e28ef1607d6f5452cb`（tree `71a081794b744e5c3166e374b89f2105511c9d77`）
- R1 实现 tip：`75cffef186464a6e78fc327eefaffacbd879a2d7`
- R1 tree：`02fde44121404270153cc94ec8464c267709a3ec`
- R1 审查代码范围：`git diff 5c2dad1..75cffef`（40 个文件，+1378/-191）
- 首轮审查包：`bc9954e`；本复审请求和进度/契约文档为后续文档提交，不改变 R1 实现 tip。
- 工作区提交后干净；未合并、未推送、未部署；未修改 `.env`、凭证、业务库或真实资金配置。

关键文件指纹（R1 tip）：

| 文件 | SHA256 |
| --- | --- |
| `backend/src/app/agent/interactive/artifacts.py` | `103d86bffc43a44d11de6d8d55caf1134353d58b055bdf343b652caa730ff2fd` |
| `backend/src/app/agent/interactive/graph.py` | `70530e50491705036adaf54c4da6976cf710296cce4e873b89d8d45e39e0ce71` |
| `backend/src/app/infrastructure/mcp/client.py` | `fb50b8aae834b81ea2bd653566a7d3da3bc44f11eff75f9049e5e4daab06484c` |
| `backend/src/app/infrastructure/mcp/server.py` | `e5630dee93d3492580b65fda6f3e5dd3705f85c7a09521ea3984bec4a2b493e1` |
| `backend/src/app/infrastructure/interactive_agent.py` | `8c7064153419c099a0f8ce9751887e237f3077aff1ca429f524748d1af2b8f1c` |
| `backend/src/app/api/routes/agent_runs.py` | `6c6df44f7eb32b4ff677562dcf29036d206679b2d3bf675ad28fb99cb3f03bcd` |
| `backend/src/app/api/routes/planning_profiles.py` | `e69b135251cc9321435d40b91d0963fa15bc21926b7685c2425bafc01172bfd5` |
| `backend/src/app/infrastructure/persistence/agent_run_repository.py` | `dde356fcfc7f263d5b9ec08febfb72cc18123e2a4f5e6c4e9da71cc196457157` |
| `backend/src/app/infrastructure/persistence/knowledge_index.py` | `631020e55689db27857e30ddc3025736a90d40301a3b9be2938cd334d6838d41` |

## 2. 逐项修复与复审条件

| 编号 | 修复 | 回归证据 | 复审条件/剩余限制 |
| --- | --- | --- | --- |
| F1 P1 规划旗标 | `build_interactive_components` 仅在 `manual_planning_enabled` 时登记 `build_manual_trade_plan`；关闭时不注入 `plan_reviews`/`revalidations`，图对带 planning refs 的旧任务返回 `manual_planning_disabled`；`POST /agent-runs` 拒绝带 planning 的准入；规划 build 增加运行产品/资料产品等值检查 | `test_planning_disabled_removes_tool_from_production_catalog`（SQL/真实装配）、`test_planning_task_is_rejected_when_manual_planning_flag_is_off`、`test_old_planning_task_degrades_when_plan_review_port_is_disabled`、`test_build_rejects_run_product_that_differs_from_planning_profile` | 关闭旗标后的真实旧任务恢复/AP-01 入口未跑完整 worker+SQL 旅程；代码在 prepare 的确定性分支和装配层同时 fail-closed |
| F2 P1 消息应用 | `GraphDependencies.messages` 注入 `MessageService`；prepare 在上下文/审核恢复前调用 `mark_applied(fence, received_message_seq)`，推进本修订水位 | `test_pending_message_is_applied_once_before_answered_plan_resume`；SQL `test_message_history_only_returns_applied_messages` 证明真实仓储应用/历史 | 未用真实 worker 跑“等待审核留言→approve→重新认领”完整 SQL 旅程；单测覆盖图调用一次，SQL 覆盖仓储水位 |
| F3 P1 MCP 路由 | `ResearchMcpRuntime.mount_app` 根挂载；`main` 只在外层挂一次 `MCP_MOUNT_PATH`；`mcpAvailable` 要求挂载入口；测试未认证请求返回 401 而非 404 | `test_host_mount_uses_single_mcp_prefix_and_requires_service_credential`；既有 T10 真实 loopback `tests/mcp/` 全通过 | 未用宿主应用真实 uvicorn/loopback 完成带凭据工具读取；T14 测试为 ASGI 宿主挂载 + T10 真实 runtime TCP 分开证明 |
| F4 P1 传输预算 | `BoundedMcpTransport` 每请求回调；`_McpTransportMeter` 在发送前 C5 `TRANSPORT` 预留、发送后结算，成功使用逻辑传输结果引用，网络异常 UNKNOWN，协议/响应失败 FAILED；多次调用共享任务账本；规划报价读取也预留/结算一次公开传输尝试 | `test_registered_tool_is_called_through_real_tcp_mcp` 断言 3 个真实请求/4 个结算；`test_multiple_mcp_calls_accumulate_shared_transport_attempts` 断言两次 6 个独立序号；MCP 全套 14 passed | 规划报价只预留一次传输尝试，公开行情网关内部 retry fan-out 未逐请求计数；预算耗尽停止发送未做真实 SQL 账本集成测试 |
| F5 P1 跨产品 | `ManualPlanningService.build` 新增 `expected_product`；在候选/报价/暂存前比较资料产品与运行产品；规划工具传入 `RunInput.product` | `test_build_rejects_run_product_that_differs_from_planning_profile` | 未单独测试 revalidate 的跨产品输入；重验路由从计划/父任务绑定产品 |
| F6 P1 产物完整性 | 正文/安全摘要用 `contains_unbound_numeric_claim` 拒绝未绑定数值；`fact_refs` 必须来自注入 `FactCatalogPort`；生产 `StrategyFactCatalog` 重放当前策略评估事实；报告/决策全部校验后才批量暂存 | `test_unverified_numeric_text_and_fact_references_are_rejected` 覆盖无事实目录、合法事实目录；`test_report_and_decision_stage_without_plan_financial_values`；安全投影测试 | 生产事实目录只覆盖策略评估事实，不覆盖其他未来工具事实；合法事实测试使用注入目录，未跑真实模型产物 |
| F7 P2 原子产物 | 新增 `save_business_artifacts` 单事务批量写入；服务先完成计划/事实/数值校验再写报告/决策 | `test_business_artifact_batch_is_atomic_on_invalid_second_item`；`test_plan_validation_happens_before_any_public_artifact_is_written` | 伪造“第二次写入失败”以批量预校验/单事务覆盖，未注入真实数据库故障 |
| F8 P2 两个 AP-01 入口 | CONTROL 中直接 `adopt_manual_plan`/`adopt_revised_plan` 返回 `degraded: plan_review_requires_final_analysis`；FINALIZE 审核到期取 min(TTL, 计划到期)，计划过期不建待办；`PlanReviewMaterial.expires_at` 进入材料 | `test_direct_control_plan_adoption_is_rejected_in_favor_of_finalize`、`test_plan_review_expiry_is_capped_by_plan_expiry` | 未验证真实 SQL 中到期后响应被 coordinator 拒绝；T13 SQL 已覆盖过期采纳拒绝 |
| F9 P2 重验 blocked | 新增 `PlanRevalidationResult(refs, reason_code)`；adapter 对 blocked/needs_inputs/needs_revalidation/expired 返回原因；图以 DEGRADED 终结并保留新版本引用 | `test_revalidation_blocked_readiness_degrades_task_and_keeps_version` | 未跑真实 SQL 的 blocked 重验旅程；T13 已证明 blocked 检查版本保存 |
| F10 P2 SSE | 事件读取使用 `Last-Event-ID` 与 `after` 较大值，非法 header 400；补拉断线后按最后事件续读 | `test_agent_runs` 断言 `Last-Event-ID: 1` 只返回 id 2、非法值 400 | 仍不做长连接实时推送/心跳；浏览器/代理重连未验收 |
| F11 P2 规划引导 | `GET /planning-pool` 返回 poolId/generation/refs（空库 0）；profile/policy 用独立最新读取，政策不再因无 profile 被吞；新增 `POST /planning-venue-rules/refresh` | `test_planning_pool_and_policy_reads_do_not_require_existing_profile`；装配 SQL 测试 | 未跑“空库→资料/政策→规则刷新→首份 refs”完整 SQL/HTTP 旅程；路由使用 T03 已测服务 |
| F12 P2 知识路径 | `KnowledgeService.get_version` 按精确 ref 读取；发布路由核对路径 document_id 与版本文档，不一致 409 | `test_knowledge_publish_rejects_path_document_mismatch` | 未跑真实 SQL 发布双文档状态断言；SQL `get_version` 方法已实现但未单独覆盖 |

## 3. 验证

执行目录：`D:/project_git/t14/backend`（统一入口 `D:/project_git/t14`）。测试库为隔离 PostgreSQL 17 容器 `t14-test-postgres`，固定测试库 `crypto_research_test` / 受限角色 `crypto_research_test_runner`，经 `scripts.check_test_database` 只读身份预检；`TEST_DATABASE_URL` 只在测试进程注入，验证后回收容器。宿主环境 `CORS_ALLOWED_ORIGINS`/`DEEPSEEK_MODEL` 在命令中清除；未修改 `.env`。

| 检查 | 命令 | 退出码 | 结果 |
| --- | --- | --- | --- |
| R1 聚焦 | `uv run --locked --no-sync pytest tests/agent/interactive tests/api/test_agent_session.py tests/api/test_agent_runs.py tests/api/test_agent_catalogs.py tests/api/test_manual_plans.py tests/reports tests/security tests/tooling/test_interactive_agent_lifespan.py tests/trade_planning/test_planning_service.py tests/mcp -q --basetemp=../.tmp/pytest/t14-r1-focused` | 0 | 305 passed / 0 failed / 0 skipped |
| R1 SQL | `TEST_DATABASE_URL` 进程注入；`uv run --locked --no-sync pytest tests/persistence/test_interactive_artifacts.py tests/persistence/test_interactive_assembly.py -q --basetemp=../.tmp/pytest/t14-r1-sql` | 0 | 6 passed / 0 failed / 0 skipped |
| R1 统一 full | `D:/project_git/t14`：`TEST_DATABASE_URL` 进程注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --timeout 3000 --report .tmp/quality/t14-r1-full-backend.json` | 0 | `verification=passed`；1701 collected / 1701 passed / 0 failed / 0 skipped / 0 collection errors；含 Ruff/格式/Pyright/架构/迁移链/离线评估 |
| 格式/lint | `uv run --locked --no-sync ruff check src tests`；`... ruff format --check src tests` | 0 | 全通过；415 files formatted |
| 类型 | `uv run --locked --no-sync pyright` | 0 | 0 errors / 0 warnings |
| 架构/迁移 | `python -m scripts.check_architecture`；`alembic heads` | 0 | files_scanned=102、findings=[]；head `0028_manual_plans` |

证据：`.tmp/pytest/t14-r1-focused`、`.tmp/pytest/t14-r1-sql`、`.tmp/quality/t14-r1-full-backend.json`。

## 4. 未验证与重点复审

未验证：真实模型调用/语义质量、真实宿主 TCP MCP 带凭据工具读取、真实 worker+SQL 的留言/AP-01 approve 全旅程、F11 完整空库资料/规则/refs SQL 旅程、F12 SQL 双文档状态、浏览器/代理 SSE 重连、业务库迁移/部署、进程重启/跨进程工具历史。测试先红后绿仍无证据（首轮报告已指出）。

重点复审：

1. F1 关闭旗标时目录/准入/旧任务/AP-01 四层是否都 fail-closed；F5 产品检查是否在取报价/暂存之前。
2. F2 消息应用水位与 coordinator 提交条件；是否可能重复应用或只应用一次。
3. F3 宿主单前缀与实际登记路径；`mount_app` 与 `app` 的用途是否清晰；`mcpAvailable` 是否仍可能误报。
4. F4 每实际请求的 C5 预留/发送/结算顺序、预算耗尽/失败路径、成功结果引用是否满足 C5；规划报价只预留一次的证明边界。
5. F6 事实目录与数值校验是否 fail-closed、合法事实是否可发布、公开产物是否原子；F7 批量写入事务边界。
6. F8 CONTROL 拒绝是否覆盖两个采纳动作；FINALIZE 到期上限与计划过期；F9 blocked 重验是否保留版本且不改写旧采纳/占用。
7. F10 `Last-Event-ID` 优先级/非法值；F11 pool/refs/规则入口与现有 T03 语义；F12 路径文档绑定与 SQL 读取。

## 5. 结论边界

- 开发自测为 `verified`，仅表示 R1 实现/聚焦/SQL/静态/full 完成；不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；T15 未开始；未合并/推送/部署。
- 请以 `5c2dad1..75cffef`（tree `02fde44`）为准确 R1 代码范围独立复审；审查材料不替代该正式结论。
