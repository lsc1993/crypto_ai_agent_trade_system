# T15 R10 正式复审

**结论为 `changes_requested`。R9-1 关闭，R9-2 的成本分支和政策缺字段反例已修复，政策规范正文指纹仍有 1 项 P2。T15 不放行，T16 继续暂停。**

受审分支为 `t15-frontend-workbench`。实现 tip 为 `4d904dcfd58a5d749a8f78bf2e551e1a19b49141`，tree 为 `5df05da9548c370295d5ee00711588791c36b745`。范围 `1defb13..4d904dc` 共 2 文件、+150/−1。至 `ba72efb` 的后续变更均为文档。

## R10-1 · P2 · 政策指纹保留了非规范 JSON 类型

`backend/src/app/infrastructure/persistence/planning_input_repository.py` 的 `_canonical_policy_hash`（第 1125 行）将布尔开关和池代次从原文直接复制到待哈希正文。历史模型会先将可转换的输入序列化为 JSON 布尔值或整数，再验证 ref。后续的草稿构造虽然执行类型转换，却使用新摘要封存。原始摘要、行摘要与 ref 完全相符时，R10 因此可能将历史模型无法封存的政策归为可恢复。

独立对照使用完整政策、旧负零 `max_daily_loss="-0"` 和行代次整数 0。逐例仅改动表中字段，再重算原文、行及 ref 的摘要。

| 原文中的 JSON 字段 | 历史模型 | R10 行读取器 |
| --- | --- | --- |
| `"stop_loss_required": true` | 通过 | `planning_legacy_snapshot` |
| `"stop_loss_required": 1` | 拒绝 | `planning_legacy_snapshot` |
| `"enforce_cooldown": "true"` | 拒绝 | `planning_legacy_snapshot` |
| `"pool_generation": false` 或 `0.0` | 两例均拒绝 | 两例均为 `planning_legacy_snapshot` |

**影响与关闭条件。** 本问题影响旧记录能否进入重新填报流程，未观察到旧值被直接用于规划。按历史序列化结果生成完整政策摘要，或在计算摘要前严格核对所有字段的规范 JSON 类型。上述四个非规范输入应返回 `planning_integrity_violation`，完整规范政策的旧负零正例应继续允许恢复。

## R9 处置与验证

- **R9-1 关闭。** 资料与保证金证据在替换旧超界值前，按原始 Decimal 比较杠杆并比较非空模式。以 M 表示 30 个 1 组成的整数，资料杠杆 M+2 对证据 M、M+1 均被拒；两端 M+2、模式均为 isolated 时可恢复。仅将证据模式改为 cross 也被拒。四例与历史模型一致。
- **R9-2 部分关闭。** 含旧负零的规范成本来源可恢复，首尾有空格的来源被拒。省略默认字段的政策被拒，字段齐全且类型规范的旧负零政策可恢复。
- 在 `backend/` 逐例比较了两个独立 Python 进程的结果，一侧使用 `b8000f5` 的 DecimalText 与历史快照模型，另一侧使用 R10 仓储行读取器。两版领域模型文件的差异仅为新增恢复错误类及其导出。对照使用合成行。
- 在 `backend/` 重跑请求列出的 10 个 pytest 文件，**153 passed**。当前未配置 `TEST_DATABASE_URL`，本轮未运行后端 full、真实 PostgreSQL 或浏览器与 HTTP/SSE 联验。
- 仓库根目录统一前端 full 的 8 项检查全部通过，报告为 `.tmp/quality/t15-r10-formal-frontend.json`。
