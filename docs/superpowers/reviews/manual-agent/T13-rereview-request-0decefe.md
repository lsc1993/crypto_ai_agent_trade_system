# T13 第三次复审请求：S1–S3 修复

- 审查单元：T13（D4-P）
- 首轮结论：`changes_requested`（`T13-review-result.md`）
- 第二次复审：`changes_requested`（`T13-rereview-a4f04d4.md`）
- 第三次复审：`changes_requested`（`T13-rereview-b3104ca.md`）
- 第三次受审实现：`b3104ca`
- 第三次审查材料：`59a4fc9`
- 本轮修复实现 tip：`0decefe83f502f5a4b899cf4fff1038de81ee5d9`（`fix: retain T13 risk holds and bind blocked evidence`）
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
| 第三次复审 tip | `b3104ca55eb3d504dc5669754a4cdcf5799d177a` |
| 第三次复审材料 | `59a4fc987183d65e3977e19ec99d99339a1df0bb` |
| 本轮修复 tip | `0decefe83f502f5a4b899cf4fff1038de81ee5d9` |
| 本轮修复代码范围 | `b3104ca..0decefe`：5 个后端实现/测试文件，+283/-100 |
| 累计代码范围 | `e23528b..0decefe`：19 个后端源码/测试/迁移文件，+7819/-33 |
| 迁移 head | `0028_manual_plans`（未发布前向迁移，继续修正约束） |
| 主工作区 | `D:/project_git/crypto_ai_agent_trade_system`（`main`，干净；未合并/推送/部署） |

第三次复审报告已保留为 `docs/superpowers/reviews/manual-agent/T13-rereview-b3104ca.md`。未修改业务库、`.env`、凭证、模型或交易权限。

## 2. S1–S3 修复

| 发现 | 修复与回归 |
| --- | --- |
| S1/P1/R3 A 的风险阻断会随 B 释放消失 | 新增“未协调风险”判定：当前计划非占用态（released/resolved_after_execution）且最新反馈 `remaining_risk_retained=true` 时，池内其他计划不得通过任何占用处理释放；返回 `plan_risk_unreconciled`。A 必须先用最新完整平仓反馈办理 closed，或用承接新资料办理 carried，之后 B 才可释放，C 才能采纳。迁移允许 released/resolved_after_execution 单向协调为 resolved_after_execution/resolved_to_declaration。回归：`test_unreconciled_risk_survives_other_plan_release_until_closed`（覆盖 B 释放被拒绝、A 闭环、B 释放、C 采纳）。 |
| S2/P1/R4 首版清单止损可篡改 | `_validate_content` 现在首次落库即核对清单入场区间、触发价、计划入场/止损/目标与冻结计划一致；后续版本仍保留操作参数不可变比较。回归：`test_first_stage_rejects_checklist_plan_price_mismatch`、`test_stage_rejects_changed_checklist_stop_loss`。 |
| S3/P2/R1 blocked 证据仍绑定旧报价 | 市价重验统一按新报价构造 `PlanningRequest`；失败时 blocked 检查/清单使用本次请求 `material_sha256()`，计划正文和原数量保留。不同报价证据产生不同检查指纹和 plan_ref，不再在相同评估时刻返回同一 ref。回归：`test_different_blocked_quote_evidence_produces_distinct_plan_refs`、`test_market_quote_crossing_approved_bound_persists_blocked_version`。 |

## 3. 关键行为

- `_plan_risk_unreconciled` 只把非占用态（`released_unexecuted`/`resolved_after_execution`）且最新反馈仍保留风险的计划视为未协调风险。
- B 的 `unexecuted_no_orders`/`carried`/`closed` 处理都会先检查池内其他未协调风险；存在时拒绝，B 保持 `unresolved`，不会释放唯一槽。
- A 可从非占用态用 `closed_after_execution`（最新完整反馈）或 `carried_by_declared_exposure`（完整新资料）协调风险；DB 触发器允许 `released_unexecuted/resolved_after_execution -> resolved_after_execution/resolved_to_declaration`，不重新占用唯一槽。
- 市价 blocked 版本的清单仍保留原计划操作参数，但 `material_hash`/`checks` 绑定本次报价证据；`stage` 的清单操作参数比较忽略验证材料字段，因此合法重验可追加版本。
- 计划正文、原数量、止损/目标不被 blocked 核验改写。

## 4. 验证证据

执行目录除特别说明外为 `D:/project_git/t13/backend`；`TEST_DATABASE_URL` 只在测试进程注入。

| 检查 | 完整命令 | 退出码 | 实际结果 |
| --- | --- | --- | --- |
| T13 聚焦（单元 + SQL） | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning/test_readiness.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py -q --basetemp=../.tmp/pytest/t13-s123` | 0 | 76 passed / 0 failed / 0 skipped |
| 阶段回归 | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning tests/research/strategies tests/persistence/test_strategy_catalog.py tests/persistence/test_planning_inputs.py tests/persistence/test_agent_segments.py tests/persistence/test_agent_interactions.py tests/persistence/test_agent_segment_recovery.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py tests/persistence/test_migrations.py tests/security -q --basetemp=../.tmp/pytest/t13-s123-stage` | 0 | 327 passed / 0 failed / 0 skipped |
| 后端 full | 根目录 `D:/project_git/t13`：`TEST_DATABASE_URL` 注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --report .tmp/quality/t13-r3-full-backend.json` | 0 | `verification=passed`；1589 collected / 1589 passed / 0 failed / 0 skipped / 0 collection errors |
| Ruff / 格式 / Pyright | `ruff check .`；`ruff format --check .`；`pyright` | 0 | 全通过；Pyright 0 errors |
| 架构 / 迁移 | `python -m scripts.check_architecture`；`alembic heads` | 0 | architecture `status=passed`、`files_scanned=98`、`findings=[]`；head `0028_manual_plans` |

证据路径：`.tmp/quality/t13-r3-full-backend.json`、`.tmp/pytest/t13-s123`、`.tmp/pytest/t13-s123-stage`。

测试库为临时 PostgreSQL 17 容器，本机回环、固定测试库/受限角色，通过 `scripts.check_test_database` 只读身份预检；未指向业务库，验证后回收。

## 5. 未验证与重点复审

- 未执行前端、HTTP/SSE、浏览器 e2e、生产 lifespan/worker/MCP 装配；未调用真实模型/MCP/私有账户/交易执行；无真实收益证据。
- S3 blocked 版本保留原计划操作参数，但使用本次报价的核验指纹；请确认审计语义与 T12 `PlanningRequest.material_sha256` 的绑定方式。
- S1 的“未协调风险”依赖最新反馈 sequence 与 commitment 非占用状态；请复核 A 的 closed/carried 协调路径、B 的拒绝路径，以及两者处理后的 C 采纳。
- 未验证业务库迁移、生产时钟/跨日集成、真实用户资料或公开规则持续可用性。

开发自测为 `verified`；正式审查仍为 `awaiting_review`，不进入 T14。
