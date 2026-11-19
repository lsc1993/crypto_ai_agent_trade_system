# T13 修复版本 b3104ca 正式复审

**结论为 `changes_requested`，T14 暂缓。** 本轮独立复审确认 R2、R5、R6 已关闭。R1 的越界阻断、R3 的即时阻断以及 R4 的后续版本保护均已生效，仍有两项 P1 和一项 P2。

分支为 `t13-manual-plans`，base 为 `e23528bd99bc99411968af616eef686b56b117fa`。本轮核对 `a4f04d4b3fa7f575c5c54c744fcf312cd14b39fb..b3104ca55eb3d504dc5669754a4cdcf5799d177a`。工作区 HEAD 为文档提交 `59a4fc987183d65e3977e19ec99d99339a1df0bb`，与受审实现之间只有文档差异。开发自测记录为 `verified`。

## 仍需修复

**S1 · P1 · R3：处理 B 的占用会一并解除 A 的风险阻断。** A 以未执行释放，B 采纳。随后 A 报告入场 1、退出 0.4，系统保存反馈并将 B 置为 unresolved，A 仍为 released_unexecuted。此时用户可以如实声明 B 未执行且无挂单并释放 B。该事务只检查 B，自此同池没有占用。本次通过正常采纳流程验证了第三份计划 C 可以达到 ready_for_manual_execution，全程没有为 A 补充平仓或承接依据。应让池的阻断可追溯到造成风险的 A；处理 B 后仍须保留 A 的阻断，直到 A 的风险有可审计的处理依据。复审须覆盖“B 已正确处理、A 仍未处理”以及两者均处理后的恢复路径。[迟到反馈处理](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L522) · [占用释放](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L761)

**S2 · P1 · R4：首版允许人工清单的止损与已验证计划不一致。** 同一 plan_id 的后续 stage 已拒绝变更止损，但首次 stage 没有上一版可比较，内容校验也未核对止损。用有效 fence 直接调用仓储，提交止损 95、全部检查通过的计划，将随附清单止损改为 1，再走正常用户批准和采纳流程。最终读取结果同时包含计划止损 95、清单止损 1 和 ready_for_manual_execution。该反例涉及仓储入口，正常 build 构造器会生成一致的清单。应在第一次落库时核对入场、止损、目标及必要操作步骤与确定性结果的一致性，后续版本再验证不可变性。[版本比较](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L180) · [内容校验](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L1086)

**S3 · P2 · R1：blocked 已写入，失败证据仍指向原报价。** 对报价和上界均为 100 的计划，以不同报价引用分别在 101、102 重验，上界保持 100。两次均被正确阻断，但新增检查的 material_hash 和清单指纹仍是原报价 100 的指纹，与两份新请求的 T12 核验指纹均不相符。在相同服务端评估时刻，两份不同证据甚至返回同一 plan_ref。原因是合并函数从旧检查复制材料指纹，只改写状态、原因及时间。保留原采纳参数是合理的，失败核验需要绑定其实际使用的报价证据。复审应验证冻结的计划语义保持稳定，而不同报价证据在核验版本中可区分。[失败检查合并](../../../../backend/src/app/trade_planning/service.py#L318) · [T12 核验指纹字段](../../../../backend/src/app/trade_planning/contracts.py#L341)

## R1–R6 逐项判定

| 项目 | 复审结果 |
| --- | --- |
| R1 | 固定上界 100、报价 100→101 的原例已写入最新 blocked 核验，保留原数量，历史 ref 为 expired。证据归属仍有 S3。 |
| R2 | 已关闭。池锁内分配每计划 sequence，平仓处理在同一池锁内核对最新反馈 ID。先完整、后部分的场景拒绝用旧完整记录释放。 |
| R3 | 空槽时可以重占，已有 B 时会阻断 B 并记录 A 的反馈。继续合法处理 B 后可重现 S1。 |
| R4 | 同一计划已有版本后，止损及其他操作参数受完整清单比对保护。首次 stage 仍有 S2。 |
| R5 | 已关闭。终态 INSERT 要求非空 resolution_kind。NULL kind 的直接插入和填入合法 kind 但借用其他计划处理记录的更新均被数据库拒绝。 |
| R6 | 已关闭。核对范围内的状态、处理类型、CHECK、sequence 唯一性和复合外键与迁移一致。实际插入 A 的平仓处理、引用 B 的反馈时，PostgreSQL 明确返回 fk_manual_plan_resolutions_feedback 约束错误。迁移另保留单列 resolution_id 外键，其引用存在性已由终态形状和复合外键覆盖。 |

## 验证范围

在 `D:/project_git/t13/backend` 使用隔离 PostgreSQL 17 和受限测试角色，通过只读身份预检后运行复审包列出的六个 pytest 文件。结果为 **73 passed，0 skipped**。

另用相同迁移夹具运行四项独立数据库验证：S1 跨计划释放后采纳 C、S2 首版清单不一致后完成采纳、S3 不同失败报价的核验指纹，以及 R6 反馈归属外键。前三项断言确认错误行为可复现，第四项确认数据库按预期拒绝跨计划反馈依据。

本轮未独立重跑后端 full、前端或生产装配。请求包中的 1586 passed 为开发自测结果。审查只新增本报告，未修改实现、迁移或状态索引。
