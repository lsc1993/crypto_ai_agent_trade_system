# T14 交互式 Agent 已装配组件契约：API/main 只消费本对象，不自行创建数据库、模型或 worker。
# 组件在功能旗标关闭或依赖缺失时可为 None/False；能力接口必须明确不可用，不能回退 Mock。
# 本模块只做组合声明，不执行模型、工具、数据库或交易操作。
from __future__ import annotations

import asyncio
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Protocol

from starlette.types import ASGIApp

from app.agent.interactive.artifacts import (
    InteractiveArtifactReader,
    PlanReviewAnswerReader,
)
from app.agent_runs.interactions import InteractionService
from app.agent_runs.messages import MessageReader, MessageRepository, MessageService
from app.agent_runs.ports import AgentRunQueryRepository
from app.agent_runs.service import AgentRunService
from app.api.agent_session import AgentSessionManager
from app.research.knowledge.service import KnowledgeService
from app.research.strategies.ports import StrategyCatalog
from app.shared.agent_types import ProductKey
from app.trade_planning.commitments import CommitmentService
from app.trade_planning.feedback import FeedbackService
from app.trade_planning.input_repository import PlanningInputRepository
from app.trade_planning.input_service import PlanningInputService
from app.trade_planning.ports import ManualPlanRepository


# 后台 worker 的最小生命周期协议；具体实现是 InteractiveAgentWorker。
class WorkerPort(Protocol):
    async def run_forever(self, stop: asyncio.Event) -> None: ...


# 本地 MCP 宿主协议；只允许挂载固定的同进程只读服务。
class McpHostPort(Protocol):
    app: ASGIApp
    mount_app: ASGIApp

    def lifespan(self) -> AbstractAsyncContextManager[None]: ...


# 已装配组件；字段可选是因为功能关闭/依赖缺失需要明确不可用，而不是伪造成功。
@dataclass(frozen=True)
class InteractiveComponents:
    session_manager: AgentSessionManager
    runs: AgentRunQueryRepository
    run_service: AgentRunService
    messages: MessageReader
    message_repository: MessageRepository
    message_service: MessageService
    interactions: InteractionService
    plans: ManualPlanRepository
    artifacts: InteractiveArtifactReader
    plan_reviews: PlanReviewAnswerReader
    strategies: StrategyCatalog
    knowledge: KnowledgeService
    planning_inputs: PlanningInputService
    planning_input_repository: PlanningInputRepository
    feedback: FeedbackService
    commitments: CommitmentService
    planning_products: tuple[ProductKey, ...] = ()
    model_available: bool = False
    mcp_available: bool = False
    planning_enabled: bool = False
    tool_names: tuple[str, ...] = ()
    unavailable_reasons: tuple[str, ...] = ()
    worker: WorkerPort | None = None
    mcp_runtime: McpHostPort | None = None

    @property
    def enabled(self) -> bool:
        return True


__all__ = [
    "InteractiveComponents",
    "McpHostPort",
    "WorkerPort",
]
