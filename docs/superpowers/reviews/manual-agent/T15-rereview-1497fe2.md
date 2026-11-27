# T15 R4 正式复审

**结论为 `changes_requested`。T15 不放行，T16 继续暂停。** 已核对分支 `t15-frontend-workbench`、实现 `1497fe2`、tree `80bd9028a8e0d77d76380ad0c43baff4a37d9414`。代码范围 `2ba04e8..1497fe2` 为 5 文件、+391/−60；至 `c6a1078` 的后续 13 文件均为文档。开发自测状态保留为 `verified`。

## 剩余发现

| 编号 | 位置与实际影响 | 复审条件 |
| --- | --- | --- |
| R4-1 · P1 | **池代次已可读，当前资料／政策 GET 仍阻断恢复。** `backend/src/app/infrastructure/persistence/planning_input_repository.py:374`、`:397` 捕获 ValueError；PlanningLegacySnapshotError 和 PlanningIntegrityError 都继承它。用旧实现分别生成负零和旧上界政策，调用实际服务和仓储，两次均先得到 generation=2、refs=None，随后 get_current_policy 把行读取器的 planning_legacy_snapshot 包装为 planning_input_unavailable。现有 HTTP 映射为 503，页面只将前一种错误识别为可重新录入，因而禁用保存。profile GET 有相同的异常捕获逻辑。 | 保留领域错误经过仓储与路由时的身份。用真实错误映射分别验证旧 profile、旧 policy 的完整编辑基线可读，新版本可写，损坏记录仍阻断。只验证池返回或直接调用行读取器均无法覆盖这个断点。 |
| R4-2 · P2 | **无关契约错误仍可被归类为旧十进制。** `planning_input_repository.py:844` 扫描任意字符串，`:873` 仅校验部分字段，规则分支直接返回 true。实测用当前模型合法生成 source 为文本 `"-0"` 的规则，所有金融字段均正常。仅在 ref 加入当前和旧模型都禁止的额外字段，保留原摘要及所有行索引，读取器返回 planning_legacy_snapshot。对真实旧政策的 ref 加入同样的额外字段也得到相同结果。摘要不包含 ref 本身，故两个反例都无需更改行指纹。 | 完整校验 ref、快照字段与业务约束，仅在已声明的 DecimalText 字段采用历史语义。以有合法旧数值但同时存在其他契约错误的快照，以及仅文本看似负零的规则作拒绝回归。 |
| R4-3 · P2 | **遇到旧政策后，视图提前返回，掩盖独立的成本引用错误。** `planning_input_repository.py:480` 在整段组合读取外捕获 legacy。实测让正常 profile 的 costs_ref 指向缺失成本行。当前政策为普通零时，成本查询执行一次并返回 planning_integrity_violation；换成等值的合法旧负零政策后，成本查询执行零次，得到同一池代次和空 refs。这里没有发放可用 refs，但原应阻断编辑的完整性问题变得与纯历史恢复无法区分。 | 在同一事务中保留已确认的 legacy 状态，继续验证可独立核对的行、索引和引用。用合法旧政策分别搭配正常成本、缺失成本及错误指纹，断言只有纯 legacy 组合可进入恢复。 |

## 上轮处置

- **R3-1 的池读取子项通过，端到端恢复仍开放。** get_pool_and_refs 只调用一次 resolve_current_view，仓储在同一事务中取池及相关行。该结论指一次视图读取，底层会执行多条 SQL。纯 legacy 返回实际代次和空 refs，完整读取 resolve_current 显式抛出 legacy。R4-1 发生在页面下一步读取 profile/policy；R4-3 涉及同时存在另一处完整性错误的情况。
- **R3-2 部分关闭。** 版本 UUID、行摘要和原文摘要均先核对；进入恢复分支前还比较相应的池、代次、时间或产品索引。此前仅替换版本 ID、错配政策代次的反例已被拒绝。无关契约错误的反例见 R4-2。
- **R3-3 关闭。** profile、policy、cost、rules 四个行读取器均先执行 _verify_raw_snapshot，再调用模型解析器。保留原指纹将当前 `"0"` 改为 `"-0"` 会得到完整性错误；真实旧负零及旧上界可在行读取层识别。此前关闭的规划稳定基线与知识文档归档结论保留。

## 独立验证

- 仓库根目录执行 `uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-r4-formal-frontend.json`，退出码 0，前端 full 的 8 项检查全部通过。
- 在 `backend/` 使用主工作区已安装依赖的解释器，PYTHONPATH 指向受审源码，复跑复审请求列出的 9 个 pytest 文件，**117 passed**。
- 另用 `b8000f5` 的 DecimalText 与真实领域模型生成两份政策（负零及旧上界），用 R4 的服务、SQL 仓储方法与合成行验证返回值和异常原因。对规则及政策额外 ref 字段、缺失关联成本分别执行独立反例。SQL 会话使用替身，未访问业务库。
- 环境未配置 TEST_DATABASE_URL。本轮未执行后端 full、真实 PostgreSQL、浏览器或 HTTP 联验；503 为实测仓储错误经现有 HTTP 状态映射的结果。
