# T14 R5 独立复审

**正式结论为 `approved`。** R4-1 已关闭，本轮未发现新的阻塞项。T14 的审查门槛已通过，可按项目流程进入 T15；本次工作止于复审。

| 范围 | 核对结果 |
| --- | --- |
| 分支与增量 | `t14-interactive-api`，`2bfdf5b..153e4f9` |
| 受审实现 | `153e4f9fc64ec1542991d7220950eac34af8636f` |
| 实现 tree | `beaf0b007777e4a003d00b857dc4d1d79b1a085c` |
| 复审包 | `f0ba836`；与受审实现相比仅改动文档 |

## R4-1 的裁定

上轮反例是在同一合法 run/revision 下先重验 A，再直接向规划服务传入 B。R5 的生产适配器在取价前将目标 plan_id 交给标记读取器；普通和 blocked 重验共用的仓储写入路径则在有效围栏下传入本次计划的 plan_id。标记命中时，两条路径都会读取标记所指版本，核对工作台、版本 SHA 和目标计划身份。目标计划不同返回 `manual_plan_revalidation_conflict`；引用版本缺失、工作台或 SHA 不符走 `manual_plan_integrity_violation`。详见 [标记校验](../../../../backend/src/app/infrastructure/persistence/manual_plan_repository.py#L1386) 与 [适配器入口](../../../../backend/src/app/infrastructure/interactive_agent.py#L150)。

独立重跑真实 PostgreSQL 回归：A 重验后共两个版本，随后对 B 的调用抛出预期冲突，A 仍为两个版本，B 仍为一个，B 的最新引用仍是原引用。同计划遭遇迟到留言并重新认领时，结果引用相同，报价共一次；独立 run 可生成新版本。直接调用规划服务时，冲突可能在报价及检查计算之后才被仓储拒绝，这一成本边界仍然存在。

## Cookie 时钟

路由使用会话管理器自身的时钟计算 Max-Age。除重跑会话测试外，本次通过同一 ASGI 客户端独立观察到：固定时钟下响应为 `Max-Age=28800`，等待 1.1 秒后读取能力返回 200；将管理器时钟推进到八小时到期点后返回 401。上轮已经复现的一秒过期条件已消除。早期 full 单次失败的具体断言仍无法从当时的记录反推。

## 验证与放行边界

本次命令在 `D:/project_git/t14/backend` 执行，使用锁定依赖。

| 独立检查 | 结果 |
| --- | --- |
| 复审包聚焦 pytest 集合 | 332 passed in 34.92s |
| 重验及装配两个测试文件 | 14 passed in 59.07s；使用独立临时 PostgreSQL 17，专用库和受限角色通过身份预检，容器已停止 |
| Ruff check / format | 均通过，416 个文件格式符合要求 |
| Pyright | 0 errors，0 warnings |

开发记录的定向 SQL 108 项和后端 full 1735 项属于开发自测。本次核读了 full 报告，独立执行范围见上表。未演练真实进程崩溃恢复、完整后台 worker、真实模型或 Binance、业务库部署、浏览器/SSE 旅程。既有 F3/F5/F11 的限定范围沿用前轮结论。批准对象为上述固定实现，不扩展其已验收能力。
