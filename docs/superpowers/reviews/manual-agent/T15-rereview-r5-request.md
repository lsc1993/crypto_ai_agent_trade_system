# T15 R5 复审请求：R4-1–R4-3 修复

- 任务/审查单元：T15（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T15-rereview-1497fe2.md`（对 `1497fe2`/tree `80bd902` 判 `changes_requested`：R4-1 P1 + R4-2/R4-3 P2；R3-3 关闭）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、契约 v1.1（新增 C8.13）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（不预填通过；T16 继续暂停）
- 后续：R5 复审结论为 `changes_requested`（报告 `T15-rereview-6198763.md`）；R6 修复与复审范围见 `T15-rereview-r6-request.md`。本文件保留 R5 受审范围历史，不表示当前实现 tip。

## 1. 修复提交与准确范围

- 工作区：`D:/project_git/t15`；分支 `t15-frontend-workbench`
- 首轮受审：`450bbac`；R1：`a9202a4`；R2：`88bc376`；R3：`db00b46`；R4：`1497fe2`（tree `80bd902`）；R4 文档包：`c6a1078`
- **R5 修复 tip**：`6198763027f518d8b85c1c66a9eb2d89f972b62b`
- **R5 tree**：`87018bf29667ae76ce6b8a69acea3511d239aea2`
- **R5 修复范围**：`c6a1078..6198763`（3 个文件，+493/−68；仅后端仓储与测试，前端无改动）
- 审查包文档（本文件、R4 复审报告、契约/计划/进度/状态/README/AGENTS 同步）为 `6198763` 之后的独立文档提交，不改变实现 tip；本文件不能自引用所在提交哈希，最终文档提交以 `git log` 和交付回复为准。
- 未合并、未推送、未部署；未修改 `.env`、凭证、业务库、依赖或迁移。

## 2. 逐项修复与回归

| 编号 | 修复 | 回归证据 |
| --- | --- | --- |
| **R4-1 P1 领域错误保留** | `get_current_profile`/`get_current_policy` 先捕获并原样抛出 `PlanningInputError`，再处理其他 ValueError/TypeError；`planning_legacy_snapshot` 经既有路由映射保持 409，不再包装成 `planning_input_unavailable` 503。完整性错误同样保留。 | `test_current_policy_get_preserves_legacy_domain_error`、`test_current_profile_get_preserves_legacy_domain_error`：真实仓储方法+替身会话返回 code `planning_legacy_snapshot`；`test_current_policy_get_still_blocks_integrity_error` 仍为完整性错误。 |
| **R4-2 P2 恢复格式限定** | `_verify_raw_snapshot` 先用 `VersionRef` 校验 ref 结构并拒绝额外字段；恢复扫描只覆盖各模型声明的 DecimalText 字段，不再把 `source` 等文本的 `"-0"` 当旧数值；恢复前拒绝额外顶层字段，并用 policy/profile/margin/cost 字段模型和 `VenueRuleSnapshot.build` 校验其余字段与业务约束。 | `test_legacy_recovery_rejects_extra_ref_fields`、`test_rule_text_looking_like_negative_zero_is_not_legacy`、`test_rule_with_plain_negative_zero_source_reads_normally`、既有 `test_legacy_recovery_rejects_unrelated_contract_error`；合法旧负零/旧上界仍返回 `planning_legacy_snapshot`。 |
| **R4-3 P2 旧政策不掩盖成本损坏** | 视图读取不再在首个 legacy 时整体返回。policy/profile/rule 的 legacy 状态被记录后，继续查询并校验成本行；缺失成本、错误指纹仍抛 `planning_integrity_violation`，只有纯 legacy 组合返回 `pool + refs=None + legacy=True`。 | `test_legacy_policy_does_not_mask_missing_referenced_cost`、`test_legacy_policy_does_not_mask_tampered_referenced_cost`：均抛完整性错误且成本查询执行一次；`test_legacy_policy_with_valid_cost_returns_legacy_view`：valid cost 时 legacy 视图、池代次 2、refs None。 |
| 已关闭项 | R3-3 四读取器原始指纹、R2-1 稳定基线、R2-3 知识文档归档、R1-3 并发 CSRF、F1/F2/F5/F6/F7 回归继续保留。 | 后端聚焦 126 passed；前端完整 Vitest 364 passed。 |

## 3. 接口/后端契约影响

- `get_current_profile`/`get_current_policy` 不再把领域 `PlanningLegacySnapshotError`/`PlanningIntegrityError` 包装成仓储不可用；HTTP 路由对 `planning_legacy_snapshot` 返回 409，完整性错误保持阻断。
- 恢复分类新增 ref 结构、声明字段范围、顶层字段和业务约束校验；不新增数据库 schema、依赖或迁移，不改旧记录。
- 视图在 legacy 状态下仍验证可独立核对的行/索引/引用；纯 legacy 才返回 `legacy=True` 和空 refs。
- 旧版快照完整业务值仍不可直接读取/复用；用户必须重新填写并创建新版本。

## 4. 验证

执行目录：`D:/project_git/t15/frontend` 与 `D:/project_git/t15/backend`。前端测试进程 `NODE_ENV=test`，生产 build 使用默认 production；后端测试使用主工作区已安装依赖的解释器并仅注入 `PYTHONPATH=D:/project_git/t15/backend/src`，未修改依赖文件。命令为 PowerShell 语法。

| 检查 | 完整命令 | 退出码 | 实际结果 | 证据 |
| --- | --- | --- | --- | --- |
| R5 后端共享/规划/历史兼容/仓储恢复聚焦 | `pytest tests/shared/test_agent_types.py tests/trade_planning/test_legacy_snapshot_read.py tests/trade_planning/test_planning_repository_recovery.py tests/agent_runs/test_contracts.py tests/trade_planning/test_inputs.py tests/trade_planning/test_sizing.py tests/trade_planning/test_risk_checks.py tests/trade_planning/test_checklist.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py -q` | 0 | 126 passed | `.tmp/quality/t15-r5-backend-contracts.txt` |
| 后端 Ruff/Format/Pyright | `ruff check`；`ruff format --check`；`pyright --venvpath <主工作区 backend>` | 0 | 全部通过 | `.tmp/quality/t15-r5-backend-*.txt` |
| R5 完整 Vitest | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot` | 0 | 48 files / 364 tests passed；有既有 act 警告，未失败 | `.tmp/quality/t15-r5-full.txt` |
| Lint | `npm run lint` | 0 | 无错误 | `.tmp/quality/t15-r5-lint.txt` |
| Typecheck | `npm run typecheck` | 0 | 无错误 | `.tmp/quality/t15-r5-typecheck.txt` |
| 生产 build | `npm run build` | 0 | 256 modules；`index-*.js` 809.76 kB（gzip 239.69 kB）；仅既有 >500 kB chunk 警告 | `.tmp/quality/t15-r5-build.txt` |
| 统一前端 full 档 | 根目录 `Remove-Item Env:NODE_ENV; uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-r5-verify-frontend.json` | 0 | `verification=passed`，8 项 passed | `.tmp/quality/t15-r5-verify-frontend.json` |

## 5. 未验证、已知限制与重点复审

**未验证/未执行**：

- 真实浏览器双标签页 Cookie/CSRF 竞态；由前端固定响应测试证明。
- 真实后端 HTTP/SSE、真实 PostgreSQL、业务库迁移/部署；`TEST_DATABASE_URL` 未配置，未运行后端 full。
- 浏览器 e2e、响应式/可访问性视觉检查；真实模型/MCP。
- 真实 PostgreSQL 中的旧快照；本轮使用真实仓储方法、真实领域模型与替身会话。
- 历史快照完整业务值不可直接读取/复用，只提供经验证原始指纹与身份绑定的受控新版本恢复。

**重点复审**：

1. R4-1：profile/policy GET 是否保留 `planning_legacy_snapshot` 领域身份并经路由返回 409；完整性错误是否仍阻断；页面是否能取得代次并创建新版本。
2. R4-2：ref 额外字段、额外顶层字段、非 DecimalText 文本负零、无关契约错误是否都停止恢复；合法旧负零/旧上界是否仍可恢复；规则完整 build 校验是否覆盖业务约束。
3. R4-3：legacy policy/profile/rule 状态下是否仍执行成本查询；缺失/错误指纹成本是否阻断；纯 legacy 组合是否只返回空 refs 与真实池代次。

## 6. 结论边界

- 开发自测 `verified` 仅表示 R5 修复、后端聚焦、前端完整验证与静态检查完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；未合并/推送/部署，未开始 T16。
- 请以 `c6a1078..6198763`（tree `87018bf`）为 R5 代码审查范围，并结合报告 `T15-rereview-1497fe2.md` 独立复审；本材料不替代正式结论。
