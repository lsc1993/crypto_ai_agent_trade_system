# T13 第八次复审请求：Y1–Y6 修复

- 审查单元：T13（D4-P）
- 前序结论：连续 `changes_requested`
- 第七次受审实现：`6c0b318d149fe483a3a2ac66b3eafff1e19cedc5`
- 第七次复审材料：`f5104d108be670c453c2f8ac7ffa61164a387eda`
- 本轮修复实现 tip：`491964f49ae1d3f8d61d057caa507d725bc349d2`（`fix: close T13 closeout and risk fact gaps`）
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
| 第七次复审 tip | `6c0b318d149fe483a3a2ac66b3eafff1e19cedc5` |
| 第七次复审材料 | `f5104d108be670c453c2f8ac7ffa61164a387eda` |
| 本轮修复 tip | `491964f49ae1d3f8d61d057caa507d725bc349d2` |
| 本轮修复代码范围 | `6c0b318..491964f`：8 个后端实现/测试文件，+735/-49 |
| 累计代码范围 | `e23528b..491964f`：20 个后端源码/测试/迁移文件，+10287/-43 |
| 迁移 head | `0028_manual_plans` |
| 主工作区 | `D:/project_git/crypto_ai_agent_trade_system`（`main`，干净；未合并/推送/部署） |

第七次复审报告保留为 `docs/superpowers/reviews/manual-agent/T13-rereview-6c0b318.md`。未修改业务库、`.env`、凭证、模型或交易权限。

## 2. Y1–Y6 修复

| 发现 | 修复与回归 |
| --- | --- |
| Y1/P1 较早退出时间结清更晚部分成交 | `_validate_closed_feedback` 除最新完整样本外，逐笔读取全部 active 风险行，要求 closed 的 `exit_at` 不早于每笔风险成交的 `entry_at`；未知/无入场时间的风险也保持阻断。较早退出样本被拒后所有风险行和池级 hold 保留；覆盖后续成交的新完整样本才可统一结算。回归：`test_closed_basis_must_cover_later_pending_entry`。 |
| Y2/P2 占槽 B 凭自身未知提前释放 | 未执行释放区分历史非占槽计划与当前占槽计划：非占槽计划可逐一澄清自身 hold；当前占槽计划即使有自身 hold，只要池内还有 A/D 风险仍拒绝。A 澄清后 B 才能释放。回归：`test_current_slot_with_own_unknown_cannot_ignore_other_risk_hold`；原有 `test_two_unknown_history_plans_can_be_clarified_one_by_one` 保持通过。 |
| Y3/P2 跨终态回指旧处理 | 数据库触发器把处理序号前进检查从“同状态替换”扩展到所有更换 `resolution_id` 的转换；从 closed 回指更早 carried/closed 处理即使同时清 hold 也回滚。风险行与 hold 保持，后续 C 仍被池级门禁阻断。回归：`test_cross_terminal_cannot_reference_earlier_resolution`。 |
| Y4/P2 风险行绑定不存在/借用的处理 | 风险事实新增 `(feedback_id, plan_id, workspace_id, feedback_sequence)` 复合外键到反馈真实序号，`(resolution_id, plan_id, workspace_id)` 复合外键到正式处理；并添加风险行身份不可变、已结算不可回退/改挂的触发器。伪造、借用、错序号和不存在处理均拒绝；合法批量结算/重放保留。回归：`test_risk_feedback_cannot_bind_missing_resolution`。 |
| Y5/P2 已澄清未知反馈重占空槽 | 从 released/closed 回到 unresolved 时，触发器要求存在同计划、本次终态处理之后创建的 **open** 风险行；已结算的旧未知反馈即使 ID/序号真实也不能重开。正常新未知反馈仍可重开。回归：`test_resolved_unknown_feedback_cannot_reopen_released_plan`。 |
| Y6/P2 聚焦套件依赖运行日期 | SQL 夹具改用进程启动后统一测试时钟（`SQL_NOW`，未来窗口避免与数据库 `created_at` 排序竞争），所有 SQL 请求/反馈/成本/保证金默认值使用同一基准；保留显式过期拒绝用例。六个聚焦文件不再受夹具固定日期过期影响。 |

## 3. 关键实现

- `manual_plan_risk_feedback` 现在同时绑定反馈事实（反馈 ID、计划、工作台、真实序号）和正式处理（处理 ID、计划、工作台）；触发器禁止身份改写和已结算回退。
- `record_feedback` 在更新占用前先插入并 flush 新 open 风险行，确保触发器能看到本次迟到风险，而不是按会话 flush 顺序误判。
- `resolve_commitment` 的未执行释放同时考虑自身 hold 与当前是否占槽；历史逐一澄清路径不变。
- closed 校验按风险行逐笔验证退出时间覆盖，批量结算只在校验通过后执行。
- 跨终态处理序号检查统一在触发器入口执行，旧处理回指在所有终态间都失败。
- SQL 测试使用动态 `SQL_NOW` 和 `build_sql_request`，保留专门的过期拒绝路径。

## 4. 验证证据

执行目录除特别说明外为 `D:/project_git/t13/backend`；`TEST_DATABASE_URL` 只在测试进程注入。

| 检查 | 完整命令 | 退出码 | 实际结果 |
| --- | --- | --- | --- |
| T13 聚焦（单元 + SQL） | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning/test_readiness.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py -q --basetemp=../.tmp/pytest/t13-y-focused` | 0 | 102 passed / 0 failed / 0 skipped |
| 阶段回归 | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning tests/research/strategies tests/persistence/test_strategy_catalog.py tests/persistence/test_planning_inputs.py tests/persistence/test_agent_segments.py tests/persistence/test_agent_interactions.py tests/persistence/test_agent_segment_recovery.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py tests/persistence/test_migrations.py tests/security -q --basetemp=../.tmp/pytest/t13-y-stage` | 0 | 353 passed / 0 failed / 0 skipped |
| 后端 full | 根目录 `D:/project_git/t13`：`TEST_DATABASE_URL` 注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --timeout 3000 --report .tmp/quality/t13-y-full-backend-final.json` | 0 | `verification=passed`；1615 collected / 1615 passed / 0 failed / 0 skipped / 0 collection errors |
| Ruff / 格式 / Pyright | `ruff check .`；`ruff format --check .`；`pyright` | 0 | 全通过；Pyright 0 errors |
| 架构 / 迁移 | `python -m scripts.check_architecture`；`alembic heads` | 0 | architecture `status=passed`、`files_scanned=98`、`findings=[]`；head `0028_manual_plans` |

证据：`.tmp/quality/t13-y-full-backend-final.json`、`.tmp/pytest/t13-y-focused`、`.tmp/pytest/t13-y-stage`。

测试库为临时 PostgreSQL 17 容器，本机回环、固定测试库/受限角色，通过 `scripts.check_test_database` 只读身份预检；未指向业务库，验证后回收。

## 5. 未验证与重点复审

- 未执行前端、HTTP/SSE、浏览器 e2e、生产 lifespan/worker/MCP 装配；未调用真实模型/MCP/私有账户/交易执行；无真实收益证据。
- 请重点复核 Y1 逐笔平仓覆盖、Y2 占槽/历史计划区分、Y3 跨终态序号、Y4 风险事实复合外键与不可变触发器、Y5 open 风险重开条件、Y6 动态 SQL 时钟。
- 未验证业务库迁移、生产时钟/跨日集成、真实用户资料或公开规则持续可用性。
- 迁移 `0028_manual_plans` 仍未应用到业务库；测试仅使用合成财务数据。

开发自测为 `verified`；正式审查仍为 `awaiting_review`，不进入 T14。
