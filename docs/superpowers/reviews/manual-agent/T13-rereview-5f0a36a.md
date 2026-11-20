# T13 修复版本 5f0a36a 正式复审

**结论为 `changes_requested`，T14 暂缓。** 全池查询已能找到多份历史计划的风险标记，普通完整反馈也会保留标记。但新计划的采纳入口仍可在池内存在未协调风险时放行。首版清单、异常分支和市价 blocked 证据的本轮复核通过。

分支为 `t13-manual-plans`，base 为 `e23528bd99bc99411968af616eef686b56b117fa`，上轮受审为 `0decefe83f502f5a4b899cf4fff1038de81ee5d9`，本轮受审为 `5f0a36aaae47a390f1306266ff257ef5c35a59e3`。审查材料为 `3fe4e53c62d0995990eae699102c0bef229fc7c7`，其与受审实现间的差异均为文档。开发自测记录为 `verified`。

## 需修复的发现

**V1 · P1 · 采纳未检查池内仍为真的 risk_hold。** A 已按未执行释放，B 占槽时，A 报告部分成交，A 的 risk_hold 置为真，B 变为 unresolved。B 随后报告自己的完整平仓并正式办理 closed。此时允许 B 完成自身协调是合理的，但新计划采纳只查 active/unresolved，遗漏已释放的 A。实测 C 成功获批并显示 ready_for_manual_execution，采纳前后 A 的 risk_hold 均为真。应保留 B 的合法协调路径，同时在 C 的准入事务中检查全池未协调风险。复审应证明 A 正式协调前后 C 分别被拒绝和放行。[处理分支](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L745) · [采纳判定](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L1000)

**V2 · P2 · 合法的新平仓依据触发同状态更新拒绝。** A 已平仓，B 占槽时 A 又报告部分执行，A 保持 resolved_after_execution 并带上 risk_hold。A 随后提交新的完整反馈及人工平仓确认。仓储需要写入新的 resolution_id 并清除 hold，但触发器对该同状态转换要求旧依据不变、hold 为真。实测返回 ManualPlanStorageError，事务回滚，A 的风险仍无法按这份新依据关闭。应分别验证重复使用旧依据和使用覆盖迟到风险的新依据。[触发器](../../../../backend/alembic/versions/0028_manual_plans.py#L437) · [处理写入](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L825)

**V3 · P2 · 已承接后的迟到反馈无法记账。** A 部分成交后用有效 profile 办理 carried，再报告一份部分成交。记录方法对所有剩余风险设置 risk_hold，触发器拒绝修改 resolved_to_declaration 行。实测反馈写入返回 ManualPlanStorageError，重读只有第一份反馈。应能保存迟到事实，并明确它与既有承接资料之间的关系；无需重开已承接的占用来保存反馈。[反馈写入](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L565) · [终态保护](../../../../backend/alembic/versions/0028_manual_plans.py#L463)

**V4 · P2 · 由未知澄清为确实未执行的计划无法正式释放。** 单池仅有 A。先报告执行未知，核对交易所后补报未执行，再以当前代次明确确认未执行、无挂单且已核对交易所。因为本计划自己的 risk_hold 仍为真，正式处理返回 plan_risk_unreconciled。用户没有成交依据可以办理 closed，也没有仓位或挂单可以办理 carried。应区分“已知部分执行”与“先前未知、现在明确核实未执行”，在保留前者保护的同时，为后者提供可审计的恢复路径。[反馈标记](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L565) · [未执行处理](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L745)

**V5 · P2 · 数据库重开检查接受调用者自行填入的风险标记。** 在空槽中，一份已按未执行释放的计划没有任何执行反馈。直接 SQL 更新为 unresolved，同时清空处理字段并设置 risk_hold=true，即可成功重占。相同条件下更新为 active 被拒绝。现有回归使用 risk_hold=false，覆盖了字段形状，却未验证风险依据的存在。若终态重开需要迟到事实，数据库应能将这一转换绑定到本计划的新反馈。业务写入路径与直接 SQL 的权限边界应在契约中保持一致。[重开触发器](../../../../backend/alembic/versions/0028_manual_plans.py#L447)

**V6 · P2 · 承接额度累计受默认 Decimal 精度影响。** 两份通过全部必需检查的计划各占 100000000000，最新资料声明的占用为 199999999999.999999999999999999，比两者之和少一个最小小数单位。数据库回读的资料金额正确，但用默认 Decimal 上下文将其与零相加时发生舍入，第二份计划仍成功办理 carried。应在足以覆盖契约位数和累计规模的精度下完成求和及比较。复审应同时检验额度刚好等于总额和少 0.000000000000000001 两侧。[声明金额求和](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L1662) · [累计比较](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L1687)

## 已验证的修复

- **U1、U2 的原始反例。** 处理 B 的未执行释放时会检查全池所有 risk_hold；历史 A 的风险在追加普通完整反馈后仍保留。只有在其他准入入口也消费该标记，全池阻断才成立，见 V1。
- **U3 的逐一承接。** 两份计划名义额各为 190，同一份资料声明 380 时可依次承接两份计划，两个标记分别清除，随后 B 可以正常办理未执行释放。仓储按同一 profile 版本查询历史处理记录累计使用量。
- **U4 已关闭。** 首版校验与清单构造使用同一组按市价/限价选择的标准步骤及异常分支。独立构造十个变体，包括删减步骤、降级 required、改变步骤顺序、删减异常分支和篡改 requires_user_action，全部被仓储内容校验拒绝。
- **U5 的重复依据已被拦截。** 新请求键重复引用同一平仓反馈不能再推进代次。重复依据和迟到风险后的新依据仍应产生不同结果，见 V2。
- **唯一占用与市价核验。** 部分唯一索引仍约束 active/unresolved，V1 从始至终未出现两个占用槽。另在同一时刻重验四组报价：固定上界 100、报价分别为 101 和 102，以及报价和上界分别同时改为 99 和 99.5。四次均返回 blocked、保留原计划、检查与清单指纹均匹配本次请求，四个版本 ID 互异。

元数据核对另见一个默认值差异。0028 给 risk_hold 设置数据库默认 false；ORM 只声明客户端 default=False。使用 ORM 元数据建表后，绕过 ORM 直接 INSERT 的调用者必须显式提供该列。[迁移](../../../../backend/alembic/versions/0028_manual_plans.py#L203) · [ORM](../../../../backend/src/app/infrastructure/persistence/models/manual_plans.py#L235)

## 独立验证

在 `D:/project_git/t13/backend` 使用隔离 PostgreSQL 17、受限测试角色和只读身份预检，重跑请求包的六个 pytest 文件，**82 passed，0 skipped**。另执行八项数据库验证，六项复现 V1–V6，两项验证额度恰好足够的逐一承接和四组报价证据绑定。十个畸形清单变体另通过仓储内容校验函数验证。

本轮未独立重跑后端 full、前端或生产装配。1595 passed 为开发自测记录。工作区仅新增本报告，未修改实现、迁移或项目状态索引。
