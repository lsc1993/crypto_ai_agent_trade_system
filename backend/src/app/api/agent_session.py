# T14 本地访问会话：同源 bootstrap、HttpOnly/SameSite=Strict Cookie、CSRF 和固定工作台。
# 该层只证明“同一本机工作台操作者”，不是用户登录或多租户隔离；不授予订单/账户权限。
# 会话与 CSRF 值只在进程内存和 Cookie/响应体中使用，不写日志、事件、模型上下文或数据库。
from __future__ import annotations

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from starlette.requests import Request

# 单用户本地工作台固定范围；必须与 C1 的公开常量一致，不能由浏览器提交覆盖。
LOCAL_WORKSPACE_ID = uuid5(NAMESPACE_URL, "crypto-ai-agent/local-workspace/v1")
SESSION_COOKIE_NAME = "agent_session"
CSRF_HEADER_NAME = "x-csrf-token"
SESSION_TTL = timedelta(hours=8)
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


# 会话层稳定错误；API 层据此返回安全错误信封，不把 Cookie/CSRF 原文写入消息。
class AgentSessionError(RuntimeError):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


# 进程内会话事实；令牌只在本对象和 Cookie/响应体中存在，不以 repr 记录。
@dataclass(frozen=True)
class AgentSession:
    session_id: str
    workspace_id: UUID
    csrf_token: str
    expires_at: datetime


# 读取/写入依赖的访问上下文；工作台由服务端会话决定，不接受客户端覆盖。
@dataclass(frozen=True)
class AgentAccess:
    session_id: str
    workspace_id: UUID


# 本地会话管理器；单进程首期，进程重启后浏览器需重新 bootstrap，持久任务/计划不丢失。
class AgentSessionManager:
    def __init__(
        self,
        *,
        allowed_origins: tuple[str, ...],
        workspace_id: UUID = LOCAL_WORKSPACE_ID,
        clock: Callable[[], datetime] | None = None,
        ttl: timedelta = SESSION_TTL,
    ) -> None:
        if not allowed_origins:
            raise ValueError("本地会话必须配置至少一个允许来源")
        if ttl <= timedelta(0):
            raise ValueError("本地会话有效期必须为正")
        self._allowed_origins = frozenset(allowed_origins)
        self._workspace_id = workspace_id
        self._clock = clock or (lambda: datetime.now(UTC))
        self._ttl = ttl
        self._sessions: dict[str, AgentSession] = {}

    @property
    def allowed_origins(self) -> tuple[str, ...]:
        return tuple(sorted(self._allowed_origins))

    # bootstrap：先验证精确 Origin/Host，再创建随机会话与绑定 CSRF；不接收客户端范围。
    def create(self, request: Request) -> tuple[AgentSession, bool]:
        self._validate_origin(request, required=True)
        self._validate_host(request)
        now = self._now()
        session = AgentSession(
            session_id=secrets.token_urlsafe(32),
            workspace_id=self._workspace_id,
            csrf_token=secrets.token_urlsafe(32),
            expires_at=now + self._ttl,
        )
        self._sessions[session.session_id] = session
        return session, _is_secure(request)

    # 读取：只验证 Cookie 会话；不把 UUID、任务标识或查询参数当作授权。
    def require_read(self, request: Request) -> AgentAccess:
        session = self._session_from_request(request)
        return AgentAccess(session_id=session.session_id, workspace_id=session.workspace_id)

    # Cookie Max-Age 必须使用与本管理器相同的时钟；测试固定时钟不能被宿主系统时间
    # 缩短成 1 秒，否则会话会在后续请求前过期。
    def cookie_max_age(self, session: AgentSession) -> int:
        return max(1, int((session.expires_at - self._now()).total_seconds()))

    # 写入：会话 + 精确 Origin + 绑定 CSRF；缺少 Origin 的跨站写入默认拒绝。
    def require_write(self, request: Request) -> AgentAccess:
        session = self._session_from_request(request)
        self._validate_origin(request, required=True)
        self._validate_host(request)
        csrf = request.headers.get(CSRF_HEADER_NAME)
        if csrf is None or not secrets.compare_digest(csrf, session.csrf_token):
            raise AgentSessionError(403, "csrf_invalid", "写入请求缺少或使用了无效 CSRF 凭据")
        return AgentAccess(session_id=session.session_id, workspace_id=session.workspace_id)

    # 只从 Cookie 读取会话；过期项立即移除，避免长时间保留内存令牌。
    def _session_from_request(self, request: Request) -> AgentSession:
        token = request.cookies.get(SESSION_COOKIE_NAME)
        if not token:
            raise AgentSessionError(401, "session_required", "需要先建立本地工作台会话")
        session = self._sessions.get(token)
        if session is None:
            raise AgentSessionError(401, "session_invalid", "本地工作台会话无效，请重新建立")
        if session.expires_at <= self._now():
            self._sessions.pop(token, None)
            raise AgentSessionError(401, "session_expired", "本地工作台会话已过期")
        return session

    # 精确来源校验；只允许配置的开发来源，不使用通配 CORS 或子串匹配。
    def _validate_origin(self, request: Request, *, required: bool) -> None:
        origin = request.headers.get("origin")
        if origin is None:
            if required:
                raise AgentSessionError(403, "origin_required", "请求必须提供明确的同源 Origin")
            return
        if origin not in self._allowed_origins:
            raise AgentSessionError(403, "origin_rejected", "请求来源不在本地允许列表")

    # Host 必须来自回环或已配置来源；防止 DNS rebinding/外部 Host 借浏览器会话访问。
    def _validate_host(self, request: Request) -> None:
        host = request.headers.get("host")
        if not host:
            raise AgentSessionError(400, "host_required", "请求缺少 Host")
        parsed = urlsplit(f"//{host}")
        hostname = parsed.hostname
        if hostname is None:
            raise AgentSessionError(403, "host_rejected", "请求 Host 无效")
        if hostname in _LOOPBACK_HOSTS:
            return
        allowed_netlocs = {
            parsed_origin.netloc.lower()
            for origin in self._allowed_origins
            if (parsed_origin := urlsplit(origin)).netloc
        }
        if host.lower() in allowed_netlocs:
            return
        raise AgentSessionError(403, "host_rejected", "请求 Host 不在本地允许范围")

    def _now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("本地会话时钟必须返回带时区时间")
        return value


# Secure 只在 HTTPS（含受信任代理头）设置，避免本地 HTTP 开发 Cookie 被浏览器丢弃。
def _is_secure(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    forwarded = request.headers.get("x-forwarded-proto", "")
    return forwarded.split(",", 1)[0].strip().lower() == "https"


# 生成新会话 ID 的能力由调用方保留；显式暴露便于测试/装配核对语义。
def new_session_identifier() -> UUID:
    return uuid4()


__all__ = [
    "CSRF_HEADER_NAME",
    "LOCAL_WORKSPACE_ID",
    "SESSION_COOKIE_NAME",
    "SESSION_TTL",
    "AgentAccess",
    "AgentSession",
    "AgentSessionError",
    "AgentSessionManager",
    "new_session_identifier",
]
