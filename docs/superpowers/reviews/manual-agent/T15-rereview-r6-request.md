# T15 R6 复审请求：R5-1–R5-2 修复

- 任务/审查单元：T15（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T15-rereview-6198763.md`（对 `6198763`/tree `87018bf` 判 `changes_requested`：2 项 P2；R4-1、R4-3 关闭）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、契约 v1.1（新增 C8.14）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（不预填通过；T16 继续暂停）
- 后续：R6 复审结论为 `changes_requested`（报告 `T15-rereview-badf490.md`）；R7 修复与复审范围见 `T15-rereview-r7-request.md`。本文件保留 R6 受审范围历史，不表示当前实现 tip。

## 1. 修复提交与准确范围

- 工作区：`D:/project_git/t15`；分支 `t15-frontend-workbench`
- 首轮受审：`450bbac`；R1：`a9202a4`；R2：`88bc376`；R3：`db00b46`；R4：`1497fe2`；R5：`6198763`（tree `87018bf`）；R5 文档包：`54b1e30`
- **R6 修复 tip**：`badf490486372bf7a4ffd904b28f03f7a3be09eb`
- **R6 tree**：`17758b9c51ca5b36283a22b573503e23436012f3`
- **R6 修复范围**：`54b1e30..badf490`（2 个文件，+102/−20；仅后端仓储与测试，前端无改动）
- 审查包文档（本文件、R5 复审报告、契约/计划/进度/状态/README/AGENTS 同步）为 `badf490` 之后的独立文档提交，不改变实现 tip；本文件不能自引用所在提交哈希，最终文档提交以 `git log` 和交付回复为准。
- 未合并、未推送、未部署；未修改 `.env`、凭证、业务库、依赖或迁移。

## 2. 逐项修复与回归

| 编号 | 修复 | 回归证据 |
| --- | --- | --- |
| **R5-1 P2 合法旧规则被误拒** | 历史 DecimalText 恢复不再统一替换为 `1`：负零保留 `0`，旧正值钳到当前合法上限 `30 个 1`，旧负值钳到负上限；规则/资料的 min/max 等字段因此保留“大值”关系。 | `test_legacy_rule_upper_bound_preserves_valid_interval`：min_price=2、max_price=30 个 1 加 0.1 的旧规则返回 `planning_legacy_snapshot`；`test_legacy_rule_invalid_historical_interval_is_rejected`：min 旧上界、max=2 的非法历史区间仍为完整性错误。 |
| **R5-2 P2 无关契约错误仍恢复** | 恢复校验改用完整快照构造器/封存路径：policy 走 `PlanningRiskPolicy.build`，cost 走 `CostAssumptions.build`（执行 `_validate_local_expiry`），profile 走 `_seal_snapshot`（执行有效期、冷却、保证金、跨字段校验），rule 继续走 `VenueRuleSnapshot.build`。 | `test_legacy_profile_active_cooldown_without_deadline_is_rejected`：旧负零 + active 冷却无截止时间被拒；`test_legacy_cost_expiry_beyond_local_limit_is_rejected`：旧负零 + 24 小时有效期被拒；`test_legacy_cost_with_legal_negative_zero_recovers` 与既有 profile 正例仍可恢复。 |
| 已关闭项 | R4-1 领域错误保留、R4-3 旧政策下成本引用校验、R3-3 四读取器原始指纹、R2-1 基线、R2-3 知识文档归档、R1-3 并发 CSRF、F1/F2/F5/F6/F7 回归继续保留。 | 后端聚焦 131 passed；前端完整 Vitest 364 passed。 |

## 3. 接口/后端契约影响

- 恢复分类的旧数值规范化改为“保留大小关系”的钳制，不改变新写入边界；旧上界仍不会作为新值写回。
- profile/policy/cost/rule 的恢复候选现在都经过对应完整快照模型/构造器校验，包括有效期、冷却、保证金、上下限等跨字段约束。
- 不新增数据库 schema、依赖或迁移，不改旧记录；纯 legacy 仍返回池代次、refs=None，缺失/错误成本或无关契约错误继续按完整性拒绝。
- 旧版快照完整业务值仍不可直接读取/复用；用户必须重新填写并创建新版本。

## 4. 验证

执行目录：`D:/project_git/t15/frontend` 与 `D:/project_git/t15/backend`。前端测试进程 `NODE_ENV=test`，生产 build 使用默认 production；后端测试使用主工作区已安装依赖的解释器并仅注入 `PYTHONPATH=D:/project_git/t15/backend/src`，未修改依赖文件。命令为 PowerShell 语法。

| 检查 | 完整命令 | 退出码 | 实际结果 | 证据 |
| --- | --- | --- | --- | --- |
| R6 后端共享/规划/历史兼容/仓储恢复聚焦 | `pytest tests/shared/test_agent_types.py tests/trade_planning/test_legacy_snapshot_read.py tests/trade_planning/test_planning_repository_recovery.py tests/agent_runs/test_contracts.py tests/trade_planning/test_inputs.py tests/trade_planning/test_sizing.py tests/trade_planning/test_risk_checks.py tests/trade_planning/test_checklist.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py -q` | 0 | 131 passed | `.tmp/quality/t15-r6-backend-contracts.txt` |
| 后端 Ruff/Format/Pyright | `ruff check`；`ruff format --check`；`pyright --venvpath <主工作区 backend>` | 0 | 全部通过 | `.tmp/quality/t15-r6-backend-*.txt` |
| R6 完整 Vitest | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot` | 0 | 48 files / 364 tests passed；有既有 act 警告，未失败 | `.tmp/quality/t15-r6-full.txt` |
| Lint | `npm run lint` | 0 | 无错误 | `.tmp/quality/t15-r6-lint.txt` |
| Typecheck | `npm run typecheck` | 0 | 无错误 | `.tmp/quality/t15-r6-typecheck.txt` |
| 生产 build | `npm run build` | 0 | 256 modules；`index-*.js` 809.76 kB（gzip 239.69 kB）；仅既有 >500 kB chunk 警告 | `.tmp/quality/t15-r6-build.txt` |
| 统一前端 full 档 | 根目录 `Remove-Item Env:NODE_ENV; uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-r6-verify-frontend.json` | 0 | `verification=passed`，8 项 passed | `.tmp/quality/t15-r6-verify-frontend.json` |

## 5. 未验证、已知限制与重点复审

**未验证/未执行**：

- 真实浏览器双标签页 Cookie/CSRF 竞态；由前端固定响应测试证明。
- 真实后端 HTTP/SSE、真实 PostgreSQL、业务库迁移/部署；`TEST_DATABASE_URL` 未配置，未运行后端 full。
- 浏览器 e2e、响应式/可访问性视觉检查；真实模型/MCP。
- 真实 PostgreSQL 中的旧快照；本轮使用真实领域模型、仓储方法和替身会话。
- 历史快照完整业务值不可直接读取/复用，只提供经验证原始指纹与身份绑定的受控新版本恢复。

**重点复审**：

1. R5-1：旧上界值是否只作为恢复校验占位且保留上下限关系；合法旧规则区间是否恢复、非法历史区间是否阻断；新写入边界是否未放宽。
2. R5-2：profile/policy/cost/rule 是否都经过完整快照约束（有效期、冷却、保证金、上下限）；active 冷却无截止时间、24 小时成本有效期是否拒绝；合法旧负零正例是否仍可恢复。
3. 回归：R4-1 409 领域错误、R4-3 成本引用、R3-3 原始指纹、R2-1 基线、R2-3 知识归档是否保持关闭。

## 6. 结论边界

- 开发自测 `verified` 仅表示 R6 修复、后端聚焦、前端完整验证与静态检查完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；未合并/推送/部署，未开始 T16。
- 请以 `54b1e30..badf490`（tree `17758b9`）为 R6 代码审查范围，并结合报告 `T15-rereview-6198763.md` 独立复审；本材料不替代正式结论。
