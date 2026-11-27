# T15 R11 正式复审

**结论为 `approved`。R10-1 P2 关闭，T15 在本次受审实现上通过正式代码审查。T16 的 T15 审查前置条件已满足，T16 尚未启动。**

| 审查项 | 已核对范围 |
| --- | --- |
| 分支与实现 | `t15-frontend-workbench`，tip `d9cbe6caff4742aec2ba54b5dcca3ad68445ed8e`，tree `4f137bba7df5c98850d4a17fef468160f9184810` |
| 实现差异 | `ba72efb..d9cbe6c`，2 文件、+53/−1，仅涉及政策规范正文哈希及其回归测试 |
| 审查包 | `29be2b1`，实现 tip 之后的 12 个变更文件均为文档 |

## R10-1 处置

在 `backend/src/app/infrastructure/persistence/planning_input_repository.py` 的 `_canonical_policy_hash` 中，三个政策开关只接受 JSON 布尔值或 null，池代次只接受整数且显式排除布尔值，池 ID 和来源要求字符串。这些检查发生在规范正文计算摘要之前。原文摘要、行绑定与历史业务约束仍由仓储读取路径核对。

独立验证使用完整的旧负零政策（`max_daily_loss="-0"`），每例只改一个字段，重新计算原文、行与 ref 的摘要，再调用 `_policy_from_row`。使用同一正文对照历史模型，结果如下。

| 政策原文中的字段 | 历史模型 | R11 仓储读取结果 |
| --- | --- | --- |
| `"stop_loss_required": 1` | 拒绝 | `planning_integrity_violation` |
| `"enforce_cooldown": "true"` | 拒绝 | `planning_integrity_violation` |
| `"pool_generation": false` | 拒绝 | `planning_integrity_violation` |
| `"pool_generation": 0.0` | 拒绝 | `planning_integrity_violation` |
| `"stop_loss_required": true` | 接受 | `planning_legacy_snapshot`，允许重新填报并创建新版本 |

在两个独立 Python 进程中，分别加载 `b8000f5` 的 DecimalText 配套领域模型和 R11 仓储读取器。对三个开关、池代次、池 ID、来源、声明时间和可空十进制字段分别代入 13 种 JSON 输入。数值代次使用对应的整数行索引，以单独检验正文类型。104 组中，历史模型接受的均归为受控恢复，拒绝的均归为完整性错误。

## 独立验证与验收边界

- 在 `backend/` 使用 Python 3.12 并将 PYTHONPATH 指向本工作区源码，复跑请求列出的 10 个 pytest 文件，**158 passed**，包含前序杠杆、成本、规则指纹与仓储恢复回归。
- 当前未配置 `TEST_DATABASE_URL`。本轮未执行后端 full、真实 PostgreSQL 旧快照、浏览器双标签页或 HTTP/SSE 联验。正式结论适用于上述实现和审查范围。
- 在仓库根目录运行统一前端 full，8 项检查全部通过，含 lint、类型检查、测试与构建。报告为 `.tmp/quality/t15-r11-formal-frontend.json`。
