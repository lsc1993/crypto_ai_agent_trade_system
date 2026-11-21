# T13 第九次复审请求：Z1–Z5 修复

- 审查单元：T13（D4-P）
- 前序结论：连续 `changes_requested`
- 第八次受审实现：`491964f49ae1d3f8d61d057caa507d725bc349d2`
- 第八次复审材料：`09a7405220d34c2d2223a11c49e842bdf63d0bfc`
- 本轮修复实现 tip：`1fa32854cd364e5f50d7d5767c13de1925c9d705`（`fix: close T13 risk coverage and clarification gaps`）
- 开发自测：`verified`；正式审查：`awaiting_review`
- 日期：2026-11-19
- 执行模型：环境提供 `PI_PROVIDER=deepseek`、`PI_MODEL=deepseek-flash`、`PI_REASONING_LEVEL=max`；模型自评不构成验收。
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、实施契约 v1.1、跨模型交接 v1.1、开发模型提示词 v1.0。

## 1. 提交范围

| 项目 | 值 |
| --- | --- |
| 隔离工作区 | `D:/project_git/t13` |
| 分支 | `t13-manual-plans` |
| base | `e23528bd99bc99411968af616eef686b56b117fa` |
| 第八次复审 tip | `491964f49ae1d3f8d61d057caa507d725bc349d2` |
| 第八次复审材料 | `09a7405220d34c2d2223a11c49e842bdf63d0bfc` |
| 本轮修复 tip | `1fa32854cd364e5f50d7d5767c13de1925c9d705` |
| 本轮修复代码范围 | `491964f..1fa3285`：8 个后端实现/测试文件，+443/-20 |
| 累计代码范围 | `e23528b..1fa3285`：20 个后端源码/测试/迁移文件，+10712/-45 |
| 迁移 head | `0028_manual_plans` |
| 主工作区 | `D:/project_git/crypto_ai_agent_trade_system`（`main`，干净；未合并/推送/部署） |

第八次复审报告保留为 `docs/superpowers/reviews/manual-agent/T13-rereview-491964f.md`。未修改业务库、`.env`、凭证、模型或交易权限。

## 2. Z1–Z5 修复

| 发现 | 修复与回归 |
| --- | --- |
| Z1/P1 较早退出时间结清较晚部分退出 | closed 覆盖校验同时比较每笔 active 风险的 `entry_at` 与已知 `exit_at`；较早退出样本不能结算较晚部分退出，风险行和池级 hold 保留。回归：`test_closed_basis_must_cover_later_partial_exit`；原 `test_closed_basis_must_cover_later_pending_entry` 保持通过。 |
| Z2/P2 重开后回指上次释放依据 | 占用新增只增不减的 `last_resolution_sequence`；重开清空 `resolution_id` 时不回退水位。任何新 resolution 的 sequence 必须严格大于历史水位，直接引用重开前同一释放记录回滚；新的正式声明可正常解决。回归：扩展 `test_resolved_unknown_feedback_cannot_reopen_released_plan`，验证旧记录拒绝、新处理成功。 |
| Z3/P2 风险行挂到早于事实的处理 | 风险事实触发器和插入/更新路径核对正式处理的创建时间不早于风险事实；首次结算也不能绑定早于该成交的旧未执行/承接记录，合法同事务批量结算保留。回归：`test_risk_feedback_cannot_bind_resolution_created_before_it`。 |
| Z4/P2 旧未知缺少正式澄清路径 | `CommitmentResolution` 增加 `clarified_feedback_id`，仅允许绑定同计划、仍 open、无入场/退出时间的未知反馈；closed 同时绑定真实完整成交，carried 同时引用覆盖其余风险的新资料。原始未知反馈、风险行和 resolution 关联均保留审计。回归：`test_closed_can_explicitly_clarify_old_unknown_feedback`、`test_carry_can_explicitly_clarify_old_unknown_feedback`。 |
| Z5/P2 SQL 承接夹具风险日期固定 | `profile_defaults(now)` 的风险日期从传入测试时钟派生；`build_sql_request` 自动把 `daily_risk_as_of` 覆盖为 `SQL_NOW.date()`，所有 SQL 直接构造的 profile 也使用同一时钟。回归：`test_sql_profile_risk_date_follows_test_clock`，跨日时 P1/P2/P3 承接路径使用同一日期。 |

## 3. 关键实现

- closed 校验逐笔比较 active 风险的入场和退出时间；显式 `clarified_feedback_id` 只跳过被绑定的未知行，其余行仍须被覆盖。
- `last_resolution_sequence` 由数据库触发器维护，重开不清零；新处理序号必须超过历史水位，跨终态回指也失败。
- 风险事实触发器在 INSERT/UPDATE 时检查正式处理创建时间，防止把新风险挂到旧处理；已结算行仍不可回退或改挂。
- `clarified_feedback_id` 通过复合外键绑定同计划、同工作台反馈，resolution 审计记录保留该关联；UNEXECUTED 不允许携带。
- SQL profile 草稿和 `build_sql_request` 使用动态风险日期，过期拒绝用例仍显式使用旧时间。

## 4. 验证证据

执行目录除特别说明外为 `D:/project_git/t13/backend`；`TEST_DATABASE_URL` 只在测试进程注入。

| 检查 | 完整命令 | 退出码 | 实际结果 |
| --- | --- | --- | --- |
| T13 聚焦（单元 + SQL） | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning/test_readiness.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py -q --basetemp=../.tmp/pytest/t13-z-focused` | 0 | 107 passed / 0 failed / 0 skipped |
| 阶段回归 | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning tests/research/strategies tests/persistence/test_strategy_catalog.py tests/persistence/test_planning_inputs.py tests/persistence/test_agent_segments.py tests/persistence/test_agent_interactions.py tests/persistence/test_agent_segment_recovery.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py tests/persistence/test_migrations.py tests/security -q --basetemp=../.tmp/pytest/t13-z-stage` | 0 | 358 passed / 0 failed / 0 skipped |
| 后端 full | 根目录 `D:/project_git/t13`：`TEST_DATABASE_URL` 注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --timeout 3000 --report .tmp/quality/t13-z-full-backend.json` | 0 | `verification=passed`；1620 collected / 1620 passed / 0 failed / 0 skipped / 0 collection errors |
| Ruff / 格式 / Pyright | `ruff check .`；`ruff format --check .`；`pyright` | 0 | 全通过；Pyright 0 errors |
| 架构 / 迁移 | `python -m scripts.check_architecture`；`alembic heads` | 0 | architecture `status=passed`、`files_scanned=98`、`findings=[]`；head `0028_manual_plans` |
| quick 后端 | 根目录 `D:/project_git/t13`：`TEST_DATABASE_URL` 注入；`uv run --project backend --locked --no-sync python scripts/verify.py quick --component backend --report .tmp/quality/t13-z-quick-final.json` | 0 | 1307 passed / 0 failed / 0 skipped |

证据：`.tmp/quality/t13-z-full-backend.json`、`.tmp/pytest/t13-z-focused`、`.tmp/pytest/t13-z-stage`。

测试库为临时 PostgreSQL 17 容器，本机回环、固定测试库/受限角色，通过 `scripts.check_test_database` 只读身份预检；未指向业务库，验证后回收。

## 5. 未验证与重点复审

- 未执行前端、HTTP/SSE、浏览器 e2e、生产 lifespan/worker/MCP 装配；未调用真实模型/MCP/私有账户/交易执行；无真实收益证据。
- 请重点复核 Z1 退出时间覆盖、Z2 重开水位、Z3 风险事实与处理时序、Z4 `clarified_feedback_id` 的 closed/carried 绑定语义、Z5 SQL 风险日期。
- `last_resolution_sequence`、`clarified_feedback_id` 和风险触发器均为 0028 未发布迁移内的同步修改，未应用到业务库。
- 未验证生产时钟/跨日集成、真实用户资料或公开规则持续可用性。

开发自测为 `verified`；正式审查仍为 `awaiting_review`，不进入 T14。
