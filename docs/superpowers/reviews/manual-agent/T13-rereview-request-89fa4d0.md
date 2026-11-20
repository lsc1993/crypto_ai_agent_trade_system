# T13 第五次复审请求：V1–V6 修复

- 审查单元：T13（D4-P）
- 前序结论：连续 `changes_requested`（`T13-review-result.md`、`T13-rereview-a4f04d4.md`、`T13-rereview-b3104ca.md`、`T13-rereview-0decefe.md`、`T13-rereview-5f0a36a.md`）
- 第四次受审实现：`5f0a36a`
- 第四次审查材料：`3fe4e53`
- 本轮修复实现 tip：`89fa4d08bd13cf5cab1d5ae3d0a3a62d4dc551f4`（`fix: close T13 pool risk and precision gaps`）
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
| 第四次复审 tip | `5f0a36aaae47a390f1306266ff257ef5c35a59e3` |
| 第四次复审材料 | `3fe4e53c62d0995990eae699102c0bef229fc7c7` |
| 本轮修复 tip | `89fa4d08bd13cf5cab1d5ae3d0a3a62d4dc551f4` |
| 本轮修复代码范围 | `5f0a36a..89fa4d0`：4 个后端实现/测试文件，+438/-45 |
| 累计代码范围 | `e23528b..89fa4d0`：20 个后端源码/测试/迁移文件，+8596/-39 |
| 迁移 head | `0028_manual_plans`（未发布前向迁移继续修正约束） |
| 主工作区 | `D:/project_git/crypto_ai_agent_trade_system`（`main`，干净；未合并/推送/部署） |

第四次复审报告保留为 `docs/superpowers/reviews/manual-agent/T13-rereview-5f0a36a.md`。未修改业务库、`.env`、凭证、模型或交易权限。

## 2. V1–V6 修复

| 发现 | 修复与回归 |
| --- | --- |
| V1/P1 采纳遗漏全池 risk_hold | `apply_plan_adoption` 在池锁内检查全池 `risk_hold=true`；存在未协调风险时返回 `plan_risk_unreconciled`，不写采纳/占用。B 的自身 closed/carried 处理仍允许；A 正式协调前 C 拒绝，A 协调后 C 可采纳。回归：`test_adoption_rejects_pool_risk_hold_until_a_reconciled`。 |
| V2/P2 新平仓依据被同状态触发器拒绝 | 触发器允许 `resolved_after_execution/resolved_to_declaration` 在 `resolution_id` 变化、风险/处理字段合法时写入**新的** closed/carried 依据；旧依据重复由仓储 `_matching_resolution` 拦截。回归：`test_new_complete_basis_can_replace_late_risk_after_close`。 |
| V3/P2 已承接后的迟到反馈无法记账 | `resolved_to_declaration` 可保存迟到反馈并置 `risk_hold`；保留原承接记录，不重开占用。反馈按请求键幂等，新增事实仍阻断新计划。回归：`test_late_feedback_after_carried_is_recorded_and_idempotent`。 |
| V4/P2 未知执行无法澄清为未执行 | 仅有 `executed IS NULL` 反馈时可凭明确未执行/无挂单/已核对交易所声明释放，并清除 hold；存在 `executed=true` 的部分/完整记录仍拒绝未执行释放。回归：`test_unknown_execution_can_be_clarified_as_unexecuted`。 |
| V5/P2 终态重开只验证布尔值 | 新增 `risk_hold_feedback_id`，通过延迟复合外键绑定同计划、同工作台、`remaining_risk_retained=true` 的反馈；无反馈/借用其他计划反馈不能重开。回归：`test_reopen_requires_verifiable_risk_feedback`。 |
| V6/P2 承接额度精度舍入 | `carryover_is_covered` 使用 `CALCULATION_PRECISION` 显式上下文求和与比较；恰好 `200000000000` 通过，少一个最小单位拒绝。回归：`test_carryover_precision_boundary`。 |

## 3. 关键实现

- `manual_plan_commitments.risk_hold_feedback_id` 通过延迟复合外键绑定风险事实；`risk_hold=true` 必须有对应反馈。
- `apply_plan_adoption` 在池锁内检查所有 `risk_hold`，与占用唯一索引共同阻断 C。
- 同状态终态更新允许两路径：仅标记新的风险 hold；或用新的 resolution_id 替换迟到风险依据并清除 hold。
- 已承接计划可追加迟到反馈、保留原 resolution；反馈保存幂等，不重开占用。
- 未知执行反馈可被明确未执行声明澄清；有实际执行反馈的计划不能走该路径。
- 承接额度求和/比较在显式精度上下文内完成，避免 30+18 位金额舍入。

## 4. 验证证据

执行目录除特别说明外为 `D:/project_git/t13/backend`；`TEST_DATABASE_URL` 只在测试进程注入。

| 检查 | 完整命令 | 退出码 | 实际结果 |
| --- | --- | --- | --- |
| T13 聚焦（单元 + SQL） | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning/test_readiness.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py -q --basetemp=../.tmp/pytest/t13-v-focused` | 0 | 88 passed / 0 failed / 0 skipped |
| 阶段回归 | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning tests/research/strategies tests/persistence/test_strategy_catalog.py tests/persistence/test_planning_inputs.py tests/persistence/test_agent_segments.py tests/persistence/test_agent_interactions.py tests/persistence/test_agent_segment_recovery.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py tests/persistence/test_migrations.py tests/security -q --basetemp=../.tmp/pytest/t13-v-stage` | 0 | 339 passed / 0 failed / 0 skipped |
| 后端 full | 根目录 `D:/project_git/t13`：`TEST_DATABASE_URL` 注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --timeout 1800 --report .tmp/quality/t13-v-full-backend.json` | 0 | `verification=passed`；1601 collected / 1601 passed / 0 failed / 0 skipped / 0 collection errors |
| Ruff / 格式 / Pyright | `ruff check .`；`ruff format --check .`；`pyright` | 0 | 全通过；Pyright 0 errors |
| 架构 / 迁移 | `python -m scripts.check_architecture`；`alembic heads` | 0 | architecture `status=passed`、`files_scanned=98`、`findings=[]`；head `0028_manual_plans` |

证据：`.tmp/quality/t13-v-full-backend.json`、`.tmp/pytest/t13-v-focused`、`.tmp/pytest/t13-v-stage`。

测试库为临时 PostgreSQL 17 容器，本机回环、固定测试库/受限角色，通过 `scripts.check_test_database` 只读身份预检；未指向业务库，验证后回收。

## 5. 未验证与重点复审

- 未执行前端、HTTP/SSE、浏览器 e2e、生产 lifespan/worker/MCP 装配；未调用真实模型/MCP/私有账户/交易执行；无真实收益证据。
- 请重点复核 V1 采纳池锁内全池 risk_hold、V2 同状态新依据触发器、V3 已承接反馈记账、V4 未知→未执行、V5 风险反馈复合外键、V6 Decimal 精度边界。
- `risk_hold_feedback_id` 为内部审计字段，不进入模型投影；请确认迁移/ORM 与反馈生命周期一致。
- 未验证业务库迁移、生产时钟/跨日集成、真实用户资料或公开规则持续可用性。

开发自测为 `verified`；正式审查仍为 `awaiting_review`，不进入 T14。
