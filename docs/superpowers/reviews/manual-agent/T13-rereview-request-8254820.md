# T13 第二十三次复审请求：NN1–NN2 修复

- 审查单元：T13（D4-P）
- 前序结论：`changes_requested`（第二十二次正式复审，报告 `T13-rereview-2e2ba47.md`）
- base：`e23528bd99bc99411968af616eef686b56b117fa`
- 上一轮受审实现：`2e2ba47bb31705185edf7db4fb56b07af624f163`
- 本轮修复实现 tip：`82548208891f887fea97a59c364a045ee8021c60`（`fix: exclude corrected T13 feedback from new settlement`）
- 本轮修复代码范围：`2e2ba47..8254820`，2 个后端文件，+1067/-10
- 累计代码范围：`e23528b..8254820`，21 个后端源码/测试/迁移文件
- 迁移 head：`0028_manual_plans`（无 schema 变更）
- 开发自测：`verified`；正式审查：`awaiting_review`；T14 暂缓
- 日期：2026-11-25
- 执行模型：环境提供 `PI_PROVIDER=deepseek`、`PI_MODEL=deepseek-flash`、`PI_REASONING_LEVEL=max`；模型自评不构成验收。
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、实施契约 v1.1、跨模型交接 v1.1、开发模型提示词 v1.0。

## 1. 提交范围

本轮只修改 T13 手工结算/占用相关的仓储判断与永久回归测试，不改变数据库 schema、HTTP/前端、模型、交易权限或生产配置。

| 项目 | 值 |
| --- | --- |
| 隔离工作区 | `D:/project_git/t13` |
| 分支 | `t13-manual-plans` |
| 上一轮审查 tip | `2e2ba47bb31705185edf7db4fb56b07af624f163` |
| 本轮修复实现 tip | `82548208891f887fea97a59c364a045ee8021c60` |
| 本轮修复代码 | `backend/src/app/infrastructure/persistence/manual_plan_repository.py`、`backend/tests/persistence/test_manual_plan_corrected_history.py` |
| 主工作区 | `D:/project_git/crypto_ai_agent_trade_system`（`main`；未合并/推送/部署） |

上一轮报告保留为 `T13-rereview-2e2ba47.md`。未修改业务库、`.env`、凭证、模型或交易权限。

## 2. 已更正反馈的统一判定表

“历史更正”指先前事务已提交的 `manual_plan_resolution_clarifications.relation_kind='corrected'`；“本次更正/澄清”指当前请求的 `corrected_feedback_ids` / `clarified_feedback_ids`。两类都在写入任何关联前完成判断。

| 反馈状态 | 依据选择（能否作 `closed` 平仓依据） | 成交归属（历史身份候选） | 数量计算（历史入场/退出上限） | 风险计数（普通 open 风险候选） | 请求重放 |
| --- | --- | --- | --- | --- | --- |
| 普通已执行反馈 | 可作完整闭合依据；仍须覆盖同组时间与历史数量 | 可参与，按 `trade_ref` 或无引用入场事实归组 | 计入该身份的最大入场/退出数量 | 作为普通风险候选，只能结算对应成交组 | 原请求键返回首次回执 |
| 未知反馈（`executed=None`） | 不可：不是完整闭合样本 | 不可：没有可核对入场事实 | 不计入 | 必须显式澄清或由新资料承接，不能普通结算 | 原反馈请求键返回首次回执 |
| 已澄清反馈（历史 `clarified`） | 不可：仍是未知反馈 | 不作为身份候选 | 不计入 | 风险行由澄清处理结算，排除普通候选 | 关联保留；原反馈/澄清请求可重放首次回执 |
| 已更正反馈（历史 `corrected`） | **禁止**；返回 `plan_closed_feedback_incomplete` | **排除**：不再占据引用/同参数身份 | **排除**：误报大数量不再抬高上限 | **排除**：仓储风险组与数据库候选计数都不再计入 | 关联保留；原更正请求重放首次回执 |
| 本次请求声明的更正 | 不得与 `execution_feedback_id` 相同（契约拒绝）；同时排除历史/本次身份、数量与后续失效扫描 | 同一事务内排除 | 同一事务内排除 | 同一事务内排除；成功后写 `corrected` 关联 | 成功后按原请求键重放首次回执 |
| 本次请求声明的澄清 | 不得与 `execution_feedback_id` 相同（契约拒绝）；必须仍是同计划 open 未知 | 不作为身份候选 | 不计入 | 从普通风险组排除并由本处理结算；写 `clarified` 关联 | 成功后按原请求键重放首次回执 |

补充约束：

- 更正/澄清只改变“后续结算能否继续使用该反馈”的判断，不删除原反馈、风险行或审计关联。
- 请求重放在代次校验与依据校验之前，按 `(workspace_id, request_id)` 返回已持久化首次回执；同键异内容仍返回 `manual_plan_request_conflict`。
- 历史更正的风险行由原更正处理结算；若异常数据仍为 open，也只保留 hold，不再作为普通候选绑定新依据。

## 3. NN1/NN2 修复

### NN1 · 已更正的完整反馈不能再作新依据

在 `_validate_closed_feedback` 中，先读取本计划已提交的历史更正 ID，再执行任何风险分组或代次推进：

- 所选 `execution_feedback_id` 命中历史更正或本次更正集合时，直接返回领域拒绝 `plan_closed_feedback_incomplete`。
- 校验发生在写 resolution、风险行和澄清关联之前；失败整体回滚，hold、open 风险、池代次和关联计数保持原值。
- 换成新的有效完整依据后仍可协调；原更正/释放请求按原请求键重放首次回执。

实现位置：[manual_plan_repository.py `_validate_closed_feedback`](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L1849)。

### NN2 · 历史更正从身份、数量与数据库候选中排除

同一函数内逐处排除 `corrected_history_ids`：

| 判断点 | 修复 |
| --- | --- |
| 历史身份集合 | `historical_bases` 不再收录已更正反馈，避免已更正的引用 A 让后续同参数无引用成交被判为归属不唯一。 |
| 历史入场/退出上限 | `history_entry_max`/`history_exit_max` 跳过已更正反馈，误报的 10 手不再抬高真实 1/1 的门槛；本次声明的关系同样跳过。 |
| 后续反馈失效 | 同组后续反馈扫描跳过历史更正与本次声明，避免更正本身阻断新依据。 |
| 风险分组 | 历史更正的风险行不再作为普通候选；其风险应由原更正处理结算。 |
| 数据库候选计数 | `2e2ba47` 已在 `0028_manual_plans` 的 `matching_risks` 与身份键计数中排除历史 `corrected`；本轮以永久测试保留该对照。 |
| 本次请求更正 | `historical_bases` 也排除本次 `corrected_set`，使“同一请求内更正误报 + 无引用唯一成交”可正确归属。 |

### 请求重放与审计

- 所有成功请求继续由 `ManualPlanCommitmentResolutionRecord.request_sha256` 校验同键同内容，并返回首次回执。
- `corrected`/`clarified` 关联仍为不可变 join 审计；失败请求不会新增关联。
- 本轮未修改数据库触发器或迁移，`0028_manual_plans` 保持向后兼容。

## 4. 永久回归测试

新增 `backend/tests/persistence/test_manual_plan_corrected_history.py`，共 10 个测试函数、16 个参数化用例：

- NN1：`test_corrected_history_cannot_be_new_close_basis`
- NN2①：`test_corrected_history_quantity_does_not_block_valid_close`
- NN2① 反面对照：`test_uncorrected_history_quantity_still_blocks_close`
- NN2②：`test_corrected_history_identity_does_not_block_untagged_close`
- NN2② 本次更正对照：`test_current_request_correction_excludes_identity_candidate`
- NN2② 反面对照：`test_uncorrected_mixed_identity_still_blocks_untagged_close`
- NN2③ 数据库对照：`test_corrected_same_parameter_history_uses_only_valid_database_candidates`
- MM2：`test_untagged_literal_is_distinct_from_missing_reference_in_database[untagged|null|ref:null]`
- MM3：`test_history_quantity_applies_without_ordinary_open_risk[clarify/covered]`
- A/B 与重放：`test_two_trade_groups_settle_independently_and_replay[trade-a|trade-b]`

每个放行规则均有反面对照：未更正的大数量仍约束平仓，未消歧的同参数引用仍拒绝自动归属；避免为了放行合法场景而意外放宽校验。

## 5. 验收场景 → 测试 → 实际结果

### 5.1 受审版本 `2e2ba47` 复现

在独立 worktree（detached `2e2ba47`）放入本轮新增测试后运行，结果为 **4 failed / 12 passed / 0 skipped**：

| 编号 | 测试名称 | 旧版本结果 |
| --- | --- | --- |
| NN1 | `test_corrected_history_cannot_be_new_close_basis` | **FAIL**：`DID NOT RAISE ManualPlanConflictError` |
| NN2① | `test_corrected_history_quantity_does_not_block_valid_close` | **FAIL**：`平仓依据未覆盖历史累计入场数量` |
| NN2② | `test_corrected_history_identity_does_not_block_untagged_close` | **FAIL**：`无成交引用的同参数风险归属不唯一，不能自动结算` |
| NN2② 本次更正 | `test_current_request_correction_excludes_identity_candidate` | **FAIL**：同上，旧代码未排除本次更正 |

NN2③、MM2、MM3 和 A/B 在旧版本已通过；本轮将其固化为永久测试。

### 5.2 修复版本 `8254820` 结果

| 验收场景 | 测试名称 | 旧版本 | 修复版本 |
| --- | --- | --- | --- |
| NN1 已更正反馈不得作新依据；拒绝不推进代次/不新增关联；有效新依据可协调；原请求可重放 | `test_corrected_history_cannot_be_new_close_basis` | FAIL | **PASS** |
| NN2① 更正 10 手误报后，真实 1/1 可结算并重放 | `test_corrected_history_quantity_does_not_block_valid_close` | FAIL | **PASS** |
| NN2① 未更正 10 手仍约束 1/1 平仓 | `test_uncorrected_history_quantity_still_blocks_close` | PASS | **PASS** |
| NN2② 更正带引用 A 后，同参数无引用成交可结算并重放 | `test_corrected_history_identity_does_not_block_untagged_close` | FAIL | **PASS** |
| NN2② 本次请求更正也排除身份候选 | `test_current_request_correction_excludes_identity_candidate` | FAIL | **PASS** |
| NN2② 未更正混合引用仍拒绝无引用自动归属 | `test_uncorrected_mixed_identity_still_blocks_untagged_close` | PASS | **PASS** |
| NN2③ 数据库候选只统计剩余有效风险/身份，更正关联与实际结算 ID 正确 | `test_corrected_same_parameter_history_uses_only_valid_database_candidates` | PASS | **PASS** |
| MM2 `untagged`/`null`/`ref:null` 与缺失引用可区分 | `test_untagged_literal_is_distinct_from_missing_reference_in_database[...]` | PASS | **PASS** |
| MM3 没有普通 open 风险行时仍检查历史数量 | `test_history_quantity_applies_without_ordinary_open_risk[...]` | PASS | **PASS** |
| A/B 任一笔先平只结算本组，首笔 hold、末笔解除，历史回执可重放 | `test_two_trade_groups_settle_independently_and_replay[...]` | PASS | **PASS** |

修复版本新增测试文件独立执行为 **16 passed / 0 failed / 0 skipped**（JUnit：`.tmp/pytest/t13-nn-new.xml`；旧版本复现：`.tmp/pytest/t13-nn-old-2e2ba47.xml`）。

## 6. 验证证据

执行目录除特别说明外为 `D:/project_git/t13/backend`；`TEST_DATABASE_URL` 只在测试进程注入，使用隔离 PostgreSQL 17、受限测试角色和逐例迁移的随机 schema。

| 检查 | 范围 | 退出码 | 实际结果 |
| --- | --- | --- | --- |
| T13 聚焦（单元 + SQL） | `tests/trade_planning/test_readiness.py`、`test_feedback.py`、`test_planning_service.py`、`tests/persistence/test_manual_plan_commitments.py`、`test_manual_plan_revalidation.py`、`test_manual_plan_review_fixes.py`、`test_manual_plan_corrected_history.py` | 0 | **146 passed / 0 failed / 0 skipped** |
| 阶段回归 | `tests/trade_planning`、`tests/research/strategies`、规划输入/策略目录/片段/交互/恢复/手工计划/迁移/安全 | 0 | **397 passed / 0 failed / 0 skipped** |
| 后端完整验证 | 根目录 `uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --timeout 3000 --report .tmp/quality/t13-nn-full-backend.json` | 0 | `verification=passed`；1659 collected / 1659 passed / 0 failed / 0 skipped / 0 collection errors |
| Ruff / 格式 / Pyright | `ruff check .`、`ruff format --check .`、`pyright` | 0 | 全通过；Pyright 0 errors |
| 架构 / 迁移 | `scripts.check_architecture`、`alembic heads` | 0 | architecture passed；head `0028_manual_plans` |
| 旧版本复现 | 独立 worktree `2e2ba47` + 新测试 | 1 | 4 failed / 12 passed（预期复现） |

证据：`.tmp/pytest/t13-nn-focused.xml`、`.tmp/pytest/t13-nn-stage.xml`、`.tmp/pytest/t13-nn-new.xml`、`.tmp/pytest/t13-nn-old-2e2ba47.xml`、`.tmp/quality/t13-nn-full-backend.json`。

## 7. 未验证与复审重点

- 未执行前端、HTTP/SSE、浏览器 e2e、生产 lifespan/worker/MCP 装配；未调用真实模型、私有账户或交易执行；无真实收益证据。
- 未应用到业务库；`0028_manual_plans` 的触发器修复仍属于未发布迁移内的同步修改。
- 未验证生产时钟/跨日集成、真实用户资料或公开规则持续可用性。
- 请重点复核：判定表中“历史更正/本次更正”的区分、NN1 拒绝后的完整回滚、NN2 三例的实际结算反馈 ID 与更正关联、以及反面对照是否仍保持原有拒绝强度。

开发自测为 `verified`；正式审查保持 `awaiting_review`，待独立复审通过后再决定是否进入 T14。
