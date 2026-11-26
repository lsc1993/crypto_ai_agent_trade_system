# T15 R1 正式复审

**结论为 `changes_requested`。T15 不放行，T16 继续暂停。** 已核对分支 `t15-frontend-workbench`、实现 `a9202a4`、tree `e3755c3fe9bc32de202f49dd48c52698976885b1`。代码差异 `a18abdb..a9202a4` 为 19 个文件、+1208/−148。其后至 `b8000f5` 的 12 个文件均为文档。

## 剩余发现与复审条件

| 编号 | 位置 | 影响与复审条件 |
| --- | --- | --- |
| R1-1 · P1 · F3 | `frontend/src/features/planning/PlanningProfilePage.tsx:627`、`:637`、`:647` | 409 后分别失效 pool、profile、policy。已有数据在后台重读时仍为 success，按钮只检查 isPending/isError。复现中，用户在空资料上编辑，另一写入先创建资料并将可用保证金设为 50。首次保存正确收到 409。延迟资料响应、让池代次 1 先返回，此时按钮仍可用。再次点击将旧表单连同新代次送入仓储，保存成功，可用保证金变为 null。应让资料、政策及表单的写入代次属于同一轮确认过的基线，在重读、失败或基线不一致时禁止提交。用延迟、乱序响应覆盖两种保存，同时保留单纯规则刷新后的可恢复性。 |
| R1-2 · P2 · F8 | `frontend/src/features/planning/PlanningProfilePage.tsx:256`、`frontend/src/domain/agent-common.ts:18` | DTO 已接受 21+18 位，页面预校验仍用旧的总位数 38。实测输入 `123456789012345678901.123456789012345678` 后页面报错，API 调用数为零；已有该值的快照也无法只改其他字段再保存。须覆盖表单、DTO 和服务端线格式往返。另在默认 Python Decimal 精度 28 下，T14 的 `abs(parsed)` 会舍入，实际接受 30 个 1 再加 0.1，序列化也可输出负零，前端拒绝两者（`backend/src/app/shared/agent_types.py:98`、`:107`）。修正实际契约或规范化服务端输出，并考虑已有值；保持旧工作台规则独立。 |
| R1-3 · P2 · F4 | `frontend/src/shared/api/agent-http-api.ts:372` | 收到 csrf_invalid 的每个写请求均清空 sessionPromise 并独立 bootstrap。同一标签页有两笔并发写入、另一标签页已更换 Cookie 时，会触发两次会话重建。受控测试令第一次重建的响应正文迟到，第二次重建先完成，结果一笔成功、一笔唯一的重试仍被拒，迟到的 CSRF 又写回客户端。应协调同实例在途恢复并防止过期结果覆盖，验证同一旧会话的两个请求共用一次恢复，各自保持正文和 requestId，最多重试一次。 |
| R1-4 · P2 · 知识 Mock 发布 | `frontend/src/shared/api/agent-mock-api.ts:277` | Mock 按版本 UUID 查找后只比对文档 ID 和代次。用正确 UUID、错误 sha256 调用发布可以成功；随后用新的 requestId 和当前代次再次发布同一已发布版本，又会推进文档代次。T14 校验精确引用、草稿状态以及文档未归档（`backend/src/app/infrastructure/persistence/knowledge_index.py:243`）。这会让依赖 Mock 的目录和 CAS 测试接受生产拒绝的状态转换。应覆盖三种拒绝并断言当前代次与版本状态不变。 |

## 首轮发现处置

- **F1、F2 关闭。** HTTP 路径携带所属文档 ID，正文保留版本 ID 和指纹。当前页面保留导入响应，成功发布后移除草稿并刷新已发布目录。生产没有草稿列表端点，刷新页面后的草稿恢复仍是已披露限制。R1-4 单独针对 Mock 的拒绝路径。
- **F3、F4、F8 部分修复，仍开放。** 权威池读取已接通；单笔写入仅在精确的 403 csrf_invalid 后重建并重试一次，401、其他 403 及网络错误不触发该重试；Agent DTO 与旧基础 Schema 已分开。剩余条件见 R1-1 至 R1-3。
- **F5、F6 关闭。** 两类 Mock 归档均在修改前比较资源代次，过期值返回 409。两个目录均可翻页。测试从第二页对旧版本发起归档，并断言请求采用第一页同一资源的新代次。生产仓储仍在写入时比较代次。
- **F7 关闭。** 只编辑其他字段时，冷却截止与保证金证据有效期复用原始 UTC 字符串。已有回归经过表单提交，断言两处六位小数秒原样保留。已有成本版本的空、部分、完整重填也均有页面覆盖。

## 独立验证

仓库根目录执行 `uv run --project backend --locked --no-sync python scripts/verify.py full --component frontend --report .tmp/quality/t15-r1-formal-frontend.json`。报告状态 passed，环境、依赖、lint、类型、Vitest 与构建共 8 项返回码均为 0。

在 `frontend/` 用 Vitest 独立运行 4 个临时反例，分别断言上述旧表单覆盖、合法金额被拦、并发恢复冲突和 Mock 错误发布。4 个反例均观察到所述行为，临时测试已移除。另以 Python 标准库单独执行受审后端 DecimalText 的解析和序列化函数，核对金额边界。验证范围为页面组件、内存适配器、受控 HTTP 响应及源码，未执行真实浏览器双标签页、后端 full 或真实 HTTP/SQL 联验。
