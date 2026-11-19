# T13 第四次复审请求：U1–U5 修复

- 审查单元：T13（D4-P）
- 前序结论：`changes_requested`（`T13-review-result.md`、`T13-rereview-a4f04d4.md`、`T13-rereview-b3104ca.md`）
- 第三次复审：`changes_requested`（`T13-rereview-0decefe.md`）
- 第三次受审实现：`0decefe`
- 第三次审查材料：`fe50dfd`
- 本轮修复实现 tip：`5f0a36aaae47a390f1306266ff257ef5c35a59e3`（`fix: harden T13 risk holds and checklist steps`）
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
| 第三次复审 tip | `0decefe83f502f5a4b899cf4fff1038de81ee5d9` |
| 第三次复审材料 | `fe50dfd02768ca1428bbafe9909d1c8674bf32d6` |
| 本轮修复 tip | `5f0a36aaae47a390f1306266ff257ef5c35a59e3` |
| 本轮修复代码范围 | `0decefe..5f0a36a`：5 个后端实现/测试文件，+432/-54 |
| 累计代码范围 | `e23528b..5f0a36a`：20 个后端源码/测试/迁移文件，+8203/-39 |
| 迁移 head | `0028_manual_plans`（未发布前向迁移继续修正约束） |
| 主工作区 | `D:/project_git/crypto_ai_agent_trade_system`（`main`，干净；未合并/推送/部署） |

第三次复审报告保留为 `docs/superpowers/reviews/manual-agent/T13-rereview-0decefe.md`。未修改业务库、`.env`、凭证、模型或交易权限。

## 2. U1–U5 修复

| 发现 | 修复与回归 |
| --- | --- |
| U1/P1 多历史风险只查任意一份 | 占用新增持久 `risk_hold` 标记；B 的 `unexecuted` 处理查询**全池**所有 `risk_hold=true` 的历史占用，任一未协调即返回 `plan_risk_unreconciled`，不再取任意单行。回归：`test_release_checks_all_historical_risk_holds`。 |
| U2/P1 仅补完整反馈即可释放 | `risk_hold` 只在正式 closed/carried 协调时清除，补充完整反馈不会清除部分成交留下的风险；B 释放仍被阻断，直到 A 显式办理 closed 或 carried。回归：`test_complete_feedback_does_not_clear_uncoordinated_risk`、`test_closed_resolution_rejects_older_complete_feedback_after_partial`。 |
| U3/P2 多风险同时承接被互相阻断 | carried 处理不再因其他计划的风险标记而拒绝；按 profile 版本累计已承接计划名义额，要求 `声明占用 ≥ 本次计划 + 已承接其他计划`。可逐一承接且拒绝重复计算额度。回归：`test_multiple_risk_holds_carry_one_by_one_without_double_counting`。 |
| U4/P1 首版删除保护止损步骤 | checklist 导出 `expected_checklist_items/expected_exception_branches`；仓储首次 stage 即核对步骤代码、核对属性、required 和异常分支与当前操作类型一致。回归：`test_first_stage_rejects_missing_protective_stop_step`。 |
| U5/P2 重复平仓/直接 SQL 改状态 | `resolve_commitment` 在推进代次前按 `(plan_id, kind, feedback/profile ref)` 检查相同处理依据，重复请求返回 `plan_commitment_resolved`；DB 触发器要求 released/unresolved 变 unresolved 必须 `risk_hold=true`，且同状态更新只允许标记 risk_hold。回归：`test_duplicate_closed_resolution_does_not_advance_generation`、`test_released_commitment_cannot_reopen_without_risk_hold`。 |

## 3. 关键实现

- `manual_plan_commitments.risk_hold` 为持久标记：部分/未知/不完整反馈置 true；正式 closed/carried 协调置 false；普通完整反馈不清除。
- B 的 `unexecuted` 处理只要任一其他占用风险未协调即拒绝；`carried`/`closed` 允许处理本计划，其他风险保留。
- 承接额度按同一 profile 版本历史 resolution 的名义额累加，防止把同一份仓位资料重复用于多份计划。
- 首版 checklist 必须包含完整固定步骤/异常分支，后续版本操作参数仍不可变。
- 相同 closed/carried 处理依据不能被新请求键再次推进代次；DB 不允许无 risk_hold 的直接状态重开。
- closed/carried 成功后清 risk_hold，但仍保留历史反馈/处理记录。

## 4. 验证证据

执行目录除特别说明外为 `D:/project_git/t13/backend`；`TEST_DATABASE_URL` 只在测试进程注入。

| 检查 | 完整命令 | 退出码 | 实际结果 |
| --- | --- | --- | --- |
| T13 聚焦（单元 + SQL） | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning/test_readiness.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py -q --basetemp=../.tmp/pytest/t13-u-focused` | 0 | 82 passed / 0 failed / 0 skipped |
| 阶段回归 | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning tests/research/strategies tests/persistence/test_strategy_catalog.py tests/persistence/test_planning_inputs.py tests/persistence/test_agent_segments.py tests/persistence/test_agent_interactions.py tests/persistence/test_agent_segment_recovery.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py tests/persistence/test_migrations.py tests/security -q --basetemp=../.tmp/pytest/t13-u-stage` | 0 | 333 passed / 0 failed / 0 skipped |
| 后端 full | 根目录 `D:/project_git/t13`：`TEST_DATABASE_URL` 注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --timeout 1800 --report .tmp/quality/t13-u-full-backend-2.json` | 0 | `verification=passed`；1595 collected / 1595 passed / 0 failed / 0 skipped / 0 collection errors。默认 900 秒超时曾触发一次 timeout，使用 1800 秒重跑通过；这是测试耗时而非断言失败 |
| Ruff / 格式 / Pyright | `ruff check .`；`ruff format --check .`；`pyright` | 0 | 全通过；Pyright 0 errors |
| 架构 / 迁移 | `python -m scripts.check_architecture`；`alembic heads` | 0 | architecture `status=passed`、`files_scanned=98`、`findings=[]`；head `0028_manual_plans` |

证据路径：`.tmp/quality/t13-u-full-backend-2.json`、`.tmp/pytest/t13-u-focused`、`.tmp/pytest/t13-u-stage`。

测试库为临时 PostgreSQL 17 容器，本机回环、固定测试库/受限角色，通过 `scripts.check_test_database` 只读身份预检；未指向业务库，验证后回收。

## 5. 未验证与重点复审

- 未执行前端、HTTP/SSE、浏览器 e2e、生产 lifespan/worker/MCP 装配；未调用真实模型/MCP/私有账户/交易执行；无真实收益证据。
- 请重点复核 U1 的全池 risk_hold 查询、U2 的 risk_hold 持久性、U3 的 profile 承接额度累计、U4 的首版步骤/异常分支校验、U5 的重复依据/同状态触发器。
- `risk_hold` 为内部持久标记，不进入模型投影或完整视图之外；请确认审计/迁移语义。
- 未验证业务库迁移、生产时钟/跨日集成、真实用户资料或公开规则持续可用性。

开发自测为 `verified`；正式审查仍为 `awaiting_review`，不进入 T14。
