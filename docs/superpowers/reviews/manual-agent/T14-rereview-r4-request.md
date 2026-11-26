# T14 R4 复审请求：R3 正式复审 1 P1 + 2 P2 修复

- 任务/审查单元：T14（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T14-rereview-85364b7.md`（对 `85364b7`/tree `12c8de2` 判 `changes_requested`：R3-1 P1 + R3-2/R3-3 P2）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（未预填通过；T15 仍暂缓）

## 1. 范围与提交

- 工作区：`D:/project_git/t14`；分支 `t14-interactive-api`
- base（main）：`ed7d6262565be47991a027c0ada3994e79c9d911`
- R3 实现：`85364b788b76dbe6636dbd82cdc2665df6fc1c0b`（tree `12c8de21f7b608c5076de56872d2b2a0e21a2ac5`）
- R3 复审包：`54c0b2ba05f2aeb1a123fe565da8924d27794c94`
- **R4 实现 tip**：`7c0a130dd5a2b7c2789f2295c71c1a85fb47f0b1`
- **R4 tree**：`83483df47395629cb4c5e4f85cea76fc2dfb710b`
- **准确复审范围**：`git diff 54c0b2b..7c0a130`（10 个文件，+542/−34；不含本轮文档提交）
- R4 复审包为本文件及状态/进度/契约文档的后续提交，不改变 R4 实现 tip。
- 提交后工作区干净；未合并、未推送、未部署；未修改 `.env`、凭证、业务库或真实资金配置。

关键文件指纹（R4 tip）：

| 文件 | SHA256 |
| --- | --- |
| `backend/src/app/infrastructure/persistence/manual_plan_repository.py` | `0852fd8cfeacc31dba5876aaddfff47b11fd44fc5915bd8e1b18a61600a53d7a` |
| `backend/src/app/infrastructure/interactive_agent.py` | `e7d36207e64e2bea5551adc2b6c0fd172c9c1b06da80f74aef3c842d6b05da9a` |
| `backend/src/app/market/binance_usdm.py` | `d8e3ad305c3c3a0a3687b38c8f93a5e874b91b8049fb0493aee5fa25a87afc55` |
| `backend/src/app/agent/interactive/adapters/planning_ports.py` | `9a26fc538232289c8f559857d08843a7e65f9e5ee2a2e46f31948e0110832459` |
| `backend/src/app/trade_planning/ports.py` | `20caf4688f565299dbbacebaf812b9b8c1377ab994ed08596d2b9a02b3cffe70` |
| `backend/src/app/trade_planning/service.py` | `9b4d9f027e1c5a2b27deb14814bd35e6e9c1022a245e35f312cf4a3ab2cf66c4` |

## 2. 逐项修复与复审条件

| 编号 | 修复 | 回归证据 | 复审条件/剩余限制 |
| --- | --- | --- | --- |
| **R3-1 P1 重验幂等** | `ManualPlanRepository.stage_revalidation` 在写入检查版本的**同一事务**内写入 `revalidation_result` 内部标记（键为 run/revision，文档仅含 `planRef`），标记与版本原子提交。`ManualPlanRevalidationAdapter` 在读取计划与报价前先查询该标记；命中时读取已持久化版本、核对计划身份/策略并重新派生 readiness，不再调用报价或追加第二个检查版本。独立 run/revision 使用不同标记，仍可重新取价。 | `test_late_message_requeue_reuses_revalidation_result_without_second_quote`：真实图 + 真实重验服务 + SQL 计划/消息仓储 + coordinator；第一段写版本后追加留言，commit 返回 `messages_pending`，重领后应用留言并复用版本，断言报价 1 次、仅 1 个新增版本、applied=1、run completed。`test_revalidation_marker_reuses_same_run_version_on_reclaim` 断言标记与版本数；另一独立 run 仍生成新版本。`test_revalidation_adapter_reuses_persisted_result_without_quote` 断言标记命中不调用重验。 | 未启动完整后台 worker；集成测试显式认领两次。真实崩溃/进程重启下的标记行为未单独演练，但标记与版本同事务提交。 |
| **R3-2 P2 非法报价结算** | `BinanceUsdmPublicMarketGateway.get_quote` 将 `PublicPriceQuote` 的 Pydantic 校验失败（200 响应中的零价/负价等）转换为 `MarketDataUnavailableError("market_data_invalid_response", response_received=True)`；报价端口据此结算 `FAILED / planning_quote_failed`。连接错误/超时仍为 `UNKNOWN`。 | 参数化 `test_quote_settles_known_response_failure_and_unknown_transport_differently` 增加 `zero_price`/`negative_price`：真实 Binance 网关 + `httpx.MockTransport`，各 1 次 GET、1 次预留、结算 FAILED；400/503 与连接错误回归保留。 | 未对真实 Binance 发起 HTTP。 |
| **R3-3 P2 研究模式装配** | `build_interactive_components` 先读取 `manual_planning_enabled`；仅当手动规划开启时才要求注入行情网关实现单端点 `get_quote`，缺少时在创建 worker 前 `ValueError` 拒绝。规划关闭时允许仅实现 `get_summaries`/`get_market` 的研究网关完成装配。`PublicMarketPlanningQuoteSource.load_quote` 在缺少 `get_quote` 时于预算预留前返回 `planning_quote_unavailable`，不恢复聚合回退。 | `test_planning_disabled_removes_tool_from_production_catalog` 改用仅研究行情网关并通过装配；`test_planning_enabled_rejects_research_only_market_before_worker` 断言开启规划时明确拒绝；`test_quote_source_rejects_aggregating_gateway_before_budget_or_market_call` 断言不调用聚合行情、不预留预算。 | 装配测试未实际执行一次研究行情读取；只有构造/目录断言。 |

## 3. 验证

执行目录：`D:/project_git/t14/backend`。测试库为隔离 PostgreSQL 17 容器 `t13-test-postgres`，库名 `crypto_research_test`、受限角色 `crypto_research_test_runner`，经 `scripts.check_test_database` 预检；`TEST_DATABASE_URL` 只在进程注入，未修改 `.env`，未打印连接串。验证后已停止临时容器。

| 检查 | 命令 | 退出码 | 结果 |
| --- | --- | --- | --- |
| R4 聚焦 | `uv run --locked --no-sync pytest tests/agent/interactive tests/api/test_agent_session.py tests/api/test_agent_runs.py tests/api/test_agent_catalogs.py tests/api/test_manual_plans.py tests/reports tests/security tests/tooling/test_interactive_agent_lifespan.py tests/trade_planning/test_planning_service.py tests/mcp -q --basetemp=../.tmp/pytest/t14-r4-focused-final` | 0 | 332 passed / 0 failed / 0 skipped |
| R4 定向 SQL | `TEST_DATABASE_URL` 进程注入；`uv run --locked --no-sync pytest tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_interactive_assembly.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_review_fixes.py -q --basetemp=../.tmp/pytest/t14-r4-sql2` | 0 | 107 passed / 0 failed / 0 skipped |
| R4 统一 full | `TEST_DATABASE_URL` 进程注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --timeout 3000 --report .tmp/quality/t14-r4-full-backend-2.json` | 0 | `verification=passed`；1734 collected / 1734 passed / 0 failed / 0 skipped / 0 collection errors；含 Ruff/格式/Pyright/架构/迁移链/离线评估 |
| 静态 | `ruff check src tests`；`ruff format --check src tests`；`pyright` | 0 | 全通过；416 files formatted；0 type errors |
| 架构/迁移 | `python -m scripts.check_architecture`；`alembic heads` | 0 | 纳入 full 通过；迁移 head 仍为 `0028_manual_plans` |

首次 full 运行曾出现 `tests/api/test_manual_plans.py::test_manual_plan_view_revalidation_feedback_and_commitment` 单次失败（1733/1734 passed）。该测试在隔离运行、整个 `tests/api` 目录、`tests/agent + tests/api` 组合以及复跑 full 中均通过；未复现，也未定位到与本次修改相关的确定性原因。上面的 full 记录为复跑结果。

## 4. 未验证与重点复审

未验证：真实模型调用/语义质量；真实 Binance HTTP（非法报价用内存响应）；完整后台 worker 的留言/重验旅程（集成测试显式认领）；浏览器/代理 SSE；业务库迁移/部署；跨进程重启与工具历史恢复。未更改 F5/F11/F3 的实现，前轮关闭证据保持。

重点复审：

1. R3-1：标记是否确实与版本同事务；标记命中是否发生在任何报价/计划重验之前；同一 run/revision 重领是否只返回一个版本；独立 run 是否仍能取新价；版本/标记不一致时是否 fail-closed。
2. R3-2：200 零价/负价是否只发一次 GET、只预留一次并结算 FAILED；连接错误是否仍为 UNKNOWN；400/503 是否保持 FAILED。
3. R3-3：规划关闭时仅研究网关是否可完成装配；规划开启时缺少 `get_quote` 是否在 worker 前拒绝；是否仍无聚合行情回退。

## 5. 结论边界

- 开发自测 `verified` 仅表示 R4 实现/聚焦/SQL/静态/full 完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；T15 未开始；未合并/推送/部署。
- 请以 `54c0b2b..7c0a130`（tree `83483df`）为准确 R4 代码范围独立复审；本材料不替代正式结论。
