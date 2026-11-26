# T14 R5 复审请求：R4 正式复审 P2 修复

- 任务/审查单元：T14（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T14-rereview-7c0a130.md`（对 `7c0a130`/tree `83483df` 判 `changes_requested`：R4-1 P2）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（未预填通过；T15 仍暂缓）

## 1. 范围与提交

- 工作区：`D:/project_git/t14`；分支 `t14-interactive-api`
- base（main）：`ed7d6262565be47991a027c0ada3994e79c9d911`
- R4 实现：`7c0a130dd5a2b7c2789f2295c71c1a85fb47f0b1`（tree `83483df47395629cb4c5e4f85cea76fc2dfb710b`）
- R4 复审包：`2bfdf5ba05f2aeb1a123fe565da8924d27794c94`（仅文档）
- **R5 实现 tip**：`153e4f9fc64ec1542991d7220950eac34af8636f`
- **R5 tree**：`beaf0b007777e4a003d00b857dc4d1d79b1a085c`
- **准确复审范围**：`git diff 2bfdf5b..153e4f9`（7 个文件，+101/−9；不含本轮文档提交）
- R5 复审包为本文件及状态/进度/契约文档的后续提交，不改变 R5 实现 tip。
- 提交后工作区干净；未合并、未推送、未部署；未修改 `.env`、凭证、业务库或真实资金配置。

关键文件指纹（R5 tip）：

| 文件 | SHA256 |
| --- | --- |
| `backend/src/app/infrastructure/persistence/manual_plan_repository.py` | `8c59188bf1b1f247f84e9952057510d0e199948978d1ec310faf4f6eee3eb037` |
| `backend/src/app/infrastructure/interactive_agent.py` | `9ebb25a76b3dc7c9c40412a62d2214f6daad566e3c9da9f6d0efd54f6b182acf` |
| `backend/src/app/api/agent_session.py` | `362eea75fa902b8827e4261b11092af7dd3c46e2b4c4b68a75ca77d3a64107db` |
| `backend/src/app/api/routes/agent_runs.py` | `feac6c8b980ff1f679bb38f4e94b097629df7f4ff070d83c4489e68e362cc102` |

## 2. 逐项修复与复审条件

| 编号 | 修复 | 回归证据 | 复审条件/剩余限制 |
| --- | --- | --- | --- |
| **R4-1 P2 幂等键计划绑定** | `_load_revalidation_marker` 在返回标记引用前读取 `ManualPlanVersionRecord`，核对版本属于当前工作台、`sha256` 与标记一致，并在传入目标计划时比较 `version.plan_id`。同一 run/revision 的幂等键绑定另一计划时返回稳定 `ManualPlanConflictError(code="manual_plan_revalidation_conflict")`，不返回首个计划的结果，也不写入新检查版本。适配器读取标记时传入当前目标计划；`stage_revalidation` 命中分支同样校验。同计划重领复用与独立 run 重新取价正例保留。 | `test_revalidation_same_key_with_different_plan_returns_stable_conflict`：真实 PostgreSQL、同一 run/revision 先重验计划 A，再传计划 B；断言稳定冲突码、B 不新增版本、B 最新版本仍为原引用、A 仅一个新增版本。原有 `test_revalidation_marker_reuses_same_run_version_on_reclaim`（同计划复用 + 独立 run 新版本）继续通过。适配器 fake 断言读取标记时传入目标计划。 | 未启动完整后台 worker；失败发生在报价/检查计算之后（仓储 `stage_revalidation`），生产适配器会在取价前用同一校验拒绝。未演练真实崩溃/重启。 |
| **非阻塞测试稳定性** | `AgentSessionManager.cookie_max_age` 使用会话管理器自身时钟计算 Cookie `Max-Age`，路由不再使用宿主系统时间；固定时钟夹具下 Cookie 不再降为 1 秒。 | 会话 API 回归断言 `Max-Age=28800`；`tests/api/test_agent_session.py` 通过。 | 不改变生产会话 TTL；该修复对应上一轮 full 单次失败的可复现时钟解释，不计为新增阻塞项。 |

## 3. 验证

执行目录：`D:/project_git/t14/backend`。测试库为隔离 PostgreSQL 17 容器 `t13-test-postgres`，库名 `crypto_research_test`、受限角色 `crypto_research_test_runner`，经 `scripts.check_test_database` 预检；`TEST_DATABASE_URL` 只在进程注入，未修改 `.env`，未打印连接串。验证后已停止临时容器。

| 检查 | 命令 | 退出码 | 结果 |
| --- | --- | --- | --- |
| R5 聚焦 | `uv run --locked --no-sync pytest tests/agent/interactive tests/api/test_agent_session.py tests/api/test_agent_runs.py tests/api/test_agent_catalogs.py tests/api/test_manual_plans.py tests/reports tests/security tests/tooling/test_interactive_agent_lifespan.py tests/trade_planning/test_planning_service.py tests/mcp -q --basetemp=../.tmp/pytest/t14-r5-focused-final` | 0 | 332 passed / 0 failed / 0 skipped |
| R5 定向 SQL | `TEST_DATABASE_URL` 进程注入；`uv run --locked --no-sync pytest tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_interactive_assembly.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_review_fixes.py -q --basetemp=../.tmp/pytest/t14-r5-sql` | 0 | 108 passed / 0 failed / 0 skipped |
| R5 统一 full | `TEST_DATABASE_URL` 进程注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --timeout 3000 --report .tmp/quality/t14-r5-full-backend.json` | 0 | `verification=passed`；1735 collected / 1735 passed / 0 failed / 0 skipped / 0 collection errors；含 Ruff/格式/Pyright/架构/迁移链/离线评估 |
| 静态 | `ruff check src tests`；`ruff format --check src tests`；`pyright` | 0 | 全通过；416 files formatted；0 type errors |
| 架构/迁移 | `python -m scripts.check_architecture`；`alembic heads` | 0 | 纳入 full 通过；迁移 head 仍为 `0028_manual_plans` |

证据：`.tmp/pytest/t14-r5-focused-final`、`.tmp/pytest/t14-r5-sql`、`.tmp/quality/t14-r5-full-backend.json`。

## 4. 未验证与重点复审

未验证：完整后台 worker、真实崩溃/进程重启下的标记行为；真实 Binance、真实模型、业务库迁移/部署、浏览器/SSE。F3/F5/F11 沿用上一轮限定范围内的关闭结论。

重点复审：

1. R4-1：标记命中分支是否核对引用版本的工作台/指纹/目标计划；不同计划是否稳定冲突；是否不会向 B 返回 A 的结果或写 B 版本；同计划重领与独立 run 正例是否保持。
2. 非阻塞项：Cookie `Max-Age` 是否使用会话管理器时钟，固定时钟测试是否不再 1 秒过期。

## 5. 结论边界

- 开发自测 `verified` 仅表示 R5 实现/聚焦/SQL/静态/full 完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；T15 未开始；未合并/推送/部署。
- 请以 `2bfdf5b..153e4f9`（tree `beaf0b0`）为准确 R5 代码范围独立复审；本材料不替代正式结论。
