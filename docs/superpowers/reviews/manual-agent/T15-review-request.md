# T15 审查请求：前端契约、适配器与策略/知识/规划资料页面

- 任务/审查单元：T15（D4-U）
- 执行模型：DeepSeek Harness / `deepseek-flash`（具体构建版本未知）
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、契约 v1.1（新增 C8.8）
- 开发自测状态：`verified`
- 正式审查状态：`awaiting_review`（不预填通过；T16 继续暂停）
- 后续：首轮审查结论为 `changes_requested`（报告 `T15-review-result.md`）；R1 修复与复审范围见 `T15-rereview-request.md`。本文件保留首轮受审范围历史，不表示当前实现 tip。

## 1. 工作区、提交与准确范围

- 工作区：`D:/project_git/t15`（隔离 worktree，从 `main` 创建）
- 分支：`t15-frontend-workbench`
- base（main）：`590453f2ba05f73487c5f0a6664dfc8a513226bc`（T14 合并后）
- **实现 tip**：`450bbacaff585af08a070c490ecbc58ddd03edb1`
- **实现 tree**：`2441324271d217e67b932f0c9c0d2f5166ea8fd7`
- **准确代码范围**：`git diff 590453f..450bbac`，25 个文件，+5350/−2
- 审查包文档（本文件、契约/计划/进度/状态/README/AGENTS 同步）为实现 tip 之后的独立文档提交，不改变实现 tip；本文件不能自引用所在提交哈希，最终文档提交以 `git log` 和交付回复为准。
- 未合并、未推送、未部署；未修改 `.env`、凭证、业务库或真实资金配置；未新增生产依赖或数据库迁移。

实现提交：`feat: add strategy knowledge and planning workbench forms`（`450bbac`）。改动文件：

```text
M  frontend/src/app/router.tsx
M  frontend/src/components/layout/Sidebar.tsx
A  frontend/src/domain/agent-common.ts
A  frontend/src/domain/agent-run.ts
A  frontend/src/domain/agent-strategy.ts
A  frontend/src/domain/knowledge.ts
A  frontend/src/domain/manual-plan.ts
A  frontend/src/features/agent-strategies/StrategyPoolPage.tsx
A  frontend/src/features/agent-strategies/StrategyPoolPage.test.tsx
A  frontend/src/features/planning/PlanningProfilePage.tsx
A  frontend/src/features/planning/PlanningProfilePage.test.tsx
A  frontend/src/features/research-knowledge/KnowledgePage.tsx
A  frontend/src/features/research-knowledge/KnowledgePage.test.tsx
A  frontend/src/shared/api/agent-api.test.ts
A  frontend/src/shared/api/agent-http-api.ts
A  frontend/src/shared/api/agent-mock-api.ts
A  frontend/src/shared/api/agent-workbench-contract.ts
M  frontend/src/shared/api/http-workbench-api.ts
M  frontend/src/shared/api/hybrid-workbench-api.ts
M  frontend/src/shared/api/hybrid-workbench-api.test.ts
M  frontend/src/shared/api/mock-workbench-api.ts
M  frontend/src/shared/api/workbench-api.ts
M  frontend/src/shared/mocks/MockModeControls.test.tsx
M  frontend/src/styles/index.css
M  frontend/vite.config.ts
```

## 2. 任务范围与 FR/AC/HN 映射

T15 只交付前端目录/资料层：策略目录、知识目录、本地规划资料/政策表单，以及它们经 `WorkbenchApi` 的 HTTP/Mock/Hybrid 适配器。未交付任务交互、计划审核页面（T16）、真实 HTTP/SQL 旅程（T17）或真实模型质量（T18）。

| 标识 | 本轮覆盖 | 证明/限制 |
| --- | --- | --- |
| FR-04 | 知识导入、版本状态、检索预览、无命中与停用展示 | Mock/HTTP 契约与页面测试；非真实 RAG 质量 |
| FR-10 | 不可变策略版本、组合组成版本、能力集合、无评估器明确不能生成数值计划 | 目录/页面测试；未实现 MACD/三重过滤等未来算法 |
| FR-14 | 本地资金/保证金/风险政策/成本/保证金证据表单；未知保持 null；政策修改显示前后差异 | 前端表单与契约测试；未接真实用户财务资料或数据库 |
| AC-04 | 知识无命中/停用可见，版本状态分开 | 页面测试 |
| AC-08 | 无评估器条目明确“仅可用于方法研究；不能生成数值计划” | 策略页测试 |
| AC-18 | 旧路由/页面保留，仅新增 `/agent-strategies`、`/research-knowledge`、`/planning` | 完整前端回归 48 files/347 tests |
| AC-22 | 未知资金/风险不填 0，提交为 null；已有成本版本拒绝静默丢失 | 页面测试与表单逻辑 |
| AC-28 | 组合组成版本/角色/参数可读，不执行或编造组合算法 | 策略页 Mock 测试 |
| AC-29 | 财务值不进入聊天、URL、localStorage、前端日志；无私有账户/订单入口 | 页面实现与契约测试；非真实 HTTP/模型链路 |
| HN-12 | 浏览器只读取目录/资料授权投影；不展示原始模型/Prompt/凭证 | 契约 Schema 与页面无相关字段 |
| HN-14 | 结构化财务值仅保存在受限规划表单/规划 API，模型/事件投影不包含 | 前端不写聊天/URL/localStorage；后端隔离沿用 T14 |

## 3. 关键实现取舍与公共契约

1. **只扩展 AgentCatalogApi**：`WorkbenchApi extends AgentCatalogApi`；`AgentRunApi` 仅在 `agent-workbench-contract.ts` 声明，不并入 WorkbenchApi，不返回假任务/空计划/T16 占位成功，符合 C8.1 的分批约束。
2. **同源 HTTP 会话**：`AgentHttpApi` 固定请求同源 `/api/v1`，首次读取/写入先 `POST /agent-session`，HttpOnly Cookie 由浏览器管理，CSRF 只在内存；写请求携带 `X-CSRF-Token`；204 归档不解析正文；未知副作用的 401 不自动重放。显式 `createAgentSession()` 会等待在途 bootstrap 后再重建，避免旧会话迟到响应覆盖新 CSRF。Vite dev/preview 仅代理 `/api` 到默认 `127.0.0.1:8000`，可用非 `VITE_` 的 `AGENT_PROXY_TARGET` 覆盖。
3. **不静默回退**：`market-api`/`api` 的目录请求失败直接抛出安全错误；Hybrid 对 `AgentCatalogApi` 直接委托 HTTP，不回落 Mock。`AgentMockApi` 明确返回 `mock_demo_only`，检索只是演示词项匹配，不作为 RAG 质量证据。
4. **未知与差异**：规划资料/政策字段为空时提交 `null`，不按 0/默认百分比/默认杠杆处理；政策表单在已有政策时展示字段前后差异；强制止损、冷却、熔断没有关闭开关。
5. **保证金绑定**：表单包含适用产品、方向、入场价、数量、名义额、维持保证金/强平参考等字段，说明必须与具体计划一致；用户声明不被描述为交易所账户核实。
6. **契约修正**：C8.1 原清单把占用处理回执写成 `PlanningFeedbackReceipt`；实现按 T14 `CommitmentResolutionReceipt` 定义为 `PlanningCommitmentReceipt`，并把 `ExecutionFeedbackInput`/`CommitmentResolutionInput` 定义为去掉 `requestId`/`expectedPoolGeneration` 的正文，由 `CommandMeta.expectedVersion` 在 HTTP 边界映射为 `expectedGeneration`。该修正已写入契约 C8.1/C8.8。
7. **成本版本限制**：`PlanningProfileSnapshot` 只返回 `costsRef` 不返回成本正文；已有成本版本的资料再次保存时，页面要求重新填写成本并拒绝提交，防止新资料静默丢成本。
8. **规划代次**：C8.1 无独立 pool 读取端点；页面用当前 profile/policy 的最大已知 `poolGeneration` 作为写入 `expectedVersion`。并发推进时服务端 409，页面提示刷新，不伪造成功。
9. **归档 CAS**：策略/知识归档用同策略/同文档的最大已知代次作为乐观版本；期间有新发布/草稿变更时服务端 409。
10. **检查集合**：前端 `ManualPlanViewSchema` 校验安全 DTO 形状与十进制字符串（number 数量被拒绝），但不复制后端 34 项固定检查名集合；完整性仍由服务端强制。若审查认为前端也应固定该集合，可作为后续修正项。

## 4. 接口、依赖与迁移影响

- 前端公共接口：`WorkbenchApi` 新增 `AgentCatalogApi` 的 16 个方法；三个适配器同批实现。`AgentRunApi` 声明 16 个方法，T16 才并入。
- 新增前端领域模块与页面；未修改后端代码、数据库 schema、Alembic 链、Compose、`.env` 或锁文件。
- 无新增生产依赖；使用既有 React 19、Zod 4、TanStack Query、React Router、Vitest/Testing Library。构建仍为既有 Vite 入口。
- 财务数值全部使用十进制字符串；未使用 `number` 做金融计算。时间仍为 UTC RFC3339；表单 `datetime-local` 只在输入边界转换为 UTC ISO。
- 迁移 head 未变，本轮不运行数据库迁移或业务库操作。

## 5. 验证

执行目录：`D:/project_git/t15/frontend`（测试进程 `NODE_ENV=test`；生产 build 使用默认 production 环境）。环境：Node `v24.14.0`、npm `11.9.0`。宿主进程初始 `NODE_ENV=production` 导致 `npm ci` 省略 devDependencies，本轮用 `npm ci --include=dev` 安装锁定测试依赖；未修改 `package.json`/`package-lock.json`。下表命令均为 PowerShell 语法。

| 检查 | 完整命令 | 退出码 | 实际结果 | 证据 |
| --- | --- | --- | --- | --- |
| 红阶段 | `$env:NODE_ENV="test"; npm run test -- --run src/shared/api/agent-api.test.ts src/features/agent-strategies/StrategyPoolPage.test.tsx src/features/research-knowledge/KnowledgePage.test.tsx src/features/planning/PlanningProfilePage.test.tsx` | 1 | 4 文件失败；`agent-api.test.ts` 因模块缺失为 0 test，3 个页面 7 failed / 0 passed | 本轮会话输出；未单独落盘，不能当作通过 |
| 聚焦 | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot src/shared/api/agent-api.test.ts src/features/agent-strategies/StrategyPoolPage.test.tsx src/features/research-knowledge/KnowledgePage.test.tsx src/features/planning/PlanningProfilePage.test.tsx` | 0 | 4 files / 15 tests passed | `D:/project_git/t15/.tmp/quality/t15-frontend-focused.txt` |
| 完整 Vitest | `$env:NODE_ENV="test"; npm run test -- --run --reporter=dot` | 0 | 48 files / 347 tests passed；有既有 `providers.test.tsx` act 警告，未失败 | `D:/project_git/t15/.tmp/quality/t15-frontend-full.txt` |
| Lint | `npm run lint` | 0 | 无错误 | `D:/project_git/t15/.tmp/quality/t15-frontend-lint.txt` |
| Typecheck | `npm run typecheck` | 0 | 无错误 | `D:/project_git/t15/.tmp/quality/t15-frontend-typecheck.txt` |
| 生产 build | `npm run build` | 0 | 255 modules；`index-*.js` 801.41 kB（gzip 237.08 kB）；仅既有 >500 kB chunk 警告 | `D:/project_git/t15/.tmp/quality/t15-frontend-build.txt` |
| 统一前端 full 档 | 根目录 `D:/project_git/t15`：`Remove-Item Env:NODE_ENV; uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-verify-frontend.json` | 0 | `verification=passed`；python/node/npm/依赖/lint/types/tests/build 8 项 passed | `D:/project_git/t15/.tmp/quality/t15-verify-frontend.json` |

`.tmp/` 为本地忽略证据目录，不随提交传递；审查包只保留安全摘要与重现命令，不包含原始浏览器 trace、连接串或财务资料。

## 6. 未验证项、已知风险与重点审查

**未验证/未执行（不记为通过）**：

- 真实后端 HTTP/SSE、真实 PostgreSQL、会话 Cookie 跨代理、CSRF/Origin/Host 的实际浏览器行为；未运行 `http-e2e`。
- 浏览器 e2e、响应式/可访问性视觉检查；未运行 Playwright。
- 真实模型、真实 TCP MCP、业务库迁移/部署、真实用户资金/费率/保证金资料或任何实盘可实施性。
- 根目录后端 full、Alembic 业务库升级；本轮仅前端组件范围。
- 页面只经 Vitest/Testing Library 与 Mock 验证；不可据此宣称手动规划闭环已上线。

**已知风险/限制**：

1. 规划写入代次来自 profile/policy 的最大已知 `poolGeneration`，不是独立 pool 端点；并发窗口由 409 兜底。
2. 成本正文不随 profile 返回；已有成本版本必须重填，否则页面拒绝提交。这是保守失败，不是静默保留旧成本。
3. 策略/知识归档的期望代次是最大已知值，不是当前目录定义/文档代次；并发更新会 409，页面提示刷新。
4. 前端不复制 34 项固定检查名，计划视图检查集合完整性依赖后端。
5. `AgentHttpApi` 会话过期只把 401 安全抛出，不自动刷新重放；用户需刷新/重建会话。该行为未做浏览器联验。
6. Vite proxy 未在真实 dev/preview 进程验证；测试只验证客户端 URL/请求形状。
7. 规划表单字段较多，未做完整键盘/屏幕阅读器旅程；T16/T17 可继续补充。

**建议重点审查**：

1. `agent-http-api.ts`：同源路径、会话 bootstrap 去重、CSRF 注入、204 处理、401 不重放、错误信封、分页 camelCase。
2. `agent-workbench-contract.ts`：AgentCatalogApi 是否与 C8.1 一致；AgentRunApi 是否确实未并入；`ExecutionFeedbackInput`/`CommitmentResolutionInput`/回执修正是否合理。
3. `manual-plan.ts`：DecimalString/null 语义、`ManualPlanViewSchema` 是否拒绝 number 数量、是否漏掉关键安全字段。
4. `PlanningProfilePage.tsx`：未知→null、已有成本版本拒绝静默丢失、政策差异、强制止损/冷却/熔断无关闭开关、读取失败时禁止写入。
5. `StrategyPoolPage.tsx`/`KnowledgePage.tsx`：无评估器文案、归档 CAS、停用/无命中状态、不得把 Mock 当真实数据。
6. `hybrid-workbench-api.ts`：目录请求不回落 Mock；`mock-workbench-api.ts` 的 `mock_demo_only` 与内存写入边界。
7. `vite.config.ts`：仅 `/api` 同源代理、默认 loopback、无通配 CORS/凭证扩张。

## 7. 结论边界

- 开发自测 `verified` 仅表示本轮前端契约/适配器/页面、聚焦、完整 Vitest、静态检查、生产 build 与统一前端 full 档已完成，不等于原审查助手正式通过。
- 正式审查状态保持 `awaiting_review`；未自行标记通过，未合并/推送/部署，未开始 T16。
- 请以 `590453f..450bbac`（tree `2441324`）为准确代码范围独立审查；实现 tip 之后的文档提交只同步状态与审查材料。
