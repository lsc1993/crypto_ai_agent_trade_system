# T13 修复版本复审

**正式结论为 `changes_requested`。** 分支 `t13-manual-plans`，base `e23528bd99bc99411968af616eef686b56b117fa`，首轮受审 `e7092f218d5b65dd76fddcafc2c1aa249d8265df`，本轮受审 `a4f04d4b3fa7f575c5c54c744fcf312cd14b39fb`，文档 `acd0977a7e9ac79816244f4b91b794e3dfae4ce9`。两个 tip 之间只有文档差异。开发自测记录为 `verified`，本轮暂缓 T14。

## 需修复的发现

表中行号对应受审实现。R1–R5 均通过 PostgreSQL 17 的迁移、仓储和合成计划夹具复现；R6 为迁移与 ORM 元数据静态对照。

| 编号 | 位置 | 反例、影响与复审条件 |
| --- | --- | --- |
| R1 · P1 · F6 | `backend/src/app/trade_planning/service.py:175`、`:222`；`backend/src/app/infrastructure/persistence/manual_plan_repository.py:1108` | 原已采纳市价计划的报价和最大不利价均为 100。固定上界 100，只将报价改为 101。T12 将数量从 1.9 阻断为零，重验将新清单与旧计划配对后抛出 `manual_plan_integrity_violation`。实测最新版本仍是旧 ref，状态仍为 `ready_for_manual_execution`。新增测试只覆盖上界本身改值。复审需要在原始输入上看到新 blocked 版本，旧引用 expired，原计划数量保留供审计。 |
| R2 · P1 · closed_after_execution | `backend/src/app/infrastructure/persistence/manual_plan_repository.py:1430` | 先记录完整平仓反馈，再记录同计划、退出量只有 0.4 的部分成交反馈，后者回执保留风险。用当前池代次和第一份反馈 ID 仍可办理平仓释放。校验验证所引反馈自身完整，却未协调之后的相反记录。应覆盖旧平仓反馈后又有部分或未知反馈的顺序，并要求处理依据明确覆盖待协调风险。 |
| R3 · P1 · F5 | `backend/src/app/infrastructure/persistence/manual_plan_repository.py:474`、`:485` | 已平仓释放的计划再次收到部分退出反馈，仓储成功返回 `remaining_risk_retained=true`，占用仍为 `resolved_after_execution`，随后同池新计划成功采纳。另一条路径也已复现：A 以未执行释放，B 已采纳，A 收到迟到成交反馈时仓储返回冲突，B 重读仍可实施。前者给出失真的风险回执，后者未使有冲突的实施资格失效。复审须覆盖空槽和已占槽，使矛盾可审计，并在明确协调前阻断该池新的手动实施。 |
| R4 · P1 · F8 关联的清单完整性 | `backend/src/app/infrastructure/persistence/manual_plan_repository.py:174`、`:1091` | 原数量篡改已被 plan 正文比较拦截。但持有合法 fence 的仓储调用者可保持正文、全部 PASS 检查和采纳不变，只将人工清单的止损从 95 改为 1 并追加版本。实测重读最新版本仍为可实施，计划和实际向人展示的清单给出不同止损。触发入口是仓储 stage。重验应保留已审操作参数，核对清单中的入场、止损、目标及可执行步骤与冻结计划一致。 |
| R5 · P2 · F11 | `backend/alembic/versions/0028_manual_plans.py:211`、`:459` | 直接 INSERT 计划 B 的终态占用，填入计划 A 的合法 resolution_id、非空 resolved_at 和 NULL resolution_kind。实测提交成功。终态 CHECK 的类型比较结果为 UNKNOWN，复合外键遇到 NULL 跳过，单列外键仅验证 ID 存在。UPDATE 触发器不能保护 INSERT。应明确要求终态 kind 非空，并保留直接 INSERT 以及 kind 已填但归属错误的独立回归。 |
| R6 · P2 · F11 / 关闭状态 | `backend/src/app/infrastructure/persistence/models/manual_plans.py:26`、`:295` | ORM 的状态及类型枚举仍缺 `resolved_after_execution` 和 `closed_after_execution`，resolution shape 也只允许原两类。按迁移建立的库可以办理平仓，按 ORM 元数据定义的表会拒绝同一合法记录。需逐项对齐两套 CHECK，并验证执行反馈依据与所属计划的关联。当前服务检查反馈归属，迁移中的 feedback 外键仅绑定 ID。 |

## 首轮发现逐项结论

| 首轮项 | 复审结果 |
| --- | --- |
| F1 | 已关闭。批准材料要求包含同一版本 ID 和 SHA 的 ArtifactRef。同语义哈希替换成新版会被拒绝。 |
| F2 | 采纳原子性已关闭。缺审计前缀会在采纳前结束。另在审计预检成功后注入终态审计失败，验证真实事务回滚，采纳及占用均不存在，交互保持 answered，事件流没有 interaction.applied。 |
| F3 | 已关闭。采纳时在池锁内核对当前 profile、policy、规则和 profile 关联成本的精确引用，旧政策配上新池代次被拒绝。 |
| F4 | 已关闭。读取历史核验版本返回 expired，当前实施资格取决于最新版本。R1 涉及新核验写入失败。 |
| F5 | 空槽下从 released_unexecuted 重占为 unresolved 已通过。其他终态和已占槽的矛盾反馈见 R3。 |
| F6 | 改变最大不利价时可以持久化 blocked。首轮固定上界、报价越界的反例仍成立，见 R1。 |
| F7 | 已关闭。计划从冻结规则取得合约乘数并纳入语义哈希，反馈仓储将该乘数传给净收益函数。 |
| F8 | 首轮改变 plan 正文的反例已关闭。最新核验的人工清单仍可与已审参数分离，见 R4。 |
| F9 | 首轮锁前状态回传问题已关闭。build 和 revalidate 在 stage 后重读指定 ref，从返回视图构造状态及模型投影。 |
| F10 | 首轮问题已关闭。反馈及处理在池锁内复查请求键，再做代次校验，业务时钟也在锁后采样。两类并发同请求回放测试均通过。 |
| F11 | 已实现复合外键，并在读取与采纳前比对检查行数、名称及各字段。部分唯一索引仍涵盖 active/unresolved。终态 INSERT 和 ORM 仍有 R5、R6。 |
| 完整平仓 | 本计划完整反馈加三项人工确认可释放，直接引用部分成交反馈会被拒绝。反馈记录先后矛盾及释放后出现开放风险仍有 R2、R3。 |

另有一处 coordinator 行为变化值得保留回归。等待输入或批准的分支在 `agent_commit_coordinator.py:734` 对缺失审计前缀抛异常，该分支没有完成/降级分支的前缀预检。首轮实现会写失败终态。此项为静态观察，未纳入上述阻断项。

## 独立验证

在 `D:/project_git/t13/backend` 使用独立 PostgreSQL 17、受限测试角色和只读身份预检，运行复审请求列出的六个 pytest 文件，**66 passed，0 skipped**。另跑五项临时数据库反例，覆盖 R1–R5，其中 R2 与 R3 的平仓路径共用一个连续场景，另一项单独覆盖池已有占用。五项均观察到上述错误行为。另有一项注入审计失败的真实数据库事务测试通过。

本次未独立重跑后端 full、前端或生产装配。只新增复审报告，未修改实现、迁移或项目状态索引。
