# T15 R8 复审请求：R7-1–R7-3 修复

- 任务/审查单元：T15（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T15-rereview-471fc01.md`（对 `471fc01`/tree `047fff9` 判 `changes_requested`：3 项 P2；R6-2 关闭）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、契约 v1.1（新增 C8.16）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（不预填通过；T16 继续暂停）
- 后续：R8 复审结论为 `changes_requested`（报告 `T15-rereview-5d75297.md`）；R9 修复与复审范围见 `T15-rereview-r9-request.md`。本文件保留 R8 受审范围历史，不表示当前实现 tip。

## 1. 修复提交与准确范围

- 工作区：`D:/project_git/t15`；分支 `t15-frontend-workbench`
- 首轮受审：`450bbac`；R1：`a9202a4`；R2：`88bc376`；R3：`db00b46`；R4：`1497fe2`；R5：`6198763`；R6：`badf490`；R7：`471fc01`（tree `047fff9`）；R7 文档包：`535e08f`
- **R8 修复 tip**：`5d75297b27d91c4eb38f28d981fb80fbe4a9a7ef`
- **R8 tree**：`a00cdc7104313fec1e3b701f2099c98832457fd8`
- **R8 修复范围**：`535e08f..5d75297`（2 个文件，+145/−42；仅后端仓储与测试，前端无改动）
- 审查包文档（本文件、R7 复审报告、契约/计划/进度/状态/README/AGENTS 同步）为 `5d75297` 之后的独立文档提交，不改变实现 tip；本文件不能自引用所在提交哈希，最终文档提交以 `git log` 和交付回复为准。
- 未合并、未推送、未部署；未修改 `.env`、凭证、业务库、依赖或迁移。

## 2. 逐项修复与回归

| 编号 | 修复 | 回归证据 |
| --- | --- | --- |
| **R7-1 P2 量化碰撞/1e-18 步长** | 规则恢复不再做缩放/量化，改为按历史 DecimalText 原文逐字段精确校验：旧格式正则、30 位整数/18 位小数、默认 28 位上下文上界；价格/步长使用 `Decimal` 原值比较。 | `test_legacy_rule_rejects_one_e18_inverted_prices`：相差 1e-18 的倒置价格拒绝；`test_legacy_rule_accepts_tiny_historical_price_tick`：合法 1e-18 价格步长恢复。 |
| **R7-2 P2 旧值范围遗漏** | 历史格式接受函数按旧版默认 28 位上下文比较 `30 个 1` 上界，因此旧版实际接受的 `M+2` 等值可进入恢复；规则原文不再被改写到新上限后再校验。 | `test_legacy_rule_accepts_historical_value_above_new_limit`：`[2, M+2]` 恢复；原有 `[2, M+0.1]` 正例保持。 |
| **R7-3 P2 非法格式被误收** | 规则恢复逐字段校验历史十进制格式；`"1e1"`、19 位小数等非历史格式直接完整性错误。同时校验产品/数量单位、正数、三组上下限、60 分钟规则有效期、`order_types`/`time_in_force` 原始数组类型及标签长度。 | `test_legacy_rule_rejects_non_historical_decimal_format`（科学计数法、19 位小数）；原有顺序/类型/额外字段回归全部通过。 |
| 已关闭项 | R6-2 数组类型、R5-2 完整快照约束、R4-1 领域错误保留、R4-3 成本引用、R3-3 原始指纹、R2-1 基线、R2-3 知识文档归档、R1-3 并发 CSRF、F1/F2/F5/F6/F7 回归继续保留。 | 后端聚焦 142 passed；前端完整 Vitest 364 passed。 |

## 3. 接口/后端契约影响

- 规则恢复改为原文精确校验，不再缩放/量化；新写入边界不变。
- 历史规则恢复仍要求原始指纹/ref/行索引一致，并且只对历史十进制格式生效；非法格式、倒置区间、无关契约错误均阻断。
- 不新增数据库 schema、依赖或迁移，不改旧记录；纯 legacy 仍返回池代次、refs=None，缺失/错误成本继续按完整性拒绝。
- 旧版快照完整业务值仍不可直接读取/复用；用户必须重新填写并创建新版本。

## 4. 验证

执行目录：`D:/project_git/t15/frontend` 与 `D:/project_git/t15/backend`。前端测试进程 `NODE_ENV=test`，生产 build 使用默认 production；后端测试使用主工作区已安装依赖的解释器并仅注入 `PYTHONPATH=D:/project_git/t15/backend/src`，未修改依赖文件。命令为 PowerShell 语法。

| 检查 | 完整命令 | 退出码 | 实际结果 | 证据 |
| --- | --- | --- | --- | --- |
| R8 后端共享/规划/历史兼容/仓储恢复聚焦 | `pytest tests/shared/test_agent_types.py tests/trade_planning/test_legacy_snapshot_read.py tests/trade_planning/test_planning_repository_recovery.py tests/agent_runs/test_contracts.py tests/trade_planning/test_inputs.py tests/trade_planning/test_sizing.py tests/trade_planning/test_risk_checks.py tests/trade_planning/test_checklist.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py -q` | 0 | 142 passed | `.tmp/quality/t15-r8-backend-contracts.txt` |
| 后端 Ruff/Format/Pyright | `ruff check`；`ruff format --check`；`pyright --venvpath <主工作区 backend>` | 0 | 全部通过 | `.tmp/quality/t15-r8-backend-*.txt` |
| R8 完整 Vitest | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot` | 0 | 48 files / 364 tests passed；有既有 act 警告，未失败 | `.tmp/quality/t15-r8-full.txt` |
| Lint | `npm run lint` | 0 | 无错误 | `.tmp/quality/t15-r8-lint.txt` |
| Typecheck | `npm run typecheck` | 0 | 无错误 | `.tmp/quality/t15-r8-typecheck.txt` |
| 生产 build | `npm run build` | 0 | 256 modules；`index-*.js` 809.76 kB（gzip 239.69 kB）；仅既有 >500 kB chunk 警告 | `.tmp/quality/t15-r8-build.txt` |
| 统一前端 full 档 | 根目录 `Remove-Item Env:NODE_ENV; uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-r8-verify-frontend.json` | 0 | `verification=passed`，8 项 passed | `.tmp/quality/t15-r8-verify-frontend.json` |

## 5. 未验证、已知限制与重点复审

**未验证/未执行**：

- 真实浏览器双标签页 Cookie/CSRF 竞态；由前端固定响应测试证明。
- 真实后端 HTTP/SSE、真实 PostgreSQL、业务库迁移/部署；`TEST_DATABASE_URL` 未配置，未运行后端 full。
- 浏览器 e2e、响应式/可访问性视觉检查；真实模型/MCP。
- 真实 PostgreSQL 中的旧快照；本轮使用真实领域模型、仓储方法和替身会话。
- 历史快照完整业务值不可直接读取/复用，只提供经验证原始指纹与身份绑定的受控新版本恢复。

**重点复审**：

1. R7-1：规则是否完全按历史原文精确校验；1e-18 倒置拒绝、1e-18 步长恢复；是否仍有缩放/量化残留。
2. R7-2：历史旧上界判断是否接受 `M+2` 等旧版实际合法值；旧格式边界与新写入边界是否分离。
3. R7-3：科学计数法、19 位小数、非数组列表、额外字段、倒置区间是否全部阻断；合法旧规则是否恢复。
4. 回归：R6-2 数组类型、R5-2 完整快照约束、R4-1 409 领域错误、R4-3 成本引用、R3-3 原始指纹、R2-1 基线、R2-3 知识归档是否保持关闭。

## 6. 结论边界

- 开发自测 `verified` 仅表示 R8 修复、后端聚焦、前端完整验证与静态检查完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；未合并/推送/部署，未开始 T16。
- 请以 `535e08f..5d75297`（tree `a00cdc7`）为 R8 代码审查范围，并结合报告 `T15-rereview-471fc01.md` 独立复审；本材料不替代正式结论。
