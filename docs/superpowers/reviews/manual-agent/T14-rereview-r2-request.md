# T14 R2 复审请求：第二轮 P1/P2 修复

- 任务/审查单元：T14（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T14-rereview-75cffef.md`（对 `75cffef`/tree `02fde44` 仍判 `changes_requested`：F2/F4/F5 三项 P1 + P2）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（未预填通过；T15 仍暂缓）

## 1. 范围与提交

- 工作区：`D:/project_git/t14`；分支 `t14-interactive-api`
- base（main）：`ed7d6262565be47991a027c0ada3994e79c9d911`
- R1 实现：`75cffef186464a6e78fc327eefaffacbd879a2d7`（tree `02fde44121404270153cc94ec8464c267709a3ec`）
- **R2 实现 tip**：`100639f09a590d5b0e8db86f3fd0417029725930`
- **R2 tree**：`46cb2308946e8cf250fda0327375c6b4dc52ffee`
- **准确复审范围**：`git diff 75cffef..100639f`（24 个文件，+744/-95；新增 `tests/agent/interactive/test_planning_ports.py`）
- R1 复审包：`319a151`；R2 复审包为本文档后续文档提交，不改变 R2 实现 tip。
- 提交后工作区干净；未合并、未推送、未部署；未修改 `.env`、凭证、业务库或真实资金配置。

关键文件指纹（R2 tip）：

| 文件 | SHA256 |
| --- | --- |
| `backend/src/app/agent/interactive/context.py` | `0c07c4b88657acfae340a5a3e0824ad2f1470f11944bdc076a1398afa8843bcd` |
| `backend/src/app/agent/interactive/graph.py` | `ff6512e3aebfdc59accf2510060587bb948c91bdb8e437b024f12a8dec4008a8` |
| `backend/src/app/agent/interactive/artifacts.py` | `b9892e3b24a31372aa2ff4c708462605e4751ad749f71ceec758ddac5f78dc8e` |
| `backend/src/app/agent/interactive/adapters/planning_ports.py` | `e82197ecb6d4d08f002aa261882c541595efa22c4f359810d4c99a6465d3b469` |
| `backend/src/app/market/binance_usdm.py` | `cfb412919ec1f9bf2dbe52ab2ed8903108e46bf2884428d14ffc6fc888ff3b4f` |
| `backend/src/app/main.py` | `c63755c3e32f9b331bcc3edc1855069a95059cca8111084dd982613147e9f0bc` |
| `backend/src/app/infrastructure/mcp/transport.py` | `ce8b385e11818f8866da5c377662dbb3a281ad3e699247324168dc7c59051492` |
| `backend/src/app/trade_planning/input_service.py` | `b2e9cb0b98450ce9f9414e6fc989cabdb8380ff9f5ff2181a9ff88d812498b53` |

## 2. 逐项修复与复审条件

| 编号 | 修复 | 回归证据 | 复审条件/剩余限制 |
| --- | --- | --- | --- |
| **F2 P1 消息应用** | 新增 `ContextHistoryReader.load_for_application` 与 SQL `load_for_application`：读取到目标水位为止的全部已记录消息，允许 `applied_at` 尚空。图先构建上下文（新留言为必含块），成功后才 `mark_applied`；紧预算不能把新留言当旧历史裁剪，水位不前进。已回答 AP-01 且有留言时先构建/应用再恢复确定性采纳 | `test_pending_message_is_built_into_context_before_mark_applied` 断言调用参数 1、`context` 先于 `mark_applied`；`test_new_messages_must_all_be_present_before_advancing_watermark` 增加紧预算失败；`test_answered_plan_review_with_pending_message_builds_then_resumes`；SQL `test_message_history_only_returns_applied_messages` 增加 `load_for_application` 返回未应用留言 | 未用真实 worker+SQL 跑完整留言/approve 旅程；已回答 AP-01 恢复不调用模型，只把留言纳入 manifest 并应用后恢复采纳；上下文预算失败时以 FAILED 终结避免无限重排 |
| **F4 P1 传输预算** | 生产网关新增 `get_quote`：只读 ticker、`max_attempts=1`；报价端口只预留/发送一个 C5 TRANSPORT。MCP 传输对 4xx/5xx 结算 FAILED `mcp_http_error`；预算耗尽测试断言只发 1 次且不会到达策略读取 | `test_planning_quote_uses_one_budgeted_single_endpoint_read`（1 次 market 调用/1 次 reserve/1 个成功结算）；`test_multiple_mcp_calls...`（6 个独立请求）；`test_transport_budget_exhaustion_stops_before_extra_http_requests`；`test_missing_service_credential...` 断言 401 传输结算 FAILED | 单端点生产网关的实际 HTTP 未由 T14 测试打真实 Binance；规划报价冷缓存/重验路径通过端口测试与 `max_attempts=1` 静态核对。真实 C5 SQL 账本下的 MCP 耗尽/最后发送仍未集成重跑 |
| **F5 P1 产品绑定** | `InteractiveArtifactService.validate_and_stage` 读取运行快照后比较 `view.plan.product == snapshot.input.product`；不一致返回 `plan_product_mismatch`，在计划材料/公开产物之前 | `test_direct_plan_reference_must_match_current_run_product`：ETH 运行直接引用 BTC 已存在计划，暂存前拒绝且无产物 | 真实 SQL 计划读取与跨产品 AP-01 未单独跑；T13 已有精确版本读取测试 |
| **F3 P2 MCP 可用性** | `create_app` lifespan 对 `agent_internal_api_port` 的固定内部路径发未认证探测，只有返回 401 才保持 `mcp_available`；失败替换为 false + `mcp_unreachable`，能力接口返回该原因 | `test_unreachable_mcp_port_is_reported_unavailable`：真实 `create_app` lifespan + 空闲端口，断言状态与能力 JSON | 探测只验证宿主内部路径/鉴权，不验证工具协议；端口恢复不自动重探 |
| **F1 P2 关闭规划产物** | FINALIZE 暂存前若 `plan_ref` 存在且计划审核端口关闭，直接 `manual_planning_disabled`；产物服务自身增加 `planning_enabled` fail-closed；旧 AP-01 的响应入口在规划关闭时拒绝计划采纳回答 | `test_plan_reference_is_not_staged_when_planning_disabled` 断言 stager 0 调用；`test_plan_reference_is_rejected_when_planning_is_disabled` 断言 store 为空 | 旧 AP-01 响应入口只有代码检查，未做 API 反例 |
| **F6 P2 事实/证据** | 事实目录返回 `fact_id -> evidence_ids`；块内 fact 绑定的证据必须属于块证据集合；正文/摘要含 `[[fact:...]]` 未渲染标记直接拒绝 | `test_unverified_numeric_text_and_fact_references_are_rejected` 增加证据错配与内联标记反例；合法事实仍可发布 | 生产事实目录只来自策略评估；其他未来工具事实未覆盖 |
| **F10 P2 游标上界** | `after` 与 `Last-Event-ID` 均限制到 `0..2147483647`，超界 SQL 前 400 `invalid_event_page` | `test_agent_runs` 增加 after/header 上界与上界后一位 | 浏览器/代理重连仍未验收 |
| **F11 P2 代次一致** | `PlanningInputService.get_pool_and_refs` 单次 `resolve_current` 同时产出 pool/refs；路由改用该投影，不再两次读取 | `test_pool_and_refs_share_one_consistent_current_read` 断言 `current_reads=1`、`pool_reads=0`、refs 代次等于 pool | 未跑完整空库 HTTP/SQL 规则引导 |
| **F2/F1 SQL 既有项** | 消息 `load` 仍只读已应用，`load_for_application` 读目标水位全部；T08 语义未变 | T14 SQL 6 passed；聚焦图/API/报告/安全/MCP 313 passed | 未独立重跑 1709 full（开发记录见下） |

## 3. 验证

执行目录：`D:/project_git/t14/backend`。测试库为隔离 PostgreSQL 17 容器 `t14-test-postgres`，`crypto_research_test` / 受限角色 `crypto_research_test_runner`，经 `scripts.check_test_database` 预检；`TEST_DATABASE_URL` 只在进程注入，验证后回收。`CORS_ALLOWED_ORIGINS`/`DEEPSEEK_MODEL` 在命令中清除；未修改 `.env`。

| 检查 | 命令 | 退出码 | 结果 |
| --- | --- | --- | --- |
| R2 聚焦 | `uv run --locked --no-sync pytest tests/agent/interactive tests/api/test_agent_session.py tests/api/test_agent_runs.py tests/api/test_agent_catalogs.py tests/api/test_manual_plans.py tests/reports tests/security tests/tooling/test_interactive_agent_lifespan.py tests/trade_planning/test_planning_service.py tests/mcp -q --basetemp=../.tmp/pytest/t14-r2-focused-final` | 0 | 313 passed / 0 failed / 0 skipped |
| R2 SQL | `TEST_DATABASE_URL` 进程注入；`uv run --locked --no-sync pytest tests/persistence/test_interactive_artifacts.py tests/persistence/test_interactive_assembly.py -q --basetemp=../.tmp/pytest/t14-r2-sql` | 0 | 6 passed / 0 failed / 0 skipped |
| R2 统一 full | `TEST_DATABASE_URL` 进程注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --timeout 3000 --report .tmp/quality/t14-r2-full-backend-final.json` | 0 | `verification=passed`；1709 collected / 1709 passed / 0 failed / 0 skipped / 0 collection errors；含 Ruff/格式/Pyright/架构/迁移链/离线评估 |
| 静态 | `ruff check src tests`；`ruff format --check src tests`；`pyright` | 0 | 全通过；416 files formatted；0 type errors |
| 架构/迁移 | `python -m scripts.check_architecture`；`alembic heads` | 0 | 102 files、findings=[]；head `0028_manual_plans` |

证据：`.tmp/pytest/t14-r2-focused-final`、`.tmp/pytest/t14-r2-sql`、`.tmp/quality/t14-r2-full-backend-final.json`。

## 4. 未验证与重点复审

未验证：真实模型调用/语义质量；真实 worker+SQL 留言→approve 全旅程；真实 SQL 跨产品 AP-01；生产单端点报价对真实 Binance HTTP；真实 C5 SQL 账本的 MCP 耗尽/最后发送；宿主真实 uvicorn 端口探测恢复；浏览器/代理 SSE 重连；业务库迁移/部署；进程重启/跨进程工具历史。测试先红后绿仍无证据（首轮报告已指出）。

重点复审：

1. F2 图是否确实先构建上下文再 `mark_applied`；`load_for_application` 不破坏 T08“已应用历史”语义；紧预算/answered 分支不会无限重排或提前记应用。
2. F4 报价单端点是否确实一次 HTTP、预算只预留一次；MCP 4xx/5xx 失败结算；预算耗尽后是否停止发送。
3. F5 FINALIZE 直接引用已有计划时是否在暂存/AP-01 前绑定当前运行产品。
4. F3 暴露能力前是否验证宿主内部端口；不可达时状态/原因是否稳定。
5. F1 关闭规划时是否无带 `plan_ref` 的公开决策，旧 AP-01 响应是否被门禁。
6. F6 事实证据错配/内联标记是否 fail-closed；F10 上界是否 SQL 前拒绝；F11 pool/refs 是否来自同一读取。

## 5. 结论边界

- 开发自测 `verified` 仅表示 R2 实现/聚焦/SQL/静态/full 完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；T15 未开始；未合并/推送/部署。
- 请以 `75cffef..100639f`（tree `46cb230`）为准确 R2 代码范围独立复审；本材料不替代正式结论。
