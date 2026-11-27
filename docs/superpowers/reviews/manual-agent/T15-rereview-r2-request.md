# T15 R2 复审请求：R1-1–R1-4 修复

- 任务/审查单元：T15（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T15-rereview-a9202a4.md`（对 `a9202a4`/tree `e3755c3` 判 `changes_requested`：R1-1 P1 + R1-2/R1-3/R1-4 P2）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、契约 v1.1（新增 C8.10）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（不预填通过；T16 继续暂停）
- 后续：R2 复审结论为 `changes_requested`（报告 `T15-rereview-88bc376.md`）；R3 修复与复审范围见 `T15-rereview-r3-request.md`。本文件保留 R2 受审范围历史，不表示当前实现 tip。

## 1. 修复提交与准确范围

- 工作区：`D:/project_git/t15`；分支 `t15-frontend-workbench`
- 首轮受审实现：`450bbac`（tree `2441324`）
- R1 受审实现：`a9202a4`（tree `e3755c3`）；R1 文档包：`b8000f5`
- **R2 修复 tip**：`88bc376afb65660969059c77cd9d310fbd46cfa2`
- **R2 tree**：`f57ff6d27806274c33ad4eb156ab55104061705e`
- **R2 修复范围**：`b8000f5..88bc376`（7 个文件，+340/−15；含后端 `DecimalText` 规范化与新增测试）
- 审查包文档（本文件、R1 复审报告、契约/计划/进度/状态/README/AGENTS 同步）为 `88bc376` 之后的独立文档提交，不改变实现 tip；本文件不能自引用所在提交哈希，最终文档提交以 `git log` 和交付回复为准。
- 未合并、未推送、未部署；未修改 `.env`、凭证、业务库、依赖或迁移。

## 2. 逐项修复与回归

| 编号 | 修复 | 回归证据 |
| --- | --- | --- |
| **R1-1 P1 旧表单覆盖** | 规划页写入门禁从 `isPending` 扩展为 `isPending || isFetching`，必须等 pool/profile/policy 全部重读完成；409 后新代次先到、最新资料仍读取时保存按钮保持禁用。延迟 profile 响应时不会发生第二次提交，最新资料返回后表单按新引用重挂载。 | `blocks an old form from overwriting a concurrent update while profile refresh is pending`：空资料编辑中另一写入设置可用保证金 50；首次保存 409，池代次 1 先返回时按钮禁用、提交次数不变；释放 profile 响应后表单重挂载为可用保证金 50、旧资金字段清空，未覆盖并发更新。 |
| **R1-2 P2 十进制** | 表单 `parseOptionalDecimal` 改用 Agent 专用 `agentPositiveDecimalStringSchema`/`agentNonNegativeDecimalStringSchema`，不再使用旧总位数 38 规则。后端 `parse_decimal_text` 在 precision=80 上下文执行绝对值上限，拒绝默认 28 位精度舍入后误接受的“30 个 1 加 0.1”；`serialize_decimal_text` 将 `-0`/`-0.0` 规范化为 `"0"`。旧工作台 DecimalString 保持不变。 | 前端 `round-trips a legal 21+18 digit amount from an existing profile`：既有 21+18 位金额只改其他字段后原样提交；`matches the backend decimal integer, fraction and absolute-value bounds` 覆盖正负边界与负零。后端 `tests/shared/test_agent_types.py` 7 passed：21+18、30 个 1、30 个 1 加 0.1、30 个 9、31 位、19 位小数、负零序列化。 |
| **R1-3 P2 CSRF 并发恢复** | 同一 `AgentHttpApi` 实例共享一个在途 `sessionRecovery`；旧会话的并发 403 只 bootstrap 一次。`bootstrapEpoch` 阻止迟到 bootstrap 覆盖新令牌；若另一请求已完成恢复，当前请求直接使用新会话重试。仍最多重试一次，401/网络错误/其他 403 不重放。 | `shares one CSRF recovery across concurrent writes and never writes back a stale token`：两笔并发写同时收 403，仅 2 次 session 请求（初始 + 恢复）、4 次写请求（两初试 + 两重试），两重试均使用新 CSRF 且正文/requestId 保持不变。原有单请求恢复与 401 不重放测试继续通过。 |
| **R1-4 P2 知识 Mock 发布** | Mock 发布同时校验路径文档、精确 `ref.sha256`、草稿状态、文档/版本未归档和 expectedVersion；错误指纹、已发布版本再次发布、归档文档发布均返回稳定 409，不推进代次。 | `rejects wrong knowledge fingerprints and republishing a published version`：错误 sha256 被拒且版本 stateVersion 不变；已发布版本再次发布被拒且状态/代次不变。原有草稿发布、归档 CAS 测试继续通过。 |
| 已关闭项 | F1/F2/F5/F6/F7 的回归继续保留：知识发布路径、导入草稿当前页发布、Mock 归档 CAS、分页跨页代次、原始小数秒、已有成本版本空/部分/完整重填。 | 同一聚焦集合 28 passed；完整 Vitest 360 passed。 |

## 3. 后端契约影响

`backend/src/app/shared/agent_types.py` 的 `DecimalText` 规范化是本次唯一的后端改动：

- 解析仍限制整数最多 30 位、小数最多 18 位、绝对值不超过 30 个 1；改为在 precision=80 局部上下文比较，避免默认 28 位精度舍入导致“30 个 1 加 0.1”被误接受。
- 序列化仍去除多余尾零，但负零统一输出 `"0"`，防止前端拒绝 `-0`。
- 这是对既有文档化边界的收紧/输出规范化，不新增数据库迁移、不改变表结构、不改变旧工作台 DecimalString 规则。此前被 28 位精度误接受的超界值属于未文档化输入；当前没有业务库迁移或历史回写。
- 后端共享/规划聚焦 90 passed；Ruff、Ruff format、Pyright 通过。`TEST_DATABASE_URL` 未配置，未运行后端 full 或真实 SQL 验证。

## 4. 验证

执行目录：`D:/project_git/t15/frontend` 与 `D:/project_git/t15/backend`。前端测试进程 `NODE_ENV=test`，生产 build 使用默认 production；命令为 PowerShell 语法。后端测试使用主工作区已安装依赖的解释器并仅注入 `PYTHONPATH=D:/project_git/t15/backend/src`，未修改依赖文件。

| 检查 | 完整命令 | 退出码 | 实际结果 | 证据 |
| --- | --- | --- | --- | --- |
| R2 前端聚焦 | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot src/shared/api/agent-api.test.ts src/features/agent-strategies/StrategyPoolPage.test.tsx src/features/research-knowledge/KnowledgePage.test.tsx src/features/planning/PlanningProfilePage.test.tsx` | 0 | 4 files / 28 tests passed | `.tmp/quality/t15-r2-focused.txt` |
| R2 完整 Vitest | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot` | 0 | 48 files / 360 tests passed；有既有 act 警告，未失败 | `.tmp/quality/t15-r2-full.txt` |
| Lint | `npm run lint` | 0 | 无错误 | `.tmp/quality/t15-r2-lint.txt` |
| Typecheck | `npm run typecheck` | 0 | 无错误 | `.tmp/quality/t15-r2-typecheck.txt` |
| 生产 build | `npm run build` | 0 | 256 modules；`index-*.js` 808.71 kB（gzip 239.33 kB）；仅既有 >500 kB chunk 警告 | `.tmp/quality/t15-r2-build.txt` |
| 统一前端 full 档 | 根目录 `Remove-Item Env:NODE_ENV; uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-r2-verify-frontend.json` | 0 | `verification=passed`，8 项 passed | `.tmp/quality/t15-r2-verify-frontend.json` |
| 后端共享/规划聚焦 | `pytest tests/shared/test_agent_types.py tests/agent_runs/test_contracts.py tests/trade_planning/test_inputs.py tests/trade_planning/test_sizing.py tests/trade_planning/test_risk_checks.py tests/trade_planning/test_checklist.py tests/trade_planning/test_feedback.py -q` | 0 | 90 passed | `.tmp/quality/t15-r2-backend-contracts.txt` |
| 后端 Ruff/Format/Pyright | `ruff check`；`ruff format --check`；`pyright --venvpath <主工作区 backend>` | 0 | 全部通过 | `.tmp/quality/t15-r2-backend-*.txt` |

## 5. 未验证、已知限制与重点复审

**未验证/未执行**：

- 真实浏览器双标签页共享 Cookie 的 CSRF 竞态；R1-3 由固定响应测试证明。
- 真实后端 HTTP/SSE、真实 PostgreSQL、业务库迁移/部署；`TEST_DATABASE_URL` 未配置，未运行后端 full。
- 浏览器 e2e、响应式/可访问性视觉检查；真实模型/MCP。
- 知识草稿刷新后的恢复：生产公开列表不含草稿，当前 C8.1 没有草稿列表端点；刷新后需重新导入。这是已披露限制。

**重点复审**：

1. R1-1：`readBlocked` 是否覆盖 `isFetching` 且不会因池代次先返回而放行；延迟 profile 响应测试是否真正阻止第二次提交并重挂载最新资料。
2. R1-2：表单是否只使用 Agent Schema；后端 precision=80 比较是否真正拒绝“30 个 1 加 0.1”；负零序列化是否统一；旧工作台规则是否未受影响。
3. R1-3：并发 403 是否只建一次会话；迟到 bootstrap 是否不能写回旧令牌；重试是否仍最多一次、保持 requestId/正文。
4. R1-4：Mock 发布是否校验路径文档、精确指纹、草稿/归档状态和代次；错误路径是否不改变状态。

## 6. 结论边界

- 开发自测 `verified` 仅表示 R2 修复、前端完整验证、后端聚焦与静态检查完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；未合并/推送/部署，未开始 T16。
- 请以 `b8000f5..88bc376`（tree `f57ff6d`）为 R2 代码审查范围，并结合报告 `T15-rereview-a9202a4.md` 独立复审；本材料不替代正式结论。
