# T14 R2 独立复审

**正式结论为 `changes_requested`，T15 继续暂缓。** 受审分支 `t14-interactive-api`，增量 `75cffef..100639f`，实现 tree `46cb2308946e8cf250fda0327375c6b4dc52ffee`，复审包 `9c2c9c0`。实现至复审包只改文档。以下源码路径相对 `backend/src/app/`。

## 未关闭项

| 编号 | 证据、影响和复审条件 |
| --- | --- |
| **R2-1 · P1 · F2** | 正常 prepare 已先把未应用留言作为必含块构建 manifest，再推进水位；上下文超限会 FAILED 并保留旧水位。但几个提前返回分支仍避开这段逻辑。`agent/interactive/graph.py:474` 在消息处理前执行确定性重验；476 行附近对关闭规划的旧任务直接返回 DEGRADED。独立组合运行真实图和仓库测试替身，关闭规划、received=1、applied=0 时得到 `degraded / manual_planning_disabled`，应用调用数为零。生产 coordinator 在 `infrastructure/persistence/agent_commit_coordinator.py:536` 遇到该结果必定以 messages_pending 重排，下一片段仍遇相同条件。重验任务带待处理留言时还可能先执行重验、追加检查版本，再被重排。应覆盖关旗标旧任务、带留言的确定性重验以及准备阶段不可恢复失败，验证水位真实、任务终结、重验只执行一次。图分支已实测，重复认领及数据库副作用由提交调用链推断。 |
| **R2-2 · P2 · F3** | `main.py:846` 在 lifespan 启动完成前探测同一宿主端口。正常 uvicorn 冷启动此时尚未接受请求，一次失败就固定写入 mcp_unreachable。独立使用真实 uvicorn、同一配置和监听端口、真实 MCP runtime 与服务凭据、合成策略目录启动 create_app；启动后工具通过三次 HTTP 200 成功读取策略且 SHA 匹配，同时应用状态仍为 mcp_available=False、原因 mcp_unreachable。新增用例只验证未监听端口。复审应在可接收连接后核对可用性，并覆盖正确端口、错误端口以及暂时不可达后恢复。 |
| **R2-3 · P1 · F5 历史审核恢复** | 新 FINALIZE 的产品检查位于 `agent/interactive/artifacts.py:202`，在批量写入及建待办之前，R1 的直接引用反例已关闭。但上一版能够产生的跨产品待办若已持久化，升级后回答或恢复不会再经过 FINALIZE。`answered_for` 在同文件 276 行调用的 `_checked_plan_material` 只核对工作台内计划、策略、语义哈希和代次，未比较当前修订的运行产品；`graph.py:429` 随后可构造采纳提案。最终 SQL 核对用户批准、版本、材料、池与占用，也未核对运行产品。其他采纳条件仍须满足。此为静态兼容性反例，未声称存在此类业务数据。复审应以已持久化的同策略、跨产品 AP-01 验证恢复拒绝、无采纳或占用，并保留同产品恢复正例。 |
| **R2-4 · P2 · F4 非默认网关及报价失败结算** | 默认 Binance 路径确实每次仅发一次 ticker 请求。规划端口却仍接受不要求 get_quote 的 PublicMarketGateway；缺此方法就以一次预算调用聚合 get_market（`agent/interactive/adapters/planning_ports.py:140`），注入合规旧网关时无法保证逐请求计数。另以真实 Binance 网关、httpx 内存响应和记录型账本分别返回 200、400、503：三次各只有一个 GET、一次预留，结算依次为 succeeded、unknown、unknown。400 已有明确的上游拒绝，报价适配器的通用异常分支仍将其记为未知。MCP 的 4xx/5xx FAILED 修复已经成立。复审应使所有受支持的报价适配路径维持发送上限，并验证已知响应失败和网络结果未知的不同账本记录。 |
| **R2-5 · P2 · F11 空值分支** | 完整资料路径已由同一次持锁 resolve_current 生成顶层代次和 refs，R1 的 N/N+1 非空引用混合已修复。若尚无 profile 或池，`trade_planning/input_service.py:143` 在第一次事务返回 None 后另读 get_pool，并固定返回 refs=None。若两次读之间创建最后一份完整 profile（政策、规则可先存在），响应会携带已具备完整 refs 的新代次和旧的空结论。现有单次读取断言覆盖 current 非空。应在一次一致读取中同时表达无池、有池但缺资料、资料完整三态，并验证首次补齐与读取交错。静态事务时序，未观察到 CAS 绕过。 |

## 已核对的其他边界

- **F1** 关闭规划时，图在暂存前拒绝携带 plan_ref 的最终分析，产物服务也单独检查旗标。旧 AP-01 响应路由按工作台、run 与 interaction 识别两种采纳动作并拒绝写入。F1 关于发布和响应的反例关闭；上述旧任务的调度问题计入 F2。
- **F6** 生产事实目录保留事实对应的 evidence_ids，产物按块核对绑定关系，并在正文及摘要中拒绝未渲染的内联标记。合法结构化引用仍可通过。R1 两个残项关闭；覆盖范围为当前策略评估目录。
- **F10** after 和 Last-Event-ID 超过 2147483647 时均在 SQL 调用前返回无效游标，合法续读仍取较大值。上界及后一位的回归通过。R1 的数据库绑定溢出反例关闭。
- **F7、F8、F9、F12** 沿用 R1 对首轮反例的关闭裁定。R2 没有提供这些流程的完整端到端验收。

## 独立验证与证据边界

- 在 `D:/project_git/t14/backend` 用锁定依赖重跑复审包第 3 节的聚焦集合，**313 passed in 21.78s**。覆盖图、API、公开产物、规划服务、安全投影、lifespan 和 MCP。
- 在同目录，以独立临时 PostgreSQL 17、专用测试库及受限角色通过 `scripts.check_test_database` 预检，运行 `tests/persistence/test_interactive_artifacts.py` 和 `tests/persistence/test_interactive_assembly.py`，**6 passed in 15.87s**。该集合含替身用例。验证后已关闭临时容器。
- 另做了上表所列真实宿主 TCP 读取、图分支组合及默认报价网关内存 HTTP 检查。后者没有访问 Binance。MCP 单请求预算耗尽、后续发送停止及 401 FAILED 的用例已重跑，预算端为测试替身。
- 开发记录的 full **1709 passed** 未独立重跑。未执行完整 worker＋SQL 留言/重验/旧审核跨产品旅程、真实 C5 SQL 最后一次 MCP 发送、真实模型、浏览器/SSE 代理、线上行情或部署。没有测试先红后绿的新证据。正式结论仅适用于本次固定实现。
