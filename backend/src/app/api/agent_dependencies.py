# T14 路由共用依赖：从应用 state 取得已装配组件和本地会话，不自行创建资源。
# 读取路由要求有效会话；写入路由额外验证 Origin/CSRF；功能关闭时明确 503，不回退 Mock。
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from app.agent.interactive.components import InteractiveComponents
from app.api.agent_session import AgentAccess, AgentSessionManager
from app.api.errors import ApiError


# 功能关闭/装配缺失时不创建临时服务；返回稳定不可用码，能力接口另行说明旗标。
def get_components(request: Request) -> InteractiveComponents:
    components = getattr(request.app.state, "interactive_components", None)
    if not isinstance(components, InteractiveComponents):
        raise ApiError(503, "interactive_agent_unavailable", "交互式 Agent 未启用或装配不可用")
    return components


# 会话管理器随应用创建，即使 Agent 关闭也可建立本地会话用于能力查询。
def get_session_manager(request: Request) -> AgentSessionManager:
    manager = getattr(request.app.state, "agent_session_manager", None)
    if not isinstance(manager, AgentSessionManager):
        raise ApiError(503, "agent_session_unavailable", "本地会话服务不可用")
    return manager


# 读取访问：只要求会话 Cookie；工作台由服务端会话决定。
def require_read_access(
    request: Request,
    sessions: Annotated[AgentSessionManager, Depends(get_session_manager)],
) -> AgentAccess:
    return sessions.require_read(request)


# 写入访问：会话 + 精确 Origin + CSRF；缺一不可。
def require_write_access(
    request: Request,
    sessions: Annotated[AgentSessionManager, Depends(get_session_manager)],
) -> AgentAccess:
    return sessions.require_write(request)


ReadAccess = Annotated[AgentAccess, Depends(require_read_access)]
WriteAccess = Annotated[AgentAccess, Depends(require_write_access)]
Components = Annotated[InteractiveComponents, Depends(get_components)]


__all__ = [
    "Components",
    "ReadAccess",
    "WriteAccess",
    "get_components",
    "get_session_manager",
    "require_read_access",
    "require_write_access",
]
