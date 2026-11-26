# T15 首轮正式审查

**结论为 `changes_requested`。T15 不放行，T16 继续暂停。** 审查分支为 `t15-frontend-workbench`，实现范围为 `590453f..450bbac`，tree 为 `2441324271d217e67b932f0c9c0d2f5166ea8fd7`，共 25 个文件、+5350/−2。独立文档包 `450bbac..a18abdb` 涉及 11 个说明文件。以下代码位置均相对于仓库根目录，结论来自前端入口与 T14 服务端实现的逐项比对。

| 编号 | 位置 | 触发条件、实际影响和复审要求 |
| --- | --- | --- |
| F1 · P1 | `frontend/src/shared/api/agent-http-api.ts:198` | 知识发布将版本 UUID 填入文档路径。T14 的 `backend/src/app/api/routes/knowledge.py:80` 校验路径等于该版本所属文档。正常的两个不同 UUID 会得到 409。修正 C8.1、页面和适配器的参数传递，测试用两个不同 UUID 断言路径为文档 ID、正文保留精确版本引用。目前 HTTP 测试明确断言了错误路径。 |
| F2 · P1 | `frontend/src/features/research-knowledge/KnowledgePage.tsx:66` | 导入成功后清空输入并丢弃返回的草稿，只刷新列表。生产查询 `backend/src/app/infrastructure/persistence/knowledge_index.py:376` 仅列已发布版本，页面无法让用户选中刚导入的草稿进行发布。Mock 把草稿也列出，遮住了这个断点。复审需在符合生产列表语义的条件下走通导入、看到草稿、发布和检索。 |
| F3 · P1 | `frontend/src/features/planning/PlanningProfilePage.tsx:588` | 保存资料和政策使用两个不可变快照代次的最大值。刷新场所规则会独立推进资金池代次（`backend/src/app/infrastructure/persistence/planning_input_repository.py:317`），此后两种保存均持续 409，刷新页面仍读到相同快照。T14 已有 `GET /planning-pool`。应读取权威代次并与表单读取基线协调，覆盖规则刷新后重新读取再保存，以及编辑期间真实并发仍被拒绝。同步更正文档包对代次来源的说明。 |
| F4 · P2 | `frontend/src/shared/api/agent-http-api.ts:294` | 两个同源标签页各自 bootstrap。后打开的页面替换共享 HttpOnly Cookie，先打开的页面仍使用旧内存 CSRF，读取可成功，写入持续 403。见 `backend/src/app/api/routes/agent_runs.py:97` 与 `backend/src/app/api/agent_session.py:101`。验证两页共享 Cookie 时的会话协调或显式恢复，保留未知结果写入不自动重放的约束。 |
| F5 · P2 | `frontend/src/shared/api/agent-mock-api.ts:182`、`:250` | 两个归档实现均丢弃命令元数据，过期 expectedVersion 也能改变策略或知识状态。HTTP 页面传递的是同资源已知最大代次，生产仓储会比较当前代次。应覆盖获取旧代次、发布新版本、用旧代次归档被拒且状态不变，再用当前代次成功。 |
| F6 · P2 | `frontend/src/features/agent-strategies/StrategyPoolPage.tsx:41`、`frontend/src/features/research-knowledge/KnowledgePage.tsx:33` | 两页固定请求前 100 条，未使用 total 提供翻页。第 101 条及之后的历史版本无法在目录查看，完全落在后续页的资源也无法从页面归档。覆盖多页目录及跨页归档代次。 |
| F7 · P2 | `frontend/src/features/planning/PlanningProfilePage.tsx:304` | 回填已有 cooldownUntil 与保证金证据 validUntil 时仅保留到分钟。原冷却截止时间若为 12:34:59Z，仅修改其他字段再保存也会使截止时间提前 59 秒。应保留未编辑时的原始 UTC 值，并验证秒及小数秒的往返。 |
| F8 · P2 | `frontend/src/domain/manual-plan.ts:22`、`frontend/src/domain/primitives.ts:13` | 新 DTO 复用总位数最多 38 位的规则，T14 DecimalText 分别限制整数和小数位数，另校验绝对值（`backend/src/app/shared/agent_types.py:31`）。例如合法的 21 位整数加 18 位非零小数会让已有资料整页解码失败，而 31 位正整数能过前端校验但会被服务端拒绝。以同一组真实线格式样例验证双向边界，保留既有工作台契约。 |

## 审查请求中的其他边界

- 固定相对路径、same-origin 凭据、同实例首次会话去重、内存 CSRF、204 无正文和客户端收到 401 后不自动重放写请求，均有代码依据。Hybrid 的目录方法直接委托 HTTP，失败向上传递。Vite dev/preview 配置保留 Host，默认代理目标为回环地址。
- 空财务输入明确提交 null，显式零仍为字符串，计划数量的 number 输入会被拒绝。已有 costsRef 且未填写成本时，表单在调用 API 前阻止提交，部分重填也需通过所有必填项校验。开发审查包称成本重填有页面测试，现有 PlanningProfilePage.test.tsx 的三个场景只覆盖空值、政策差异和保证金字段展示；复审请验证已有成本的空、部分和完整重填。
- `AgentRunApi` 仍为声明，未并入 `WorkbenchApi`。本轮结论不涉及 T16 的任务与计划审核界面。

## 独立验证

在仓库根目录执行 `uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-formal-frontend.json`，退出码 0，8 项均通过，包含 lint、typecheck、完整 Vitest 与生产构建。聚焦复跑的三个目录/API 测试文件共 12 项通过。上述 F1–F8 来自跨端源码核对，本轮未执行浏览器、真实 HTTP/SQL 联验或后端 full；多标签页的 403 为会话实现推导，独立后端复现环境缺少 starlette。复审应提交新的实现 tip 并逐项附上反例回归结果。
