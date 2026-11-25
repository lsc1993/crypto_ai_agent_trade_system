# T14 R1 独立复审

**正式结论为 `changes_requested`，T15 继续暂缓。** 分支 `t14-interactive-api`，复审范围 `5c2dad1..75cffef`，实现 tree `02fde44121404270153cc94ec8464c267709a3ec`，复审包 `319a151`。已核对实现 tip 至复审包仅有文档差异。行号对应受审实现，源码路径相对 `backend/src/app/`。

## F1–F12 裁定

| 首轮项 | R1 裁定 | 已成立的修复、剩余反例与复审条件 |
| --- | --- | --- |
| F1 规划旗标 | 部分修复，余项 P2 | 关闭时移除规划工具、拒绝带 planning 的启动、停止带 planning 的旧任务，且不注入重验和计划审核端口。SQL 装配、API、图分别有回归。仍有一个顺序问题：对无 planning 的普通研究任务，若最终分析引用工作台已有、同策略且可审核的计划，`agent/interactive/graph.py:805` 附近先调用产物暂存，至 833 行才检查审核端口。任务虽降级、不采纳，此决策仍可带 plan_ref 以 complete 公开。应在暂存前执行关闭门禁，并断言公开列表。旧 pending AP-01 的通用响应入口亦未检查旗标（`api/routes/agent_runs.py:229`）；可以记录回答，不能由此推断实际采纳。 |
| F2 消息应用 | 未关闭，P1 | 原来的永久重排有了退出路径，SQL 的 fence、水位单调性与同水位重放仍有效。新实现先持久化 mark_applied，才让 ContextBuilder 重读任务（`agent/interactive/graph.py:480`、`agent/interactive/context.py:510`）。因旧、新水位此时相同，609 行的必含消息集合为空，新留言进入 629 行可因预算裁掉的历史。即使普通研究上下文省略了本次留言，也已持久化 MESSAGE_APPLIED。已回答 AP-01 分支还会在构建上下文前返回。现有图回归断言调用一次与提案存在，SQL 回归断言已应用行可读。复审需在紧预算下检查真实 manifest、消息内容与持久化水位，并覆盖审核恢复时新留言的明确处置。 |
| F3 MCP 宿主路径 | 路由修复确认，可用性余项 P2 | 主审在真实 uvicorn 上运行 create_app 的 lifespan，登记端口与监听端口匹配，带凭据通过工具网关读取合成策略，结果引用正确。重复前缀已排除。但 `infrastructure/interactive_agent.py:237` 只检查 mount_app 属性，客户端指向配置的 agent_internal_api_port，外层宿主实际监听端口独立。两者不一致或服务不可达时，能力视图仍可报告可用。复审应验证登记地址不可达时的能力状态和恢复语义。 |
| F4 传输预算 | 未关闭，P1 | MCP 每个实际请求均进入 C5 回调。新增两次调用测试用 FakeBudget 每次新建尝试，同一输入在真实 TOOL 账本可能复用成功结果，尚未证明真实账本耗尽后的最后一次发送。规划报价仍在 `agent/interactive/adapters/planning_ports.py:103` 只预留一次，然后在 127 行调用 get_market。生产网关在冷缓存时读三个摘要端点及 H1 K 线，每端点至多尝试两次（`market/binance_usdm.py:224`、393、464）。构建与重验均可在只剩一个额度时发出多个请求。复审应断言网络层实际发送次数受剩余额度限制，含重试。另需核对失败结算：`infrastructure/mcp/transport.py:133` 对通过大小及重定向检查的普通 HTTP 4xx/5xx 也传入成功标志，与复审包所述响应失败记 FAILED 不符。 |
| F5 产品绑定 | build 已修，引用路径余项 P1 | 规划工具确实传入运行产品，T13 在候选、报价、暂存前拒绝资料产品不符。新增 build 反例通过。但 FINALIZE 可直接引用已有计划；`agent/interactive/artifacts.py:164`、275 的检查比较工作台、策略、候选、代次、哈希和 readiness，没有比较已读运行的 product 与计划 product。跨产品、同策略的已有计划仍可作为本次 AP-01 的材料，绕开新增的 build 检查。应在发布和准备审核前绑定当前运行产品，覆盖直接引用另一产品的已存在计划。 |
| F6 事实与财务隔离 | 部分修复，余项 P2 | 明文数字和不在目录的结构化 fact_id 已有拒绝回归。仍有两种无法证明的引用。其一，`infrastructure/interactive_agent.py:128` 把事实缩成 ID 集合，`agent/interactive/artifacts.py:137` 无法校验该事实与块内所列证据一致。其二，正文与摘要的谓词会先移除旧格式内联事实标记（`agent/numeric_facts.py:266`），公开产物随后原样保存文本，未核对这些标记。复审应验证不存在的内联事实、事实与证据错配，以及正确绑定的事实。此发现涉及公开内容可信度，未观察到真实账户数据披露。 |
| F7 原子产物 | 首轮反例关闭 | 服务在原有计划校验后批量保存；两条文档共享同一事务（`agent/interactive/artifacts.py:194`、`infrastructure/persistence/agent_run_repository.py:765`）。独立 SQL 检查覆盖批次第二项非法时无半批写入。未注入真实连接中断；F1、F5 指向缺少的前置校验。 |
| F8 AP-01 入口与到期 | 首轮反例关闭 | 两种直接采纳 CONTROL 动作均在通用建待办路径前被拒绝；FINALIZE 使用计划到期与 TTL 的较早者，已到期直接降级（`agent/interactive/graph.py:725`、861）。聚焦检查验证直接提案与截短期限，未独立执行 SQL 到期后用户回答旅程。 |
| F9 blocked 重验 | 首轮反例关闭 | adapter 保留新 ref 并根据 readiness 给出原因，图据此返回带引用的 DEGRADED（`infrastructure/interactive_agent.py:148`、`agent/interactive/graph.py:411`）。名为 blocked 重验的新增用例实际只以替身调用 adapter，检查原因与 ref。未以真实 worker 验证终态、采纳及占用不变。 |
| F10 SSE 游标 | 正常重连已修，输入边界余项 P2 | 合法 Last-Event-ID 和 after 取较大者，非法文本返回 400。两者均只验非负（`api/routes/agent_runs.py:255`），没有与数据库事件 sequence 的 Integer 范围对齐（`infrastructure/persistence/models/agent_runs.py:158`）。超出绑定范围的正整数可抵达 SQL 并触发存储错误。应为两种来源定义相同可表示范围及稳定响应，覆盖上界和上界后一位。未做浏览器/代理重连。 |
| F11 空库引导 | 入口已补，一致性余项 P2 | profile 和 policy 独立可读，公开规则读取器有实际生产适配，已提供受限刷新及 pool/refs 端点。但 `api/routes/planning_profiles.py:60` 分两次独立读取 pool 和 refs，之间如果推进池代次，同一响应可同时返回第 N 代顶层值和第 N+1 代 refs。复审应从一致快照投影，并覆盖两次读取间发生资料/规则写入的情形。CAS 仍保护后续写入。未跑完整空库 HTTP/SQL 引导。 |
| F12 发布路径 | 首轮反例关闭 | 先按工作台、精确版本和 SHA 读取，再比较路径 document_id，不一致返回 409，发布服务不会被调用。API 反例已独立重跑，SQL 查询及版本归属经静态核对（`infrastructure/persistence/knowledge_index.py:81`）。尚无独立 SQL 双文档状态断言。 |

## 独立验证

- 在 `D:/project_git/t14/backend` 以锁定依赖重跑复审包第 3 节聚焦 pytest 集合，包括图、API、报告、安全投影、规划服务、lifespan 和 MCP。结果为 **305 passed，42.40 秒**。
- 在同一目录使用新建的回环 PostgreSQL 17 临时容器，通过 `scripts.check_test_database` 的库名和角色权限预检后，独立运行 `tests/persistence/test_interactive_artifacts.py`、`tests/persistence/test_interactive_assembly.py`。结果为 **6 passed，33.80 秒**。此集合含替身 adapter 用例。临时容器已结束。
- F3 另做一次宿主 TCP 检查，使用真实 MCP runtime、客户端、服务凭据、单前缀路由及宿主 lifespan，注入合成策略目录、测试预算和工作台组件。三次 HTTP POST 均获 200，核对了实际目录调用、策略 SHA 和服务关闭。该检查未覆盖整套 SQL 装配或 Compose。
- 开发记录的 full 1701 passed 未独立重跑。未调用真实模型、私有账户或订单接口，未运行浏览器、代理、生产部署或进程恢复。上表的剩余反例来自受审代码路径审读；不得将聚焦与 SQL 测试全绿解释为这些反例已受测。

下一轮应固定新的实现 tip，优先提交 F2、F4、F5 的跨层反例，并补齐表中其余未关闭项。开发自测状态与本次正式结论分别记录。
