# T15 R3 复审请求：R2-1–R2-3 修复

- 任务/审查单元：T15（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T15-rereview-88bc376.md`（对 `88bc376`/tree `f57ff6d` 判 `changes_requested`：R2-1 P1 + R2-2/R2-3 P2）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、契约 v1.1（新增 C8.11）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（不预填通过；T16 继续暂停）
- 后续：R3 复审结论为 `changes_requested`（报告 `T15-rereview-db00b46.md`）；R4 修复与复审范围见 `T15-rereview-r4-request.md`。本文件保留 R3 受审范围历史，不表示当前实现 tip。

## 1. 修复提交与准确范围

- 工作区：`D:/project_git/t15`；分支 `t15-frontend-workbench`
- 首轮受审：`450bbac`；R1 受审：`a9202a4`；R2 受审：`88bc376`；R2 文档包：`4096a5a`
- **R3 修复 tip**：`db00b4621b7f2f48393a1dea68d894245e158dbe`
- **R3 tree**：`ff7f09a872d6ae21f1a30d3850aef47f51c86adf`
- **R3 修复范围**：`4096a5a..db00b46`（7 个文件，+448/−54；含后端历史快照兼容与测试）
- 审查包文档（本文件、R2 复审报告、契约/计划/进度/状态/README/AGENTS 同步）为 `db00b46` 之后的独立文档提交，不改变实现 tip；本文件不能自引用所在提交哈希，最终文档提交以 `git log` 和交付回复为准。
- 未合并、未推送、未部署；未修改 `.env`、凭证、业务库、依赖或迁移。

## 2. 逐项修复与回归

| 编号 | 修复 | 回归证据 |
| --- | --- | --- |
| **R2-1 P1 同一编辑基线** | 规划页删除三个独立查询拼接，新增 `readPlanningBaseline`：先读 pool，再读 profile/policy，最后再读 pool；前后 generation 不一致则整组重读（最多 3 次），一致后才作为表单基线。409 后整组失效，只有基线重读完成且仍一致时保存按钮可用。 | 页面 `retries the whole baseline when profile and pool reads span a concurrent write`：首次 pool 读到旧代次、profile 读到 null，期间另一写入设置可用保证金 50；整组重读后显示代次 1/保证金 50，不出现空资料配新代次。延迟 profile 的 409 测试继续证明旧表单不能提交；规则刷新测试继续证明可恢复。 |
| **R2-2 P2 历史快照** | 新增 `PlanningLegacySnapshotError`（code `planning_legacy_snapshot`）。`_profile_from_row`/`_policy_from_row`/`_cost_from_row`/`_rule_from_row` 在模型或 ref 校验失败时，先对存储原文去 `ref` 计算 SHA256；与行/引用指纹一致才归类为旧版合法快照，否则仍为 `PlanningIntegrityError`。前端把 legacy 作为受控恢复：保留原记录，不读取/重放旧十进制正文，允许重新填写并创建新版本。 | 后端 `tests/trade_planning/test_legacy_snapshot_read.py`：旧 `-0`、旧上界值均经验证原始指纹返回 legacy；篡改正文仍完整性拒绝；`tests/shared/test_agent_types.py` 7 个边界测试通过。前端 `allows creating a new policy/profile when the current one is a legacy snapshot`：显示旧快照警告，政策/资料表单均可保存新版本。 |
| **R2-3 P2 知识文档归档** | Mock 增加独立文档归档集合；向已归档文档导入新版本、发布已归档文档均返回 `knowledge_not_available` 409；归档只改变文档状态，不复活旧版本。 | `rejects knowledge imports and drafts after document-level archive`：先归档再导入被拒且公开总数不变；先导入、归档、再发布被拒且草稿不进入公开列表。原有错误指纹/重复发布/归档 CAS 回归继续通过。 |
| 已关闭项 | R1-3 并发 CSRF 恢复、F1/F2/F5/F6/F7、成本空/部分/完整重填回归继续保留。 | 同一聚焦集合 32 passed；完整 Vitest 364 passed。 |

## 3. 接口/后端契约影响

- 新增后端领域错误 `planning_legacy_snapshot`（`PlanningLegacySnapshotError`），经既有 `PlanningInputError` 处理器返回 409 安全信封；没有数据库 schema、依赖或迁移变化。
- 旧版快照读取采取“原始存储指纹验证 + 受控恢复”路径：不把旧十进制正文重新解析进当前 DTO，也不改写旧记录；用户可创建新的 profile/policy 版本。这样既避免历史负零/旧上界导致整页解码失败，也不放宽新写入边界。
- 篡改正文但未同步修改存储指纹仍返回 `planning_integrity_violation`；本路径不声称防御拥有数据库写权限并同时改写索引列的对手。
- 历史快照的完整业务值不可直接读取/复用；这是明确限制，不是已恢复的能力。

## 4. 验证

执行目录：`D:/project_git/t15/frontend` 与 `D:/project_git/t15/backend`。前端测试进程 `NODE_ENV=test`，生产 build 使用默认 production；后端测试使用主工作区已安装依赖的解释器并仅注入 `PYTHONPATH=D:/project_git/t15/backend/src`，未修改依赖文件。命令为 PowerShell 语法。

| 检查 | 完整命令 | 退出码 | 实际结果 | 证据 |
| --- | --- | --- | --- | --- |
| R3 前端聚焦 | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot src/shared/api/agent-api.test.ts src/features/agent-strategies/StrategyPoolPage.test.tsx src/features/research-knowledge/KnowledgePage.test.tsx src/features/planning/PlanningProfilePage.test.tsx` | 0 | 4 files / 32 tests passed | `.tmp/quality/t15-r3-focused.txt` |
| R3 完整 Vitest | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot` | 0 | 48 files / 364 tests passed；有既有 act 警告，未失败 | `.tmp/quality/t15-r3-full.txt` |
| Lint | `npm run lint` | 0 | 无错误 | `.tmp/quality/t15-r3-lint.txt` |
| Typecheck | `npm run typecheck` | 0 | 无错误 | `.tmp/quality/t15-r3-typecheck.txt` |
| 生产 build | `npm run build` | 0 | 256 modules；`index-*.js` 809.76 kB（gzip 239.69 kB）；仅既有 >500 kB chunk 警告 | `.tmp/quality/t15-r3-build.txt` |
| 统一前端 full 档 | 根目录 `Remove-Item Env:NODE_ENV; uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-r3-verify-frontend.json` | 0 | `verification=passed`，8 项 passed | `.tmp/quality/t15-r3-verify-frontend.json` |
| 后端共享/规划/历史兼容聚焦 | `pytest tests/shared/test_agent_types.py tests/trade_planning/test_legacy_snapshot_read.py tests/agent_runs/test_contracts.py tests/trade_planning/test_inputs.py tests/trade_planning/test_sizing.py tests/trade_planning/test_risk_checks.py tests/trade_planning/test_checklist.py tests/trade_planning/test_feedback.py -q` | 0 | 93 passed | `.tmp/quality/t15-r3-backend-contracts.txt` |
| 后端 Ruff/Format/Pyright | `ruff check`；`ruff format --check`；`pyright --venvpath <主工作区 backend>` | 0 | 全部通过 | `.tmp/quality/t15-r3-backend-*.txt` |

## 5. 未验证、已知限制与重点复审

**未验证/未执行**：

- 真实浏览器双标签页 Cookie/CSRF 竞态；由固定响应测试证明。
- 真实后端 HTTP/SSE、真实 PostgreSQL、业务库迁移/部署；`TEST_DATABASE_URL` 未配置，未运行后端 full。
- 浏览器 e2e、响应式/可访问性视觉检查；真实模型/MCP。
- 历史快照的完整业务值不可直接读取/复用，只提供经验证指纹的受控新版本恢复。
- 知识草稿刷新后的恢复仍缺少后端草稿列表端点。

**重点复审**：

1. R2-1：基线是否严格按 pool → profile/policy → pool 读取并在 generation 变化时整组重读；首次加载并发写入是否不会产生旧资料配新代次；409 后旧表单是否不能提交；单纯规则刷新是否仍可恢复。
2. R2-2：原始存储指纹验证是否只对合法旧记录生效；篡改是否仍完整性拒绝；前端 legacy 是否只走新建版本路径、不读取/重放旧正文；新写入边界是否未放宽。
3. R2-3：Mock 文档归档集合是否在导入与发布两处检查；归档后导入/发布是否 409 且公开版本/代次不变。

## 6. 结论边界

- 开发自测 `verified` 仅表示 R3 修复、前端完整验证、后端聚焦与静态检查完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；未合并/推送/部署，未开始 T16。
- 请以 `4096a5a..db00b46`（tree `ff7f09a`）为 R3 代码审查范围，并结合报告 `T15-rereview-88bc376.md` 独立复审；本材料不替代正式结论。
