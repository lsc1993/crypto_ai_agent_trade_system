# T13 修复版本 6c0b318 正式复审

**结论为 `changes_requested`，T14 暂缓。** X1–X4 的原反例均已得到修复。扩大到乱序平仓、占槽计划自身也有未知反馈，以及跨状态引用历史处理时，仍可复现下列问题。

审查分支为 `t13-manual-plans`，base 为 `e23528bd99bc99411968af616eef686b56b117fa`。上轮受审实现为 `3861e2c561384e373e5b1eefd8f5ff038ad84fe8`，本轮为 `6c0b318d149fe483a3a2ac66b3eafff1e19cedc5`。文档 tip `f5104d108be670c453c2f8ac7ffa61164a387eda` 与本轮实现之间只有文档差异。

## 给开发者的修复项

| 编号 | 触发条件与实际结果 | 验收条件 |
| --- | --- | --- |
| **Y1 · P1 · 早于待处理成交的平仓依据可清除全计划风险** | A 先上报一笔部分成交，再补报一笔完整成交。完整成交的退出时间早于部分成交的入场时间，但上报序号最新。通过正常仓储提交该完整反馈及已平仓、无挂单声明，A 的所有 active 风险行一起被结算，随后 C 可采纳。 | 对涉及多笔成交的 closed 校验，确认所引事实覆盖待结算的风险。此例中应保留较晚部分成交及全池阻断。补齐能够覆盖它的平仓依据后，再允许 C 采纳。[平仓校验](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L1631) · [批量结算](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L1615) |
| **Y2 · P2 · 占槽 B 新增未知反馈后可提前按未执行释放** | 历史计划 A 有尚未协调的真实部分成交，B 是当前占槽计划。B 首次按未执行释放返回 `plan_risk_unreconciled`。仅为 B 新增一次执行未知反馈，再提交相同事实声明即可释放 B。A 的 hold 仍为真，所以新计划采纳仍有单独门禁。 | 区分历史非占槽计划逐一澄清与释放当前占用槽。B 的自身未知反馈得到澄清时，只要 A 仍在阻断，就应保留对 B 未执行释放的约束；保留 A、D 两份历史未知可逐一澄清的路径。[未执行释放条件](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L781) |
| **Y3 · P2 · 跨终态回指旧 resolution 可使 C 采纳** | A 先依法承接，后用新反馈正式平仓。B 占槽期间 A 再有部分成交，B 自身平仓后 A 是剩余阻断。直接将 A 从平仓终态改回承接终态、引用之前真实存在的承接记录并清除 hold，数据库接受。A 的 active 风险行仍在；随后用当前资料和代次通过正常批准流程，C 达到可实施。 | 处理序号前进及覆盖当前风险的校验应适用于跨状态转换。该更新应回滚，风险行与占用标记保持一致，C 继续被拒。[同状态序号检查](../../../../backend/alembic/versions/0028_manual_plans.py#L591) · [跨终态分支](../../../../backend/alembic/versions/0028_manual_plans.py#L622) · [采纳门禁](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L1056) |
| **Y4 · P2 · 可用不存在的处理记录结算风险行** | 对两笔乱序部分成交执行承接，P2 本应因较晚成交被拒。直接给该笔风险行写入 `resolved_at` 和不存在的 `resolution_id`，数据库接受。仓储随后只遍历余下的较早成交，同一份 P2 获准承接，hold 被清空。 | 风险事实应绑定同计划、同工作台的真实反馈和真实序号，结算应绑定本计划正式处理。拒绝不存在或借用的处理，保护已结算事实；保留合法批量结算和重放。[迁移](../../../../backend/alembic/versions/0028_manual_plans.py#L395) · [ORM](../../../../backend/src/app/infrastructure/persistence/models/manual_plans.py#L330) · [active 行读取](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L1754) |
| **Y5 · P2 · 已正式澄清的旧未知反馈可重占空槽** | A 报告未知，随后正式确认未执行且无挂单，唯一一条风险事实已结算。没有任何新反馈时，直接引用原反馈及其真实序号，数据库仍允许 A 从 `released_unexecuted` 回到 `unresolved`。 | 重开须引用当前处理之后新增的待协调风险。覆盖“已澄清的旧未知被拒”和“真正的新未知仍可重开”两个方向。[重开序号条件](../../../../backend/alembic/versions/0028_manual_plans.py#L562) |
| **Y6 · P2 · SQL 聚焦套件依赖运行日期** | 夹具固定在 2026-11-20 12:00 UTC，协调器采纳使用数据库实时时刻。过了夹具有效期，原样执行六个文件得到 **51 passed / 46 failed**。单独读取一次本应成功的采纳，确认运行原因是 `plan_expired`，计划没有 adoption。 | SQL 夹具与采纳时钟使用一致的测试时间基准，保留专门的过期拒绝用例。原命令应在其他日期也能验证正反两条路径。[夹具时钟](../../../../backend/tests/trade_planning/planning_fixtures.py#L33) · [协调器传递数据库时刻](../../../../backend/src/app/infrastructure/persistence/agent_commit_coordinator.py#L569) |

Y1、Y2 使用正常仓储入口。Y3–Y5 使用临时 PostgreSQL 直接检验数据库承诺的转换和关联约束。Y3 的后续采纳、Y4 的后续承接均使用正常入口。Y6 是测试可复现性问题。

## 已关闭的原反例

- **X1**　两笔部分成交乱序上报后，P2 无法覆盖较晚入场，承接被拒。发布能覆盖两笔成交的 P3 后，两笔风险行关联同一个新 resolution，原先由 P1 处理的行仍保留原关联。
- **X2**　先澄清历史计划 A 时，另一历史计划 D 的 active 行及 hold 均保留，B 的未执行释放被拒。澄清 D 后可释放 B，新计划可采纳。Y2 的区别是占槽的 B 也有自身 hold。
- **X3**　更新现有占用时，错配序号和明确未执行的依据被拒。另独立确认 NULL 序号命中风险形状约束，真实的新部分成交仍能重开。Y5 使用的是已被正式处理的旧事实。
- **X4**　同状态回指较早 resolution 被拒，包括当前没有 hold 的两次平仓情形。独立检查确认后者由处理序号触发器拒绝。Y3 涉及跨终态转换。

## 验证范围

从 `backend/` 使用临时 PostgreSQL 17 和受限测试角色运行请求材料列出的六个聚焦文件。原样结果为 **51 passed / 46 failed**。为诊断时间依赖，在独立测试进程内将夹具的固定基准移到进程启动时刻之后七分钟，保持整轮测试使用同一组合成材料，六个文件得到 **97 passed**。后者覆盖全池 hold 采纳门禁、同池部分唯一索引、市价越界 blocked 持久化及不同报价绑定不同 plan_ref。此结果依赖调整过的夹具，仅用于定位 Y6。

另运行五个反例检查，分别确认 Y1–Y5，并运行三项独立正向或拒绝路径检查；均在对齐夹具时间后通过。另以未调整的夹具重读采纳失败原因，确认 Y6 的 `plan_expired`。开发侧记录为 `verified`，阶段 348 项和后端全量 1610 项未在本轮独立重跑。本次交付只新增本审查报告。
