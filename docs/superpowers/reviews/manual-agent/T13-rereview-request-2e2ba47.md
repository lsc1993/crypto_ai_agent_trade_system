# T13 第二十二次复审请求：MM1–MM3 修复

- 审查单元：T13（D4-P）
- 前序结论：连续 `changes_requested`
- 第九次受审实现：`1fa32854cd364e5f50d7d5767c13de1925c9d705`
- 第九次复审材料：`1d1f8885ae2979214e17e19321de19434fed1546`
- 本轮修复实现 tip：`2e2ba47bb31705185edf7db4fb56b07af624f163`（`fix: exclude corrected T13 history from candidates`）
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
| 第九次复审 tip | `1fa32854cd364e5f50d7d5767c13de1925c9d705` |
| 第九次复审材料 | `1d1f8885ae2979214e17e19321de19434fed1546` |
| 本轮修复 tip | `2e2ba47bb31705185edf7db4fb56b07af624f163` |
| 本轮修复代码范围 | `1fa3285..2e2ba47`：9 个后端实现/测试文件，+2679/-81 |
| 累计代码范围 | `e23528b..2e2ba47`：20 个后端源码/测试/迁移文件，+13310/-45 |
| 迁移 head | `0028_manual_plans` |
| 主工作区 | `D:/project_git/crypto_ai_agent_trade_system`（`main`，干净；未合并/推送/部署） |

第九次复审报告保留为 `docs/superpowers/reviews/manual-agent/T13-rereview-1fa3285.md`。未修改业务库、`.env`、凭证、模型或交易权限。

## 2. AA1–AA5 修复

| 发现 | 修复与回归 |
| --- | --- |
| AA1/P1 时间满足但数量不足 | closed 按“入场时间 + 入场价 + 入场数量”分组，同一成交的进度反馈只取最新剩余量，不同成交剩余量累加；closed 退出数量必须覆盖全部待协调数量。数量不足样本保持阻断，覆盖相同成交的多次进度反馈不重复累计；增加 `corrected_feedback_ids` 与 join 审计，显式更正误报后才能跳过原风险。回归：`test_closed_basis_must_cover_outstanding_quantity`、`test_closed_can_audit_correct_misreported_quantity`。 |
| AA2/P2 仅报告入场后无法完成 | 对已执行、仅报告入场且没有 `exit_at` 的风险行，closed 需引用同一 `entry_at`/`entry_price` 的完整成交，并满足数量覆盖后允许平仓；已有较晚退出时间的风险仍按时间与数量双重校验。回归：`test_entry_only_feedback_can_be_completed_by_same_trade`。 |
| AA3/P2 相同时间戳挂旧处理 | 风险行首次 INSERT/UPDATE 的触发器同时比较处理与反馈的 `pool_generation`，并要求处理创建时间不早于风险事实；相同时间戳但旧代次处理被拒。保留合法同事务批量结算。回归：`test_risk_feedback_rejects_old_resolution_same_timestamp`；原时间早于风险用例保持通过。 |
| AA4/P2 多条未知无法一次协调 | `clarified_feedback_ids` 支持一次绑定多条旧未知；新增 `manual_plan_resolution_clarifications` 审计 join 表，逐条保存处理/反馈关联。仍对每条要求同计划、open、无成交时间；未澄清行继续阻断。回归：`test_resolution_can_clarify_multiple_unknown_feedback`；单条 closed/carried 用例保持通过。 |
| AA5/P2 UTC 零点边界 | `build_sql_request` 的 `daily_risk_as_of` 从资料声明日派生，而不是从评估时刻派生；00:00–00:04 UTC 声明前一日资料时不再构造失败。回归：`test_build_sql_request_handles_utc_midnight`；专门过期资料用例保留。 |

## 3. CC1–CC4 修复

| 发现 | 修复与回归 |
| --- | --- |
| CC1/P1 同参数独立成交被合并 | 分组身份加入结构化 `trade_ref`；无 trade_ref 时退出量下降视为另一笔成交，不能合并结算。平 A 后 B 的剩余风险保留并继续阻断。回归：`test_same_parameter_trades_are_not_merged_when_quantity_falls`、`test_trade_ref_distinguishes_same_parameter_trades`。 |
| CC2/P2 全计划最新反馈限制过早平仓 | 只要求所选反馈是其**成交组**的最新完整反馈，不再要求全计划最新；支持先保存 A/B 两份完整反馈，再逐笔办理。同组后续反馈仍使旧依据失效。回归：`test_older_complete_feedback_can_close_its_own_trade`。 |
| CC3/P2 回执无法区分部分结算 | 处理记录新增 `remaining_risk`，`CommitmentResolutionReceipt.remaining_risk` 与 `PlanCommitment.risk_hold` 暴露剩余风险；重放读取历史记录中的结果。回归：`test_same_parameter_trades_are_not_merged_when_quantity_falls` 及回执/视图断言。 |
| CC4/P2 已完成处理可追加不实审计关联 | 新增关联插入触发器：处理必须是 closed/carried，反馈必须先于处理、代次不超前，未知/已知性质匹配，且风险行确实由本条 resolution 结算；不可向旧处理追加关联。回归：`test_audit_relation_cannot_attach_to_old_resolution`。 |

## 4. DD1–DD4 修复

| 发现 | 修复与回归 |
| --- | --- |
| DD1/P1 无 trade_ref 同参数独立成交 | 无 trade_ref 时同参数风险归属不唯一，closed 明确拒绝自动结算，必须先提供结构化 trade_ref 或显式协调；不会按读取顺序/退出量猜测。回归：`test_same_parameter_without_trade_ref_remains_blocked`、`test_trade_ref_distinguishes_same_parameter_trades`。 |
| DD2/P1 同一 trade_ref 的矛盾后续反馈 | trade_ref 存在时身份只取引用，后续数量/状态变化也会使旧完整依据失效，最新组内依据才可使用。回归：`test_same_trade_ref_later_fact_invalidates_complete_basis`。 |
| DD3/P2 另一组风险序号阻止合法平仓 | 移除按当前 hold 反馈与全计划序号比较的旧触发器检查；覆盖校验由本次匹配组的完整依据和结算绑定承担，A/B 两组按任意顺序均可结算并更新 remaining_risk。回归：`test_two_trade_groups_can_close_after_complete_feedback_order`。 |
| DD4/P2 事后追加未声明更正 | 处理记录保存声明的 clarified/corrected ID 列表；关联插入触发器要求 ID 与关系类型都在声明集合内，并继续核对结算绑定。正常结算不能被追加更正；显式澄清/更正、回滚和重放保留原始集合。回归：`test_normal_resolution_cannot_append_undeclared_correction`。 |

## 5. EE1–EE3 修复

| 发现 | 修复与回归 |
| --- | --- |
| EE1/P1 混合引用错误结算 | 无引用 closed 依据在相同入场参数下存在任何带引用组或其他候选时一律拒绝；明确 trade_ref 后只结算对应组。回归：`test_mixed_trade_ref_attribution_is_ambiguous_for_untagged_close`。 |
| EE2/P2 数据库跨组/旧依据结算 | 处理记录声明本次结算的反馈 UUID 集合；风险行触发器要求成员匹配，并对 closed 校验完整依据序号不早于风险事实。回归：`test_resolution_cannot_settle_risk_not_declared_by_it`；合法 A/B 顺序继续通过。 |
| EE3/P2 声明数组含 NULL | 成员比较使用 `COALESCE(..., false)`，NULL 元素不会被当作匹配；clarified/corrected 分别校验声明集合。 |

## 6. FF1–FF4 修复

| 发现 | 修复与回归 |
| --- | --- |
| FF1/P1 歧义旧依据复用 | 无引用 closed 依据的归属从完整反馈历史（含已结算反馈）推导，而非只依赖当前 open 行；A 的无引用依据在 A 结算后仍因历史存在带引用 A 而拒绝，不能转而结算 B。回归：`test_ambiguous_old_basis_remains_blocked_after_other_trade_closes`。 |
| FF2/P2 数据库结算/占位矛盾 | 风险触发器比较结算依据与风险反馈的 `tradeRef`/入场字段，普通 closed 不能跨组；占用转终态且 hold=false 时数据库检查仍有 open 风险，遗漏结算会回滚。 |
| FF3/P2 NULL 声明成员 | clarified/corrected 成员比较也使用 `COALESCE(..., false)`；含 NULL 的声明不能匹配未声明关联。 |
| FF4/P2 显式澄清晚到未知 | closed 的序号/身份比较跳过本次声明澄清/更正的反馈，由仓储显式人工声明处理；普通较晚风险仍拒绝旧依据。回归：`test_closed_can_clarify_later_unknown_feedback`。 |

## 7. GG1–GG4 修复

| 发现 | 修复与回归 |
| --- | --- |
| GG1/P2 触发器 JSON 字段名错误 | 触发器改用仓储实际写出的 snake_case 字段（`trade_ref`、`entry_at`、`entry_price`、`entry_quantity`），INSERT/UPDATE 都按成交身份校验。 |
| GG2/P2 终态后插入 open 风险 | 风险 insert/update 增加延迟约束触发器，事务提交时检查终态且 `risk_hold=false` 的计划不能有 open 风险；正常仓储先插风险后置 hold 的流程保持。 |
| GG3/P2 已知成交冒作澄清 | 风险触发器先验证 clarified 必须是未知反馈、corrected 必须是已执行反馈，再给予序号/身份豁免；延迟约束要求声明的澄清/更正必须存在对应审计关联。 |
| GG4/P2 同引用晚到未知澄清 | 同组成交的后续反馈扫描跳过本次显式声明的 clarified/corrected ID，带引用的晚到未知可正常协调；未声明后续普通风险仍使旧依据失效。回归：`test_closed_can_clarify_later_unknown_feedback`。 |

## 8. HH1–HH3 修复

| 发现 | 修复与回归 |
| --- | --- |
| HH1 同引用补齐入场事实 | 数据库 closed 身份检查在存在 trade_ref 时只比较稳定引用，不再要求历史入场字段相等；无引用仍比较入场事实。回归：`test_same_trade_ref_can_fill_missing_entry_price`。 |
| HH2 并发 open/hold 漏拦 | 风险行触发器与占用触发器按 plan_id 获取事务级 advisory lock，固定并发写入顺序；延迟检查读取当前行版本。 |
| HH3 同事务误拒 | open-risk 延迟触发器在提交时重新查询风险行的当前 `resolved_at`，不再使用 INSERT 事件的旧值；同事务先插入后结算不再误拒。 |

## 9. II1–II3 修复

| 发现 | 修复与回归 |
| --- | --- |
| II1 数据库错挂/多候选 | 无引用 closed 依据拒绝结算带引用风险；结算集合中同入场事实的无引用风险数量超过一条时拒绝，唯一可归属路径保留。 |
| II2 REPEATABLE READ 并发 | 风险/占用写入触发器明确拒绝非 `read committed` 隔离级别；默认级别保留 advisory lock 序列化。 |
| II3 同引用缺数量/时刻 | 存在 trade_ref 时，风险行缺少入场数量/时刻仍可归组，由后续完整依据补齐；无引用仍要求完整入场事实。 |

## 10. JJ1–JJ4 修复

| 发现 | 修复与回归 |
| --- | --- |
| JJ1 漏填入场量 | 同引用组使用历史明确提供的最大入场量，后续漏填不能抹去已报告数量；完整依据仍须覆盖剩余量。 |
| JJ2 较早未知被普通结算 | 风险分组要求 `executed=True`，未知执行必须显式澄清；声明后跳过并写关联。 |
| JJ3 无引用多候选 | 增加提交时延迟唯一性检查，统计同参数无引用风险事实，超过一条即拒绝，不依赖声明子集或插入顺序。 |
| JJ4 显式协调被混合引用拒绝 | 数据库无引用分支跳过本次声明的 clarified/corrected 反馈，避免把人工协调当普通候选；性质/关联校验保留。 |

## 11. KK1–KK4 修复

| 发现 | 修复与回归 |
| --- | --- |
| KK1 矛盾累计数量 | 同引用组保留历史最大入场量；最新累计退出量超过该数量时直接拒绝，不再把负差值截零。 |
| KK2 未知风险普通结算 | 数据库普通风险分支要求反馈执行状态为 true，未知必须列入 clarified 并产生关联。 |
| KK3 无引用唯一性 | 提交时延迟检查统计同入场事实的全部风险（含带引用候选），并在风险行追加/结算时复核，覆盖跨事务和混合引用。 |
| KK4 显式更正被计入候选 | 无引用唯一性计数排除本次声明 clarified/corrected 的反馈，只对仍需普通归属的事实判断唯一性。 |

## 12. LL1–LL4 修复

| 发现 | 修复与回归 |
| --- | --- |
| LL1 漏填退出量/入场量 | 同引用组从完整反馈历史取最大明确入场量和累计退出量；最终完整依据必须同时覆盖两者，空值不能抹去历史数量。 |
| LL2 完整依据补齐入场量 | 历史数量比较纳入本次完整依据自身明确报告的入场/退出量；12/12 可覆盖历史 10/12，1/1 仍拒绝。 |
| LL3 反馈历史候选 | 数据库唯一性检查在风险行之外统计同入场参数的反馈成交身份，排除已审计更正，带引用无风险行的成交也参与候选。 |
| LL4 历史更正排除 | 唯一性检查排除已提交的 corrected 关联，历史误报不会再次计为普通候选。 |

## 13. MM1–MM3 修复

| 发现 | 修复与回归 |
| --- | --- |
| MM1 历史更正重新计数 | 仓储历史身份/数量集合排除已提交 corrected 关联；数据库 matching_risks 计数也排除历史 corrected 行。 |
| MM2 `untagged` 身份碰撞 | SQL 身份键使用 `null`/`ref:` 前缀区分缺失引用与真实字符串，处理侧和风险侧计数一致。 |
| MM3 历史数量依赖 open 行 | 历史最大入场/退出比较移到匹配组之外；即使只有澄清声明、没有普通 open 行，也执行同一数量标准。 |

## 14. 关键实现

- closed 风险覆盖现在同时检查时间与数量：同一入场事实取最新进度，不同入场事实累加剩余量；`feedback.exit_quantity` 必须解释全部 active 风险。
- 仅入场反馈若已确认执行，可由同一入场价/时间的完整成交补齐；没有入场时间的未知仍必须走 `clarified_feedback_id`/`clarified_feedback_ids`。
- 风险事实触发器同时校验 `created_at` 和 `pool_generation`，消除固定时钟下相同时间戳的旧处理绕过。
- `clarified_feedback_ids` 经契约去重后逐条校验，resolution 记录保留首条兼容字段，join 表保存全部澄清关系；原始未知反馈与风险行不被删除。
- SQL 资料风险日期改用声明日；`SQL_NOW` 的 UTC 零点边界不再产生“声明日早于风险日期”的无效请求。

## 15. 验证证据

执行目录除特别说明外为 `D:/project_git/t13/backend`；`TEST_DATABASE_URL` 只在测试进程注入。

| 检查 | 完整命令 | 退出码 | 实际结果 |
| --- | --- | --- | --- |
| T13 聚焦（单元 + SQL） | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning/test_readiness.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py -q --basetemp=../.tmp/pytest/t13-mm-focused` | 0 | 130 passed / 0 failed / 0 skipped |
| 阶段回归 | `TEST_DATABASE_URL` 注入；`uv run --locked --no-sync pytest tests/trade_planning tests/research/strategies tests/persistence/test_strategy_catalog.py tests/persistence/test_planning_inputs.py tests/persistence/test_agent_segments.py tests/persistence/test_agent_interactions.py tests/persistence/test_agent_segment_recovery.py tests/persistence/test_manual_plan_commitments.py tests/persistence/test_manual_plan_revalidation.py tests/persistence/test_manual_plan_review_fixes.py tests/persistence/test_migrations.py tests/security -q --basetemp=../.tmp/pytest/t13-mm-stage` | 0 | 381 passed / 0 failed / 0 skipped |
| 后端 full | 根目录 `D:/project_git/t13`：`TEST_DATABASE_URL` 注入；`uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --timeout 3000 --report .tmp/quality/t13-mm-full-backend.json` | 0 | `verification=passed`；1643 collected / 1643 passed / 0 failed / 0 skipped / 0 collection errors |
| Ruff / 格式 / Pyright | `ruff check .`；`ruff format --check .`；`pyright` | 0 | 全通过；Pyright 0 errors |
| 架构 / 迁移 | `python -m scripts.check_architecture`；`alembic heads` | 0 | architecture `status=passed`、`files_scanned=98`、`findings=[]`；head `0028_manual_plans` |
| quick 后端 | 根目录 `D:/project_git/t13`：`TEST_DATABASE_URL` 注入；`uv run --project backend --locked --no-sync python scripts/verify.py quick --component backend --report .tmp/quality/t13-mm-quick-final.json` | 0 | 1308 passed / 0 failed / 0 skipped |

证据：`.tmp/quality/t13-mm-full-backend.json`、`.tmp/pytest/t13-mm-focused`、`.tmp/pytest/t13-mm-stage`。

测试库为临时 PostgreSQL 17 容器，本机回环、固定测试库/受限角色，通过 `scripts.check_test_database` 只读身份预检；未指向业务库，验证后回收。

## 16. 未验证与重点复审

- 未执行前端、HTTP/SSE、浏览器 e2e、生产 lifespan/worker/MCP 装配；未调用真实模型/MCP/私有账户/交易执行；无真实收益证据。
- 请重点复核 AA1 数量分组、AA2 仅入场补齐、AA3 相同时间戳的代次校验、AA4 多条澄清 join 审计、AA5 UTC 零点日期。
- `manual_plan_resolution_clarifications`、`clarified_feedback_ids` 和风险触发器均为 `0028_manual_plans` 未发布迁移内的同步修改，未应用到业务库。
- 未验证生产时钟/跨日集成、真实用户资料或公开规则持续可用性。

开发自测为 `verified`；正式审查仍为 `awaiting_review`，不进入 T14。
