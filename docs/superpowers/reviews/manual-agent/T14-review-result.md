# T14 首轮独立审查

**正式结论为 `changes_requested`。受审实现 `5c2dad1` 未通过，T15 暂缓。** 分支为 `t14-interactive-api`，实现的直接父提交为 `ed7d626`，tree 为 `71a081794b744e5c3166e374b89f2105511c9d77`。从实现到审查包 `bc9954e` 仅有三个文档文件变化。以下行号对应实现 tip。发现依据为静态调用链，测试执行范围另列。

## 阻塞发现

| 编号 | 代码位置（相对 backend/src/app） | 实际行为、影响及复审条件 |
| --- | --- | --- |
| F1 · P1 | `infrastructure/interactive_agent.py:192`、`agent/interactive/tools/planning_tool.py:114`、`api/routes/agent_runs.py:109` | 单开交互 Agent、关闭手动规划时，生产目录仍登记规划工具，启动任务仍接受 planning refs。已有有效资料的任务可进入 T13 构建和暂存流程，能力接口同时报告关闭。复审应覆盖关闭旗标时的任务准入、工具目录、旧任务恢复和 AP-01 入口。 |
| F2 · P1 | `infrastructure/persistence/agent_run_repository.py:337`、`agent/interactive/graph.py:457`、`infrastructure/persistence/agent_commit_coordinator.py:536` | 消息写入推进 received，生产历史只读已应用消息，生产图未调用 mark_applied。提交前只要 received 大于 applied，coordinator 就重新排队。在等待 AP-01 时留言再批准或拒绝，已回答交互仍不能收尾。覆盖真实仓储的留言、回答、重新认领，断言消息恰好应用一次、任务终结且采纳次数正确。 |
| F3 · P1 | `main.py:943`、`infrastructure/mcp/server.py:90`、`infrastructure/interactive_agent.py:182` | runtime.app 自带 /internal/agent-mcp 挂载，宿主再次挂相同前缀。按登记路径请求时，内层路由匹配不到剩余路径。仅有 runtime 对象就报告 MCP 可用，且替换掉本地策略读取处理器。复审应通过应用 lifespan 和登记端口完成真实 loopback 策略读取，并验证失败状态及关闭释放。 |
| F4 · P1 | `infrastructure/interactive_agent.py:185`、`infrastructure/mcp/client.py:213`、`agent/interactive/adapters/planning_ports.py:93` | MCP 工具级尝试和单次客户端传输计数都已存在，但多次调用中的实际 HTTP 请求没有共享 C5 任务级 TRANSPORT 账本。新规划报价路径也直接调用行情网关。进度文档 T10 已明确把 MCP 任务总预算交接给 T11/T14。复审应验证多次工具调用的总计数、预算耗尽后停止发送，以及失败请求计账。 |
| F5 · P1 | `agent/interactive/adapters/planning_ports.py:49`、`trade_planning/service.py:120` | 生产适配器从运行的冻结证据求候选，T13 却用 planning refs 对应 profile 的产品取报价和构建计划。两处之间只核对候选 ID 和策略，缺少运行产品与资料产品的等值约束。合法的 BTC 研究任务可以混入 ETH 规划资料并进入数量和风险计算。复审应在取报价、暂存之前拒绝跨产品组合。 |
| F6 · P1 | `agent/interactive/artifacts.py:95`、`reports/interactive.py:49` | 公开前仅检查 evidence UUID 的成员关系。fact_refs 中的事实 ID 没有对照本次冻结事实目录，模型正文与 safe_summary 也可直接携带未经核验的金额或价格断言并标为 complete。现有投影测试证明示例结构没有复制计划数值，尚不能证明 C6/C8.2 的定性文本和程序事实约束。复审应覆盖虚构事实、正文及摘要中的无依据数值，并验证合法事实引用仍可发布。 |
| F7 · P2 | `agent/interactive/artifacts.py:115`、`api/routes/agent_runs.py:154` | 两次独立保存 complete 产物之后才检查计划是否存在、候选是否一致、是否已过期或 blocked。失败时任务降级，但产物列表仍枚举已提交的决策行，向用户提供被拒绝的计划引用。应验证失败后公开列表的实际内容，并覆盖第二次写入失败。 |
| F8 · P2 | `agent/interactive/graph.py:686`、`agent/interactive/graph.py:818` | 模型直接提出 adopt_manual_plan 时，通用 CONTROL 分支用提案正文哈希创建待办，绕开 FINALIZE 的计划语义材料准备，最终 SQL 仍会拒绝哈希不符的采纳。FINALIZE 的正规入口也只用 24 小时 TTL，未取计划到期与 TTL 的较早者。复审应使两个入口遵守相同材料条件，并验证到期后不能再回答。 |
| F9 · P2 | `infrastructure/interactive_agent.py:106`、`agent/interactive/graph.py:402`、`trade_planning/service.py:187` | 市价最大不利价变化时，T13 会成功保存一个 blocked 检查版本。新适配器丢掉 readiness 只返回 ref，图以非空引用判 completed，与 C8.2 对材料变化要求的 degraded 不符。计划仍受 blocked 保护，但任务状态掩盖重验结果。复审应验证该版本保留、任务降级、旧采纳与占用不被改写。 |
| F10 · P2 | `api/routes/agent_runs.py:255` | SSE 输出 id 并在补拉后主动关闭，重连却只读 URL 的 after。原生 EventSource 的重连进度位于 Last-Event-ID，URL 不变，导致重复发送同一批历史事件。覆盖显式 after、自动重连、空页和分页边界。 |
| F11 · P2 | `api/routes/planning_profiles.py:34`、`infrastructure/persistence/planning_input_repository.py:371`、`trade_planning/input_service.py:88` | GET 丢弃当前池代次。先创建政策、尚无 profile 时，组合查询直接返回空，已创建政策也无法重读。生产代码另无 refresh_venue_rules / resolve_refs 调用方，空工作台不能经现有入口取得首份规则快照和完整 refs。应验证从空库建立资料、刷新规则、读取当前代次和构造第一份规划输入的受限流程。该缺口发生在后端，与浏览器验收可分别验证。 |
| F12 · P2 | `api/routes/knowledge.py:77` | 知识发布直接丢弃路径 document_id，仅按正文 ref 决定写入对象。路径文档 A 配文档 B 的引用会发布 B，破坏资源绑定。复审应验证路径与引用不一致被拒绝，两个文档的状态均保持原值。 |

## 已核对的边界

- 会话 bootstrap 校验精确 Origin 白名单及 Host，写入另核对 Cookie 会话和该会话的 CSRF，读取只要求有效 Cookie。工作台由服务端固定，Cookie 配置 HttpOnly、SameSite=Strict。Host 接受任意回环端口，HTTPS 判定也直接读取 X-Forwarded-Proto。上述证据覆盖本地单工作台代码路径。尚无真实浏览器、代理和部署入口的来源边界验收。
- 产物查询按类型过滤 context_manifest，manual_plan 视图只包含引用。F6 针对模型文本和事实内容的完整性，F7 针对可见产物的提交时点。本次未观察到真实账户资料泄露。
- 正规 AP-01 approve 从 ANSWERED 构造含 plan_ref、语义材料哈希、pool_id 和 pool_generation 的提案，最终采纳由 coordinator 的锁内校验决定。reject/request_changes 走无采纳终态。F2、F8 限制了这条路径可成立的条件。
- 普通启动 DTO 拒绝非空 revalidate_plan_id；旧请求在规范指纹中排除空字段。重验路由校验当前池代次并从采纳任务绑定 parent、thread、策略及规划引用；prepare 在模型和证据调用前转入重验。F9 发生在重验服务返回之后。

## 验证证据

本次在 `D:/project_git/t14/backend` 独立重跑审查包第 5 节的 T14 最终聚焦 pytest 集合，使用单独 basetemp，退出码 0，**212 passed in 19.44s**。该集合包含 ASGI 路由、图与投影单测及注入替身的 lifespan 测试。装配 SQL 冒烟明确排除了 MCP 和模型密钥。开发报告所列 SQL 3 passed 与 full 1686 passed 属开发证据；本次核读了 full JSON 的计数，未独立重跑 SQL 或 full。未执行真实模型、完整 worker＋SQL 审核旅程、生产 TCP MCP、浏览器、Nginx/Compose、重启恢复或部署。测试先红后绿的红阶段也没有证据。

复审应固定新的实现 tip，并针对 F1–F12 提交相应修复及反例回归。原有聚焦与 full 结果保留各自的证据范围。
