# T13 复审请求：首轮正式审查 F1–F11 与占用契约缺口修复

- 审查单元：T13（D4-P）
- 首轮结论：`changes_requested`（报告 `T13-review-result.md`）
- 首轮受审实现：`e7092f218d5b65dd76fddcafc2c1aa249d8265df`
- 首轮审查材料：`18a5251442de78cb73f10627d9e9f0e7cdc0b380`
- 修复实现 tip：`a4f04d4b3fa7f575c5c54c744fcf312cd14b39fb`（`fix: bind T13 approvals and close review findings`）
- 开发自测：`verified`；正式审查：`awaiting_review`（未预填通过）
- 日期：2026-11-19
- 执行模型：环境提供 `PI_PROVIDER=deepseek`、`PI_MODEL=deepseek-flash`、`PI_REASONING_LEVEL=max`；模型自评不构成验收。
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、实施契约 v1.1、跨模型交接 v1.1、开发模型提示词 v1.0。

## 1. 工作区与提交范围

| 项目 | 值 |
| --- | --- |
| 隔离工作区 | `D:/project_git/t13` |
| 分支 | `t13-manual-plans` |
| base | `e23528bd99bc99411968af616eef686b56b117fa` |
| 首轮实现 | `e7092f2`（首轮审查 `changes_requested`） |
| 首轮审查材料 | `18a5251`（审查请求 `T13-review-request.md`） |
| 修复实现 tip | `a4f04d4b3fa7f575c5c54c744fcf312cd14b39fb` |
| 修复代码范围 | `e7092f2..a4f04d4`：13 个后端实现/测试文件，+1427/-118（不含文档与 `AGENTS.md`） |
| 累计代码范围 | `e23528b..a4f04d4`：19 个后端源码/测试/迁移文件，+7225/-33 |
| 迁移 head | `0028_manual_plans`（仍为同一前向迁移；修正未合并迁移的约束） |
| 主工作区 | `D:/project_git/crypto_ai_agent_trade_system`（`main`，保持干净；未合并/推送/部署） |

首轮审查报告已保留为 `docs/superpowers/reviews/manual-agent/T13-review-result.md`。本轮未修改业务库、`.env`、凭证、模型或交易权限。

## 2. 首轮发现逐项修复

| 发现 | 修复结果与回归 |
| --- | --- |
| F1/P1 AP-01 未绑定具体版本 | `apply_plan_adoption` 现在要求 AP-01 交互冻结的 `material_refs` 精确包含 `proposal.plan_ref`（版本 ID + 文档 SHA），不再只比较语义哈希；同语义 v2 被替换时返回 `plan_version_not_approved`，不采纳。回归：`test_approval_binds_exact_plan_version_not_only_semantic_hash`。 |
| F2/P1 终态审计失败仍提交采纳 | coordinator 在写入采纳前先检查当前片段是否有可写的 requested/started 审计前缀；缺失时先结束 failed，不写采纳/占用/interaction.applied；审计写入在锁内异常则整笔回滚。回归：`test_missing_terminal_audit_prefix_does_not_commit_adoption`。 |
| F3/P1 旧政策配当前池代次 | stage 仍允许历史 refs 用于追溯；readiness 读取、采纳和重验统一比较当前 profile/policy/costs/venue_rules 精确引用。旧政策即使配新 generation 也返回 `plan_revalidation_required`，不会进入可实施。回归：`test_stale_policy_with_current_generation_cannot_adopt`。 |
| F4/P1 历史引用仍显示可实施 | `read_version` 对非最新版本返回 `expired`；只有最新核验能表达当前实施资格。回归：`test_historical_version_is_not_executable_after_newer_checks`。 |
| F5/P1 迟到反馈遗漏占用 | 已按“未执行且无挂单”释放后，若迟到反馈报告已执行/未知执行，占用在池锁内重新置为 `unresolved`（清空 resolution 关联）；若已有其他占用则拒绝反馈，不再返回“保留风险”却留下空槽。DB 迁移允许该单向重占用并保持历史。回归：`test_late_executed_feedback_reoccupies_released_slot`。 |
| F6/P1 市价重验失败无法保存 | 市价最大不利价改变时不再抛异常丢失核验；保存原计划参数和一条 `market_price_bound_supported=fail` 的 blocked 版本，记录当前时间和 `quote_revalidation` 来源，最新视图为 blocked、历史旧版本 expired。回归：单元 `test_market_revalidation_rejects_changed_adverse_price_bound`（现断言 blocked）、SQL `test_market_revalidation_persists_blocked_result_when_bound_changes`。 |
| F7/P2 净收益漏合约乘数 | `ManualTradePlan` 冻结 `contract_multiplier` 并纳入计划语义指纹；`calculate_net_profit(..., contract_multiplier=...)` 按乘数计算；反馈仓储传计划乘数。回归：`test_net_profit_includes_contract_multiplier`。 |
| F8/P1 同 plan_id 可替换计划正文 | stage 读取上一版本计划正文，要求同一 `plan_id` 的完整 `ManualTradePlan` 完全相同；只允许检查/清单核验版本追加，数量等正文变化返回 `manual_plan_body_immutable`。回归：`test_stage_rejects_changed_plan_body_for_same_plan_id`。 |
| F9/P2 重验返回锁前旧状态 | build/revalidate 暂存后重新读取权威 `ManualPlanView`（最新检查、adoption/commitment、池代次、服务器时刻），用该视图组装结果和模型投影；不再用锁前读取的采纳/占用/代次。回归：`test_revalidate_returns_state_from_post_stage_authoritative_view`。 |
| F10/P2 并发同请求键与锁前时钟 | 反馈和占用处理在取得池行锁后重新检查请求键；同内容并发返回首次回执，异内容才冲突。占用处理在锁内重新采样 UTC 时间，跨有效期/UTC 日界不沿用旧时钟。回归：`test_concurrent_same_feedback_returns_first_receipt`、`test_concurrent_same_resolution_returns_first_receipt`。 |
| F11/P2 占用依据/形状约束不足 | 迁移改为复合外键绑定 `(resolution_id, resolution_kind, commitment, plan, pool)`；表级 check 要求 resolved 状态必须有匹配的 `resolution_kind`，禁止 resolved 但无依据的 INSERT；处理类型与终态一一对应。读取/采纳同时核对检查行与版本文档；额外检查行测试返回 `ManualPlanStorageError`。回归：`test_commitment_cannot_reference_another_plans_resolution`、`test_resolved_commitment_requires_resolution_reference`、`test_read_rejects_extra_check_rows_not_present_in_document`。 |
| 占用契约缺口（已执行且完整平仓） | 新增 `CommitmentResolutionKind.CLOSED_AFTER_EXECUTION` 与 `PlanCommitmentState.RESOLVED_AFTER_EXECUTION`（非占用终态）。处理必须引用本计划的完整闭合执行反馈（executed、退出=入场数量、退出价/时间、无剩余风险），并明确完整平仓、无挂单、已核对交易所；成功后释放唯一槽。回归：`test_complete_execution_can_close_occupancy_with_auditable_feedback`、`test_closed_occupancy_rejects_partial_feedback`。 |

## 3. 关键接口/迁移变化

- `CommitmentResolutionKind` 增加 `closed_after_execution`；`CommitmentResolution` 增加 `execution_feedback_id`、`reported_fully_closed`。`CommitmentResolutionReceipt` 可返回 `resolved_after_execution`。
- `PlanCommitmentState` 增加 `resolved_after_execution`；仅 `active`/`unresolved` 占用唯一槽。
- `ManualTradePlan` 增加 `contract_multiplier`，计划语义指纹包含该值。
- `ManualPlanRepository` 的 stage 现在拒绝同一 `plan_id` 的不同计划正文；读取/采纳核对检查行与文档；反馈/占用处理在锁内重检请求键。
- `0028_manual_plans` 仍为同一未发布前向迁移，但修正了：
  - resolved 状态必须有 `resolution_id` + `resolution_kind`；
  - `resolution_kind` 与终态一致；
  - 复合外键禁止引用其他占用的处理记录；
  - committed resolution 可引用本计划的完整执行反馈；
  - `release_unexecuted -> unresolved` 仅允许迟到反馈重占用。
- 未新增生产依赖、外部服务或交易/账户能力；未生成 `TradeIntent`；未接入 HTTP/前端/生产 lifespan。

## 4. 验证证据

执行目录除特别说明外为 `D:/project_git/t13/backend`；`TEST_DATABASE_URL` 只在测试进程注入。

| 检查 | 完整命令 | 退出码 | 实际结果 |
| --- | --- | --- | --- |
| T13 聚焦（单元 + SQL） | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning/test_readiness.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py -q --basetemp=../.tmp/pytest/t13-rereview-focused` | 0 | 66 passed / 0 failed / 0 skipped |
| 阶段回归（规划/策略/T03/T06/T07/迁移/安全） | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning tests/research/strategies tests/persistence/test_strategy_catalog.py tests/persistence/test_planning_inputs.py tests/persistence/test_agent_segments.py tests/persistence/test_agent_interactions.py tests/persistence/test_agent_segment_recovery.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py tests/persistence/test_migrations.py tests/security -q --basetemp=../.tmp/pytest/t13-rereview-stage` | 0 | 317 passed / 0 failed / 0 skipped |
| 后端 full | 根目录 `D:/project_git/t13`：`TEST_DATABASE_URL` 注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --report .tmp/quality/t13-rereview-full-backend-3.json` | 0 | `verification=passed`；1579 collected / 1579 passed / 0 failed / 0 skipped / 0 collection errors |
| Ruff / 格式 / Pyright | `ruff check .`；`ruff format --check .`；`pyright` | 0 | 全通过；Pyright 0 errors |
| 架构 / 迁移 | `python -m scripts.check_architecture`；`alembic heads` | 0 | architecture `status=passed`、`files_scanned=98`、`findings=[]`；head `0028_manual_plans` |

证据路径：`.tmp/quality/t13-rereview-full-backend-3.json`、`.tmp/pytest/t13-rereview-focused`、`.tmp/pytest/t13-rereview-stage`。

测试库为临时 PostgreSQL 17 容器，本机回环、固定测试库/受限角色，通过 `scripts.check_test_database` 只读身份预检；未指向业务库，验证后回收。

## 5. 未验证与重点复审位置

- 未执行前端、HTTP/SSE、浏览器 e2e、生产 lifespan/worker/MCP 装配；T13 未接入这些层。
- 未调用真实模型/MCP/私有账户/交易执行；无真实收益证据。
- 市价阻断核验以失败检查版本保存，未运行新的 T12 报价求解；请确认该失败事实/原因足以满足 F6，且不会把旧数量当作当前可实施。
- `closed_after_execution` 是新增占用契约；请重点审查其状态/迁移/反馈引用是否符合 FR-17 与 HN-15，以及是否给 T14 前端/API 留下不清晰的状态。
- 请重点复核：F1 的精确 `material_refs`、F2 的审计预检与回滚、F3 的当前 refs 比较、F8 的正文字段不可变、F9 的暂存后重读、F10 的池锁内请求重放、F11 的复合外键/状态形状/检查行核对。
- 未验证业务库迁移、生产时钟/跨日集成、真实用户资料和产品规则持续可用性。

本轮开发自测为 `verified`；正式审查仍为 `awaiting_review`，不进入 T14。
