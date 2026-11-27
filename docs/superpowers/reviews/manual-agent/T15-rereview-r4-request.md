# T15 R4 复审请求：R3-1–R3-3 修复

- 任务/审查单元：T15（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T15-rereview-db00b46.md`（对 `db00b46`/tree `ff7f09a` 判 `changes_requested`；R2-1、R2-3 关闭，R2-2 仍开放，1 P1 + 2 P2）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、契约 v1.1（新增 C8.12）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（不预填通过；T16 继续暂停）
- 后续：R4 复审结论为 `changes_requested`（报告 `T15-rereview-1497fe2.md`）；R5 修复与复审范围见 `T15-rereview-r5-request.md`。本文件保留 R4 受审范围历史，不表示当前实现 tip。

## 1. 修复提交与准确范围

- 工作区：`D:/project_git/t15`；分支 `t15-frontend-workbench`
- 首轮受审：`450bbac`；R1：`a9202a4`；R2：`88bc376`；R3：`db00b46`（tree `ff7f09a`）；R3 文档包：`2ba04e8`
- **R4 修复 tip**：`1497fe2a1a58dd772455e60a7ee50b7ec5b62bdd`
- **R4 tree**：`80bd9028a8e0d77d76380ad0c43baff4a37d9414`
- **R4 修复范围**：`2ba04e8..1497fe2`（5 个文件，+391/−60；仅后端仓储/服务/端口与测试，前端无改动）
- 审查包文档（本文件、R3 复审报告、契约/计划/进度/状态/README/AGENTS 同步）为 `1497fe2` 之后的独立文档提交，不改变实现 tip；本文件不能自引用所在提交哈希，最终文档提交以 `git log` 和交付回复为准。
- 未合并、未推送、未部署；未修改 `.env`、凭证、业务库、依赖或迁移。

## 2. 逐项修复与回归

| 编号 | 修复 | 回归证据 |
| --- | --- | --- |
| **R3-1 P1 池代次可读** | `CurrentPlanningView` 增加 `legacy` 标记。SQL `resolve_current_view` 在 profile/policy/规则/成本为经验证旧版快照时返回 `pool + current=None + legacy=True`，不再抛 409；`get_pool_and_refs` 保持一次视图读取，返回真实池代次、refs 为 None。`resolve_current` 对 legacy 显式抛 `planning_legacy_snapshot`，避免规划服务把不可解码误当“尚未录入”；完整性错误继续抛出。 | `test_pool_and_refs_returns_generation_for_verified_legacy_view`：legacy 视图下返回 pool 代次 7、refs None，且只读一次；原有“无池/有池无资料/完整资料/交错补齐”单次读取测试继续通过。前端 legacy policy/profile 页面回归继续证明拿到池代次后可创建新版本。 |
| **R3-2 P2 恢复身份绑定** | 四个版本行读取器在解析前统一调用 `_verify_raw_snapshot`：原文去 `ref` 的 SHA256、`ref.version_id` 与行主键、`ref.sha256` 与行指纹必须一致。恢复分支再核对 `pool_id`/`pool_generation`/`declared_at`/`expires_at`（规则另含 venue/symbol/observed_at）；只有已知旧十进制格式通过无 ref 字段模型校验时才恢复。 | `test_legacy_recovery_rejects_replaced_ref_version_id`、`test_legacy_recovery_rejects_mismatched_row_index`、`test_legacy_recovery_rejects_unrelated_contract_error` 均拒绝；合法旧负零/旧上界仍返回 `planning_legacy_snapshot`。 |
| **R3-3 P2 原始正文完整性** | profile/policy/cost/rules 四条行读取器都在模型解析前校验原始指纹；即使当前模型能把 `-0` 规范化后成功解析，原指纹不匹配仍拒绝。新增当前 `0` 改为 `-0`、旧负零、旧上界、篡改、身份替换、索引错配、无关契约错误与四读取器参数化测试。 | `test_current_zero_changed_to_negative_zero_with_original_fingerprint_is_rejected`、profile 同类用例、`test_each_row_reader_checks_raw_fingerprint_before_decoding`（4 个 reader）均通过；真实旧负零/旧上界正例继续通过。 |
| 已关闭项 | R2-1 稳定基线、R2-3 知识文档归档、R1-3 并发 CSRF、F1/F2/F5/F6/F7、成本空/部分/完整重填回归继续保留。 | 后端聚焦 117 passed；前端完整 Vitest 364 passed。 |

## 3. 接口/后端契约影响

- `CurrentPlanningView` 新增 `legacy: bool = False` 字段；`get_pool_and_refs` 语义扩展为：legacy 时返回真实池代次、refs=None；正常三态不变。
- 恢复分类新增“原始正文/身份绑定”前置校验；不新增数据库 schema、依赖或迁移，不改旧记录。
- 旧版快照的完整业务值仍不可直接读取/复用；用户必须重新填写并创建新版本。当前/历史读取都在规范化前验证原始内容；无关契约错误不会被当作可恢复旧格式。
- 篡改正文但未同步修改存储指纹（或替换 `ref.version_id`/行索引）返回 `planning_integrity_violation`；本路径不声称防御拥有数据库写权限并同时改写全部索引列的对手。

## 4. 验证

执行目录：`D:/project_git/t15/frontend` 与 `D:/project_git/t15/backend`。前端测试进程 `NODE_ENV=test`，生产 build 使用默认 production；后端测试使用主工作区已安装依赖的解释器并仅注入 `PYTHONPATH=D:/project_git/t15/backend/src`，未修改依赖文件。命令为 PowerShell 语法。

| 检查 | 完整命令 | 退出码 | 实际结果 | 证据 |
| --- | --- | --- | --- | --- |
| R4 后端共享/规划/历史兼容聚焦 | `pytest tests/shared/test_agent_types.py tests/trade_planning/test_legacy_snapshot_read.py tests/agent_runs/test_contracts.py tests/trade_planning/test_inputs.py tests/trade_planning/test_sizing.py tests/trade_planning/test_risk_checks.py tests/trade_planning/test_checklist.py tests/trade_planning/test_feedback.py tests/trade_planning/test_planning_service.py -q` | 0 | 117 passed | `.tmp/quality/t15-r4-backend-contracts.txt` |
| 后端 Ruff/Format/Pyright | `ruff check`；`ruff format --check`；`pyright --venvpath <主工作区 backend>` | 0 | 全部通过 | `.tmp/quality/t15-r4-backend-*.txt` |
| R4 完整 Vitest | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot` | 0 | 48 files / 364 tests passed；有既有 act 警告，未失败 | `.tmp/quality/t15-r4-full.txt` |
| Lint | `npm run lint` | 0 | 无错误 | `.tmp/quality/t15-r4-lint.txt` |
| Typecheck | `npm run typecheck` | 0 | 无错误 | `.tmp/quality/t15-r4-typecheck.txt` |
| 生产 build | `npm run build` | 0 | 256 modules；`index-*.js` 809.76 kB（gzip 239.69 kB）；仅既有 >500 kB chunk 警告 | `.tmp/quality/t15-r4-build.txt` |
| 统一前端 full 档 | 根目录 `Remove-Item Env:NODE_ENV; uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-r4-verify-frontend.json` | 0 | `verification=passed`，8 项 passed | `.tmp/quality/t15-r4-verify-frontend.json` |

## 5. 未验证、已知限制与重点复审

**未验证/未执行**：

- 真实浏览器双标签页 Cookie/CSRF 竞态；由前端固定响应测试证明。
- 真实后端 HTTP/SSE、真实 PostgreSQL、业务库迁移/部署；`TEST_DATABASE_URL` 未配置，未运行后端 full。
- 浏览器 e2e、响应式/可访问性视觉检查；真实模型/MCP。
- 真实业务库中的旧版快照：本轮使用真实领域模型、行解码函数和单次视图替身，未在真实 PostgreSQL 上读取。
- 历史快照完整业务值不可直接读取/复用，只提供经验证原始指纹与身份绑定的受控新版本恢复。

**重点复审**：

1. R3-1：legacy 视图是否在返回池代次前不抛错；`get_pool_and_refs` 是否仍单次读取；`resolve_current` 是否仍明确报错；完整性错误是否未被吞掉。
2. R3-2：版本 ID、行主键/索引列、原始指纹是否全部在恢复前校验；无关契约错误是否不再归类为 legacy；合法旧负零/旧上界是否仍可恢复。
3. R3-3：四个行读取器是否都在解析前校验原始指纹；当前 `0` 改 `-0` 保留原指纹是否拒绝；旧负零正例是否仍通过。

## 6. 结论边界

- 开发自测 `verified` 仅表示 R4 修复、后端聚焦、前端完整验证与静态检查完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；未合并/推送/部署，未开始 T16。
- 请以 `2ba04e8..1497fe2`（tree `80bd902`）为 R4 代码审查范围，并结合报告 `T15-rereview-db00b46.md` 独立复审；本材料不替代正式结论。
