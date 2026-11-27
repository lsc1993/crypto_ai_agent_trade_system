# T15 R11 复审请求：R10-1 修复

- 任务/审查单元：T15（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T15-rereview-4d904dc.md`（对 `4d904dc`/tree `5df05da` 判 `changes_requested`：1 项 P2；R9-1 关闭）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、契约 v1.1（新增 C8.19）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（不预填通过；T16 继续暂停）

## 1. 修复提交与准确范围

- 工作区：`D:/project_git/t15`；分支 `t15-frontend-workbench`
- 首轮受审：`450bbac`；R1：`a9202a4`；R2：`88bc376`；R3：`db00b46`；R4：`1497fe2`；R5：`6198763`；R6：`badf490`；R7：`471fc01`；R8：`5d75297`；R9：`b517bf8`；R10：`4d904dc`（tree `5df05da`）；R10 文档包：`ba72efb`
- **R11 修复 tip**：`d9cbe6caff4742aec2ba54b5dcca3ad68445ed8e`
- **R11 tree**：`4f137bba7df5c98850d4a17fef468160f9184810`
- **R11 修复范围**：`ba72efb..d9cbe6c`（2 个文件，+53/−1；仅后端仓储与测试，前端无改动）
- 审查包文档（本文件、R10 复审报告、契约/计划/进度/状态/README/AGENTS 同步）为 `d9cbe6c` 之后的独立文档提交，不改变实现 tip；本文件不能自引用所在提交哈希，最终文档提交以 `git log` 和交付回复为准。
- 未合并、未推送、未部署；未修改 `.env`、凭证、业务库、依赖或迁移。

## 2. 修复与回归

| 编号 | 修复 | 回归证据 |
| --- | --- | --- |
| **R10-1 P2 政策规范 JSON 类型** | `_canonical_policy_hash` 在哈希前校验字段的规范 JSON 类型：`pool_generation` 必须是非 bool 整数；`stop_loss_required`/`enforce_cooldown`/`enforce_circuit_breaker` 必须是 bool 或 None；`pool_id`/`source` 必须是字符串。非规范输入不再被草稿层类型转换掩盖。 | `test_legacy_policy_rejects_noncanonical_json_types` 参数化 `stop_loss_required=1`、`enforce_cooldown="true"`、`pool_generation=False`、`pool_generation=0.0`：均完整性拒绝；`test_legacy_policy_accepts_canonical_boolean`：`stop_loss_required=True` 的旧负零政策仍恢复。 |
| 已关闭项 | R9-1 杠杆/模式原值一致性、R9-2 成本/政策完整规范正文、R8 规则规范正文/原文格式、R7 精确区间、R6-2 数组类型、R5-2 完整快照、R4-1/R4-3、R3-3、R2-1/R2-3、R1-3、F1/F2/F5/F6/F7 回归继续保留。 | 后端聚焦 158 passed；前端完整 Vitest 364 passed。 |

## 3. 接口/后端契约影响

- 政策恢复的历史规范正文哈希现在同时校验字段 JSON 类型；非规范 bool/int/float/string 不会被草稿转换接受。
- 不新增数据库 schema、依赖或迁移，不改旧记录；新写入边界不变，纯 legacy 仍返回池代次、refs=None。
- 旧版快照完整业务值仍不可直接读取/复用；用户必须重新填写并创建新版本。

## 4. 验证

执行目录：`D:/project_git/t15/frontend` 与 `D:/project_git/t15/backend`。前端测试进程 `NODE_ENV=test`，生产 build 使用默认 production；后端测试使用主工作区已安装依赖的解释器并仅注入 `PYTHONPATH=D:/project_git/t15/backend/src`，未修改依赖文件。命令为 PowerShell 语法。

| 检查 | 完整命令 | 退出码 | 实际结果 | 证据 |
| --- | --- | --- | --- | --- |
| R11 后端共享/规划/历史兼容/仓储恢复聚焦 | `pytest tests/shared/test_agent_types.py tests/trade_planning/test_legacy_snapshot_read.py tests/trade_planning/test_planning_repository_recovery.py tests/agent_runs/test_contracts.py tests/trade_planning/test_inputs.py tests/trade_planning/test_sizing.py tests/trade_planning/test_risk_checks.py tests/trade_planning/test_checklist.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py -q` | 0 | 158 passed | `.tmp/quality/t15-r11-backend-contracts.txt` |
| 后端 Ruff/Format/Pyright | `ruff check`；`ruff format --check`；`pyright --venvpath <主工作区 backend>` | 0 | 全部通过 | `.tmp/quality/t15-r11-backend-*.txt` |
| R11 完整 Vitest | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot` | 0 | 48 files / 364 tests passed；有既有 act 警告，未失败 | `.tmp/quality/t15-r11-full.txt` |
| Lint | `npm run lint` | 0 | 无错误 | `.tmp/quality/t15-r11-lint.txt` |
| Typecheck | `npm run typecheck` | 0 | 无错误 | `.tmp/quality/t15-r11-typecheck.txt` |
| 生产 build | `npm run build` | 0 | 256 modules；`index-*.js` 809.76 kB（gzip 239.69 kB）；仅既有 >500 kB chunk 警告 | `.tmp/quality/t15-r11-build.txt` |
| 统一前端 full 档 | 根目录 `Remove-Item Env:NODE_ENV; uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-r11-verify-frontend.json` | 0 | `verification=passed`，8 项 passed | `.tmp/quality/t15-r11-verify-frontend.json` |

## 5. 未验证、已知限制与重点复审

**未验证/未执行**：

- 真实浏览器双标签页 Cookie/CSRF 竞态；由前端固定响应测试证明。
- 真实后端 HTTP/SSE、真实 PostgreSQL、业务库迁移/部署；`TEST_DATABASE_URL` 未配置，未运行后端 full。
- 浏览器 e2e、响应式/可访问性视觉检查；真实模型/MCP。
- 真实 PostgreSQL 中的旧快照；本轮使用真实领域模型、仓储方法和替身会话。
- 历史快照完整业务值不可直接读取/复用，只提供经验证原始指纹与身份绑定的受控新版本恢复。

**重点复审**：

1. R10-1：政策哈希前是否严格校验 bool/int/float/string 类型；四类非规范输入是否全部完整性拒绝；规范布尔 `true` 的旧负零政策是否恢复。
2. 回归：R9-1 杠杆/模式、R9-2 成本/政策规范正文、R8 规则规范正文、R7 精确区间、R6-2 数组类型、R5-2 完整快照、R4-1 409、R4-3 成本引用、R3-3 原始指纹、R2 基线/知识归档是否保持关闭。

## 6. 结论边界

- 开发自测 `verified` 仅表示 R11 修复、后端聚焦、前端完整验证与静态检查完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；未合并/推送/部署，未开始 T16。
- 请以 `ba72efb..d9cbe6c`（tree `4f137bb`）为 R11 代码审查范围，并结合报告 `T15-rereview-4d904dc.md` 独立复审；本材料不替代正式结论。
