# T14 R3 复审请求：第三轮 P1/P2 修复

- 任务/审查单元：T14（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T14-rereview-100639f.md`（对 `100639f`/tree `46cb230` 仍判 `changes_requested`：2 项 P1 + 3 项 P2）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（未预填通过；T15 仍暂缓）

## 1. 范围与提交

- 工作区：`D:/project_git/t14`；分支 `t14-interactive-api`
- base（main）：`ed7d6262565be47991a027c0ada3994e79c9d911`
- R1 实现：`75cffef186464a6e78fc327eefaffacbd879a2d7`（tree `02fde44121404270153cc94ec8464c267709a3ec`）
- R2 实现：`100639f09a590d5b0e8db86f3fd0417029725930`（tree `46cb2308946e8cf250fda0327375c6b4dc52ffee`）
- R2 复审包：`9c2c9c0d7a44bfe20997dfafb35e9b79554da7a9`（只改文档）
- **R3 实现 tip**：`85364b788b76dbe6636dbd82cdc2665df6fc1c0b`
- **R3 tree**：`12c8de21f7b608c5076de56872d2b2a0e21a2ac5`
- **准确复审范围**：`git diff 9c2c9c0..85364b7`（20 个文件，+1061/-167；不含本轮文档提交）
- R3 复审包为本文件及状态/进度/契约文档的后续提交，不改变 R3 实现 tip。
- 提交后工作区干净；未合并、未推送、未部署；未修改 `.env`、凭证、业务库或真实资金配置。

关键文件指纹（R3 tip）：

| 文件 | SHA256 |
| --- | --- |
| `backend/src/app/agent/interactive/graph.py` | `e08eec3082254cb8739a6bd4c90ca71056c11f0a4fa12fd5b8d820957cf804df` |
| `backend/src/app/agent/interactive/artifacts.py` | `c7eb7fcd0516337e0ee4c9cb33075ca8915decac95a71baa1c2342972c43d423` |
| `backend/src/app/agent/interactive/adapters/planning_ports.py` | `eda4f6263c7294a918d4bf55b14f28aaefc83d83c98abe6d487f0eb40b889aa7` |
| `backend/src/app/main.py` | `f5bd2df3f76fc8b10403c8741a78a2555ce56352c20edd1ead35026f2d0cb2fd` |
| `backend/src/app/market/binance_usdm.py` | `8dc3105296745540d169d9ab132251bde96249e07b2e9c71c4ccaccbe2903fa0` |
| `backend/src/app/market/contracts.py` | `d8c75753e71ff7fc13cb3c94e98f58fb22e15319df175497033eb340243f8396` |
| `backend/src/app/trade_planning/input_service.py` | `c5d4436f5eec282d022251c055130443a5d33b1647f200521846c6a0ea9a86b5` |
| `backend/src/app/trade_planning/input_repository.py` | `9ed2483a1e897046c7802ec515739cf3864890a3cd3e084afa61a39ffc489619` |
| `backend/src/app/infrastructure/persistence/planning_input_repository.py` | `8c45a2dba417738508c4e17e37a317fa33eff3c6822121b533d94e0369de67b6` |
| `backend/src/app/infrastructure/persistence/manual_plan_repository.py` | `10c78d8698f6a1aca7177b53168d48ab54d65fce146578a2420c0913fafe2164` |

## 2. 逐项修复与复审条件

| 编号 | 修复 | 回归证据 | 复审条件/剩余限制 |
| --- | --- | --- | --- |
| **F2 P1 消息应用** | `_prepare` 对显式重验、关闭规划旧任务、已回答 AP-01 恢复都先调用 `_apply_pending_messages`：构建包含新留言的必含上下文并成功 `mark_applied` 后才继续重验/恢复。存在未应用留言时，证据/上下文/预算/消息端口等准备阶段失败以 `FAILED` 终结，不再返回会被 coordinator 按 `messages_pending` 重排的 `DEGRADED`；成功应用后 `applied == received`，`DEGRADED` 可正常终结。 | `test_old_planning_task_applies_pending_message_before_degrading`（水位=1、顺序 context→mark_applied）；`test_old_planning_task_with_unbuildable_message_terminates_failed`；`test_revalidation_applies_pending_message_once_before_revalidating`（重验恰好一次、顺序 context→mark_applied→revalidate）；`test_revalidation_with_unbuildable_pending_message_terminates_failed`；`test_revalidation_without_message_port_terminates_failed`。 | 未用真实 worker+SQL 跑完整“留言→重验/关旗标”旅程；数据库副作用由 `mark_applied` 事务与提交条件推断。 |
| **F5 P1 产品绑定** | `InteractiveArtifactService.answered_for`/`material_for` 读取当前运行修订产品，并在 `_checked_plan_material` 与计划产品比较；旧 AP-01 恢复无法读取运行产品时以 `plan_product_unverified` fail-closed。`apply_plan_adoption` 在池/任务锁内读取运行修订 `RunInput`，在写采纳/占用前再次比较 `plan.product == run.product`，不一致返回 `plan_product_mismatch`。 | `test_answered_plan_review_restore_rejects_cross_product_material`；`test_answered_plan_review_restore_fails_closed_without_run_snapshot`；SQL `test_adoption_sql_rejects_cross_product_run_revision`（ETH 运行 + BTC 已批准/待恢复计划 → `DEGRADED`、无采纳/占用）；同产品恢复正例保留。 | 真实 SQL 用合成计划/运行修订，未观察旧版本实际业务数据；未跑完整旧审核恢复 API 旅程。 |
| **F3 P2 MCP 可用性** | lifespan 启动时先 fail-closed 标记 `mcp_unreachable`，不再把“宿主尚未监听”的一次失败固定；后台任务在启动窗口以 50ms 间隔探测登记端口（最多 20 次），之后 0.5s 周期，检测未认证 401 后更新 `app.state.interactive_components`；临时不可达恢复后重新报告可用。关闭时取消探测任务。 | `test_mcp_availability_refreshes_after_host_starts_listening`（真实 uvicorn 同端口，能力接口 `mcpAvailable=true`）；`test_mcp_availability_recovers_after_temporary_probe_failure`（初始不可达→401 可用→503 不可用→401 恢复）；原空闲端口不可用测试保留。 | 探测仍只验证固定内部路径与鉴权 401，不验证完整 MCP 工具协议；恢复测试用探针端点 503/401 切换模拟。 |
| **F4 P2 报价预算与结算** | `PublicMarketPlanningQuoteSource` 改为只接受 `SingleEndpointQuoteGateway`；缺少 `get_quote` 的旧网关在构造时 `ValueError` 拒绝，删除 `get_market` 聚合回退，一次报价仍只预留/发送一个 C5 `TRANSPORT`。`MarketDataUnavailableError.response_received` 区分已收到 3xx/4xx/5xx/无效响应（账本 `FAILED`、`planning_quote_failed`）与超时/连接失败（`UNKNOWN`）。 | `test_planning_quote_uses_one_budgeted_single_endpoint_read`（真实 Binance 网关 + MockTransport：1 次 GET、1 次预留、成功）；参数化 `test_quote_settles_known_response_failure_and_unknown_transport_differently`（400/503 → FAILED，连接错误 → UNKNOWN）；`test_planning_quote_rejects_gateway_without_single_endpoint_method`。 | 未对真实 Binance 发 HTTP；未验证冷缓存/重验之外的报价路径。 |
| **F11 P2 池与引用** | 新增 `CurrentPlanningView(pool, current)`；`SqlAlchemyPlanningInputRepository.resolve_current_view` 在单事务/同一读取锁内返回无池、有池但无资料、有资料三态。`PlanningInputService.get_pool_and_refs` 只读一次，不再在 `resolve_current` 为空后另读 `get_pool`。 | 单元 `test_pool_and_refs_express_no_pool_pool_without_profile_and_complete`、`test_pool_and_refs_read_a_profile_completed_during_interleaving_once`（`pool_reads=0`）；真实 PostgreSQL `test_pool_and_refs_view_distinguishes_three_states_in_one_read`。 | 未跑完整空库/首份资料 HTTP 规则引导旅程。 |

## 3. 验证

执行目录：`D:/project_git/t14/backend`。测试库为隔离 PostgreSQL 17 容器 `t13-test-postgres`，库名 `crypto_research_test`、受限角色 `crypto_research_test_runner`，经 `scripts.check_test_database` 预检；`TEST_DATABASE_URL` 只在进程注入，未修改 `.env`，未打印连接串。

| 检查 | 命令 | 退出码 | 结果 |
| --- | --- | --- | --- |
| R3 聚焦 | `uv run --locked --no-sync pytest tests/agent/interactive tests/api/test_agent_session.py tests/api/test_agent_runs.py tests/api/test_agent_catalogs.py tests/api/test_manual_plans.py tests/reports tests/security tests/tooling/test_interactive_agent_lifespan.py tests/trade_planning/test_planning_service.py tests/mcp -q --basetemp=../.tmp/pytest/t14-r3-focused-final` | 0 | 329 passed / 0 failed / 0 skipped |
| R3 定向 SQL | `TEST_DATABASE_URL` 进程注入；`uv run --locked --no-sync pytest tests/persistence/test_planning_inputs.py::test_pool_and_refs_view_distinguishes_three_states_in_one_read tests/persistence/test_manual_plan_review_fixes.py::test_adoption_sql_rejects_cross_product_run_revision tests/persistence/test_interactive_artifacts.py tests/persistence/test_interactive_assembly.py -q --basetemp=../.tmp/pytest/t14-r3-sql-final` | 0 | 8 passed / 0 failed / 0 skipped |
| R3 统一 full | `TEST_DATABASE_URL` 进程注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --timeout 3000 --report .tmp/quality/t14-r3-full-backend.json` | 0 | `verification=passed`；1727 collected / 1727 passed / 0 failed / 0 skipped / 0 collection errors；含 Ruff/格式/Pyright/架构/迁移链/离线评估 |
| 静态 | `ruff check src tests`；`ruff format --check src tests`；`pyright` | 0 | 全通过；416 files formatted；0 type errors |
| 架构/迁移 | `python -m scripts.check_architecture`；`alembic heads` | 0 | 纳入 full 通过；迁移 head 仍为 `0028_manual_plans` |

证据：`.tmp/pytest/t14-r3-focused-final`、`.tmp/pytest/t14-r3-sql-final`、`.tmp/quality/t14-r3-full-backend.json`。

## 4. 未验证与重点复审

未验证：真实模型调用/语义质量；真实 worker+SQL 的留言→重验/关旗标/旧审核恢复旅程；真实旧版本业务库中的跨产品 AP-01 数据；真实 Binance HTTP 报价（只用 `httpx.MockTransport`）；真实 C5 SQL 账本下的最后一次报价发送；浏览器/代理 SSE 重连；业务库迁移/部署；进程重启/跨进程工具历史；MCP 工具协议级可用性（探测只做内部路径 401）。测试先红后绿仍无新证据。

重点复审：

1. F2：确定性重验、关闭规划旧任务、已回答 AP-01 恢复等提前返回分支是否确实先应用留言；存在未应用留言时失败是否都终结为 `FAILED`；重验是否只追加一次检查版本；成功应用后 `applied == received` 是否足以让 coordinator 正常终结。
2. F5：恢复路径是否实际读取当前运行修订产品并在形成采纳提案前拒绝；SQL 复核是否在采纳/占用写入前；无法读取运行快照时是否 fail-closed。
3. F3：真实 uvicorn 监听后可用性是否刷新；错端口是否保持不可用；暂时不可达恢复后是否重新可用；关闭时任务是否停止。
4. F4：是否只剩单端点路径；旧聚合网关是否无法再消耗一次预算；400/503 与网络错误的账本状态是否不同。
5. F11：三态是否来自一次一致读取；是否仍存在空结果后的第二次 `get_pool`；首次补齐交错是否可能混合代次。

## 5. 结论边界

- 开发自测 `verified` 仅表示 R3 实现/聚焦/SQL/静态/full 完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；T15 未开始；未合并/推送/部署。
- 请以 `9c2c9c0..85364b7`（tree `12c8de2`）为准确 R3 代码范围独立复审；本材料不替代正式结论。
