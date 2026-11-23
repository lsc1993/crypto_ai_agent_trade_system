# T13 修复版本 343c89a 正式复审

**结论为 `changes_requested`，T14 暂缓。** FF1 的历史歧义反例、FF3 的两种 NULL 成员反例、合法 A/B 顺序及重放均通过。FF2 的跨组错挂原例仍能提交，open 风险与终态的一致性也取决于写入顺序。FF4 修复了不带引用的晚到未知；同一成交引用下的显式澄清仍被正常仓储拒绝。

分支 `t13-manual-plans`，base `e23528bd99bc99411968af616eef686b56b117fa`。比较上一轮实现 `299fb31af87c3aac885cf07923fd1a28304213f4` 与本轮实现 `343c89a9d185160b9e0e095271aa11bdb7da6566`。本轮实现到文档 tip `4285104a43d7522afa6c12c9bb38f577ebdf8472` 只有文档变化。

## 请开发者修复

### GG1 · P2 · 数据库读取的 JSON 字段与真实反馈不同，普通平仓仍可跨组结算

通过仓储依次记录 B 的部分成交、A 的完整成交。用直接数据库写入建立 closed 处理，以 A 为依据，把 B 列入 settled 集合，澄清、更正集合均为空。将 B 的 open 风险更新为由 A 结算，事务成功。另行测试直接插入已结算风险行，带不同引用的 A/B，以及均无引用但入场时刻不同的 A/B，两例也均成功。

反馈正文按 `by_alias=False` 存储；实测文档含 `trade_ref`。迁移两条触发分支读取 `tradeRef`、`entryAt`、`entryPrice`、`entryQuantity`。不存在的键在两侧都得到 SQL NULL，因此字段比较无法区分两笔成交。验收应使用仓储实际写出的 JSON，分别覆盖 INSERT、UPDATE，并与仓储身份规则一致：有引用按稳定引用识别，无引用按入场事实核对。[持久化序列化](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L409) · [仓储身份](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L1780) · [INSERT 判断](../../../../backend/alembic/versions/0028_manual_plans.py#L646) · [UPDATE 判断](../../../../backend/alembic/versions/0028_manual_plans.py#L760)

### GG2 · P2 · 先形成终态再插入 open 风险，可提交 hold=false 并放行下一计划

先通过正常仓储完整平仓。随后在隔离库的一个事务中追加同计划、同引用的迟到部分反馈及其 open 风险行，使用真实反馈序号并推进池代次，未更新占用。事务提交后，风险行存在且未结算，计划视图仍显示 hold=false；通过正常采纳入口可采纳下一计划。

本轮已能拒绝“先有 open 风险，再更新占用为无 hold 终态”的原例。反向写入时，风险表 INSERT 分支允许 open 行直接返回，占用更新触发器没有机会复核。验收应使两种顺序在事务提交时满足同一条件，并保留仓储在同一事务先插风险、再设置 hold 的合法流程。[风险行 INSERT](../../../../backend/alembic/versions/0028_manual_plans.py#L571) · [终态检查](../../../../backend/alembic/versions/0028_manual_plans.py#L956)

### GG3 · P2 · 已知成交被声明为未知澄清时，可跳过序号校验且没有审计关联

A 的完整反馈先保存，随后 B 上报已执行、部分退出。直接写一条以 A 为依据的 closed 处理，把 B 同时列入 settled 和 clarified 集合，省略澄清关联行。数据库接受 B 的风险结算、终态解除 hold 及池代次推进；查不到 B 的澄清关联，正常采纳入口仍可放行下一计划。此例的 B 比 A 的依据更新，即使两个引用比较失效，普通序号校验也应拒绝。

处理数组里的成员资格即触发序号与身份豁免，反馈性质检查仅在插入关联行时执行。验收应保证每笔使用豁免的风险确实满足对应澄清或更正条件，且同一处理留下匹配的不可变关联；缺失关联或已知成交冒作未知的事务应回滚。[序号与身份豁免](../../../../backend/alembic/versions/0028_manual_plans.py#L730) · [关联性质检查](../../../../backend/alembic/versions/0028_manual_plans.py#L852)

### GG4 · P2 · 带同一 trade_ref 的晚到未知已显式澄清，正常入口仍拒绝原完整依据

A 先报部分成交、再报完整成交，之后收到一条 executed=null、无入退出场时间的未知反馈。将未知反馈 UUID 明确放入当前请求的 clarified 集合。不填未知反馈的引用时，仓储允许平仓、写入 clarified 关联，原请求也能重放。仅将这条未知反馈的引用填为 A，仓储即返回 `plan_closed_feedback_incomplete`。后续同引用扫描在验证澄清声明之前已拒绝旧完整依据。

验收应允许符合条件且已由当前请求显式澄清的同引用未知完成协调；缺少澄清声明、或后续事实为普通已知部分成交时，旧依据仍应失效。[后续同组反馈判断](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L1877) · [未知澄清资格](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L1740)

## 已验证的修复与对照

- FF1：同参数混合引用的旧无引用依据在 A 结算前后均被拒绝。第二次拒绝后 B 的风险行仍 open，池代次未变。[历史候选判断](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L1961)
- FF2：对已存在的 open 风险，尝试清除 hold 并转终态会回滚。普通结算仍拒绝较旧的依据序号、未声明的风险，以及仅含 NULL 的 settled 集合。
- FF3：分别测试 clarified 与 corrected。只含 NULL 的对应声明均无法授权目标 UUID 的关联，事务回滚，风险行保持 open。正常声明与不可变关联的对照通过。
- A 先平、B 先平两种顺序均成功；每次的 settled 集合只含本组风险，第一笔保留 hold，末笔清除 hold。全部结算后重放两个原请求，各自得到首次回执。改变原请求的更正集合会被拒绝。

送审材料第 6 节 FF2 的数据库跨组结论需修正；第 7 节仍写跨组累加，第 9 节仍列 AA1–AA5。请同步为当前结算规则与本轮验证范围。[送审材料](T13-rereview-request-343c89a.md)

## 独立验证

在 `backend/` 使用临时 PostgreSQL 17、受限角色和逐例迁移的隔离 schema 运行。17 项独立补测中，6 项以实测异常为断言，11 项核对修复及正常路径。GG1–GG3 检查数据库直接写入的约束，GG4 使用正常仓储入口。开发侧阶段回归 380 项、全后端 1642 项未在本轮独立重跑。

送审材料列出的六个聚焦文件独立运行结果为 **129 passed，0 failed，0 errors，0 skipped**。本轮仅新增此审查报告。
