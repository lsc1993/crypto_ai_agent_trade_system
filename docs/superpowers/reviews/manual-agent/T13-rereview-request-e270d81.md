# T13 第二十四次复审请求：OO1 数据库依据修复

- 审查单元：T13（D4-P）
- 前序结论：`changes_requested`（第二十三次正式复审，报告 `T13-rereview-8254820.md`）
- base：`e23528bd99bc99411968af616eef686b56b117fa`
- 上一轮受审实现：`82548208891f887fea97a59c364a045ee8021c60`
- 本轮修复实现 tip：`e270d81ae1e739eedbf92f6de55bf5ab8b480a17`（`fix: reject corrected T13 close basis in database`）
- 本轮修复代码范围：`8254820..e270d81`，2 个后端文件，+341/-2
- 迁移 head：`0028_manual_plans`（未发布迁移内同步补充延迟约束触发器；无新增列/表）
- 开发自测：`verified`；正式审查：`awaiting_review`；T14 暂缓
- 日期：2026-11-25
- 执行模型：环境提供 `PI_PROVIDER=deepseek`、`PI_MODEL=deepseek-flash`、`PI_REASONING_LEVEL=max`；模型自评不构成验收。
- 文档版本：需求 v2.0、架构 v2.0、实施计划 v1.1、实施契约 v1.1、跨模型交接 v1.1、开发模型提示词 v1.0。

## 1. OO1 修复

上一轮报告 OO1：正常仓储已拒绝“用历史已更正 A 作新平仓依据”，但具有表写权限的调用方直接提交 resolution 时，数据库仍接受；提交后旧 A 同时是历史 `corrected` 反馈和新平仓依据。

本轮在 `0028_manual_plans` 增加延迟约束触发器：

- 函数 `validate_closed_resolution_basis_not_corrected()`：仅检查 `closed_after_execution` 且 `execution_feedback_id` 非空的新处理。
- 查询同一 `workspace_id`、`plan_id` 下该反馈是否存在 `relation_kind='corrected'` 的不可变关联；存在则抛出 `corrected feedback cannot be a new close basis`。
- 触发器 `trg_manual_plan_closed_basis_not_corrected` 为 `AFTER INSERT ... DEFERRABLE INITIALLY DEFERRED`。更正关联可能在 resolution 之后写入，只有提交时检查才能同时覆盖跨事务和同事务的最终状态。
- 不改仓储、契约或表结构；正常仓储仍在写入前返回 `plan_closed_feedback_incomplete`，数据库层作为直接表写的最后防线。
- 合法更正处理不受影响：更正处理使用另一笔有效依据，`execution_feedback_id` 本身不是被更正的反馈。

## 2. 永久 PostgreSQL 正反用例

新增在 `backend/tests/persistence/test_manual_plan_corrected_history.py`：

| 用例 | 场景 | 关键断言 |
| --- | --- | --- |
| `test_database_rejects_corrected_close_basis` | 先由 B 平仓并正式更正 A，再记录引用 A 的未知反馈；以旧 A 为 basis、显式澄清未知，直接 SQL 提交 | 提交抛 `corrected feedback cannot be a new close basis`；池代次保持 6；未知风险和 `risk_hold` 保留；resolution/澄清关联数量不变；下一计划采纳仍被阻断；原更正请求重放首次回执 |
| `test_database_accepts_fresh_close_basis` | 同一场景，换成新收到的有效完整 A 反馈，直接 SQL 提交 | 提交成功，代次推进到 8；未知风险结算；原更正关联保留并新增澄清关联；下一计划正常采纳；原更正请求重放首次回执 |

旧版本复现（独立 worktree，detached `8254820`，新测试复制后运行）：**1 failed / 1 passed**。失败项为 `test_database_rejects_corrected_close_basis`，`DID NOT RAISE DBAPIError`；合法路径在旧版本已通过。

修复版本：**2 passed / 0 failed / 0 skipped**。

## 3. 验证证据

执行目录除特别说明外为 `D:/project_git/t13/backend`；`TEST_DATABASE_URL` 只在测试进程注入，使用隔离 PostgreSQL 17、受限测试角色和逐例迁移的随机 schema。

| 检查 | 范围 | 退出码 | 实际结果 |
| --- | --- | --- | --- |
| T13 聚焦（单元 + SQL） | `tests/trade_planning/test_readiness.py`、`test_feedback.py`、`test_planning_service.py`、`tests/persistence/test_manual_plan_commitments.py`、`test_manual_plan_revalidation.py`、`test_manual_plan_review_fixes.py`、`test_manual_plan_corrected_history.py` | 0 | **148 passed / 0 failed / 0 skipped** |
| 阶段回归 | `tests/trade_planning`、`tests/research/strategies`、规划输入/策略目录/片段/交互/恢复/手工计划/迁移/安全 | 0 | **399 passed / 0 failed / 0 skipped** |
| 后端完整验证 | 根目录 `uv run --project backend --locked --no-sync python scripts/verify.py full --component backend --timeout 3000 --report .tmp/quality/t13-oo1-full-backend.json` | 0 | `verification=passed`；1661 collected / 1661 passed / 0 failed / 0 skipped / 0 collection errors |
| Ruff / 格式 / Pyright | `ruff check .`、`ruff format --check .`、`pyright` | 0 | 全通过；Pyright 0 errors |
| 架构 / 迁移 | `scripts.check_architecture`、`alembic heads` | 0 | architecture passed；head `0028_manual_plans` |
| 旧版本复现 | 独立 worktree `8254820` + 新测试 | 1 | 1 failed / 1 passed（预期复现 OO1） |

证据：`.tmp/pytest/t13-oo1-focused.xml`、`.tmp/pytest/t13-oo1-stage.xml`、`.tmp/pytest/t13-oo1-old-8254820.xml`、`.tmp/quality/t13-oo1-full-backend.json`。

## 4. 未验证与复审重点

- 未执行前端、HTTP/SSE、浏览器 e2e、生产 lifespan/worker/MCP 装配；未调用真实模型、私有账户或交易执行；无真实收益证据。
- 未把本轮迁移变更应用到业务库；`0028_manual_plans` 仍为未发布迁移，测试 schema 每次重新迁移。
- 未验证生产时钟/跨日集成、真实用户资料或公开规则持续可用性。
- 请重点复核：延迟触发器是否在提交时看到历史更正关联；直接 SQL 非法事务是否整体回滚；合法新依据是否不被误伤；原更正关联和请求回放是否保留。

开发自测为 `verified`；正式审查保持 `awaiting_review`，待独立复审通过后再决定是否进入 T14。
