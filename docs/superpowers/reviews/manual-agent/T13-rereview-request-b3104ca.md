# T13 第二次复审请求：R1–R6 修复

- 审查单元：T13（D4-P）
- 首轮结论：`changes_requested`（`T13-review-result.md`）
- 首轮修复受审：`a4f04d4`
- 第二次复审结论：`changes_requested`（`T13-rereview-a4f04d4.md`）
- 第二次复审材料：`acd0977`
- 本轮修复实现 tip：`b3104ca55eb3d504dc5669754a4cdcf5799d177a`（`fix: resolve T13 rereview market and occupancy gaps`）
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
| 第二次复审 tip | `a4f04d4b3fa7f575c5c54c744fcf312cd14b39fb` |
| 第二次复审材料 | `acd0977a7e9ac79816244f4b91b794e3dfae4ce9` |
| 本轮修复 tip | `b3104ca55eb3d504dc5669754a4cdcf5799d177a` |
| 本轮修复代码范围 | `a4f04d4..b3104ca`：6 个后端实现/测试文件，+454/-43 |
| 累计代码范围 | `e23528b..b3104ca`：19 个后端源码/测试/迁移文件，+7636/-33 |
| 迁移 head | `0028_manual_plans`（仍为未发布前向迁移，修正约束） |
| 主工作区 | `D:/project_git/crypto_ai_agent_trade_system`（`main`，干净；未合并/推送/部署） |

第二次复审报告已保留为 `docs/superpowers/reviews/manual-agent/T13-rereview-a4f04d4.md`。未修改业务库、`.env`、凭证、模型或交易权限。

## 2. R1–R6 修复

| 发现 | 修复与回归 |
| --- | --- |
| R1/P1 市价重验保留旧可实施状态 | 市价重验现在对**新报价**先执行 T12：若 sizing blocked 或任一必需检查非 PASS，就用原计划/原清单保存最新 blocked 检查版本，合并失败/未知状态与原因，不把新清单与旧计划配对；最新视图 blocked，旧 ref 历史 expired，原计划数量保留。覆盖“最大不利价不变、报价 100→101”反例。回归：`test_market_quote_crossing_approved_bound_persists_blocked_version`。 |
| R2/P1 旧平仓反馈覆盖后续风险 | 反馈表增加每计划单调 `sequence`；`closed_after_execution` 必须引用本计划的**最新**执行反馈，且该反馈为完整闭合、无剩余风险。先完整后部分成交时，旧完整反馈不能再办理平仓。回归：`test_closed_resolution_rejects_older_complete_feedback_after_partial`。 |
| R3/P1 迟到反馈未可靠阻断同池 | 已平仓/未执行释放后的部分或未知反馈：空槽时原占用重开为 `unresolved`；已存在另一占用时将该占用置为 `unresolved`，保留反馈审计，双方都不能继续显示可实施。迁移允许 `resolved_after_execution/released_unexecuted -> unresolved` 的单向重占用。回归：`test_partial_feedback_after_closed_reoccupies_empty_slot`、`test_late_feedback_blocks_other_occupied_plan`。 |
| R4/P1 人工清单可改止损 | stage 对同一 plan_id 除计划正文外还要求人工清单的入场/止损/目标/操作步骤/异常分支等操作参数不变；只允许检查、阻断项和验证材料更新。回归：`test_stage_rejects_changed_checklist_stop_loss`。 |
| R5/P2 终态 INSERT 绕过复合外键 | 终态 CHECK 现在显式要求 `resolution_kind IS NOT NULL`，避免 NULL 使 CHECK 为 UNKNOWN、复合外键跳过；直接 INSERT 使用其他计划 resolution 且 kind 为 NULL 被拒绝。另覆盖 kind 已填但归属错误。回归：`test_terminal_insert_with_null_resolution_kind_is_rejected`、`test_commitment_cannot_reference_another_plans_resolution_with_kind`。 |
| R6/P2 ORM 与 0028 不一致 | ORM 的 commitment state、resolution kind、resolution shape、feedback sequence/unique、execution feedback 复合关联与迁移逐项对齐；反馈依据通过 `(execution_feedback_id, plan_id, workspace_id)` 复合外键绑定所属计划。迁移与 ORM 均覆盖 `resolved_after_execution`/`closed_after_execution`。 |

## 3. 验证证据

执行目录除特别说明外为 `D:/project_git/t13/backend`；`TEST_DATABASE_URL` 只在测试进程注入。

| 检查 | 完整命令 | 退出码 | 实际结果 |
| --- | --- | --- | --- |
| T13 聚焦（单元 + SQL） | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning/test_readiness.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py -q --basetemp=../.tmp/pytest/t13-r2-focused` | 0 | 73 passed / 0 failed / 0 skipped |
| 阶段回归 | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning tests/research/strategies tests/persistence/test_strategy_catalog.py tests/persistence/test_planning_inputs.py tests/persistence/test_agent_segments.py tests/persistence/test_agent_interactions.py tests/persistence/test_agent_segment_recovery.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py tests/persistence/test_migrations.py tests/security -q --basetemp=../.tmp/pytest/t13-r2-stage` | 0 | 324 passed / 0 failed / 0 skipped |
| 后端 full | 根目录 `D:/project_git/t13`：`TEST_DATABASE_URL` 注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --report .tmp/quality/t13-r2-full-backend.json` | 0 | `verification=passed`；1586 collected / 1586 passed / 0 failed / 0 skipped / 0 collection errors |
| Ruff / 格式 / Pyright | `ruff check .`；`ruff format --check .`；`pyright` | 0 | 全通过；Pyright 0 errors |
| 架构 / 迁移 | `python -m scripts.check_architecture`；`alembic heads` | 0 | architecture `status=passed`、`files_scanned=98`、`findings=[]`；head `0028_manual_plans` |

证据路径：`.tmp/quality/t13-r2-full-backend.json`、`.tmp/pytest/t13-r2-focused`、`.tmp/pytest/t13-r2-stage`。

测试库为临时 PostgreSQL 17 容器，本机回环、固定测试库/受限角色，通过 `scripts.check_test_database` 只读身份预检；未指向业务库，验证后回收。

## 4. 未验证与重点 review

- 未执行前端、HTTP/SSE、浏览器 e2e、生产 lifespan/worker/MCP 装配；未调用真实模型/MCP/私有账户/交易执行；无真实收益证据。
- R1 的 blocked 版本保存了当前失败检查与原计划参数，但不保存 T12 的完整 blocked 数量清单；请确认“保留原计划参数 + 失败事实/原因”符合复审要求。
- R3 在已有其他占用时把该占用置 `unresolved` 以阻断继续实施；请检查该跨计划审计/状态处理是否可接受，以及是否存在用户误解为已核实账户状态的风险。
- 请重点复核：`sequence` 单调性/并发、closed feedback 最新性、`resolved_after_execution -> unresolved` 的 DB 触发器、终态 INSERT 的 NULL kind、复合外键顺序、R4 清单不可变字段范围。
- 未验证业务库迁移、生产时钟/跨日集成、真实用户资料或公开规则持续可用性。

开发自测为 `verified`；正式审查仍为 `awaiting_review`，不进入 T14。
