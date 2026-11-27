# T15 R7 复审请求：R6-1–R6-2 修复

- 任务/审查单元：T15（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T15-rereview-badf490.md`（对 `badf490`/tree `17758b9` 判 `changes_requested`：2 项 P2；R5-2 关闭）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、契约 v1.1（新增 C8.15）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（不预填通过；T16 继续暂停）
- 后续：R7 复审结论为 `changes_requested`（报告 `T15-rereview-471fc01.md`）；R8 修复与复审范围见 `T15-rereview-r8-request.md`。本文件保留 R7 受审范围历史，不表示当前实现 tip。

## 1. 修复提交与准确范围

- 工作区：`D:/project_git/t15`；分支 `t15-frontend-workbench`
- 首轮受审：`450bbac`；R1：`a9202a4`；R2：`88bc376`；R3：`db00b46`；R4：`1497fe2`；R5：`6198763`；R6：`badf490`（tree `17758b9`）；R6 文档包：`f073244`
- **R7 修复 tip**：`471fc01c48aa78a22d8f85e456f608f87983200a`
- **R7 tree**：`047fff986aa2379817eff719e21c529e8bc7e2de`
- **R7 修复范围**：`f073244..471fc01`（2 个文件，+70/−9；仅后端仓储与测试，前端无改动）
- 审查包文档（本文件、R6 复审报告、契约/计划/进度/状态/README/AGENTS 同步）为 `471fc01` 之后的独立文档提交，不改变实现 tip；本文件不能自引用所在提交哈希，最终文档提交以 `git log` 和交付回复为准。
- 未合并、未推送、未部署；未修改 `.env`、凭证、业务库、依赖或迁移。

## 2. 逐项修复与回归

| 编号 | 修复 | 回归证据 |
| --- | --- | --- |
| **R6-1 P2 倒置旧区间仍可恢复** | 旧 DecimalText 恢复不再把超界值统一钳到上限，而是对**所有声明数值字段**统一应用严格单调缩放 `M/(M+1)`（M=30 个 1）并量化到 18 位小数。缩放保留原值相等/大小关系，且所有结果落入当前上限内。 | `test_legacy_rule_interval_mapping_preserves_original_order` 四组：`[M+0.2, M+0.1]` 拒绝、`[M+0.1, M]` 拒绝、`[M+0.1, M+0.1]` 恢复、`[M, M+0.1]` 恢复；原有 `[2, M+0.1]` 合法区间继续恢复。 |
| **R6-2 P2 类型转换掩盖错误** | 规则恢复在 `VenueRuleSnapshot.build` 前校验 `order_types`、`time_in_force` 必须是字符串列表，并用该列表构造 tuple；不再把标量字符串拆成字符 tuple。 | `test_legacy_rule_scalar_list_field_is_rejected` 参数化 `order_types="LIMIT"` 与 `time_in_force="GTC"`：含合法旧上界仍返回完整性错误；合法数组规则继续恢复。 |
| 已关闭项 | R5-2 完整快照约束、R4-1 领域错误保留、R4-3 成本引用、R3-3 四读取器原始指纹、R2-1 基线、R2-3 知识文档归档、R1-3 并发 CSRF、F1/F2/F5/F6/F7 回归继续保留。 | 后端聚焦 137 passed；前端完整 Vitest 364 passed。 |

## 3. 接口/后端契约影响

- 恢复校验中的旧数值规范化改为全局单调缩放，保持相等/大小关系；不改变新写入边界，不把旧值写回新版本。
- 规则恢复先按持久化契约验证 `order_types`/`time_in_force` 的原始数组类型，再调用完整规则构造器。
- 不新增数据库 schema、依赖或迁移，不改旧记录；纯 legacy 仍返回池代次、refs=None，缺失/错误成本或无关契约错误继续按完整性拒绝。
- 旧版快照完整业务值仍不可直接读取/复用；用户必须重新填写并创建新版本。

## 4. 验证

执行目录：`D:/project_git/t15/frontend` 与 `D:/project_git/t15/backend`。前端测试进程 `NODE_ENV=test`，生产 build 使用默认 production；后端测试使用主工作区已安装依赖的解释器并仅注入 `PYTHONPATH=D:/project_git/t15/backend/src`，未修改依赖文件。命令为 PowerShell 语法。

| 检查 | 完整命令 | 退出码 | 实际结果 | 证据 |
| --- | --- | --- | --- | --- |
| R7 后端共享/规划/历史兼容/仓储恢复聚焦 | `pytest tests/shared/test_agent_types.py tests/trade_planning/test_legacy_snapshot_read.py tests/trade_planning/test_planning_repository_recovery.py tests/agent_runs/test_contracts.py tests/trade_planning/test_inputs.py tests/trade_planning/test_sizing.py tests/trade_planning/test_risk_checks.py tests/trade_planning/test_checklist.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py -q` | 0 | 137 passed | `.tmp/quality/t15-r7-backend-contracts.txt` |
| 后端 Ruff/Format/Pyright | `ruff check`；`ruff format --check`；`pyright --venvpath <主工作区 backend>` | 0 | 全部通过 | `.tmp/quality/t15-r7-backend-*.txt` |
| R7 完整 Vitest | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot` | 0 | 48 files / 364 tests passed；有既有 act 警告，未失败 | `.tmp/quality/t15-r7-full.txt` |
| Lint | `npm run lint` | 0 | 无错误 | `.tmp/quality/t15-r7-lint.txt` |
| Typecheck | `npm run typecheck` | 0 | 无错误 | `.tmp/quality/t15-r7-typecheck.txt` |
| 生产 build | `npm run build` | 0 | 256 modules；`index-*.js` 809.76 kB（gzip 239.69 kB）；仅既有 >500 kB chunk 警告 | `.tmp/quality/t15-r7-build.txt` |
| 统一前端 full 档 | 根目录 `Remove-Item Env:NODE_ENV; uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-r7-verify-frontend.json` | 0 | `verification=passed`，8 项 passed | `.tmp/quality/t15-r7-verify-frontend.json` |

## 5. 未验证、已知限制与重点复审

**未验证/未执行**：

- 真实浏览器双标签页 Cookie/CSRF 竞态；由前端固定响应测试证明。
- 真实后端 HTTP/SSE、真实 PostgreSQL、业务库迁移/部署；`TEST_DATABASE_URL` 未配置，未运行后端 full。
- 浏览器 e2e、响应式/可访问性视觉检查；真实模型/MCP。
- 真实 PostgreSQL 中的旧快照；本轮使用真实领域模型、仓储方法和替身会话。
- 历史快照完整业务值不可直接读取/复用，只提供经验证原始指纹与身份绑定的受控新版本恢复。

**重点复审**：

1. R6-1：缩放是否严格单调并落在新上限内；`[M+0.2,M+0.1]`、`[M+0.1,M]` 是否拒绝；`[M+0.1,M+0.1]`、`[M,M+0.1]`、`[2,M+0.1]` 是否恢复；新写入边界是否未放宽。
2. R6-2：`order_types`/`time_in_force` 是否在转换前按原始 JSON 数组类型校验；标量字符串是否拒绝；合法数组是否恢复。
3. 回归：R5-2 完整快照约束、R4-1 409 领域错误、R4-3 成本引用、R3-3 原始指纹、R2-1 基线、R2-3 知识归档是否保持关闭。

## 6. 结论边界

- 开发自测 `verified` 仅表示 R7 修复、后端聚焦、前端完整验证与静态检查完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；未合并/推送/部署，未开始 T16。
- 请以 `f073244..471fc01`（tree `047fff9`）为 R7 代码审查范围，并结合报告 `T15-rereview-badf490.md` 独立复审；本材料不替代正式结论。
