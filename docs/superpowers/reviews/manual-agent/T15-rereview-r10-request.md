# T15 R10 复审请求：R9-1–R9-2 修复

- 任务/审查单元：T15（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T15-rereview-b517bf8.md`（对 `b517bf8`/tree `5fef962` 判 `changes_requested`：2 项 P2；R8-1 关闭）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、契约 v1.1（新增 C8.18）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（不预填通过；T16 继续暂停）
- 后续：R10 复审结论为 `changes_requested`（报告 `T15-rereview-4d904dc.md`）；R11 修复与复审范围见 `T15-rereview-r11-request.md`。本文件保留 R10 受审范围历史，不表示当前实现 tip。

## 1. 修复提交与准确范围

- 工作区：`D:/project_git/t15`；分支 `t15-frontend-workbench`
- 首轮受审：`450bbac`；R1：`a9202a4`；R2：`88bc376`；R3：`db00b46`；R4：`1497fe2`；R5：`6198763`；R6：`badf490`；R7：`471fc01`；R8：`5d75297`；R9：`b517bf8`（tree `5fef962`）；R9 文档包：`1defb13`
- **R10 修复 tip**：`4d904dcfd58a5d749a8f78bf2e551e1a19b49141`
- **R10 tree**：`5df05da9548c370295d5ee00711588791c36b745`
- **R10 修复范围**：`1defb13..4d904dc`（2 个文件，+150/−1；仅后端仓储与测试，前端无改动）
- 审查包文档（本文件、R9 复审报告、契约/计划/进度/状态/README/AGENTS 同步）为 `4d904dc` 之后的独立文档提交，不改变实现 tip；本文件不能自引用所在提交哈希，最终文档提交以 `git log` 和交付回复为准。
- 未合并、未推送、未部署；未修改 `.env`、凭证、业务库、依赖或迁移。

## 2. 逐项修复与回归

| 编号 | 修复 | 回归证据 |
| --- | --- | --- |
| **R9-1 P2 杠杆一致性** | profile 恢复在归一化前用历史原文 Decimal 精确比较 `leverage` 与 `margin_evidence.leverage`，并比较两端非空的 `margin_mode`；不再在“都把超界值替换为 M”之后比较。 | `test_legacy_profile_rejects_leverage_mismatch` 参数化 M/M+1：资料 M+2、证据 M 或 M+1 均完整性拒绝；`test_legacy_profile_accepts_matching_historical_leverage`：两端 M+2 仍可恢复。 |
| **R9-2 P2 政策/成本规范正文指纹** | policy 恢复按历史完整字段集生成规范正文（补齐默认 None、decimal 历史规范、source、UTC `Z`），cost 同理；生成 SHA256 与存储行/ref 指纹比较，不再仅从草稿重建新内容。 | `test_legacy_cost_rejects_noncanonical_source_body`：`" synthetic "` 成本来源拒绝；`test_legacy_policy_omitting_default_fields_is_rejected`：省略默认字段的政策拒绝；完整旧负零成本/政策正例继续恢复。 |
| 已关闭项 | R8 规则规范正文、R8 非规则原文格式、R7 规则精确校验、R6-2 数组类型、R5-2 完整快照约束、R4-1 领域错误保留、R4-3 成本引用、R3-3 原始指纹、R2-1 基线、R2-3 知识归档、R1-3 并发 CSRF、F1/F2/F5/F6/F7 回归继续保留。 | 后端聚焦 153 passed；前端完整 Vitest 364 passed。 |

## 3. 接口/后端契约影响

- profile 恢复新增资料/保证金证据的杠杆、模式原值一致性校验，避免 clamp 掩盖不同旧值。
- policy/cost 恢复新增历史规范正文哈希校验（完整字段集 + 默认值补齐 + 历史序列化），防止“原文摘要一致但历史 ref 不符”的文档进入恢复。
- 不新增数据库 schema、依赖或迁移，不改旧记录；新写入边界不变，纯 legacy 仍返回池代次、refs=None。
- 旧版快照完整业务值仍不可直接读取/复用；用户必须重新填写并创建新版本。

## 4. 验证

执行目录：`D:/project_git/t15/frontend` 与 `D:/project_git/t15/backend`。前端测试进程 `NODE_ENV=test`，生产 build 使用默认 production；后端测试使用主工作区已安装依赖的解释器并仅注入 `PYTHONPATH=D:/project_git/t15/backend/src`，未修改依赖文件。命令为 PowerShell 语法。

| 检查 | 完整命令 | 退出码 | 实际结果 | 证据 |
| --- | --- | --- | --- | --- |
| R10 后端共享/规划/历史兼容/仓储恢复聚焦 | `pytest tests/shared/test_agent_types.py tests/trade_planning/test_legacy_snapshot_read.py tests/trade_planning/test_planning_repository_recovery.py tests/agent_runs/test_contracts.py tests/trade_planning/test_inputs.py tests/trade_planning/test_sizing.py tests/trade_planning/test_risk_checks.py tests/trade_planning/test_checklist.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py -q` | 0 | 153 passed | `.tmp/quality/t15-r10-backend-contracts.txt` |
| 后端 Ruff/Format/Pyright | `ruff check`；`ruff format --check`；`pyright --venvpath <主工作区 backend>` | 0 | 全部通过 | `.tmp/quality/t15-r10-backend-*.txt` |
| R10 完整 Vitest | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot` | 0 | 48 files / 364 tests passed；有既有 act 警告，未失败 | `.tmp/quality/t15-r10-full.txt` |
| Lint | `npm run lint` | 0 | 无错误 | `.tmp/quality/t15-r10-lint.txt` |
| Typecheck | `npm run typecheck` | 0 | 无错误 | `.tmp/quality/t15-r10-typecheck.txt` |
| 生产 build | `npm run build` | 0 | 256 modules；`index-*.js` 809.76 kB（gzip 239.69 kB）；仅既有 >500 kB chunk 警告 | `.tmp/quality/t15-r10-build.txt` |
| 统一前端 full 档 | 根目录 `Remove-Item Env:NODE_ENV; uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-r10-verify-frontend.json` | 0 | `verification=passed`，8 项 passed | `.tmp/quality/t15-r10-verify-frontend.json` |

## 5. 未验证、已知限制与重点复审

**未验证/未执行**：

- 真实浏览器双标签页 Cookie/CSRF 竞态；由前端固定响应测试证明。
- 真实后端 HTTP/SSE、真实 PostgreSQL、业务库迁移/部署；`TEST_DATABASE_URL` 未配置，未运行后端 full。
- 浏览器 e2e、响应式/可访问性视觉检查；真实模型/MCP。
- 真实 PostgreSQL 中的旧快照；本轮使用真实领域模型、仓储方法和替身会话。
- 历史快照完整业务值不可直接读取/复用，只提供经验证原始指纹与身份绑定的受控新版本恢复。

**重点复审**：

1. R9-1：杠杆/模式是否在归一化前比较原始 Decimal；资料 M+2 对证据 M/M+1 是否拒绝，两端 M+2 是否恢复。
2. R9-2：policy/cost 是否按历史完整字段集、默认值和历史序列化生成规范正文；带空格来源成本、省略默认字段政策是否拒绝；完整旧负零快照是否恢复。
3. 回归：R8 规则规范正文、R8 原文格式、R7 精确区间、R6-2 数组类型、R5-2 完整快照、R4-1/R4-3、R3-3、R2 基线/知识归档是否保持关闭。

## 6. 结论边界

- 开发自测 `verified` 仅表示 R10 修复、后端聚焦、前端完整验证与静态检查完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；未合并/推送/部署，未开始 T16。
- 请以 `1defb13..4d904dc`（tree `5df05da`）为 R10 代码审查范围，并结合报告 `T15-rereview-b517bf8.md` 独立复审；本材料不替代正式结论。
