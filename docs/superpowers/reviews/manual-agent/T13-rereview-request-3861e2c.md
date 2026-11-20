# T13 第六次复审请求：W1–W5 修复

- 审查单元：T13（D4-P）
- 前序结论：连续 `changes_requested`（`T13-review-result.md`、`T13-rereview-a4f04d4.md`、`T13-rereview-b3104ca.md`、`T13-rereview-0decefe.md`、`T13-rereview-5f0a36a.md`、`T13-rereview-89fa4d0.md`）
- 第五次受审实现：`89fa4d08bd13cf5cab1d5ae3d0a3a62d4dc551f4`
- 第五次复审材料：`a6c4e2c`
- 本轮修复实现 tip：`3861e2c561384e373e5b1eefd8f5ff038ad84fe8`（`fix: close T13 reconciliation and risk sequence gaps`）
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
| 第五次复审 tip | `89fa4d08bd13cf5cab1d5ae3d0a3a62d4dc551f4` |
| 第五次复审材料 | `a6c4e2cbf6736c3cca7e909e1c140320a06beb3c` |
| 本轮修复 tip | `3861e2c561384e373e5b1eefd8f5ff038ad84fe8` |
| 本轮修复代码范围 | `89fa4d0..3861e2c`：4 个后端实现/测试文件，+467/-21 |
| 累计代码范围 | `e23528b..3861e2c`：20 个后端源码/测试/迁移文件，+9042/-39 |
| 迁移 head | `0028_manual_plans`（未发布前向迁移继续修正约束） |
| 主工作区 | `D:/project_git/crypto_ai_agent_trade_system`（`main`，干净；未合并/推送/部署） |

第五次复审报告保留为 `docs/superpowers/reviews/manual-agent/T13-rereview-89fa4d0.md`。未修改业务库、`.env`、凭证、模型或交易权限。

## 2. W1–W5 修复

| 发现 | 修复与回归 |
| --- | --- |
| W1/P1 迟到完整成交未触发协调 | 已按未执行释放的计划收到 `executed=true` 反馈（即使退出=入场、`remaining_risk_retained=false`）时，也设置 `risk_hold` 并绑定该反馈；C 采纳在 A 正式 closed 前被拒，A 用最新完整反馈 + 无挂单确认办理 closed 后放行。回归：`test_late_complete_feedback_contradicts_unexecuted_release`。 |
| W2/P2 已释放计划未知反馈无法澄清 | 非占用态的 `unexecuted` 处理允许在 `risk_hold` 存在、但无任何 `executed=true` 反馈时，凭本次明确未执行/无挂单/已核对声明清除 hold；真实成交记录仍拒绝。回归：`test_unknown_feedback_after_release_can_be_clarified`。 |
| W3/P2 早于新成交的资料清除新风险 | carried 校验读取当前 hold 绑定的反馈，要求 `profile.declared_at >= feedback.entry_at`；资料声明早于成交时拒绝。新资料声明晚于成交后可协调。回归：`test_carryover_requires_profile_declared_after_risk_entry`（含 P2 拒绝、P3 成功）。 |
| W4/P2 旧风险反馈可再次重开占用 | 触发器记录当前 closed resolution 的反馈 sequence；重开时要求新风险反馈 sequence 严格晚于当前处理依据。无引用/跨计划/旧反馈均拒绝；真实新反馈可重开。回归：`test_direct_reopen_rejects_feedback_covered_by_current_resolution`，以及既有 `test_reopen_requires_verifiable_risk_feedback`、跨计划反馈用例。 |
| W5/P2 同状态更新可回指旧处理 | 当 resolution_id 变化且旧 hold 存在时，触发器比较新 resolution 的 feedback sequence 与当前风险反馈 sequence；回指更早处理失败，引用覆盖当前风险的新处理成功。回归：`test_direct_new_resolution_cannot_roll_back_to_older_basis`。 |

## 3. 关键实现

- `risk_hold_feedback_sequence` 固化风险反馈顺序；触发器直接用该值比较，避免在未 flush 的新反馈上查询不到 sequence。
- `risk_hold_feedback_id` 绑定本计划反馈（复合外键 `id, plan_id, workspace_id`）；无反馈/借用其他计划反馈被拒绝。
- 反馈写入先计算 sequence，再在同一事务写反馈、hold 和池代次；风险冲突反馈保留可审计记录。
- 同状态终态允许“只标记风险”或“用新 resolution_id 替换依据”；回退旧 resolution 由 sequence 规则拒绝。
- carried 依据必须覆盖当前风险反馈的入场时间；承接额度仍按 profile 累计名义额。
- 采纳在池锁内读取全池 risk_hold；A 未协调时 C 不可采纳。

## 4. 验证证据

执行目录除特别说明外为 `D:/project_git/t13/backend`；`TEST_DATABASE_URL` 只在测试进程注入。

| 检查 | 完整命令 | 退出码 | 实际结果 |
| --- | --- | --- | --- |
| T13 聚焦（单元 + SQL） | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning/test_readiness.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py -q --basetemp=../.tmp/pytest/t13-w-focused` | 0 | 93 passed / 0 failed / 0 skipped |
| 阶段回归 | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning tests/research/strategies tests/persistence/test_strategy_catalog.py tests/persistence/test_planning_inputs.py tests/persistence/test_agent_segments.py tests/persistence/test_agent_interactions.py tests/persistence/test_agent_segment_recovery.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py tests/persistence/test_migrations.py tests/security -q --basetemp=../.tmp/pytest/t13-w-stage` | 0 | 344 passed / 0 failed / 0 skipped |
| 后端 full | 根目录 `D:/project_git/t13`：`TEST_DATABASE_URL` 注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --timeout 2400 --report .tmp/quality/t13-w-full-backend.json` | 0 | `verification=passed`；1606 collected / 1606 passed / 0 failed / 0 skipped / 0 collection errors |
| Ruff / 格式 / Pyright | `ruff check .`；`ruff format --check .`；`pyright` | 0 | 全通过；Pyright 0 errors |
| 架构 / 迁移 | `python -m scripts.check_architecture`；`alembic heads` | 0 | architecture `status=passed`、`files_scanned=98`、`findings=[]`；head `0028_manual_plans` |

证据：`.tmp/quality/t13-w-full-backend.json`、`.tmp/pytest/t13-w-focused`、`.tmp/pytest/t13-w-stage`。

测试库为临时 PostgreSQL 17 容器，本机回环、固定测试库/受限角色，通过 `scripts.check_test_database` 只读身份预检；未指向业务库，验证后回收。

## 5. 未验证与重点复审

- 未执行前端、HTTP/SSE、浏览器 e2e、生产 lifespan/worker/MCP 装配；未调用真实模型/MCP/私有账户/交易执行；无真实收益证据。
- 请重点复核 W1 矛盾完整成交、W2 未知→未执行、W3 成交/声明时序、W4 旧反馈重开、W5 旧 resolution 回指。
- `risk_hold_feedback_sequence` 与 resolution feedback sequence 的触发器比较是核心不变量；请确认直接 SQL 的四种输入。
- 未验证业务库迁移、生产时钟/跨日集成、真实用户资料或公开规则持续可用性。

开发自测为 `verified`；正式审查仍为 `awaiting_review`，不进入 T14。
