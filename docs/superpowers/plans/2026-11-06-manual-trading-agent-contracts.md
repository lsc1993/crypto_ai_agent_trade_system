# 实盘手动计划 Agent：实施契约清单

- 版本：1.1；日期：2026-11-06；状态：开发计划的接口约定。执行状态（2026-11-16）：T00 已复审通过并合并；T01 已实现 C1/C2 的公共类型、策略目录与评估器适配，首轮正式审查不通过后完成并发幂等、嵌套快照重验和根 Schema 校验修复，经原审查助手复审通过（`reviewed_tip=159a43b`）并合并到 `main`；T02 已实现 C2 的 `KnowledgeIndex`/`KnowledgeService`、关键词分块/评分、GIN SQL 索引和 `0020_research_knowledge` 迁移，首轮独立审查判定 P1/P2 不通过，修复提交 `8835a1d` 补充分块 INSERT 防护、发布/检索一致性校验和锁后时间采样，聚焦 40、阶段回归 136、后端 full 1089 passed 全绿，经原审查助手复审通过（`reviewed_tip=8835a1d`）并合并到 `main`；T03 已实现 C3 本地资料/政策/成本/保证金/公开规则快照、单池 generation 与 `0021_planning_inputs` 迁移；首轮 4 项、第二轮 1 项、第三轮 1 项 P2 不通过后，提交 `4f0e7ae` 补齐冷却显式状态、规则刷新带锁重放、来源抓取时间和网关异常转换，提交 `023e5a2` 补齐历史快照指纹/序列化，提交 `8d75a7a` 补齐历史 Draft 读取、双格式请求指纹和首次写入严格校验；修复后纯契约/规则 23、SQL 16、阶段回归 183、后端 full 1128 passed，自测 `verified`，经原审查助手复审通过（`reviewed_tip=8d75a7a`）并合并到 `main`；T04 已实现 C4 `RunInput`/`RunSnapshot`/`RunStatus`、`AgentRunRepository.enqueue/get/list_events`、`AgentRunService.start`、请求幂等、不可变修订、安全事件分页与 `0022_agent_tasks` 迁移；首轮审查 P2（JSONB 数值规范化导致请求指纹漂移）不通过后，修复 tip `0df86fe` 改为基于 PostgreSQL JSONB 规范文本计算指纹并保留旧稳定行兼容，聚焦 21、后端 full 1149 passed；用户于 2026-11-10 传回原审查助手正式通过结论（`reviewed_tip=0df86fe`），代码/复审文档以 fast-forward 合并到 `main`（合并 tip `35617bf`），当前为 `verified`/`approved`；T05 已实现 C4 片段纯类型与 C5 `AttemptRequest`/`StepAttempt`/`BudgetLedger`/`BudgetStatus`、按 meter 的预算账本、AP-05 追加授权和 `0023_agent_attempts` 迁移；正式审查判定 F1–F4 共 4 项 P2 不通过后，修复 tip `bd2a59d` 增加 `validate_send_fits`、跨修订可验证回执对账、发送前 failed `released` 语义和 `0024_agent_attempt_hardening` 形状约束；复审 R1 又发现次数 settled 的 NULL 三值逻辑放行，修复 tip `f9454ad` 新增前向 `0025_agent_attempt_shape_fix`；R1 修复后聚焦 41、阶段回归 185、后端 full 1183 passed，迁移 head 为 `0025_agent_attempt_shape_fix`，自测 `verified`；用户于 2026-11-11 传回原审查助手正式通过结论（`reviewed_tip=f9454ad`），T05 当前为 `verified`/`approved`，代码/批准文档以 fast-forward 合并到 `main`（合并 tip `cbffb4f`）并推送；T06 已实现 C5 `HumanInteraction`/`InteractionResponse`/`FeedbackReceipt`、`InteractionService`/`MessageService`、`ControlProposal`/`GuardDecision`/`DecisionPolicy`、消息 `recorded`/`applied` 水位、running `cancel_requested` 与 `AgentRunService.cancel`，并新增 `agent_interactions`/`agent_interaction_feedback`/`agent_user_messages`/`agent_run_cancel_requests` 及 `0026_agent_interactions` 迁移；待办 `preparing→pending` 的原子发布、反馈应用、worker 领取/心跳/恢复和计划采纳仍归 T07/T13。首轮正式审查对 `1ec0a72` 判定 F1（P2）不通过；修复 tip `dea9848`（`1ec0a72..dea9848`，4 个文件，+286/-5）直接补强未合并的 0026 触发器，禁止改写/清空已写入的阶段时间；修复后最终聚焦 51 passed、阶段回归 380 passed、后端 full 1211 passed，迁移 head 为 `0026_agent_interactions`，自测 `verified`，正式审查 `approved`（F1 复审通过，`reviewed_tip=dea9848`）；其余接口尚未实现。T07 已实现片段租约、四阶段审计、统一提交/恢复、worker 与 `0027_agent_segments`；首轮 tip `f5091f5`，正式审查 R1/P1 不通过（`T07-review.md`），R1 修复 tip `ec3e8e5`（`f5091f5..ec3e8e5`，2 个文件 +70/-5），审查包 `docs/superpowers/reviews/manual-agent/T07-review-request.md`，自测 `verified`；原审查助手 2026-11-12 复审通过（`reviewed_tip=ec3e8e5`，`T07-review.md` 最新结论），当前 `review_status=approved` 并合并到 `main`/推送。T08 已实现 C5 冻结证据/动态上下文/输入控长与公开行情证据适配器：`EvidenceService.freeze(context, *, refresh=False)` 通过注入的 `ResearchEvidencePort` 读取公开证据，按计划传输次数逐次预留/发送/结算，读取前取截止候选、读取后重采样封存时刻；已保存 epoch 默认复用，显式刷新进入新的动作序号区段，历史模式无历史可得来源时明确拒绝。`ContextBuilder.build(context, evidence, *, applied_seq)` 精确加载所选 `StrategyVersion`，按当前 epoch/历史截至过滤知识，要求新消息全部出现，按完整 call/result 配对裁剪，以 `estimate_input(payload)=len(payload)+4096` 保守控长；`ContextManifest` 持久化为内部 `context_manifest` artifact。实现 tip `08532dc`（15 个文件，+4682/-7；首轮 `deec8f2`、边界加固 `96b8270`、正式审查 R1–R4 修复 `08532dc`），聚焦 55 passed、阶段回归 422 passed、后端 full 1300 passed；未新增迁移，复用 `0022_agent_tasks` 的 `agent_evidence_epochs`/`agent_artifacts`，迁移 head 仍为 `0027_agent_segments`；2026-11-16 原审查助手复审通过（`reviewed_tip=08532dc`），当前 `review_status=approved`，审查请求 `docs/superpowers/reviews/manual-agent/T08-review-request.md`、复审报告 `T08-review-report.md`；按用户指令 fast-forward 合并到 `main` 并推送（合并 tip `06d5ff7`）。T09 已实现 C6 工具契约、不可变目录、逐次网关与六个只读研究工具；首轮正式审查提出 1 P1 + 4 P2，修复 tip `063e8a3` 后工具聚焦 108、交互式模块 87、阶段回归 307、quick 后端 1127 通过；未接入模型图/MCP/HTTP/前端或生产装配，当前 `verified`/`approved`（首轮受审 tip `2674f16`，修复 tip `063e8a3`，证据见 `docs/superpowers/reviews/manual-agent/T09-review-request.md`）。T10 已实现固定 loopback 只读 MCP 适配、进程内凭据和有界传输，自测 `verified`、正式审查 `approved`（`reviewed_tip=b5509ac`）；T11 已实现模块级原生 Tool Calling、C5 预算包装、T09 工具观察回路、准备态人工等待与 `AnalysisArtifactStager` 协议（自测 `verified`，2026-11-17 原审查助手复审通过 `reviewed_tip=7c1f336`，当前 `approved`）；T12 已实现 C7 纯契约、确定性数量/成本/保证金/风险检查与人工清单（自测 `verified`，2026-11-20 原审查助手复审通过，`reviewed_tip=9a55aad`、`reviewed_tree=ddb94ce`，当前 `approved`）；T13 首轮至第十五次正式审查均 `changes_requested`；第二十二次 MM1–MM3 修复到 `2e2ba47`，增加平仓数量覆盖、仅入场补齐、风险处理代次校验、多条未知澄清和 UTC 零点资料日期。自测 `verified`；第二十四次复审 `approved`（`reviewed_tip=e270d81`、`reviewed_tree=800eb3b`），T13 已合并。T14 已实现安全产物、受限 HTTP/SSE、规划工具、AP-01 恢复与生产组件装配；自测进行中，正式审查状态为 `awaiting_review`，HTTP 前端/真实模型/业务库迁移仍未实现。
- 主计划：[实施任务与验证](2026-11-06-manual-trading-agent-implementation.md)。
- 依据：[需求 v2.0](../specs/2026-11-06-manual-trading-agent-requirements.md)、[架构 v2.0](../specs/2026-11-06-manual-trading-agent-design.md)。

本文固定跨任务命名、类型、存储和技术选择，避免实现者分别发明接口。本文中的新路径除 T00 已迁移的 `app/governance/` 外均为待创建路径；旧 `app/harness/` 包已移除。签名省略方法体，字段清单不是完整生产代码。

## C1. 公共类型与输入

`backend/src/app/shared/agent_types.py` 定义以下不可变 Pydantic 类型，统一 `extra="forbid"`；不依赖 Agent、SQLAlchemy 或交易执行。

| 类型 | 固定字段与约束 |
| --- | --- |
| `VersionRef` | `version_id: UUID`、`sha256: str`（64 位小写十六进制）；指向不可变版本 |
| `ArtifactRef` | `artifact_id: UUID`、`sha256: str`；只作引用，不内嵌完整财务载荷 |
| `ProductKey` | `venue: Literal["binance_usdm"]`、`symbol: ResearchSymbol`、`settlement: Literal["USDT"]`、`kind: Literal["linear_perpetual"]` |
| `UtcDateTime` | 复用当前 `market/contracts.py` 的 UTC 类型；请求中的未来观测时刻不得冒充真实观测 |
| `DecimalText` | API 十进制字符串；不接受 JSON number、NaN/Infinity、指数形式，最多 30 位整数和 18 位小数；超范围拒绝，不截断；内部用 Decimal |
| `PageQuery / VersionPage[ItemT]` | page/page_size（默认 1/20、page_size 最大 100）；items/page/page_size/total，HTTP 通过别名输出 pageSize，不改旧 API 的 page_size 线协议 |

`agent_runs/contracts.py` 的 `RunInput`：`request_id: UUID`、`thread_id: UUID | None`、`parent_run_id: UUID | None`、`product: ProductKey`、`timeframes: tuple[MarketTimeframe, ...]`、`goal: str`（1–2000 字符）、`strategy: VersionRef`、`parameters: dict[str, JsonValue]`（所选参数 Schema 校验）、`planning: PlanningRefs | None`、`analysis_mode: Literal["current","historical"]`、`as_of: UtcDateTime | None`、`budget_profile: Literal["standard"]`、`revalidate_plan_id: UUID | None`。`revalidate_plan_id` 仅由 T14 受控重验入口（`POST /manual-plans/{id}/revalidations`）构造；普通 `POST /agent-runs` 拒绝非 None。该字段为 None 时从规范请求指纹中排除，保持 T04–T13 已提交请求的指纹兼容。MarketTimeframe 复用现有 market/contracts.py。工作台身份由服务端提供；历史模式没有可证明的历史来源时拒绝，永不标为当前可实施计划。

单用户默认工作台标识固定为 `uuid5(NAMESPACE_URL, "crypto-ai-agent/local-workspace/v1")`，由服务端装配注入，重启不重新随机生成。测试可注入不同工作台验证隔离，浏览器不能指定该值获权；此公开常量不是认证凭据。

`PlanningRefs` 定义于 `trade_planning/inputs.py`：`profile`、`policy`、`venue_rules`、`costs` 均为 `VersionRef`，另有 `pool_id: UUID`、`pool_generation: int`。可缺资料时整个字段为 None，先形成待补项；不能用零值替代。提交指纹包含原请求，首次解析后的有效输入另存；相同请求键重试先查原映射，不重新解析“最新版本”。

## C2. 策略与知识

| 类型及定义位置 | 字段 / 行为 |
| --- | --- |
| `StrategyVersion`，`research/strategies/contracts.py` | `ref: VersionRef`、稳定 `strategy_id`、名称/方法文本、`kind: single/composite`、组成版本/角色/参数、组合及冲突规则引用、参数 Schema、支持范围/周期/预热、`evaluator_id`、能力集合、发布时间与停用状态 |
| `PriceCandidate`，同上 | 候选稳定指纹、所选包/组成/参数/评估器版本、证据引用、方向、入场带/触发/止损/目标、有效期和适用条件；`price_rounding: strict/conservative_one_tick`；价格 Decimal，不能内含资金、数量或 TradeIntent |
| `StrategyEvaluation`，同上 | `strategy_ref: VersionRef`、参数/评估器及证据指纹、适用性、确定性事实、`candidates: tuple[PriceCandidate, ...]`、有限原因码；即使无候选也保留所选版本绑定，无评估器和无候选分开 |
| `KnowledgeVersion`，`research/knowledge/contracts.py` | 文档/版本/来源、原文指纹、适用范围、权限、首次导入/可证明可得时间、用户声明发布时间、状态；版本正文不可变 |
| `KnowledgeQuery / KnowledgeHit`，同上 | 查询文本、范围/截至/权限过滤；命中文档/版本/块、原文片段、来源/时间/指纹和整数分数 |

```python
# research/strategies/ports.py
class StrategyCatalog(Protocol):
    async def get_published(self, workspace_id: UUID, ref: VersionRef) -> StrategyVersion: ...
    async def publish(self, workspace_id: UUID, draft_id: UUID, *, expected_version: int,
                      request_id: UUID) -> StrategyVersion: ...

class StrategyEvaluator(Protocol):
    evaluator_id: str
    async def evaluate(self, strategy: StrategyVersion, parameters: dict[str, JsonValue],
                       evidence: EvidenceEpoch) -> StrategyEvaluation: ...

# research/knowledge/ports.py
class KnowledgeIndex(Protocol):
    async def import_text(self, workspace_id: UUID, draft: KnowledgeImport,
                          *, request_id: UUID) -> KnowledgeVersion: ...
    async def search(self, workspace_id: UUID, query: KnowledgeQuery) -> tuple[KnowledgeHit, ...]: ...
```

补齐管理端口：StrategyCatalog 另提供 async `create_draft(workspace_id: UUID, draft: StrategyDraft, *, request_id: UUID) -> StrategyDraft`、`update_draft(workspace_id: UUID, draft_id: UUID, draft: StrategyDraft, *, expected_version: int, request_id: UUID) -> StrategyDraft`、`list_versions(workspace_id: UUID, query: PageQuery) -> VersionPage[StrategyVersion]`、`archive(workspace_id: UUID, strategy_id: UUID, *, expected_version: int, request_id: UUID) -> None`。StrategyDraft 按 StrategyVersion 的可编辑字段及 draft_id/state_version 定义，不允许客户端赋 evaluator 实现或 published 状态。KnowledgeIndex 另提供 async `list_versions(workspace_id: UUID, query: PageQuery) -> VersionPage[KnowledgeVersion]`、`publish(workspace_id: UUID, ref: VersionRef, *, expected_version: int, request_id: UUID) -> KnowledgeVersion`、`archive(workspace_id: UUID, document_id: UUID, *, expected_version: int, request_id: UUID) -> None`。import_text 先创建不可变 draft 版本，发布后检索可见；KnowledgeImport 可携 document_id 导入新版本，不回写旧文。

`KnowledgeImport` 在同目录 contracts 中定义：标题、UTF-8 文本、来源说明、适用范围和可选声明发布时间；不接收 URL 抓取目标或本地文件路径。最大 256 KiB。原文按 1000 Unicode 字符分块、重叠 100；NFKC、小写英文词及中文双字词用于索引，不改原文。查询最多 64 个去重词项；SQL 先过滤范围/状态/时间/权限，用 GIN `text[]` 交集召回。评分固定为 `4 * 标题匹配词数 + 正文匹配词数`；同分按版本 UUID、块序号排序，最多返回 6 块；分数不称概率。用户声明的早期发布时间不能覆盖服务端首次可得记录。

已有规则适配器使用 `calculate_technical_analysis()` 的合法候选几何与状态，候选标识按内容/策略/证据哈希生成。该规则已有固定研究成本门槛，保留为此评估器的已知限制；实盘规划重新计算成本，不把旧费率当用户费率，也不假装该适配器等价于未来策略。合成组合评估器只在测试注册，生产不自动发布虚构组合。

已有规则适配器可明确声明 conservative_one_tick：结构保护向外、目标向内的幅度不超过一个产品 tick，且取整后几何/策略门槛仍成立；超出即拒绝。其他新策略默认 strict，只有用户规则及对应评估器明确支持才允许该容差，不借容差移动结构来弥补风险不合格。

## C3. 本地财务输入与产品规则

`trade_planning/inputs.py` 定义：

| 类型 | 必需内容 |
| --- | --- |
| `PlanningProfileSnapshot` | 资料 ref、pool/generation、USDT 规划资金/可用保证金/剩余单日与组合风险、已有仓位/挂单风险及资金占用、当日损益资料日期、冷却状态/截止时间、熔断状态、杠杆/保证金及持仓模式、`costs_ref: VersionRef \| None`、`margin_evidence: MarginEvidence \| None`、声明时间/有效期；未知显式为 None。冷却状态必须显式：未知不完整，`none` 不得携带截止时间，`active` 必须有晚于声明时间的截止时间 |
| `PlanningRiskPolicy` | 用户确认的单笔风险额、最大名义额/数量/杠杆、最小净盈亏比、日损与组合约束、止损强制要求、冷却/熔断规则，全部版本化；无默认金额、比例或杠杆，不读取模拟盘 RiskConfig |
| `VenueRuleSnapshot` | ProductKey、合约乘数/数量单位、PRICE_FILTER/LOT_SIZE/MARKET_LOT_SIZE/MIN_NOTIONAL 等适用过滤器、交易状态、订单/触发/有效期支持、规则时刻/来源/有效期；缺项不可用，不能只看 pricePrecision/quantityPrecision |
| `CostAssumptions` | 入场/止损/目标退出费率、滑点/价差与持有成本情景及上界、来源/声明/有效期；同一项不得在成交价和附加费重复计入 |
| `MarginEvidence` | 逐仓模式、声明杠杆、适用名义额/维持保证金档位或交易所界面预览、保证金需求/强平参考/触发价基准、来源和有效期；T12 预览绑定可选字段 `applicable_product`/`applicable_direction`/`applicable_entry_price`/`applicable_quantity` 用于证明预览对应当前计划，缺失时为待补，历史 T03 快照不物化这些默认值。用户资料标 user_declared，不能伪装公共 API 已核实 |

首批支持目录只发布 BTCUSDT、ETHUSDT 的 Binance USDT 线性永续、逐仓、新入场；这只是实施起点，不更改研究目录或模拟盘契约。反向、全仓、多资产、同品种已有仓位/挂单合并以及不支持订单模式明确阻断。新增规划产品需规则与回归证据，不能从研究准入自动加入。

初始资料有效期 15 分钟、公开规则快照 60 分钟、费用/保证金资料取用户声明有效期与 15 分钟的较早者；均不得超过各自来源有效期。用于采纳/重验的报价最多 60 秒，已收盘序列覆盖最新所需周期。上述时效是本计划的保守初值，不代表市场长期稳定。UTC 跨日后单日剩余额度必须重新声明；不按新的一天自动恢复资金或释放未知占用。

历史资料快照按载荷实际字段集合校验原指纹：首轮快照缺少 `cooldown_status` 时按旧字段集合验证并保留原 `version_id`/`sha256`，读取后状态未知、不完整；不得把默认 `None` 物化后重算旧 ref。历史序列化保留原字段集合。历史请求重放允许读取首轮“未知状态 + 截止时间”的 Draft，但首次新写/新快照仍执行严格冷却校验；请求指纹同时匹配首轮缺字段与第二轮显式 `cooldown_status:null` 两种历史格式，显式 `none`/`active` 必须进入新指纹。

公开规则适配器放在 `infrastructure/market_rules/binance_usdm.py`，复用受控公开 HTTP 边界。当前 `market/binance_usdm.py:get_exchange_info()` 仅返回六个准入字段，不能直接作实盘过滤器来源。新增有类型的规则读取端口与固定 `/fapi/v1/exchangeInfo` 解析，旧方法行为兼容；不使用签名或私有档位接口。公开网关缓存命中必须沿用首次 HTTP 抓取时刻，规则快照的 60 分钟有效期按来源时间计算；网关类型化异常在规则适配器边界转换为 `planning_rule_unavailable`。字段与模式支持必须在发布前只读复核现行官方说明。

`PlanningInputService.create_profile(workspace_id: UUID, draft: PlanningProfileDraft, *, request_id: UUID, expected_generation: int) -> PlanningProfileSnapshot` 与 `create_policy(workspace_id: UUID, draft: PlanningRiskPolicyDraft, *, request_id: UUID, expected_generation: int) -> PlanningRiskPolicy` 为 async；两个 Draft 位于 inputs.py，字段按上表，缺失资料明确保留。补录与某候选/数量/模式绑定的 MarginEvidence 也创建新 profile 版本，重验生成待审新材料；不把旧预览套用到变化数量。资料、政策、规则和成本齐备后由服务端 `resolve_refs(workspace_id: UUID) -> PlanningRefs | None` 组合引用，不要求创建一份不完整 profile 就返回完整 PlanningRefs。

PlanningProfileDraft 可带 `costs: CostAssumptionsDraft | None`，草稿按 CostAssumptions 字段填写；服务在同一事务创建不可变成本版本并关联 profile.costs_ref，不另造外部费率接口。所选 profile 中的成本可更新为新 profile/成本版本，绝不回写已审计划。resolve_refs 只组合当时同池的当前合法版本，并保留其 generation。

## C4. 任务、租约与单次提交

`agent_runs/contracts.py` 定义 `RunStatus`：queued/running/waiting_input/waiting_approval/completed/degraded/failed/cancelled/expired。终态不可重开。`RunSnapshot` 包含身份、不可变修订输入、状态号、received/applied 消息水位、当前待办、结果引用及质量；完整财务值不内嵌。

`agent_runs/segments.py` 定义：

| 类型 | 字段 |
| --- | --- |
| `RunFence` | workspace_id、run_id、revision、segment_id、owner、lease_epoch |
| `ExecutionContext` | fence、策略/工具/政策版本、授权和预算引用、证据 epoch；只能服务端构造 |
| `SegmentOutcome` | `kind: wait_input/wait_approval/completed/degraded/failed/cancelled`、产物引用、preparing 待办引用、安全原因、applied_message_seq、可选计划采纳提案 |
| `CompletionDecision` | committed/conflict/lease_lost/messages_pending、已提交状态号及安全原因；不接受模型自报成功 |
| `AgentSegment` / `SegmentStatus`（T07） | segment_id、workspace/run/revision、owner/lease_epoch、唯一 graph_namespace、running/waiting/completed/degraded/failed/cancelled/interrupted、心跳/租约/结束时间、结果类型与安全原因 |

以上纯类型在 T05 建立；T07 补齐片段快照、租约常量与 namespace。计划采纳提案类型 `PlanAdoptionProposal` 同样位于 segments.py，只含 plan_ref、interaction_id、material_hash、pool_id/generation，不导入尚未实现的规划服务；T13 才由 coordinator 核对并应用。T04 首先建立业务行的 owner/lease_epoch/lease_expires_at 字段及状态一致约束，T07 再实现实际领取与片段存储，避免预算任务依赖尚不存在的租约字段。

```python
# agent_runs/ports.py
class AgentRunReader(Protocol):
    async def get(self, workspace_id: UUID, run_id: UUID) -> RunSnapshot | None: ...

class AgentRunRepository(Protocol):
    async def enqueue(self, workspace_id: UUID, data: RunInput) -> RunSnapshot: ...
    async def get(self, workspace_id: UUID, run_id: UUID) -> RunSnapshot | None: ...
    async def cancel(...) -> RunSnapshot: ...
    async def list_events(...) -> RunEventPage: ...

# T07 实现分组：片段领取/续租/恢复与提交同属协调器，避免让 T04 仓储承担租约写入。
class SegmentRepository(Protocol):
    async def claim(self, owner: UUID) -> ExecutionContext | None: ...
    async def heartbeat(self, fence: RunFence) -> bool: ...
    async def recover_expired(self) -> int: ...
    async def commit(self, fence: RunFence, outcome: SegmentOutcome) -> CompletionDecision: ...

# agent/interactive/ports.py
class SegmentRunner(Protocol):
    async def run(self, context: ExecutionContext) -> SegmentOutcome: ...
```

租约 30 秒、10 秒心跳；领取/续租/写入在行锁后读数据库 `clock_timestamp()`，不以客户端 now 或事务开始时钟证明合法。队列可运行上限 20，工作台等待上限 100；容量在专用队列锁内检查；唯一 `(workspace_id, request_id)`，不按 symbol 合并。T07 的等待发布在同一提交事务内先取得队列锁、再锁任务/待办，保持与其他容量写入一致的锁序。

`SqlAlchemyAgentCommitCoordinator` 是 `SegmentRepository` 的实现，也是新片段审计端口的事务所有者：业务状态、pending 待办、片段、合法 Harness 终态、事件、owner 释放及适用的计划采纳/资金池占用在同一事务提交。带池操作按 pool → run → interaction/plan 取锁；非池事务不能持 run 锁后再取池锁。不可变草案可先保存，但保存本身不产生业务完成。

治理内核的新类别为 interactive_planning，旧序列化值及 harness_* 存储保留。每片段独立治理 run；正常等待只表示片段结束。异常审计序号 3 也通过带 fence 的 coordinator，不使用旧无租约追加路径。回收器只对已有 started 前缀追加合法失败序号 3；缺前缀者保留中断事实，不伪造 requested/authorized/started。

LangGraph 每片段 namespace 为 `ir:<run_id>:<revision>:<segment_id>`。人工待办先 preparing，图 END 并完成 saver 写入后才原子发布 pending、释放 owner。反馈后新片段从业务日志恢复，不保留模型协程、不重读失租片段作为权威；业务服务不另造模型循环。

## C5. 用量、尝试、反馈与上下文

| 类型 / 所在文件 | 固定字段与接口 |
| --- | --- |
| `AttemptRequest / StepAttempt`，`agent_runs/attempts.py` | 逻辑 step_id、attempt_id、动作序号、输入指纹、类别 model/tool/transport、最大预留、prepared/in_flight/succeeded/failed/unknown、已校验结果引用和用量 |
| `BudgetLedger`，`agent_runs/budget.py` | `async reserve(fence: RunFence, request: AttemptRequest) -> StepAttempt`；`async mark_sent(fence, attempt_id) -> None`；`async settle(fence, attempt_id, result: AttemptResult) -> None`。`AttemptResult` 同目录包含状态、结果引用、已知 usage 或 unknown、供应商回执与固定原因 |
| `HumanInteraction / InteractionResponse`，`agent_runs/interactions.py` | interaction_id、run/revision、动作/差异、material_hash、state_version、expires_at、preparing/pending/answered/applied/expired；响应 request_id、expected_state_version、reviewed_payload_hash、approve/reject/request_changes/provide_input 及类型化修改 |
| `InteractionService`，同上 | `async respond(workspace_id: UUID, run_id: UUID, response: InteractionResponse) -> FeedbackReceipt`；receipt 明确 recorded/applied，不提前宣称计划已采纳 |
| `MessageService`，`agent_runs/messages.py` | `async record(workspace_id: UUID, run_id: UUID, message: UserMessage) -> MessageReceipt`；消息有 request_id、文本/类型化资料引用、单调 seq，received 与 applied 分开 |
| `EvidenceEpoch`，`research/evidence.py` | 截至/封存时间、逐项来源/observed/available/fetched 时间、版本/指纹/质量、内容引用；纯研究契约；`agent_runs/evidence.py` 负责冻结服务，刷新当前资料不能冒充旧历史时点 |
| `ContextManifest / ModelContext`，`agent/interactive/context.py` | 精确策略/资料引用、事实及知识/观察引用、已应用消息水位、Prompt/Schema/工具版本、各块长度、省略理由；模型投影无原始财务值 |

`ContextBuilder.build(context: ExecutionContext, evidence: EvidenceEpoch, *, applied_seq: int) -> ModelContext` 为 async 方法。返回字段固定为 `messages`（校验后的供应商中立消息序列）、`tools`（已授权 Schema）、`manifest`、`input_reservation`。调用前再检查当前任务/取消/目录及资料代次；重建历史保留完整 assistant tool-call 与 tool result 配对，不能插入未发生过的工具调用。

T08 实现细节：`estimate_input` 位于 `agent/interactive/context_budget.py`，输入必须是 UTF-8 字节；单次上限沿用 16384。`EvidenceService.freeze` 的公开读取按 `AttemptCategory.TRANSPORT` 记账，初始读取使用高位动作序号区段避免与后续模型/工具步骤冲突；读取异常可能已发送时按 `unknown` 保留最坏预算，证据保存后逐次成功结算。`EvidenceDraft.calculation_version` 补齐 C5 逐项计算版本，历史证据缺失该字段时保持 `None` 且不改变原 epoch 指纹。`ContextManifest` 只存引用/长度/水位/省略理由，不复制金额、仓位、杠杆或原始证据载荷；`agent_run_repository.save_context_manifest` 用 `artifact_type="context_manifest"` 写入既有 `agent_artifacts`，T14 的公开产物投影必须过滤该内部类型。当前安全门禁仍按旧固定研究路径扫描工具关键字；T08 不启用任何工具，仅在 `model_validate` 中携带空/已授权 Schema，T09 再按计划细化门禁。

预算初始值逐字落实设计：模型 8 次，工具 12 次（预留 2 次供终态前核验），并发 1，单输入 16384，单输出 4096，累计输入/输出 98304/32768，模型超时 60 秒，活动时间 600 秒，外部传输 64 次，安全收尾至少 15 秒。每个逻辑调用最多 2 次已知可重试尝试；格式纠错也计模型总额，SDK 隐藏重试关闭或逐次记账。追加授权硬上限为模型 32、工具 48、输入/输出各初始四倍、活动 1800 秒、传输 256，绝不增加交易资金。

没有可靠计数器时，按最终 UTF-8 JSON 请求字节数加 4096 包络作为保守输入预留，显式标为估算，协议/工具 Schema 也计入；回执 usage 另记真实 Token。无法证明额外推理计费上界的模式不启用。unknown 保留最坏预留，不把重试、修订或恢复当预算清零；恢复不自动重放未知付费请求。初版模型适配显式关闭供应商 thinking 模式，仍提供可审计行动摘要；不保存原始隐藏推理。

## C6. 工具、模型及 MCP

T09 实现细节：新增 `agent/interactive/tools/` 的 `contracts.py`、`registry.py`、`gateway.py`、`research_tools.py`。`RegisteredTool` 冻结名称/版本、输入/输出 Schema、只读能力、范围、超时和结果大小；`ToolRegistry` 以“基础版本 + 完整目录条目哈希”构造模型可见版本，因此输入/输出 Schema、能力、范围或超时变化都会改变 `tool_catalog_sha256`。`ToolGateway.call` 每次读取运行快照，核对修订/取消/所选策略/策略版本/目录指纹，验证受限参数 Schema 和当前币种/周期/刷新模式，再读取 C5 状态分配 TOOL 动作序号、预留并 `mark_sent`，之后才调用处理器。结果经 `ToolResult`、目录输出 Schema、8 KiB 摘要、未来/到期时间检查后结算；成功以处理器提供的证据/策略引用为准，缺少时用逻辑步骤身份与结果摘要生成引用，失败/未知不携带结果引用。进程内串行且只缓存已成功观察；重启后重复逻辑步骤只复用持久化引用并降级，不重建摘要。首期六个工具只读；`read_approved_news_factors` 默认读取器明确返回 `news_source_unavailable`，生产读取器访问真实公开源时必须自行经 C5 传输预算。T09 未接入 T10 MCP、T11 模型图、HTTP/前端或生产装配，也未新增迁移。2026-11-17 原审查助手正式通过首轮 R1–R5 修复版本（`reviewed_tip=063e8a3`）；SQL 验证增量 `a9d19df`，独立 PostgreSQL full 1366 passed，当前 `verified`/`approved`。

`agent/interactive/tools/contracts.py` 定义 `RegisteredTool`（id/version、输入输出 Schema 指纹、能力/范围、超时/大小）、`ToolRequest`（name/arguments/供应商 call_id）、`ToolObservation`（工具/step/attempt、结果引用、安全摘要、质量/原因）；`GuardDecision`（allow/clarify/approve/reject）由 T06 在 agent_runs/decisions.py 定义并导入复用，不重复建第二种裁决类型。

`ToolGateway.call(context: ExecutionContext, request: ToolRequest) -> ToolObservation` 为 async；顺序是权限/版本 → Schema/范围/时间 → 原子预算预留与步骤落盘 → 实际发送 → 结果 Schema/来源/大小/时效 → 观察及结算 → 安全投影。治理内核不路由工具。七个固定工具名沿用设计 §8.1；build_manual_trade_plan 只接受候选和资料引用，不接受模型指定的最终数量或金额。

`agent/interactive/model_port.py` 定义 `ModelDecision = ToolBatch | ControlProposal | FinalAnalysis`，模型端口 `async decide(context: ModelContext) -> ModelDecision`。ToolBatch 包含 `calls: tuple[ToolRequest, ...]`、安全摘要，最多 4 项，逐一串行守卫，不因此增加并发；未执行项返回明确 not_executed 观察。ControlProposal 从 agent_runs/decisions.py 导入，字段为类型化动作类别、差异、材料引用和安全原因。FinalAnalysis 包含 `market_blocks: tuple[ClaimBlock, ...]`、`decision_blocks`、`selected_candidate_id: str | None`、`plan_ref: ArtifactRef | None`、`no_plan_reasons: tuple[str, ...]`、限制与安全摘要；ClaimBlock 在同文件定义为定性 text、evidence_ids、fact_refs（目标角色+事实 id），价格/数值只引用程序事实。控制提案与最终分析均不直接批准权限或提交业务。模型配置记录 requested/returned model、Prompt/Schema/工具指纹，不暗中切换供应商。

T11 在同一 model_port.py 定义 `AnalysisArtifactStager(Protocol)`：`async validate_and_stage(context: ExecutionContext, analysis: FinalAnalysis) -> tuple[ArtifactRef, ...]`。GraphDependencies 只消费此协议，T14 的 ArtifactService 才提供生产实现；T11 测试不导入尚不存在的 reports/interactive.py 或实际规划服务。替身用于证明图路由与提交边界，不代表生产产物校验已交付。

T10 实现细节：新增 `infrastructure/mcp/` 的 `registry.py`、`transport.py`、`client.py`、`server.py`。`McpEndpointRegistry` 冻结服务标识、`127.0.0.1` 主机、端口、固定路径、`2026-07-28` 协议以及每个工具输入/输出 Schema 指纹；进程启动时生成内部 `McpServiceCredential`，公开 `LocalMcpServiceDescriptor` 不含令牌。`BoundedMcpTransport` 在官方 SDK 前核对目标、拒绝所有 3xx、按 64 个实际 HTTP 请求/调用计数，并对非 SSE 响应增量读取、超过 64 KiB 立即中止；SSE 单事件上限通过 `streamable_http_client(max_sse_event_size=...)` 使用同一登记值。`McpToolClient` 使用官方 `Client` + Streamable HTTP，`mode="auto"` 协商后必须得到 `2026-07-28`，并在 `tools/list` 中核对工具集合与 Schema 指纹；它实现 T09 `ToolHandler`，必须在 `ToolGateway` 完成预算/目录/fence 校验后由网关调用，公共 `call` 未绑定网关时直接失败，避免第二条未守卫路径。`build_research_mcp(reader: StrategyCatalog, *, port: int = 8000, ...) -> ResearchMcpRuntime` 只登记 `read_strategy_definition`，`runtime.app` 可独立由 uvicorn 运行并自带 lifespan；挂载到宿主时应由宿主显式调用 `runtime.lifespan()`，`runtime.build_client_registry()` 在进程内创建客户端登记而不向浏览器暴露凭据。T10 未接入模型图、HTTP/SSE、前端或生产 lifespan，也未新增迁移。


T11 实现细节：新增 `agent/interactive/model_port.py`、`deepseek.py`、`prompt.py`、`graph.py`、`state.py`，并在 `worker.py` 增加 `runner` + `audit_coordinator` 注入路径。`ModelDecision` 仍是 `ToolBatch | ModelControlDecision | FinalAnalysis`；`ModelControlDecision` 是 T06 `ControlProposal` 的薄包装，额外携带本次 `usage`/`provider_request_id`，避免修改审核材料类型或丢失模型用量。`ModelPort` 除 `decide(context) -> ModelDecision` 外提供 `available`、`requested_model` 与 `estimate_request(context) -> int`，供预算预留、准确降级和 trace 指纹使用。`AnalysisArtifactStager.validate_and_stage(context, analysis)` 与 T14 `ArtifactService` 对齐；T11 不导入报告/规划实现。

`build_interactive_graph(dependencies: GraphDependencies) -> SegmentRunner` 内的 `GraphDependencies` 注入运行读取、C5 账本、证据、上下文、工具、模型、交互和产物端口；图不导入数据库/执行服务，`state.py` 只保存阶段、计数、结果类型、引用和 preparing 待办。模型每次决策先 `estimate_request` 计算保守输入，随后 `reserve`/`mark_sent`/`settle`；`mark_sent` 失败按发送前 failed 释放预留，超时/传输错误按 `unknown` 结算且不自动重放。工具批次最多四项，逐个经 T09 `ToolGateway`，硬错误后剩余调用写入 `not_executed` 工具消息；控制提案经纯 `DecisionPolicy`，禁止动作拒绝，需要澄清/审核时只创建 `preparing` 待办并结束片段。最终分析只接受当前 manifest 的证据 ID；暂存成功后无计划为 COMPLETED，有 `plan_ref` 时经 `DecisionPolicy` 形成 AP-01 `WAIT_APPROVAL`，图不设置可实施状态或计划采纳。live tool turn 仅保存在片段内存，不进入图 checkpoint；进程重启后的历史重建仍归 T14/T17。T11 未接入生产 lifespan/HTTP/前端，未调用真实模型/MCP，真实模型质量、事件投影和业务库迁移不在本任务证明范围。

预计新增顶层生产依赖为 `mcp==2.3.0`（不加 cli/rich extras）与适配器直接使用的 `httpx2>=2.10.0,<3`，锁定完整传递依赖；2026-11-06 官方元数据列出 Python >=3.10、httpx2、mcp-types 等。T10 已在 Python 3.12 锁定 `mcp==2.3.0`、`mcp-types==2.3.0`、`httpx2==2.16.2`；对比锁定文件新增 MCP 传递依赖，既有 LangGraph 1.2.10、checkpoint-postgres 3.1.2、langchain-core 1.5.3 未变。httpx2 只限 MCP 适配器，现有 httpx 0.28.1 继续服务公开源和模型；未安装 CLI/extras 或遥测 exporter。

核心装配提供同进程的只读 MCPServer，挂载 `/internal/agent-mcp/mcp`，只公开 read_strategy_definition。它由固定 loopback HTTP 客户端访问，使用进程启动时产生的内部凭据；浏览器不获该值。生产仍是同一 API 进程，无新增 Compose 服务；测试必须真实 TCP 调用，内存 transport 只能作单元测试。外部服务不默认登记，不支持 stdio、自选 URL/命令、sampling、roots、动态 elicitation 或远端自扩权。

`infrastructure/mcp/client.py:McpToolClient.call(context, request) -> ToolObservation` 使用官方 `Client` 和 Streamable HTTP，登记端点/协议/Schema 指纹固定。选择本地服务支持的 2026-07-28 协议，协商或版本检查失败明确不可用。自有 httpx2 transport 在 SDK 前拦截所有 3xx、未登记目标、超额传输及超过 64 KiB 的 JSON/SSE 消息；模型摘要最多 8 KiB。SDK 自身可能处理同源重定向，不能仅靠 follow_redirects=False。每个实际 HTTP 请求仍记账，关闭自动重连/重试或由 transport 次次限制；未通过此测试不登记工具。

`infrastructure/mcp/server.py` 使用 `MCPServer.streamable_http_app()`，宿主 lifespan 显式管理 session_manager。启动不主动调用尚未监听的本机 HTTP；消费者在服务可接收请求后再连接，有界失败后报告不可用。关闭顺序为停止/等待 worker → 关闭客户端与 MCP manager → 数据库/模型资源；无凭据日志、默认遥测导出或后台发现。

## C7. 确定性规划、产物与占用

`trade_planning/contracts.py` 定义 `PlanningRequest`：合法 PriceCandidate、精确策略 ref、PlanningRefs，以及解析并核对指纹后的 `profile: PlanningProfileSnapshot`、`policy: PlanningRiskPolicy`、`rules: VenueRuleSnapshot`、`costs: CostAssumptions`、当前公开报价引用/时刻、订单操作选择、评估时刻；MarginEvidence 从 profile 中读取。纯函数接收完整已解析数据，不通过引用自行查库。`SizingResult`：Decimal 数量/名义额/保证金/止损路径风险/目标情景净收益/净盈亏比与计算版本，**并携带本请求的 `material_hash`**；检查入口和清单入口都必须核对它。`ValidationCheck`：name/required/pass-fail-unknown/basis/source/time/material_hash/expires_at/reason_code。`PLANNING_CHECK_NAMES` 固定完整检查集合；`ManualChecklist` 要求完整名称、顺序和按操作类型的 required 语义。

```python
# trade_planning/sizing.py：纯函数，无网络/LLM
def calculate_size(request: PlanningRequest) -> SizingResult: ...

# trade_planning/service.py
class ManualPlanningService:
    async def build(self, context: ExecutionContext, candidate_id: str,
                    refs: PlanningRefs) -> PlanningResult: ...
    async def revalidate(self, context: ExecutionContext,
                         plan_ref: ArtifactRef) -> PlanningResult: ...
```

`PlanningResult` 在同目录 contracts 定义，含不可变 `ManualTradePlan`、checks、建议 readiness、`ModelPlanProjection`；不直接生效采纳。计划包括品种/策略/来源/输入版本、订单/触发/有效期、方向/价格/数量单位、资金/保证金/成本/风险/退出分配、失效/部分成交/未成交/跳价分支与人工清单。模型投影仅含引用、公开候选、检查状态/原因，不含原始财务值；完整 `ManualPlanView` 仅所属工作台受限读取。

线性产品计算固定为：合约乘数 m；方向允许入场范围中最不利价 e；止损 s；目标 t；分别计算含适用费用/滑点/持有成本的单单位止损路径损失 L 和目标路径净收益 W。风险额度 R 取用户政策与资料允许的单笔/日损剩余/组合剩余最小值；初步数量上限同时考虑 R/L、名义额、数量、可用保证金及产品档位。对步长向下取整后重新算 L*q、W*q、净盈亏比、保证金/强平核对及所有过滤器；不可把最小订单冲突修成向上加量。未知关键资料、非正 L/W、不满足用户最小净盈亏比则阻断。

价格离散化采用允许区间内的 tick 格点：下界 ceil、上界 floor；止损和目标只有所选评估器声明允许的价位容差才可向保守风险方向取整（多单止损向下/目标向下，空单止损向上/目标向上），取整后重新验证策略几何及全部风险。无合法格点/容差则阻断，不偷偷移动结构。市场入场只在有明确最大不利成交价及滑点界时支持；否则提示改为受限价条件，不能生成无价格边界的可实施清单。

首期退出分配默认单一全量目标和全量保护止损；若用户策略包提供分批方案，只有各批 step/最小额/总量和保护覆盖全部通过才可用。不是所有订单组合都自动支持；所需交易所界面/触发方式不在规则档案时阻断。保证金或强平资料不足不能用简式替代，user_declared 只能表示用户资料已校验一致，不表示系统核实账户。

Readiness 固定为 draft/needs_inputs/blocked/ready_for_review/ready_for_manual_execution/needs_revalidation/expired。必需检查全部 pass 且有效、当前资料代次合法、用户采纳和单池占用同时成立才可实施；报告质量、任务完成与其独立。读取时按服务器时刻和当前池代次派生状态，不靠一个永久 true 字段。

T12 实现细节（纯计算，尚无持久化/HTTP/采纳）：`trade_planning/contracts.py` 定义 `PlanningQuote`（artifact/price/observed/expires/source/可选 max_adverse_price）、`PlanningRequest`（候选、精确策略 ref、C3 refs/正文、报价、评估时刻、订单操作）、`PriceGeometry`、`SizingResult`、`ValidationCheck`、`ManualChecklist` 及稳定原因码 `PlanningReason`。`PlanningRequest` 校验 refs/正文/同池/当前代次不早于资料版本/产品一致，拒绝未来声明和未来报价；`material_sha256` 绑定候选、版本、报价引用/时刻/价格和操作，刻意不含评估时钟，便于 T13 在有效期内重读同一材料。

`calculate_size` 先检查资料/政策完整性、订单类型/GTC，再解析有限价格几何。入场带按 tick 向内取整（下界 ceil、上界 floor），触发价是人工观察阈值、允许离格但必须落在可执行带；止损/目标在 `strict` 下要求对齐，在 `conservative_one_tick` 下只向风险不利方向移动一个 tick。市价单必须有 `max_adverse_price`，位于取整后入场带，并与当前报价及声明的滑点/价差上界一致；该比较使用显式 80 位上下文，不继承调用方 Decimal 精度。风险额度 R 取政策单笔/日损/组合上限与资料剩余单笔/日损/组合风险的较小值。单单位止损路径损失 L 和目标净收益 W 使用成本上界：出场价按滑点+价差不利调整，入场/止损退出费、目标退出费和持有成本各计一次；限价入场使用限价，市价入场使用最大不利成交价，不重复叠加第二次入场滑点。数量上限取 R/L、政策名义额/数量、规则数量、可用保证金（min(可用额度, 规划资金) × 杠杆）和 `min_notional` 后置复核；数量只按 step 向下取整；**最终净盈亏比由向上量化的止损损失和向下量化的目标收益复算**，结算值为零时返回带稳定原因的 blocked，不构造非法结果。最小数量/名义额冲突直接 blocked，不向上加量或移动结构。风险政策最小净盈亏比不在求解阶段放大数量，而是由 `reward_risk_ratio_met` 检查阻断 readiness。

`evaluate_planning_risk` 返回 `PLANNING_CHECK_NAMES` 固定顺序的 required/非 required 检查：资料/政策完整、资料/成本/规则/报价/候选/保证金时效、当日损益声明（有效期截短至下一 UTC 零点）、冷却/熔断、产品/模式、已有仓位/挂单、杠杆、价格格点、入场/退出订单类型、TIF、市价上界、SizingResult 材料绑定、数量/最小订单/上限、计划风险、净盈亏比、初始保证金、保证金证据/预览/强平方向、逐退出腿 MARKET_LOT_SIZE 步长/上下限/最小名义额、保护性止损与目标退出分配。缺失或无法证明的项为 unknown；只有实际确定性冲突才 fail。保证金预览要求 `applicable_product`/`applicable_direction`/`applicable_entry_price`/`applicable_quantity`/名义额/初始保证金与本次计划一致；强平检查只验证止损位于预览参考价的安全一侧，不声称真实强平公式或账户已核实。`build_manual_checklist` 拒绝与请求材料不一致的 size/check，要求完整固定检查集合和正确 required 语义，再输出分层核对项（program_verified/user_declared/manual_confirmation_required）和未成交/部分成交/跳价/超时/到期/成本或规则变化等人工分支；固定 `execution_mode=manual`，不含 TradeIntent、订单号或自动发/撤单入口，阻断项完整列出。

T12 未实现 `ManualPlanningService.build/revalidate`、`ManualPlanRepository.stage/read`、readiness/采纳/资金池占用、HTTP/前端、生产 lifespan 或业务库迁移；`SizingResult` 只表示候选在本请求材料下的确定性数值，不等于可实施、已采纳或收益。`tests/trade_planning/planning_fixtures.py` 为合成测试夹具，新增 76 项测试；无新增依赖/迁移，迁移 head 仍为 `0027_agent_segments`。

T13 实现细节（服务/SQL/采纳，尚未接入 HTTP/前端/生产 lifespan）：`contracts.py` 增加 `PlanReadiness`、`ManualTradePlan`、`PlanAdoption`、`PlanCommitmentState`/`PlanCommitment`、`ModelPlanProjection`、`PlanningResult`、`ManualPlanView`。`ManualTradePlan.compute_material_hash()` 只绑定候选、策略、C3 精确 refs、订单操作和市价最大不利价，不含报价观测/失效时刻；T12 `PlanningRequest.material_sha256()`（含报价）继续作为版本核验材料，清单/检查绑定后者。`ManualPlanningService.build(context, candidate_id, refs, *, order_operation=LIMIT)` 从注入的候选/报价端口读取，按精确 refs 读取 C3 版本，调用 T12 纯函数并 stage；`revalidate` 读取精确 plan_ref、校验当前策略、重新取报价并只追加检查版本，不延长计划、不重开旧任务、不重新采纳。市价计划重验若最大不利价改变即 `planning_material_changed`。`derive_readiness` 按服务器时刻、当前池代次、采纳和占用派生：必需 fail -> blocked，必需 unknown/缺失 -> needs_inputs，检查过期或代次前进 -> needs_revalidation，未采纳且检查新鲜 -> ready_for_review，仅 adopted+active 且检查有效 -> ready_for_manual_execution；计划过期、已报告执行/未知执行或已解决占用 -> expired。`SqlAlchemyManualPlanRepository.stage` 在 fence 内校验精确 C3 版本、计划语义指纹/检查集合，写入不可变计划/版本/检查；`read`/`read_version` 返回完整受限 `ManualPlanView` 与 serverNow/readiness。`apply_plan_adoption` 仅在 coordinator 池锁/任务锁内核对 ANSWERED+approve、材料指纹、有效期、最新版本、当前代次和唯一占用，原子写采纳+active 占用+交互 `applied`，并以 `interaction.applied` 安全事件记录；失败降级并保留草案。`record_feedback` 固定 `user_reported`，缺退出/费用/部分成交时净收益 None，未知/部分成交将占用置 unresolved；`resolve_commitment` 只接受未执行且无挂单明确声明或覆盖原计划名义占用的最新完整资料承接，推进 generation，不能由到期/取消自动释放。新迁移 `0028_manual_plans` 增加计划/版本/检查/采纳/占用/反馈/处理表、同池 active/unresolved 部分唯一索引、不可变和占用单向触发器；迁移 head 为 `0028_manual_plans`。首轮新增 50 项测试；两轮审查后新增回归，最终 T13 聚焦 130、阶段 381、独立 PostgreSQL full 1643 passed（timeout 3000）。`PlanCommitmentState` 新增 `resolved_after_execution`，`CommitmentResolutionKind` 新增 `closed_after_execution`；`CommitmentResolution` 增加 `execution_feedback_id`/`reported_fully_closed`，用于已完整平仓且无挂单的可审计释放；增加 `clarified_feedback_id`/`clarified_feedback_ids` 以显式绑定同计划仍 open 的旧未知反馈；多条澄清/更正关联写入 `manual_plan_resolution_clarifications`；`corrected_feedback_ids` 支持有审计的误报更正；closed 只结算匹配成交组，clarification/correction join 表不可变；无 trade_ref 的同参数多风险保持归属不唯一并阻断；`trade_ref` 稳定关联，回执/占用暴露 `remaining_risk`。占用行增加只增不减的 `last_resolution_sequence`，重开清空 resolution 指针时仍阻止回指旧依据；风险行结算和反馈处理均核对处理创建时间。`0028_manual_plans` 以复合外键绑定处理依据、要求 resolved 状态的 `resolution_kind` 匹配，并核对检查行与文档；未发布前向迁移已同步修正。未执行 HTTP/SSE/浏览器/前端/生产装配或真实收益验证。

首轮正式审查（`c33613d..ef198f8`）判定 `changes_requested`：F1 退出腿类型/过滤器未验证、F2 SizingResult 未绑定材料、F3 清单接受不完整检查集合、F4 结算比率未复算、F5 缺项被标硬冲突、F6 日损检查跨 UTC 午夜、F7 保证金预览未绑定入场价/数量/产品/方向、F8 市价边界依赖调用方 Decimal 精度。修复增加 `SizingResult.material_hash`、`PLANNING_CHECK_NAMES` 完整/required 校验、逐退出腿检查、结算后金额复算、缺项 unknown、日界截断、预览绑定字段（历史 T03 快照按 fields_set 兼容）和显式 80 位市场边界。

复审（`e870d27..d0f5aee`）又判定 R1：`PlanningRequest` 要求三个 pool_generation 完全相等，拒绝 T03 在资料/政策分别写入及规则刷新后返回的当前池代次；R2：预览缺绑定时仍用强平参考数值判 pass/fail；R3：保守一格调整量减法/绝对值仍随调用方 Decimal 精度；R4：缺少持仓模式时把已知非零占用一起标 unknown；R5：冻结省略绑定字段的草稿仍物化显式 null。修复后只要求 profile/policy 创建代次不晚于 refs 当前代次，保留同池/精确版本；强平仅在预览 applicable 后比较；调整量使用显式 80 位上下文；已知非零占用优先 fail；扁平保证金正文按 fields_set 保留省略/显式 null 差异。全部 trade_planning 92、阶段 205、quick 1273、full 1513 passed。

`trade_planning/ports.py:ManualPlanRepository` 提供 async `stage(fence: RunFence, plan: ManualTradePlan, checklist: ManualChecklist, checks: tuple[ValidationCheck, ...]) -> ArtifactRef`、`read(workspace_id: UUID, plan_id: UUID)` 与 `read_version(workspace_id: UUID, plan_ref: ArtifactRef)`；草案写入也检查 fence，采纳/池占用仍只由 coordinator 原子应用。ManualPlanView 带 serverNow、checkedAt/expiresAt 与来源；浏览器用服务端参考时间和接收后的经过时间判断过期，后台页重新可见时重新读取，不让设备时钟偏差维持旧可实施标记。清单导出选 UTF-8 Markdown，使用固定模板和 UUID/版本文件名，保留有效期/依据/人工分支，不输出交易所可提交请求。

`PlanCommitment` 状态为 active/unresolved/resolved_to_declaration/released_unexecuted，前两者占用唯一槽。计划有稳定 plan_id 与不可变 artifact 版本；同一计划的合法重验复用占用槽，只更新核验关联，不误判为第二计划；新版本替代已采纳入场参数前须确认旧入场未实施/无挂单或按新资料承接处理。每工作台固定一逻辑池；未知执行/到期不释放。新资料、政策、用户报告推进 generation，旧核验失效；完整资料承接已有仓位/挂单或用户声明未执行且无挂单后才可处理占用，追加依据不覆盖历史。已报告实施的旧计划不再作为新入场清单。

`ExecutionFeedback` 定义于 `trade_planning/feedback.py`：计划 ref、request_id、expected_version、user_reported、是否实施、成交/退出数量/价/费/时间与已知/未知标签、偏差；不含账户身份或凭证。`FeedbackService.record(workspace_id, feedback) -> FeedbackReceipt` 为 async；缺退出/费用时净收益为 None，不把未知当零；只对完整闭合样本计算成本后表现，部分成交保留剩余风险，手工反馈不自动发给模型或进入 RAG。

## C8. API 与本地访问

新 API 统一 `/api/v1`、camelCase、分页 `{items,page,pageSize,total}`、安全错误 `{code,message,details}`。所有新资源读取均校验本地会话/工作台，写入再验证 Origin 和 CSRF。浏览器 session 为随机 HttpOnly、SameSite=Strict cookie（HTTPS 才 Secure）；CSRF 为绑定会话的随机值，通过同源 bootstrap 获取，仅内存使用；有效期 8 小时、进程重启重新建立本地会话但工作台/持久任务不丢失。首期 API 单进程、一个任务消费者，不部署多进程负载均衡。这里没有用户密码登录或多用户隔离。bootstrap 也验证精确来源/Host，跨站无 Origin 写入默认拒绝；内部 MCP 用独立服务凭据，不能复用浏览器会话。

当前全局 CORS 的 allow_credentials=False 保持不变。新 Agent 浏览器请求固定走同源 `/api/v1`，不复用旧配置中的跨源报告 URL；开发/preview 由受控 Vite `/api` proxy 转发（默认后端 8000，HTTP 验收只注入本次专属端口），部署沿用 Nginx 同源入口。新客户端使用 credentials=same-origin，旧 API/分页解析器不改；新 Zod page Schema 解 camelCase pageSize，不误用旧 createWirePageSchema。SSE 响应带 `X-Accel-Buffering: no`，由真实代理旅程验证无缓冲等待；不为此全局开放 credential CORS。

| 路径 | 请求 / 响应 |
| --- | --- |
| `GET /agent-capabilities` | 开关/模型/MCP/规划支持与不可用原因；monitoring=false；不回显配置值 |
| `POST /agent-session` | 同源空请求 → 会话 cookie、csrfToken、expiresAt；不授予订单权限 |
| `POST /agent-runs` | RunInput → 202 RunSnapshot；同键冲突 409 |
| `GET /agent-runs`、`/{id}`、`/{id}/artifacts` | 分页/单任务/安全报告与计划引用，不内嵌原始财务输入 |
| `GET/POST /agent-runs/{id}/messages`、`POST /{id}/interactions/{itemId}/responses`、`POST /{id}/cancel` | messages GET 分页重读用户上下文/处理水位，POST 类型化输入 → received/recorded、当前状态号；取消不能取消交易所订单 |
| `GET /agent-runs/{id}/interactions`、`/{id}/events?after={seq}` | 待办与事件分页；Accept:text/event-stream 时 SSE，id=seq；先补拉后订阅 |
| `/research-strategies`、`/research-knowledge` | GET 列表/详情，POST 草稿/导入；`/{id}/versions` 发布、`/{id}/archive` 停用、`/search` 检索预览；写操作 requestId + expectedVersion |
| `/planning-profiles`、`/planning-risk-policies` | GET 本地受限视图，POST 新不可变版本；风险政策修改显示前后差异；不改变模拟盘配置 |
| `GET /manual-plans/{id}`、`/{id}/checklist` | 授权完整视图和人工清单；导出保留时间/到期/来源；不得返回可提交的交易所请求 |
| `POST /manual-plans/{id}/revalidations` | requestId + expectedVersion → 202 关联新任务，不重开旧运行 |
| `/manual-plans/{id}/execution-feedback`、`/{id}/commitment-resolutions` | GET 历史，POST 用户报告/占用处理 → receipt；无私有账户请求或自动撤改 |

审核默认 AP-01 至 AP-07 全部沿用，监控未交付时 AP-07 不可启用。pending 最多一项，普通工具不逐次询问。审核默认 24 小时，计划审核取与计划到期较早者，任务最长等待 7 天。新资金/参数/范围/重大计划变化按材料重新审核；用户明确同一选择不重复确认。

### C8.1 前端 WorkbenchApi 精确扩展

下列接口定义于 `shared/api/agent-workbench-contract.ts`。AgentRun/StartAgentRun/AgentEvent/HumanInteraction/InteractionResponse/MessageReceipt/FeedbackReceipt 对应 C1/C4/C5 的 camelCase 安全 DTO；Catalog、Profile、Policy、Plan、ExecutionFeedback 类型对应 C2/C3/C7；所有输入/结果由各 domain 文件的同名 Schema 推导。CommandMeta 固定 requestId 与 expectedVersion；Page 使用现有前端 Page<T>。不在这层加入金融计算。

`domain/agent-common.ts` 单独持有 VersionRef/ArtifactRef/ProductKey/CommandMeta/PageQuery 及新 page Schema，其他新领域单向引用它；不让 agent-run.ts 与 manual-plan.ts 互相导入运行时 Zod Schema。已有 DecimalString/decimal.js 规则继续复用。StrategyVersion/KnowledgeVersion/PlanningProfileSnapshot 等按各自 domain 文件导出，AgentCapabilities/AgentSession/安全 InteractiveArtifact 放 agent-run.ts。

```ts
interface AgentCatalogApi {
  getAgentCapabilities(): Promise<AgentCapabilities>;
  createAgentSession(): Promise<AgentSession>;
  listStrategies(query: PageQuery): Promise<Page<StrategyVersion>>;
  createStrategyDraft(input: StrategyDraftInput): Promise<StrategyDraft>;
  updateStrategyDraft(id: string, input: StrategyDraftInput & CommandMeta): Promise<StrategyDraft>;
  publishStrategy(id: string, meta: CommandMeta): Promise<StrategyVersion>;
  archiveStrategy(id: string, meta: CommandMeta): Promise<void>;
  listKnowledge(query: PageQuery): Promise<Page<KnowledgeVersion>>;
  importKnowledge(input: KnowledgeImportInput): Promise<KnowledgeVersion>;
  publishKnowledge(documentId: string, ref: VersionRef, meta: CommandMeta): Promise<KnowledgeVersion>;
  archiveKnowledge(id: string, meta: CommandMeta): Promise<void>;
  searchKnowledge(input: KnowledgeQuery): Promise<KnowledgeHit[]>;
  getPlanningPool(): Promise<PlanningPool>;
  getPlanningProfile(): Promise<PlanningProfileSnapshot | null>;
  getPlanningRiskPolicy(): Promise<PlanningRiskPolicy | null>;
  createPlanningProfile(input: PlanningProfileInput & CommandMeta): Promise<PlanningProfileSnapshot>;
  createPlanningRiskPolicy(input: PlanningRiskPolicyInput & CommandMeta): Promise<PlanningRiskPolicy>;
}

interface AgentRunApi {
  startAgentRun(input: StartAgentRun): Promise<AgentRun>;
  getAgentRun(id: string): Promise<AgentRun>;
  listAgentRuns(query: PageQuery): Promise<Page<AgentRun>>;
  getAgentMessages(id: string, query: PageQuery): Promise<Page<RecordedUserMessage>>;
  getAgentInteractions(id: string): Promise<HumanInteraction[]>;
  sendAgentMessage(id: string, input: UserMessage): Promise<MessageReceipt>;
  respondAgentInteraction(id: string, itemId: string, input: InteractionResponse): Promise<FeedbackReceipt>;
  cancelAgentRun(id: string, meta: CommandMeta): Promise<AgentRun>;
  subscribeAgentEvents(id: string, afterSeq: number, onEvent: (event: AgentEvent) => void): () => void;
  getAgentArtifacts(id: string): Promise<InteractiveArtifact[]>;
  getManualPlan(id: string): Promise<ManualPlanView>;
  revalidateManualPlan(id: string, meta: CommandMeta): Promise<AgentRun>;
  getManualChecklist(id: string): Promise<ManualChecklist>;
  recordExecutionFeedback(id: string, input: ExecutionFeedbackInput & CommandMeta): Promise<PlanningFeedbackReceipt>;
  listExecutionFeedback(id: string, query: PageQuery): Promise<Page<ExecutionFeedback>>;
  resolvePlanCommitment(id: string, input: CommitmentResolutionInput & CommandMeta): Promise<PlanningCommitmentReceipt>;
}

interface AgentWorkbenchApi extends AgentCatalogApi, AgentRunApi {}
```

T15 只将 AgentCatalogApi 并入 WorkbenchApi；T16 三个适配器补齐 AgentRunApi 后再并入 AgentWorkbenchApi。不得为了让 T15 编译而返回假任务、空计划或“尚未实现但成功”的占位结果。

T15 实现说明：`ExecutionFeedbackInput`/`CommitmentResolutionInput` 是去掉 `requestId`/`expectedPoolGeneration` 的提交正文，`CommandMeta.expectedVersion` 在 HTTP 边界映射为服务端 `expectedGeneration`；占用处理回执使用 `PlanningCommitmentReceipt`（对应 T14 `CommitmentResolutionReceipt`），修正本清单早期把两种回执混写的笔误。目录客户端固定同源 `/api/v1`，不读取旧跨源 API 地址；T15 未实现 AgentRunApi 方法，也未用 Mock 填充任务/计划。R1 修正 `publishKnowledge` 以文档 ID 作路径、正文保留精确版本 ref，并新增 T14 已有的 `GET /planning-pool` 读取权威资金池代次。

AgentCapabilities 只含 enabled、modelAvailable、mcpAvailable、planningProducts、monitoring=false、有限不可用原因；AgentSession 只含 csrfToken/expiresAt。RecordedUserMessage 在 agent-run.ts 定义为 UserMessage 加 seq/createdAt/recorded-applied 状态，受限重读不把原文塞入 SSE；结构化财务表单仍不写聊天。StrategyDraftInput 与 KnowledgeImportInput 自带 requestId；其余 CommandMeta 的 expectedVersion 对应 draft/task/plan 的 stateVersion，规划写入对应当前 pool generation。PlanningFeedbackReceipt 特意区别于人机交互 FeedbackReceipt，防止把“已报告成交”混同“审核反馈已应用”。InteractiveArtifact 仅市场报告/决策安全内容或 plan_ref，绝不携完整财务计划。缺少会话时 Http 实现先同源创建会话；写请求由统一新客户端注入 CSRF，重放 POST 复用原 requestId，不用会话刷新重发未知副作用请求。

### C8.2 T14 实现细节（开发自测，待独立审查）

- **本地会话/CSRF**：`api/agent_session.py` 的 `AgentSessionManager` 使用随机 HttpOnly、SameSite=Strict Cookie（HTTPS 才 Secure）和会话绑定 CSRF，有效期 8 小时；读取依赖只校验 Cookie，写入依赖另验精确 Origin、Host 与 `X-CSRF-Token`。Host 只允许回环或配置来源的 netloc，缺 Origin 的写入默认拒绝。工作台固定为 C1 的 `crypto-ai-agent/local-workspace/v1`；不提供密码登录、多用户隔离或订单权限。进程重启后会话需重新 bootstrap，持久任务/计划不丢失。
- **API 形状**：`api/agent_responses.py` 定义 camelCase DTO。策略草稿创建要求客户端提供稳定 `draftId`/`strategyId`/`requestId`；更新使用内容 + `requestId` + `expectedVersion`；发布为 `POST /research-strategies/{draftId}/versions`，停用为 `POST /research-strategies/{strategyId}/archive`；知识导入/发布/停用沿用 requestId + expectedVersion，检索为 `POST /research-knowledge/search`。分页响应 `{items,page,pageSize,total}`。
- **SSE**：`GET /agent-runs/{id}/events` 在 `Accept: text/event-stream` 时先按 `after` 补拉全部当前事件，逐条输出 `id: <seq>` 与完整安全 `RunEvent` JSON，随后关闭连接；浏览器按 SSE 规则重连带新 `after`。断开不取消 worker、不产生业务事件；实时订阅推送与心跳留待 T16/T17 浏览器联验。
- **AP-01 材料与恢复**：`ArtifactService.validate_and_stage` 保存 `market_report`/`decision` 两个公开安全产物，并复核模型引用的计划版本、候选、策略和 readiness；带计划的分析只能用计划语义 `material_hash` 创建 AP-01，不能用 T12 含报价的核验材料。用户响应后任务重排时，图在 prepare 阶段读取当前修订的 ANSWERED 审核：approve 生成 `PlanAdoptionProposal` 交给 coordinator 原子采纳；reject/request_changes 安全完成且不采纳。非采纳的 ANSWERED 待办在任务终态提交时标记 applied，避免永久占用活动待办槽。
- **证据上下文**：图在冻结证据后把 epoch 写回本片段 ExecutionContext，供工具指纹和产物服务复核；新片段若需重建历史，`SqlAlchemyAgentRunRepository.load` 只返回已应用用户消息，当前没有持久化的 assistant/tool 轮次或摘要表，跨进程工具历史恢复仍属 T17 范围。
- **产物持久化**：`SqlAlchemyAgentRunRepository.save_business_artifact` 按 fence 写不可变 `agent_artifacts`，ID 由 run/revision/类型/正文 SHA 稳定派生并支持重放；`list_business_artifacts` 只返回 `market_report`/`decision`，内部 `context_manifest` 永不公开。计划正文仍只在受限 `manual_plans` 表，公开产物只含 `plan_ref`。
- **规划工具**：新增 `build_manual_trade_plan`，能力 `manual_plan_draft`，输入仅候选标识和 `limit|market`；调用 T13 `ManualPlanningService.build`，返回计划引用、readiness、阻断检查名和安全摘要，不复制数量/金额/保证金。阻断、过期、资料缺失或服务拒绝返回 degraded，不冒充成功；市价单的 `max_adverse_price` 当前由公开报价价格填入，可能被 T12 市场边界检查阻断，属于保守失败而非放宽规则。
- **生产装配**：`infrastructure/interactive_agent.py` 的 `build_interactive_components` 构造 SQL 仓储、预算/证据/上下文、工具网关、规划/反馈/占用服务、产物服务、图 runner、worker 与 MCP 客户端；`main.create_app` 仅在 `interactive_agent_enabled` 且数据库可用时装配，内部 MCP 固定在 `agent_internal_api_port` 的 loopback 挂载并由同一 lifespan 启停。MCP 不可用时保留本地受控策略读取，但能力接口报告 `mcpAvailable=false`；模型密钥缺失报告 `modelNotConfigured`。功能关闭或无数据库时返回明确不可用，不回退 Mock。
- **重验入口**：`POST /manual-plans/{id}/revalidations` 要求计划已采纳、持有当前采纳任务且 `expectedVersion == poolGeneration`；创建同线程、以原采纳任务为 parent 的新 run，并携带 `revalidate_plan_id`。worker 的 prepare 分支直接调用 `ManualPlanningService.revalidate`，不重新调用模型；计划语义材料变化时安全降级并保留旧计划草案。把 `revalidate_plan_id` 为 None 的请求从规范指纹中排除，保持旧请求兼容。
- **未实现/限制**：真实模型、真实 TCP MCP 发送、业务库迁移、前端、浏览器 e2e、完整生产进程恢复、后台规则刷新入口和 assistant/tool 历史持久化均未在本任务验证；`GET /manual-plans/{id}/commitment-resolutions` 只读取本地处理历史，不代表交易所对账。

### C8.3 T14 首轮审查 R1 修复（F1–F12）

- **F1 规划旗标**：关闭 `manual_planning_enabled` 时生产工具目录不登记 `build_manual_trade_plan`，`POST /agent-runs` 拒绝带 `planning` 的准入，图对带 planning refs 的旧任务返回 `manual_planning_disabled`，且不注入 AP-01/重验端口；能力接口保持关闭原因。
- **F2 消息应用**：图 prepare 在读取上下文/恢复审核前调用注入的 `MessageService.mark_applied(fence, received_message_seq)`，推进本修订水位；测试覆盖等待审核时留言后 approve 恰好应用一次并提交采纳提案。
- **F3 MCP 挂载**：`ResearchMcpRuntime.mount_app` 以根路径暴露固定工具端点，宿主只在外层挂 `MCP_MOUNT_PATH` 一次；`mcpAvailable` 还要求 runtime 具备宿主挂载入口。测试通过应用 lifespan 请求未认证路径得到 401（而不是 404）。
- **F4 传输预算**：每个实际 MCP HTTP 请求在发送前向 C5 账本预留 `TRANSPORT`、发送后结算（成功需逻辑传输结果引用，网络异常 UNKNOWN，协议/响应失败 FAILED）；多次调用共享任务账本。规划报价读取同样在 C5 预留/结算一次公开传输尝试。测试覆盖单次 3 请求、两次调用累计 6 个独立动作序号。
- **F5 产品绑定**：`ManualPlanningService.build(..., expected_product=run.product)` 在读取候选/报价/暂存前拒绝资料产品与运行产品不一致；规划工具传入 `RunInput.product`。
- **F6 产物完整性**：正文与安全摘要用 `contains_unbound_numeric_claim` 拒绝未绑定数值；`fact_refs` 必须属于注入的冻结事实目录（生产重放当前策略评估事实）。报告/决策在计划、事实、数值全部通过后才批量暂存；失败不留下公开产物。
- **F7 原子产物**：仓储 `save_business_artifacts` 在同一事务写入报告/决策，任一类型/指纹/写入失败整体不提交；服务先完成计划校验再调用批量写入。
- **F8 两个 AP-01 入口**：CONTROL 中模型直接提出 `adopt_manual_plan`/`adopt_revised_plan` 直接降级 `plan_review_requires_final_analysis`；FINALIZE 的审核到期取 min(交互 TTL, 计划到期)，计划过期不再创建待办。
- **F9 重验状态**：`PlanRevalidationResult` 保留新检查版本引用和稳定原因；blocked/needs_inputs/needs_revalidation 等 readiness 使任务 `degraded` 并保留引用，旧采纳/占用不重写。
- **F10 SSE 重连**：事件读取优先采用 `Last-Event-ID`（与 `after` 取较大值，非法值 400）；补拉后关闭时下一次重连从最后事件继续，测试覆盖显式 after 与自动 header。
- **F11 规划资料引导**：`GET /planning-pool` 返回当前 `poolId/generation/refs`（空库 generation=0）；`GET /planning-profiles`/`risk-policies` 使用独立最新读取，不再因无 profile 丢失已创建政策；新增 `POST /planning-venue-rules/refresh` 建立首份公开规则快照。
- **F12 知识路径绑定**：`KnowledgeService.get_version` 按精确 ref 读取文档；发布路由拒绝路径 document_id 与正文版本 document_id 不一致（409），两个文档均不改写。

### C8.4 T14 第二轮复审（R2）修复

- **F2 消息上下文与水位**：`ContextHistoryReader.load_for_application` 读取到目标水位为止的全部已记录消息（允许 `applied_at` 尚空）；生产 SQL 与上下文构建使用该视图。图先成功构建包含本次新留言的上下文，再调用 `mark_applied`；预算不足时新留言作为必需块失败，持久化水位不前进。已回答 AP-01 且存在待应用留言时，先构建并应用留言，再恢复采纳提案；不静默丢弃。
- **F4 单端点报价与失败结算**：生产行情网关新增 `get_quote`，只读 ticker 且 `max_attempts=1`；规划报价端口预留一个 C5 `TRANSPORT` 尝试并调用单端点，冷缓存/重验不会放大成摘要+K 线多请求。MCP 传输层对通过重定向/大小检查的普通 4xx/5xx 结算为 FAILED（`mcp_http_error`），不再记成功；预算耗尽测试断言阻塞后无额外 HTTP。
- **F5 FINALIZE 产品绑定**：产物服务在已读运行快照与计划版本比对 `plan.product == run.input.product`；不一致返回 `plan_product_mismatch`，在 AP-01 材料/公开产物之前拒绝。
- **F3 能力可用性**：`create_app` lifespan 在 MCP 注册端口启动后探测固定内部路径，未认证请求返回 401 才保持可用；连接失败/端口不匹配替换组件为 `mcp_available=false` 并附 `mcp_unreachable`，能力接口如实返回。
- **F6 事实证据与内联标记**：事实目录返回 `fact_id -> evidence_ids`，块内引用必须属于该事实证据集合（`analysis_fact_evidence_mismatch`）；正文/摘要含 `[[fact:...]]` 等未渲染标记直接拒绝（`analysis_inline_fact_marker`）。保留合法事实引用与数值拒绝回归。
- **F10 事件游标上界**：`after` 与 `Last-Event-ID` 都限制在 PostgreSQL Integer 可表示范围 `0..2147483647`；超界在 SQL 前返回 400 `invalid_event_page`。
- **F11 同代次投影**：`PlanningInputService.get_pool_and_refs` 在一次 `resolve_current` 中同时产出顶层 pool 与 refs；`GET /planning-pool` 不再分两次读取，避免响应混合第 N/N+1 代。
- **F1 关闭旗标产物/响应**：FINALIZE 在暂存前检查计划审核端口，关闭时不写带 `plan_ref` 的公开决策；产物服务自身也以 `planning_enabled` fail-closed。旧 AP-01 的响应入口在规划关闭时拒绝计划采纳回答（可读历史），不推断实际采纳。

### C8.5 T14 第三轮复审（R3）修复

- **F2 提前返回分支的消息应用**：图 prepare 对确定性重验、关闭规划旧任务和已回答 AP-01 恢复，都先调用 `_apply_pending_messages` 构建包含新留言的上下文并 `mark_applied`，再执行重验/恢复；重验因此只执行一次，不会先追加检查版本再被 `messages_pending` 重排。存在未应用留言时，证据/上下文/预算/水位推进的不可恢复失败以 `FAILED` 终结，成功应用后才返回 `DEGRADED`，使 coordinator 看到 `applied == received` 并正常终结，而不是无限重排。
- **F5 恢复与采纳 SQL 的产品绑定**：`InteractiveArtifactService.answered_for`/`material_for` 读取当前运行修订产品并在 `_checked_plan_material` 比较；旧 AP-01 恢复无法读取运行产品时以 `plan_product_unverified` fail-closed。`apply_plan_adoption` 在池/任务锁内读取运行修订 `RunInput`，在写采纳/占用前再次比较 `plan.product == run.product`，不一致返回 `plan_product_mismatch`。SQL 回归用 ETH 运行 + 已批准 BTC 计划验证恢复拒绝且无采纳/占用，同产品正例保留。
- **F3 MCP 可用性刷新**：lifespan 启动时先 fail-closed 标记 `mcp_unreachable`，不再把“宿主尚未监听”的一次失败固定；后台任务在启动窗口以短间隔探测登记端口的未认证 401，之后回落 0.5 秒周期，并在临时不可达恢复后重新报告可用。真实 uvicorn 同端口启动后能力接口恢复 `mcpAvailable=true`；错端口保持不可用；探针 401→503→401 恢复后状态随之刷新。关闭时取消探测任务。
- **F4 单端点报价与失败结算**：`PublicMarketPlanningQuoteSource` 只接受 `SingleEndpointQuoteGateway`；缺少 `get_quote` 的旧网关在构造时拒绝，删除聚合 `get_market` 回退，一次报价仍只预留/发送一个 `TRANSPORT`。`MarketDataUnavailableError.response_received` 区分已收到 3xx/4xx/5xx/无效响应（账本 `FAILED`、`planning_quote_failed`）与超时/连接失败（`UNKNOWN`）。真实 Binance 网关 + `httpx.MockTransport` 回归覆盖 200/400/503/连接错误各一次 GET、一次预留和不同结算。
- **F11 三态一致读取**：`PlanningInputRepository.resolve_current_view` 在单事务返回 `CurrentPlanningView(pool, current)`；`get_pool_and_refs` 只调用一次，无池、有池但无资料、资料完整三态均来自同一快照，不再回退 `get_pool`。单元与真实 PostgreSQL 回归覆盖三态及“首次补齐后同一响应携带新代次和完整 refs”。

### C8.6 T14 R3 正式复审（R4）修复

- **R3-1 P1 重验幂等**：`ManualPlanRepository.stage_revalidation` 在写入检查版本的同一事务内写入 `revalidation_result` 内部标记（键为 run/revision，仅含 planRef），标记与版本原子提交；`ManualPlanRevalidationAdapter` 在读取计划/取价前先查询该标记，命中时直接读取已持久化版本并重新派生 readiness，不再调用报价或追加第二个版本。`ManualPlanRevalidationAdapter` 仍按计划身份与策略核对复用版本；独立 run 使用不同标记，保留后续重新取价能力。回归覆盖“版本已写、终态未提交”时追加留言、coordinator 返回 `messages_pending`、重领后复用同一引用、报价一次、版本仅一个新增、留言应用一次并完成提交。
- **R3-2 P2 非法报价结算**：`BinanceUsdmPublicMarketGateway.get_quote` 把 `PublicPriceQuote` 的 Pydantic 校验失败（包括 200 响应中的零价/负价）转换为 `MarketDataUnavailableError("market_data_invalid_response", response_received=True)`；报价端口据此结算 `FAILED / planning_quote_failed`，不再落入通用 `UNKNOWN`。连接错误仍为 `UNKNOWN`。
- **R3-3 P2 研究模式装配**：`build_interactive_components` 先读取 `manual_planning_enabled`；仅当手动规划开启时才要求注入行情网关实现单端点 `get_quote`，缺少时在创建 worker 前 `ValueError` 拒绝；规划关闭时允许仅实现 `get_summaries`/`get_market` 的研究网关完成装配。`PublicMarketPlanningQuoteSource.load_quote` 在缺少 `get_quote` 时于预算预留前返回 `planning_quote_unavailable`，不恢复聚合 `get_market` 回退。

### C8.7 T14 R4 正式复审（R5）修复

- **R4-1 P2 幂等键计划绑定**：`_load_revalidation_marker` 在返回标记引用前读取 `ManualPlanVersionRecord`，核对版本属于当前工作台、指纹与标记一致，并在传入目标计划时比较 `version.plan_id`。同一 run/revision 的幂等键绑定另一计划时返回稳定 `ManualPlanConflictError(code="manual_plan_revalidation_conflict")`，不返回首个计划的结果，也不写入新检查版本。适配器读取标记时传入当前目标计划，仓储 `stage_revalidation` 命中分支同样校验；同计划重领复用与独立 run 重新取价正例保留。
- **非阻塞测试稳定性**：`AgentSessionManager.cookie_max_age` 使用会话管理器自身时钟计算 Cookie `Max-Age`，路由不再使用宿主系统时间；固定时钟夹具下 Cookie 不再降为 1 秒，回归断言 `Max-Age=28800`。该修复不改变生产会话 TTL，只消除测试时钟基准不一致。
- **批准记录**：2026-11-26 用户传回原审查助手 R5 正式复审 `approved`（`reviewed_tip=153e4f9`、`reviewed_tree=beaf0b0`，报告 `T14-rereview-153e4f9.md`）；T14 审查门槛通过，按用户指令合并到 `main` 并推送。真实模型、业务库迁移/部署、浏览器/SSE 等仍未验收。

### C8.8 T15 前端目录实现细节（开发自测，待独立审查）

- **领域 Schema**：新增 `domain/agent-common.ts`、`agent-run.ts`、`agent-strategy.ts`、`knowledge.ts`、`manual-plan.ts`。金额/数量/价格/费率全部为十进制字符串；未知资料为 null；`ManualPlanViewSchema` 会拒绝 number 形式的 `quantity`。`agent-common.ts` 还持有 `PlanningRefs` 与 camelCase page Schema，供 run/manual-plan 单向复用。
- **WorkbenchApi 扩展**：`WorkbenchApi extends AgentCatalogApi`；HTTP/Mock/Hybrid 三个适配器同批实现全部目录/知识/资料方法。`AgentRunApi` 仅在 `agent-workbench-contract.ts` 声明，未并入 WorkbenchApi；T15 不返回假任务、空计划或未实现成功。
- **同源 HTTP**：`AgentHttpApi` 固定请求 `/api/v1`，`credentials: same-origin`；首次读取/写入先 `POST /agent-session`，内存保存 CSRF，写入携带 `X-CSRF-Token`；204 归档按无正文处理；未知副作用的 401 不自动重放。`HttpWorkbenchApi` 组合该客户端并共享注入的 `fetchImpl` 供测试。Vite `server/preview` 仅代理 `/api` 到默认 `127.0.0.1:8000`，可用非 `VITE_` 的 `AGENT_PROXY_TARGET` 覆盖。
- **Mock 与 Hybrid**：`AgentMockApi` 提供策略/知识/规划资料的内存演示数据，能力原因显式含 `mock_demo_only`；未知资金字段保持 null；检索只做演示词项匹配，不作为质量证据。`HybridWorkbenchApi` 对目录方法直接委托远端，失败不回落 Mock。
- **页面**：`/agent-strategies` 展示组合组成版本与能力边界（无 price_candidate 明确“尚未接入评估器”）；`/research-knowledge` 支持显式文本导入、状态展示、检索无命中与发布/停用；`/planning` 提供本地资料/政策/成本/保证金表单，未知为空而非 0，政策修改显示前后差异，禁止关闭强制止损/冷却/熔断。
- **已知限制**：`/research-knowledge` 的公开列表只返回已发布版本；导入响应中的草稿只保留在当前页面会话，刷新后当前 C8.1 没有草稿列表端点可恢复。profile 快照只回传 `costsRef` 而不含成本正文，已有成本版本的资料再次保存时必须重新填写成本，否则页面拒绝提交；前端未复制后端 34 项固定检查名集合，仍以服务端校验为准。T15 未做真实 HTTP/SQL、浏览器 e2e、真实模型/MCP 或业务库迁移验收。

### C8.9 T15 R1 审查修复（F1–F8）

- **F1 知识发布路径**：`publishKnowledge(documentId, ref, meta)` 用版本所属文档 ID 作为路径参数，正文保留精确 `ref`；测试使用两个不同 UUID 断言路径和正文。
- **F2 知识草稿**：公开列表按生产语义只返回已发布版本；页面保留导入响应中的草稿并提供发布按钮，发布成功后才进入公开目录/检索。刷新后无草稿列表端点，属于明确限制。
- **F3 规划代次**：新增 `getPlanningPool()` 读取 `GET /planning-pool`；资料/政策保存只用权威 `generation`。409 时重新读取池、资料和政策，用户再次确认才重试；规则刷新后和编辑期间并发均有回归。
- **F4 多标签页 CSRF**：写请求收到 403 `csrf_invalid` 时（会话依赖在业务处理器之前拒绝）重新 bootstrap 并用同一 requestId 重试一次；401、网络错误和其他 403 不重放。
- **F5 Mock CAS**：策略/知识 Mock 归档比较当前资源代次，过期期望值返回 409 且状态不变；测试覆盖旧代次拒绝、当前代次成功。
- **F6 目录分页**：策略/知识页面支持上一页/下一页，归档前读取全部页求同资源最大已知代次；测试覆盖第 101 条后资源与跨页归档。
- **F7 时间精度**：未编辑的冷却截止/保证金有效期直接复用原始 UTC 字符串；只有实际修改才重新解析。回归覆盖带小数秒的往返。
- **F8 十进制边界**：新 Agent DTO 改用独立 `agentDecimalStringSchema`，整数最多 30 位、小数最多 18 位且绝对值不超过 30 个 1；旧工作台 DecimalString 规则不变。回归覆盖 21+18 位、30/31 位整数、30 个 9、19 位小数和负正数边界。
- **仍然限制**：未做真实浏览器多标签页/HTTP/SQL 联验；F4 的 403 恢复由固定响应测试证明。知识草稿刷新恢复仍需后续后端草稿列表端点。

### C8.10 T15 R2 复审修复（R1-1–R1-4）

- **R1-1 旧表单覆盖**：规划页的写入门禁从 `isPending` 扩展为 `isPending || isFetching`，等待 pool/profile/policy 全部重读完成；409 后旧表单不能在新代次到达、最新资料仍读取时再次提交。延迟 profile 响应的页面回归覆盖空资料和已有资料两种保存。
- **R1-2 十进制一致性**：规划表单预校验改用 Agent 专用 Schema；后端 `parse_decimal_text` 在 precision=80 上下文中执行绝对值上限，避免默认 28 位精度把“30 个 1 加 0.1”舍入为合法；`serialize_decimal_text` 将 `-0`/`-0.0` 规范化为 `"0"`。新增后端 DecimalText 边界测试与表单 21+18 位往返；旧工作台规则不变。
- **R1-3 CSRF 并发恢复**：同实例共享一个在途 `sessionRecovery`，旧会话的两个并发 403 只重建一次；`bootstrapEpoch` 阻止迟到响应覆盖新令牌，若另一个请求已完成恢复则直接使用当前会话重试。仍最多重试一次，401/网络错误/其他 403 不重放。
- **R1-4 知识 Mock 发布**：Mock 发布同时校验路径文档、精确 `ref.sha256`、草稿状态、未归档和代次；错误指纹、已发布版本再次发布、归档文档发布均返回稳定冲突且不推进代次。
- **验证限制**：后端只运行共享/规划契约聚焦 90 passed 与 Ruff/格式/Pyright；`TEST_DATABASE_URL` 未配置，未运行后端 full。真实浏览器双标签页、真实 HTTP/SQL 仍未联验。

### C8.11 T15 R3 复审修复（R2-1–R2-3）

- **R2-1 同一编辑基线**：规划页不再用三个独立查询拼接 pool/profile/policy。`readPlanningBaseline` 先读 pool，再读 profile/policy，最后再读 pool；前后 generation 不一致则整组重读（最多 3 次），一致后才把该组作为表单基线。409 后整组失效；只有基线重读完成且仍一致时保存按钮可用。回归覆盖首次加载期间另一写入、409 后延迟 profile、单纯规则刷新三种情况。
- **R2-2 历史快照兼容**：新增 `PlanningLegacySnapshotError`（code `planning_legacy_snapshot`）。仓储在模型解析/ref 校验失败时，先对存储原文去 `ref` 计算 SHA256；与行/引用指纹一致才归类为旧版合法快照，否则仍为 `PlanningIntegrityError`。前端把 legacy 作为可控恢复状态：不读取/重放旧十进制正文，原记录保留，允许用户重新填写并创建新版本。后端负零/旧上界/篡改三组测试和前端 legacy policy 回归覆盖。
- **R2-3 知识文档级归档**：Mock 维护独立文档归档集合；向已归档文档导入新版本、发布已归档文档均返回 `knowledge_not_available` 409，版本和代次不变；覆盖“先归档再导入”和“先导入、归档、再发布”。
- **仍然限制**：历史快照的完整业务值不可直接读取/复用，只提供经验证指纹的受控新版本恢复；真实业务库中的旧记录、真实浏览器多标签页和 HTTP/SQL 仍未联验。后端聚焦 93 passed；未运行后端 full。

### C8.12 T15 R4 复审修复（R3-1–R3-3）

- **R3-1 池代次可读**：`CurrentPlanningView` 增加 `legacy` 标记。SQL 读取在解码 profile/policy/规则/成本时遇经验证的旧版快照，返回 `pool + current=None + legacy=True` 而不是抛出 409；`get_pool_and_refs` 继续返回真实池代次、refs 为 None。`resolve_current` 对 legacy 显式抛出 `planning_legacy_snapshot`，避免规划服务把不可解码误当“尚未录入”。完整性错误仍直接抛出。
- **R3-2 恢复身份绑定**：所有版本行读取在解析前先验证原文去 ref 的 SHA256、ref.version_id 与行主键、ref.sha256 与行指纹；恢复分支再核对 pool_id/pool_generation/declared_at/expires_at（规则另含 venue/symbol/observed_at）。只有已知旧十进制格式通过无 ref 字段模型校验时才恢复；版本 ID、索引列或无关契约错误均按完整性拒绝。
- **R3-3 原始正文完整性**：四条行读取器（profile/policy/cost/rules）在模型解析前统一执行原始指纹校验；即使当前模型能把 `-0` 规范化后解析成功，原指纹不匹配仍拒绝。新增当前 `0` 改为 `-0`、旧负零、旧上界、篡改、身份替换、索引错配、无关契约错误与四读取器参数化测试。
- **验证**：后端共享/规划/历史兼容聚焦 117 passed，Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；未运行后端 full。

### C8.13 T15 R5 复审修复（R4-1–R4-3）

- **R4-1 领域错误保留**：`get_current_profile`/`get_current_policy` 先捕获 `PlanningInputError` 并原样抛出，再处理其他 ValueError/TypeError；`planning_legacy_snapshot` 经路由保持 409，不再被包装为 `planning_input_unavailable` 503。新增真实仓储方法+替身会话的 profile/policy legacy 与 integrity 回归；前端既有 legacy 页面流程可取得错误并创建新版本。
- **R4-2 恢复格式限定**：`_verify_raw_snapshot` 先用 `VersionRef` 校验 ref 结构（拒绝额外字段）；恢复分支只扫描各模型声明的 DecimalText 字段，不再把 `source` 等文本的 `"-0"` 当旧数值；恢复前拒绝额外顶层字段，并分别用 policy/profile/margin/cost 字段模型和 `VenueRuleSnapshot.build` 完整校验业务约束。新增额外 ref 字段、规则文本负零、合法旧负零/旧上界正例。
- **R4-3 旧政策不掩盖成本损坏**：视图读取不再在首次 legacy 时整体提前返回。policy/profile/rule 的 legacy 状态被记录后继续查询并校验成本行；缺失成本、错误指纹仍抛 `planning_integrity_violation`，只有纯 legacy 组合返回 `pool + refs=None + legacy=True`。新增缺失成本、篡改成本、正常成本三组回归。
- **验证**：后端共享/规划/历史兼容聚焦 126 passed，Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；未运行后端 full。

### C8.14 T15 R6 复审修复（R5-1–R5-2）

- **R5-1 旧数值保留大小关系**：历史 DecimalText 恢复不再把所有旧值替换为 `1`，而是负零保留 `0`、旧正值钳到当前合法上限 `30 个 1`、旧负值钳到对应负上限；规则/资料的 min/max 等字段因此保留“大值”关系。新增合法旧规则（min_price=2、max_price=旧上界）进入恢复与非法历史区间继续阻断的回归。
- **R5-2 完整快照约束**：恢复校验改用完整快照构造器/封存路径：policy 走 `PlanningRiskPolicy.build`，cost 走 `CostAssumptions.build`（执行本地有效期），profile 走 `_seal_snapshot`（执行有效期、冷却、保证金、跨字段校验），rule 继续走 `VenueRuleSnapshot.build`。新增 active 冷却无截止时间、成本 24 小时有效期仍拒绝，以及合法旧负零 profile/cost 正例。
- **验证**：后端聚焦 131 passed，Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；未运行后端 full。

### C8.15 T15 R7 复审修复（R6-1–R6-2）

- **R6-1 区间关系保留**：历史 DecimalText 恢复不再把超界值统一钳到上限，而是对所有声明数值字段统一缩放 `M/(M+1)`（M=30 个 1）并量化到 18 位小数；缩放严格单调，保留相等/大小关系，所有结果落在新上限内。`[M+0.2, M+0.1]`、`[M+0.1, M]` 仍倒置而阻断；`[M, M+0.1]`、相等值、`[2, M+0.1]` 按原序恢复。新增四组区间回归。
- **R6-2 原始类型校验**：规则恢复在调用 `VenueRuleSnapshot.build` 前先校验 `order_types`、`time_in_force` 必须是字符串列表，不再把标量字符串拆成字符 tuple；`"LIMIT"`/`"GTC"` 标量均返回完整性错误，合法数组继续恢复。新增两组类型回归。
- **验证**：后端聚焦 137 passed，Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；未运行后端 full。

### C8.16 T15 R8 复审修复（R7-1–R7-3）

- **R7-1 精确区间**：规则恢复改为直接按历史 DecimalText 原文校验，不再缩放/量化价格与步长；1e-18 级别差异保持精确，倒置区间拒绝，1e-18 合法价格步长可恢复。
- **R7-2 旧值范围**：历史格式校验按旧版 30 位整数/18 位小数和默认 28 位上下文上界判断，`[2, M+2]` 等旧版实际接受的区间进入受控恢复，不再因缩放后仍越界而误拒。
- **R7-3 原始格式**：规则恢复逐字段校验历史十进制格式，`"1e1"`、19 位小数等非历史格式返回完整性错误；同时校验产品/数量单位、正数、三组上下限、60 分钟有效期、字符串数组类型和标签长度。
- **验证**：后端聚焦 142 passed，Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；未运行后端 full。

### C8.17 T15 R9 复审修复（R8-1–R8-2）

- **R8-1 规则规范正文指纹**：规则恢复在原文指纹之外，按历史语义生成规范正文（decimal 去前导/尾零、负零保留 `-0`、`source`/`trading_status` strip、UTC 统一 `Z`），重新计算内容 SHA256；必须与原行/ref 指纹一致。`"02.00"`、`" synthetic "` 等非规范原文即使原文摘要一致也拒绝。
- **R8-2 非规则原文校验**：profile/policy/cost 恢复先逐字段校验历史十进制原文格式与规范文本（科学计数法、19 位小数、前导零/尾零不规范等拒绝），当前已接受值不再缩放，只有旧版超界值做恢复占位；随后仍走各自完整快照构造器/封存路径校验范围与跨字段约束。资料 `1e-18` 资金、`M+2` 资金可恢复，`"1e1"` 拒绝；成本费率 `1.000000000000000001` 拒绝。
- **验证**：后端聚焦 148 passed，Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；未运行后端 full。

### C8.18 T15 R10 复审修复（R9-1–R9-2）

- **R9-1 资料/证据杠杆原值一致性**：profile 恢复在归一化前用历史原文 Decimal 精确比较 `leverage` 与 `margin_evidence.leverage`，并比较两端非空的 `margin_mode`；M+2 对 M/M+1 拒绝，两端 M+2 可恢复。
- **R9-2 政策/成本历史规范正文指纹**：policy/cost 恢复按历史模型完整字段集生成规范正文（补齐默认 None、decimal 历史规范、source strip、UTC 统一 `Z`），与存储行/ref SHA256 比较；带空格成本来源、省略默认字段的政策即使原文摘要一致也拒绝。合法完整旧负零成本/政策仍恢复。
- **验证**：后端聚焦 153 passed，Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；未运行后端 full。

### C8.19 T15 R11 复审修复（R10-1）

- **R10-1 政策规范 JSON 类型**：`_canonical_policy_hash` 在哈希前校验字段的规范 JSON 类型：`pool_generation` 必须是非 bool 的整数，`stop_loss_required`/`enforce_cooldown`/`enforce_circuit_breaker` 必须是 bool 或 None，`pool_id`/`source` 必须是字符串；`1`、`"true"`、`false`/`0.0` 池代次均返回完整性错误。规范布尔 `true` 的旧负零政策仍恢复。
- **验证**：后端聚焦 158 passed，Ruff/格式/Pyright 通过；前端未改，完整 Vitest 48 files/364 tests、lint/typecheck/build、统一前端 full 8 项通过；未运行后端 full。
- **批准记录**：2026-11-27 用户传回原审查助手 R11 正式复审 `approved`（`reviewed_tip=d9cbe6c`、`reviewed_tree=4f137bb`，报告 `T15-rereview-d9cbe6c.md`）；T15 审查门槛通过，按用户指令合并到 `main` 并推送。真实模型、业务库迁移/部署、浏览器/SSE 等仍未验收；T16 尚未启动。

## C9. 前向迁移与配置契约

| 任务 | 新迁移文件（`backend/alembic/versions/`） | 主表及约束 |
| --- | --- | --- |
| T01 | `0019_strategy_catalog.py` | strategy_definitions/strategy_versions；发布不可变，历史引用不删除 |
| T02 | `0020_research_knowledge.py` | knowledge_documents/versions/chunks，词项 GIN、不可变正文 |
| T03 | `0021_planning_inputs.py` | planning_pools、profiles/policies/venue_rules/costs 版本；workspace 唯一池、generation |
| T04 | `0022_agent_tasks.py` | agent_threads/runs/revisions/requests/events/evidence_epochs/artifacts、queue；幂等/seq/版本、owner/epoch/lease 与状态约束 |
| T05 | `0023_agent_attempts.py`、`0024_agent_attempt_hardening.py`、`0025_agent_attempt_shape_fix.py` | agent_steps/attempts、budget_authorizations/reservations；真实发送独立 attempt；0024 增加发送前失败 released 与 meter/state 形状，0025 修复次数 settled 的 NULL 三值逻辑缺口 |
| T06 | `0026_agent_interactions.py` | agent_interactions/feedback/messages；单 pending、请求键及消息水位 |
| T07 | `0027_agent_segments.py` | agent_segments、owner/epoch/checkpoint namespace；扩展现有 audit run_kind 检查为 interactive_planning |
| T08 | 无新增迁移 | 复用 `0022_agent_tasks` 的 `agent_evidence_epochs`（冻结 epoch）与 `agent_artifacts`（内部 `context_manifest`） |
| T13 | `0028_manual_plans.py` | manual_plans/checks/adoptions/commitments/execution_feedback/resolutions；active/unresolved 同池部分唯一索引 |

每个文件用短于 Alembic 版本列上限的 revision 字符串，串行接前一 head；执行时若其他任务已加迁移，先按真实 head 调整本计划编号，绝不改写旧迁移或另建分叉。迁移只扩表/约束，不搬走旧审计/报告、不修改真实资金；业务库迁移与部署需另行按正式发布流程操作。

新设置由 `shared/config.py` 定义：`interactive_agent_enabled=False`、`manual_planning_enabled=False`，后者要求前者；本机 MCP 端口由部署侧 `agent_internal_api_port=8000` 指定（测试可注入本次专属端口，host/path 固定，不接受客户端 URL）；模型档案从已授权供应商配置读取 requested model，但不改现有值；工具/MCP 目录来自代码登记。新增功能关闭时消费者及内部 MCP 不启动，能力接口明确关闭；现有旧页面、API 和报告契约保留。

## C10. 官方资料与本轮核对范围

- [MCP 2.3.0 官方包元数据](https://pypi.org/pypi/mcp/2.3.0/json)：版本、Python 与传递依赖输入；本轮只读核对，未安装。
- [官方 Python SDK v2.3.0 源码](https://github.com/modelcontextprotocol/python-sdk/tree/v2.3.0)：实际适配以该标签为准，不复制浮动 main 示例。
- [MCP Client transports](https://py.sdk.modelcontextprotocol.io/client/transports/)：使用受控 HTTP 客户端、单独限制 JSON/SSE 与重定向；SDK 的传输默认不能替代项目守卫。
- [MCP ASGI 嵌入](https://py.sdk.modelcontextprotocol.io/run/asgi/)：宿主需管理挂载服务的 lifespan。
- [DeepSeek Tool Calls](https://api-docs.deepseek.com/guides/tool_calls/)：原生工具消息格式及能力；当前配置模型仍需专项能力测试，不能仅凭示例模型名自动替换配置。
- [LangGraph Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)：checkpoint 与业务状态分别治理，不假定图持久化保证外部调用恰好一次。

这些是计划制定时的技术依据，锁定环境、MCP 网络、模型质量、市场规则与产品支持均须按主计划分别验证。
