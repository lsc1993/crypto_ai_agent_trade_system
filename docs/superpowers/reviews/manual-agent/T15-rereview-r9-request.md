# T15 R9 复审请求：R8-1–R8-2 修复

- 任务/审查单元：T15（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T15-rereview-5d75297.md`（对 `5d75297`/tree `a00cdc7` 判 `changes_requested`：2 项 P2；R7-1 至 R7-3 关闭）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、契约 v1.1（新增 C8.17）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（不预填通过；T16 继续暂停）
- 后续：R9 复审结论为 `changes_requested`（报告 `T15-rereview-b517bf8.md`）；R10 修复与复审范围见 `T15-rereview-r10-request.md`。本文件保留 R9 受审范围历史，不表示当前实现 tip。

## 1. 修复提交与准确范围

- 工作区：`D:/project_git/t15`；分支 `t15-frontend-workbench`
- 首轮受审：`450bbac`；R1：`a9202a4`；R2：`88bc376`；R3：`db00b46`；R4：`1497fe2`；R5：`6198763`；R6：`badf490`；R7：`471fc01`；R8：`5d75297`（tree `a00cdc7`）；R8 文档包：`a98b4ef`
- **R9 修复 tip**：`b517bf8cf80aafef84fabff91196da5a19f70875`
- **R9 tree**：`5fef9620adb00346220faa1f2cef4d6e5f4f42a6`
- **R9 修复范围**：`a98b4ef..b517bf8`（2 个文件，+120/−22；仅后端仓储与测试，前端无改动）
- 审查包文档（本文件、R8 复审报告、契约/计划/进度/状态/README/AGENTS 同步）为 `b517bf8` 之后的独立文档提交，不改变实现 tip；本文件不能自引用所在提交哈希，最终文档提交以 `git log` 和交付回复为准。
- 未合并、未推送、未部署；未修改 `.env`、凭证、业务库、依赖或迁移。

## 2. 逐项修复与回归

| 编号 | 修复 | 回归证据 |
| --- | --- | --- |
| **R8-1 P2 规则规范正文指纹** | 规则恢复在原文 SHA256/ref/行绑定之外，按历史语义生成规范正文：decimal 去前导/尾零、负零保留 `-0`、`source`/`trading_status` strip、UTC 统一 `Z`，重新计算内容 SHA256 并与行/引用指纹比较。 | `test_legacy_rule_rejects_noncanonical_decimal_body`（`"02.00"`）与 `test_legacy_rule_rejects_noncanonical_source_body`（`" synthetic "`）均完整性拒绝；合法旧负零/旧上界/1e-18 步长正例继续通过。 |
| **R8-2 P2 非规则原文校验** | profile/policy/cost 恢复先逐字段校验历史十进制原文格式与规范文本（科学计数法、19 位小数、前导零/尾零不规范拒绝）；当前已接受值不再缩放，仅旧超界值做恢复占位，再走完整快照构造器/封存路径校验范围/跨字段。 | `test_legacy_profile_accepts_tiny_planning_capital`（1e-18）、`test_legacy_profile_accepts_historical_capital_above_limit`（M+2）恢复；`test_legacy_profile_rejects_scientific_notation`（`"1e1"`）与 `test_legacy_cost_rejects_rate_above_one`（1.000…001）拒绝。 |
| 已关闭项 | R7 规则精确校验、R6-2 数组类型、R5-2 完整快照约束、R4-1 领域错误保留、R4-3 成本引用、R3-3 原始指纹、R2-1 基线、R2-3 知识归档、R1-3 并发 CSRF、F1/F2/F5/F6/F7 回归继续保留。 | 后端聚焦 148 passed；前端完整 Vitest 364 passed。 |

## 3. 接口/后端契约影响

- 规则恢复新增历史规范正文哈希校验；原文与 ref 都是原文摘要但正文非规范时也拒绝。
- 非规则恢复先校验历史原文格式/规范文本；当前合法值不被缩放，避免 1e-18 和小值被误拒，也避免 >1 费率被缩放到合法范围；旧超界值仅用于恢复占位，不写回。
- 不新增数据库 schema、依赖或迁移，不改旧记录；纯 legacy 仍返回池代次、refs=None，缺失/错误成本继续按完整性拒绝。
- 旧版快照完整业务值仍不可直接读取/复用；用户必须重新填写并创建新版本。

## 4. 验证

执行目录：`D:/project_git/t15/frontend` 与 `D:/project_git/t15/backend`。前端测试进程 `NODE_ENV=test`，生产 build 使用默认 production；后端测试使用主工作区已安装依赖的解释器并仅注入 `PYTHONPATH=D:/project_git/t15/backend/src`，未修改依赖文件。命令为 PowerShell 语法。

| 检查 | 完整命令 | 退出码 | 实际结果 | 证据 |
| --- | --- | --- | --- | --- |
| R9 后端共享/规划/历史兼容/仓储恢复聚焦 | `pytest tests/shared/test_agent_types.py tests/trade_planning/test_legacy_snapshot_read.py tests/trade_planning/test_planning_repository_recovery.py tests/agent_runs/test_contracts.py tests/trade_planning/test_inputs.py tests/trade_planning/test_sizing.py tests/trade_planning/test_risk_checks.py tests/trade_planning/test_checklist.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py -q` | 0 | 148 passed | `.tmp/quality/t15-r9-backend-contracts.txt` |
| 后端 Ruff/Format/Pyright | `ruff check`；`ruff format --check`；`pyright --venvpath <主工作区 backend>` | 0 | 全部通过 | `.tmp/quality/t15-r9-backend-*.txt` |
| R9 完整 Vitest | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot` | 0 | 48 files / 364 tests passed；有既有 act 警告，未失败 | `.tmp/quality/t15-r9-full.txt` |
| Lint | `npm run lint` | 0 | 无错误 | `.tmp/quality/t15-r9-lint.txt` |
| Typecheck | `npm run typecheck` | 0 | 无错误 | `.tmp/quality/t15-r9-typecheck.txt` |
| 生产 build | `npm run build` | 0 | 256 modules；`index-*.js` 809.76 kB（gzip 239.69 kB）；仅既有 >500 kB chunk 警告 | `.tmp/quality/t15-r9-build.txt` |
| 统一前端 full 档 | 根目录 `Remove-Item Env:NODE_ENV; uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-r9-verify-frontend.json` | 0 | `verification=passed`，8 项 passed | `.tmp/quality/t15-r9-verify-frontend.json` |

## 5. 未验证、已知限制与重点复审

**未验证/未执行**：

- 真实浏览器双标签页 Cookie/CSRF 竞态；由前端固定响应测试证明。
- 真实后端 HTTP/SSE、真实 PostgreSQL、业务库迁移/部署；`TEST_DATABASE_URL` 未配置，未运行后端 full。
- 浏览器 e2e、响应式/可访问性视觉检查；真实模型/MCP。
- 真实 PostgreSQL 中的旧快照；本轮使用真实领域模型、仓储方法和替身会话。
- 历史快照完整业务值不可直接读取/复用，只提供经验证原始指纹与身份绑定的受控新版本恢复。

**重点复审**：

1. R8-1：规则规范正文指纹是否按历史序列化语义计算；`"02.00"`、带空格来源是否拒绝；合法旧负零/旧上界/1e-18 步长是否仍恢复。
2. R8-2：profile/policy/cost 是否先校验历史原文格式/规范文本；1e-18 与 M+2 资金是否恢复、`"1e1"` 是否拒绝；成本 >1 费率是否拒绝；当前合法值是否不再被缩放。
3. 回归：R7 规则精确校验、R6-2 数组类型、R5-2 完整快照约束、R4-1 409 领域错误、R4-3 成本引用、R3-3 原始指纹、R2-1 基线、R2-3 知识归档是否保持关闭。

## 6. 结论边界

- 开发自测 `verified` 仅表示 R9 修复、后端聚焦、前端完整验证与静态检查完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；未合并/推送/部署，未开始 T16。
- 请以 `a98b4ef..b517bf8`（tree `5fef962`）为 R9 代码审查范围，并结合报告 `T15-rereview-5d75297.md` 独立复审；本材料不替代正式结论。
