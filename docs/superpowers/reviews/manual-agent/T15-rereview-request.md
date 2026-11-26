# T15 R1 复审请求：F1–F8 修复

- 任务/审查单元：T15（D4-U）
- 上一轮报告：`docs/superpowers/reviews/manual-agent/T15-review-result.md`（对 `450bbac`/tree `2441324` 判 `changes_requested`：F1–F8，3 P1 + 5 P2）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、契约 v1.1（新增 C8.9）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（不预填通过；T16 继续暂停）
- 后续：R1 复审结论为 `changes_requested`（报告 `T15-rereview-a9202a4.md`）；R2 修复与复审范围见 `T15-rereview-r2-request.md`。本文件保留 R1 受审范围历史，不表示当前实现 tip。

## 1. 修复提交与准确范围

- 工作区：`D:/project_git/t15`；分支 `t15-frontend-workbench`
- 首轮受审实现：`450bbacaff585af08a070c490ecbc58ddd03edb1`（tree `2441324271d217e67b932f0c9c0d2f5166ea8fd7`）
- **R1 修复 tip**：`a9202a4a508544365c37aeabbc2f4f29de40679b`
- **R1 tree**：`e3755c3fe9bc32de202f49dd48c52698976885b1`
- **修复代码范围**：`a18abdb..a9202a4`（19 个文件，+1208/−148；`a18abdb` 为上一轮文档包，不含代码）
- 审查包文档（本文件、审查结果、契约/计划/进度/状态/README 同步）为 `a9202a4` 之后的独立文档提交，不改变实现 tip；本文件不能自引用所在提交哈希，最终文档提交以 `git log` 和交付回复为准。
- 未合并、未推送、未部署；未修改 `.env`、凭证、业务库、锁文件或迁移。

## 2. 逐项修复与回归

| 编号 | 修复 | 回归证据 |
| --- | --- | --- |
| **F1 P1 知识发布路径** | `AgentCatalogApi.publishKnowledge(documentId, ref, meta)`；HTTP 路径使用版本所属文档 ID，正文保留精确 `ref`；页面传入 `version.documentId`。Mock 发布同时校验路径文档与版本绑定。 | `covers knowledge and risk-policy catalog writes without Mock fallback`：文档 ID 与版本 ID 明确不同，断言 POST 路径包含文档 ID、不包含版本 ID，正文 `ref` 保留版本。 |
| **F2 P1 草稿丢失** | Mock 公开列表改为只返回已发布版本（与生产一致）；页面保存导入响应中的草稿到当前页面状态，显示“待发布草稿（本页导入）”，发布成功后才移除并进入公开目录/检索。 | `keeps an imported draft visible, publishes it, and finds it by search`：导入后看到草稿、发布后公开状态为已发布、检索命中。 |
| **F3 P1 规划代次** | 新增 `getPlanningPool()` 读取 T14 `GET /planning-pool`；资料/政策保存只用权威 `generation`。409 `planning_generation_conflict` 时重新读取池/资料/政策，用户再次提交才重试；不自动重放已到达业务层的写入。 | HTTP `reads the authoritative planning pool generation`；页面 `uses the authoritative pool generation after a venue-rule refresh`；页面 `rejects an edit made stale by a concurrent rule refresh, then retries after rereading`（首次旧代次 409、代次展示 1、再次保存成功）。 |
| **F4 P2 多标签页 CSRF** | 写请求 403 `csrf_invalid` 时重新 bootstrap 并用同一 requestId 重试一次；401、网络错误和其他 403 不重放。403 CSRF 由会话依赖在业务处理器之前拒绝，不产生业务副作用。 | `recovers once from a cross-tab CSRF rejection without replaying unknown results`：两次 session、两次写入、同一正文、第二写入使用新 CSRF；原有 401 不重放测试保持。 |
| **F5 P2 Mock 归档 CAS** | 策略/知识 Mock 维护与版本行分离的目录/文档代次；归档比较 `expectedVersion`，过期返回 409 且状态不变，当前代次才成功。 | `rejects stale Mock archive generations and keeps the old state unchanged`：发布新版本后用旧代次归档被拒、旧状态未变、当前代次成功；策略与知识均覆盖。 |
| **F6 P2 目录分页** | 策略/知识页面增加上一页/下一页；归档前 `readAllPages` 读取全部页求同策略/文档最大已知代次，避免 101+ 条或跨页资源使用旧代次。 | `paginates and archives a cross-page strategy using the latest known generation`：104 条版本中目标旧版本在第 2 页、最新版本在第 1 页，归档期望代次为最新值；知识同样 102 条、跨页归档。 |
| **F7 P2 时间精度** | `toLocalDateTime` 保留秒；未编辑的 `cooldownUntil`/保证金 `validUntil` 直接复用原始 UTC 字符串，只有实际修改才重新解析；时间输入 `step=1`。 | `preserves original UTC seconds for unchanged cooldown and margin validity`：带 6 位小数秒的冷却与保证金时间在只修改其他字段后原样提交。 |
| **F8 P2 十进制边界** | 新增 Agent 专用 `agentDecimalStringSchema`/正数/非负 Schema：整数最多 30 位、小数最多 18 位、绝对值不超过 30 个 1；旧工作台 DecimalString 规则不变，避免影响既有契约。 | `matches the backend decimal integer, fraction and absolute-value bounds`：21 位整数 + 18 位小数通过；30 个 1 通过；31 位整数、30 个 9、19 位小数、零/负数边界按预期拒绝。 |
| 附带 | 已有成本版本的空、部分、完整重填页面回归；Mock 生成冲突改为稳定 `WorkbenchHttpError(409, planning_generation_conflict)`。 | `requires cost re-entry when the profile already has an immutable cost version`：空成本拒绝、部分成本拒绝、完整成本保存成功。 |

## 3. 验证

执行目录：`D:/project_git/t15/frontend`；测试进程 `NODE_ENV=test`，生产 build 使用默认 production。环境：Node `v24.14.0`、npm `11.9.0`。下表命令均为 PowerShell 语法。

| 检查 | 完整命令 | 退出码 | 实际结果 | 证据 |
| --- | --- | --- | --- | --- |
| R1 聚焦 | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot src/shared/api/agent-api.test.ts src/features/agent-strategies/StrategyPoolPage.test.tsx src/features/research-knowledge/KnowledgePage.test.tsx src/features/planning/PlanningProfilePage.test.tsx` | 0 | 4 files / 24 tests passed | `D:/project_git/t15/.tmp/quality/t15-r1-focused.txt` |
| R1 完整 Vitest | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot` | 0 | 48 files / 356 tests passed；有既有 `providers.test.tsx` act 警告，未失败 | `D:/project_git/t15/.tmp/quality/t15-r1-full.txt` |
| Lint | `npm run lint` | 0 | 无错误 | `D:/project_git/t15/.tmp/quality/t15-r1-lint.txt` |
| Typecheck | `npm run typecheck` | 0 | 无错误 | `D:/project_git/t15/.tmp/quality/t15-r1-typecheck.txt` |
| 生产 build | `npm run build` | 0 | 256 modules；`index-*.js` 807.74 kB（gzip 239.09 kB）；仅既有 >500 kB chunk 警告 | `D:/project_git/t15/.tmp/quality/t15-r1-build.txt` |
| 统一前端 full 档 | 根目录 `D:/project_git/t15`：`Remove-Item Env:NODE_ENV; uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-r1-verify-frontend.json` | 0 | `verification=passed`；python/node/npm/依赖/lint/types/tests/build 8 项 passed | `D:/project_git/t15/.tmp/quality/t15-r1-verify-frontend.json` |

## 4. 未验证、已知限制与重点复审

**未验证/未执行**：

- 真实浏览器双标签页共享 Cookie 的 CSRF 竞态；F4 由固定响应测试证明，不是浏览器联验。
- 真实后端 HTTP/SSE、真实 PostgreSQL、真实模型/MCP、业务库迁移/部署；未运行 `http-e2e` 或后端 full。
- 浏览器 e2e、响应式/可访问性视觉检查。
- 知识草稿刷新后的恢复：生产公开列表不含草稿，当前 C8.1 没有草稿列表端点；刷新后需重新导入。这是明确限制，不是本轮修复范围。

**重点复审**：

1. F1：知识发布路径是否使用文档 ID，正文 ref 是否保留精确版本；测试是否真正使用两个不同 UUID。
2. F2：Mock 列表是否只返回已发布版本；导入草稿是否在当前页面可见、发布后才进入公开目录/检索。
3. F3：页面是否只读 `GET /planning-pool` 权威代次；规则刷新后、编辑期间 409 后是否重新读取而非自动重放旧写入；Mock 冲突码是否与后端一致。
4. F4：403 `csrf_invalid` 是否只重试一次、复用 requestId/正文；401/网络错误/其他 403 是否仍不重放；新 CSRF 是否来自第二次 bootstrap。
5. F5：Mock 归档是否比较目录/文档代次；过期期望值是否 409 且状态不变。
6. F6：分页是否覆盖 101+ 条；归档是否读取全部页求最新代次；跨页测试是否真正的第 2 页目标。
7. F7：未编辑时间是否复用原始 UTC 字符串；带小数秒测试是否经过真实表单提交。
8. F8：Agent 专用十进制边界是否与后端 `DecimalText` 一致；旧工作台 Schema 是否未被放宽或收紧。

## 5. 结论边界

- 开发自测 `verified` 仅表示 R1 修复、聚焦、完整 Vitest、静态检查、生产 build 与统一前端 full 档完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；未合并/推送/部署，未开始 T16。
- 请以 `a18abdb..a9202a4`（tree `e3755c3`）为 R1 代码审查范围，并结合首轮受审 `450bbac` 与报告 `T15-review-result.md` 独立复审；本材料不替代正式结论。
