# T13 首轮正式审查

**结论为 `changes_requested`，T14 暂缓。** 分支 `t13-manual-plans`，base `e23528bd99bc99411968af616eef686b56b117fa`，受审实现 `e7092f218d5b65dd76fddcafc2c1aa249d8265df`，审查请求及文档 `18a5251442de78cb73f10627d9e9f0e7cdc0b380`。开发自测记录为 `verified`。以下位置相对仓库根目录，行号对应受审实现。

## PostgreSQL 已复现的发现

| 编号 | 位置 | 触发、影响与复审条件 |
| --- | --- | --- |
| F1 · P1 | `backend/src/app/infrastructure/persistence/manual_plan_repository.py:771` | 用户批准 v1 后追加同语义哈希的 v2，把提案的引用换成 v2。现有校验确认 v2 最新、批准哈希相符，却没有核对交互冻结的 `material_refs`。实测任务完成且采纳行指向 v2。应核对用户看到的完整计划引用，包括版本 ID 和文档 SHA，并覆盖“提交旧引用”和“替换成新引用”两个方向。 |
| F2 · P1 | `backend/src/app/infrastructure/persistence/agent_commit_coordinator.py:557`、`:618` | 恢复已批准的片段后缺少该片段的审计前缀。coordinator 先应用批准，再走正常返回的失败终态分支。实测同一次提交留下 failed 任务、active 占用和 ready_for_manual_execution 视图。应保证终态审计失败时，失败事实可以落库，采纳、占用和 interaction.applied 事件均不能落库。 |
| F3 · P1 | `backend/src/app/infrastructure/persistence/manual_plan_repository.py:1084`、`:1088` | 创建把 max_quantity 降到 0.1 的新政策后，将旧政策引用与当前池代次 2 组合，使用现有 stage 和正常批准、采纳路径。实测计划数量 1.9 仍可实施。逐个检查历史引用存在且不晚于当前代次，不能证明这组引用是该代次的有效组合。应在推进到可实施前核对同池当前有效资料、政策、成本和规则的精确引用。需保留各资料发布代次可以不同的合法场景。 |
| F4 · P1 | `backend/src/app/infrastructure/persistence/manual_plan_repository.py:329` | 已采纳 v1 的检查仍在有效期内。限价计划重验取得已过期报价，v2 正确变为 blocked。此时通过 read_version 读取 v1，服务器仍返回 ready_for_manual_execution。旧引用可以用于复核历史，但向用户展示的当前实施资格必须反映最新核验的阻断。 |
| F5 · P1 | `backend/src/app/infrastructure/persistence/manual_plan_repository.py:455` | 用户声明未执行且无挂单、释放占用后，迟到反馈报告已入场且退出未知。实测回执显示 remaining_risk_retained=true，实际占用仍是 released_unexecuted，唯一槽可供另一个计划采纳。需要显式处理相矛盾的声明，在风险得到协调前阻断后续采纳，并覆盖已有另一份 active 计划的场景。 |

## 领域函数、仓储校验与并发路径

| 编号 | 位置 | 触发、影响与复审条件 |
| --- | --- | --- |
| F6 · P1 | `backend/src/app/trade_planning/service.py:219`、`backend/src/app/infrastructure/persistence/manual_plan_repository.py:958` | 市价计划原报价及最大不利价均为 100，数量 1.9。新报价升至 101，上界仍为 100。T12 正确阻断并生成数量为零的清单，重验却将其与旧计划配对，仓储校验抛出 manual_plan_integrity_violation。失败核验没有成为最新版本，旧通过检查在剩余有效期内仍可能显示可实施。应单独保存本次失败事实及其原因，同时保留原计划参数。已用 T12 及真实仓储内容校验函数复现。 |
| F7 · P2 | `backend/src/app/trade_planning/feedback.py:159`、`backend/src/app/infrastructure/persistence/manual_plan_repository.py:429` | 可通过规划检查的合约数量单位支持非 1 乘数。19 张、乘数 0.1、入场 100、退出 110、显式零费用时，反馈函数给出 190，按冻结规则应为 19。应绑定原计划的数量单位与合约乘数，覆盖多空、非 1 乘数及缺费。已用合成规则和实际净收益函数复现。 |
| F8 · P1 | `backend/src/app/infrastructure/persistence/manual_plan_repository.py:169`、`:965` | 已有 plan_id 再次 stage 时仅核对行身份和语义哈希。保持语义哈希、原通过检查和其余金额不变，把计划及清单数量从 1.9 同改为 2.9，真实模型与仓储内容、行身份校验均通过。采纳按 plan_id 加载，最新版可继承旧批准。触发需持有有效 fence 并直接调用仓储。应冻结同一 plan_id 的完整计划正文，重验只追加核验内容。 |
| F9 · P2 | `backend/src/app/trade_planning/service.py:174`、`:220` | 重验先读取采纳、占用、代次和时钟，在获取报价、计算和暂存后仍以这些旧值组装返回结果。若读取后、暂存前另一事务提交未知执行反馈，stage 允许保存旧代次的历史检查，服务可返回 ready_for_manual_execution，此时同一计划重读已为 expired。应从暂存后的一致视图生成当前状态及模型投影。此项按事务顺序静态核对。 |
| F10 · P2 | `backend/src/app/infrastructure/persistence/manual_plan_repository.py:363`、`:408`、`:527`、`:566` | 反馈和占用处理都在锁池前查询请求键。相同请求同时进入时，两者都可能查无回执，等待者拿到池锁后直接因代次已推进而报冲突。同内容并发重试应取得首次回执，异内容重用才返回请求键冲突。占用处理还在锁前采样 now，等待跨过有效期或 UTC 日界时会用旧时钟放行承接资料。应在锁内重检请求键并采样业务时间。此项按事务顺序静态核对。 |

## 迁移、反馈及信息边界

- 0028 与 ORM 均以 pool_id 上的部分唯一索引限制 active/unresolved。既有并发采纳、唯一索引、历史不可更新和终态不可重开的 SQL 用例本次通过。仍有两处持久化声明需要收紧或修正文档。
  - **F11 · P2**，`backend/alembic/versions/0028_manual_plans.py:399`。终态更新只要求 resolution_id 和 resolved_at 非空。普通外键只证明处理记录存在，没有保证该记录属于本占用、计划且处理类型匹配终态。数据库写入者可以引用另一占用的处理记录释放当前槽。INSERT 也不经过更新触发器，表级 shape 允许直接插入已解决且 resolution_id 为空的行。应同时验证初始状态及处理依据的归属和类型，并以直接 SQL 覆盖。
  - 审查请求称检查行与文档双重核对。实际 `manual_plan_repository.py:203` 写入检查行，读取和采纳均只解析版本 JSON。数据库中额外或缺少检查行不会触发所述拒绝。应明确权威数据源，或补上逐项核对和不一致测试。
- 当前正常路径中，未知执行、退出少于入场、缺少费用均不生成净收益。未知和部分成交保持 unresolved。尚有产品契约缺口：已完整平仓且实际持仓、挂单都为零时，占用仍为 unresolved，用户既无法如实声明未执行，也无法提供覆盖原计划名义额的非零持仓。应定义可审计的人工处理条件。
- 本次核对的模型投影只组装标识、产品、方向、状态、检查原因及到期时间；新增 interaction.applied 事件只写交互 ID 和修订号。未发现这两处向模型或事件复制财务值。PlanningResult 本身含完整财务正文，T14 接线仍须只传 model_projection。

## 验证范围

在 `D:/project_git/t13/backend` 执行。原有 `test_readiness.py`、`test_feedback.py`、`test_planning_service.py` 共 **29 passed**。用独立 PostgreSQL 17、受限测试角色通过只读预检后，原有 `test_manual_plan_commitments.py`、`test_manual_plan_revalidation.py` 共 **21 passed**。另用临时断言和相同迁移夹具确认 F1–F5 均可复现。5 个反例的断言检查的是当前错误行为，不能计为验收通过。临时数据库已回收。

本次独立审查未重跑后端 full、前端或生产装配。审查请求中的 1563 passed 属于开发自测。未修改实现、迁移及项目状态索引。
