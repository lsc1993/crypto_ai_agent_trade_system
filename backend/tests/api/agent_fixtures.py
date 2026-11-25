# T14 API 契约测试共享替身：只实现路由实际消费的端口，不证明 SQL/worker/真实 MCP。
# 合成运行/计划/资料不含真实账户或资金；所有时间固定 UTC，便于断言幂等/投影边界。
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID, uuid4

from app.agent.interactive.components import InteractiveComponents
from app.agent_runs.contracts import RunInput, RunSnapshot, RunStatus
from app.agent_runs.events import RunEvent, RunEventPage
from app.agent_runs.interactions import (
    FeedbackReceipt,
    HumanInteraction,
    InteractionResponse,
    InteractionService,
    InteractionStatus,
)
from app.agent_runs.messages import MessageReceipt, MessageService, RecordedUserMessage
from app.agent_runs.service import AgentRunService
from app.api.agent_session import AgentSessionManager
from app.market.contracts import MarketTimeframe
from app.market.symbols import ResearchSymbol
from app.reports.interactive import StoredInteractiveArtifact
from app.research.knowledge.service import KnowledgeService
from app.research.strategies.ports import StrategyCatalog
from app.shared.agent_types import ArtifactRef, ProductKey, VersionPage, VersionRef
from app.trade_planning.checklist import build_manual_checklist
from app.trade_planning.commitments import (
    CommitmentResolution,
    CommitmentResolutionReceipt,
    CommitmentService,
)
from app.trade_planning.contracts import (
    ManualPlanView,
    ManualTradePlan,
    PlanAdoption,
    PlanCommitmentState,
    PlanReadiness,
)
from app.trade_planning.feedback import (
    ExecutionFeedback,
    FeedbackService,
    PlanningFeedbackReceipt,
)
from app.trade_planning.input_repository import PlanningInputRepository
from app.trade_planning.input_service import PlanningInputService
from app.trade_planning.inputs import PlanningRefs
from app.trade_planning.ports import ManualPlanRepository
from app.trade_planning.risk_checks import evaluate_planning_risk
from app.trade_planning.sizing import calculate_size
from tests.trade_planning import planning_fixtures

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
ORIGIN = "http://localhost:5173"
WORKSPACE = UUID("99999999-9999-4999-8999-999999999999")


# 构造合成运行快照；默认 queued，不伪造完成或计划可实施。
def snapshot(
    *,
    status: RunStatus = RunStatus.QUEUED,
    result_refs: tuple[ArtifactRef, ...] = (),
    planning: PlanningRefs | None = None,
) -> RunSnapshot:
    input_data = RunInput(
        request_id=uuid4(),
        product=ProductKey(
            venue="binance_usdm",
            symbol=cast(ResearchSymbol, "BTCUSDT"),
            settlement="USDT",
            kind="linear_perpetual",
        ),
        timeframes=(MarketTimeframe.H1,),
        goal="合成研究任务",
        strategy=VersionRef(version_id=uuid4(), sha256="1" * 64),
        parameters={},
        planning=planning,
    )
    finished = (
        NOW if status.value in {"completed", "degraded", "failed", "cancelled", "expired"} else None
    )
    return RunSnapshot(
        run_id=uuid4(),
        workspace_id=WORKSPACE,
        thread_id=uuid4(),
        revision=1,
        status=status,
        state_version=0,
        input=input_data,
        received_message_seq=0,
        applied_message_seq=0,
        result_refs=result_refs,
        result_quality=None,
        created_at=NOW,
        updated_at=NOW,
        started_at=None,
        finished_at=finished,
        cancel_requested_at=None,
    )


# 构造合成手动计划视图；计划数值来自 T12 合成夹具，不连接数据库/用户资料。
def plan_view(*, adopted: bool = False) -> ManualPlanView:
    request = planning_fixtures.build_request()
    size = calculate_size(request)
    checks = evaluate_planning_risk(request, size)
    checklist = build_manual_checklist(request, size, checks)
    plan = ManualTradePlan.build(
        plan_id=uuid4(),
        request=request,
        size=size,
        checklist=checklist,
        evaluated_at=request.evaluated_at,
    )
    ref = ArtifactRef(artifact_id=uuid4(), sha256=plan.material_hash)
    adoption = None
    if adopted:
        adoption = PlanAdoption(
            plan_id=plan.plan_id,
            plan_ref=ref,
            material_hash=plan.material_hash,
            pool_id=plan.pool_id,
            pool_generation=plan.pool_generation,
            interaction_id=uuid4(),
            run_id=uuid4(),
            revision=1,
            adopted_at=NOW,
        )
    return ManualPlanView(
        plan=plan,
        plan_ref=ref,
        checklist=checklist,
        checks=checks,
        adoption=adoption,
        commitment=None,
        readiness=(
            PlanReadiness.READY_FOR_MANUAL_EXECUTION if adopted else PlanReadiness.READY_FOR_REVIEW
        ),
        server_now=request.evaluated_at,
        pool_generation=plan.pool_generation,
        checked_at=request.evaluated_at,
        expires_at=plan.expires_at,
    )


@dataclass
class FakeRuns:
    items: list[RunSnapshot] = field(default_factory=list[RunSnapshot])
    events: tuple[RunEvent, ...] = ()
    artifacts: tuple[StoredInteractiveArtifact, ...] = ()
    enqueued: list[RunInput] = field(default_factory=list[RunInput])

    async def enqueue(self, workspace_id: UUID, data: RunInput) -> RunSnapshot:
        _ = workspace_id
        self.enqueued.append(data)
        return snapshot(planning=data.planning).model_copy(update={"input": data})

    async def get(self, workspace_id: UUID, run_id: UUID) -> RunSnapshot | None:
        _ = workspace_id
        return next((item for item in self.items if item.run_id == run_id), None)

    async def list_runs(
        self,
        workspace_id: UUID,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[tuple[RunSnapshot, ...], int]:
        _ = workspace_id
        start = (page - 1) * page_size
        return tuple(self.items[start : start + page_size]), len(self.items)

    async def list_events(
        self,
        workspace_id: UUID,
        run_id: UUID,
        *,
        after_seq: int = 0,
        limit: int = 50,
    ) -> RunEventPage:
        _ = workspace_id, run_id, limit
        return RunEventPage(
            items=tuple(event for event in self.events if event.sequence > after_seq),
            next_after=None,
        )

    async def list_business_artifacts(
        self,
        workspace_id: UUID,
        run_id: UUID,
    ) -> tuple[StoredInteractiveArtifact, ...]:
        _ = workspace_id, run_id
        return self.artifacts

    async def cancel(self, *args: object, **kwargs: object):
        _ = args, kwargs
        raise AssertionError("cancel not configured")


class FakeMessages:
    def __init__(self, items: tuple[RecordedUserMessage, ...] = ()) -> None:
        self.items = items

    async def list_messages(
        self,
        workspace_id: UUID,
        run_id: UUID,
        *,
        page: int,
        page_size: int,
    ) -> tuple[tuple[RecordedUserMessage, ...], int]:
        _ = workspace_id, run_id
        start = (page - 1) * page_size
        return self.items[start : start + page_size], len(self.items)


class FakeMessageWriter:
    def __init__(self) -> None:
        self.recorded: list[tuple[UUID, RunInput]] = []

    async def record(
        self,
        workspace_id: UUID,
        run_id: UUID,
        message: Any,
    ) -> MessageReceipt:
        _ = workspace_id
        return MessageReceipt(
            request_id=message.request_id,
            message_id=uuid4(),
            run_id=run_id,
            sequence=1,
            received_message_seq=1,
            applied_message_seq=0,
            recorded_at=NOW,
        )

    async def mark_applied(self, fence: Any, up_to_seq: int) -> Any:
        _ = fence, up_to_seq
        raise AssertionError("not used")


class FakeMessageService:
    def __init__(self) -> None:
        self.calls: list[tuple[UUID, UUID, object]] = []

    async def record(self, workspace_id: UUID, run_id: UUID, message: Any) -> MessageReceipt:
        self.calls.append((workspace_id, run_id, message))
        return MessageReceipt(
            request_id=message.request_id,
            message_id=uuid4(),
            run_id=run_id,
            sequence=1,
            received_message_seq=1,
            applied_message_seq=0,
            recorded_at=NOW,
        )


class FakeInteractions:
    def __init__(self, items: tuple[HumanInteraction, ...] = ()) -> None:
        self.items = items
        self.responses: list[InteractionResponse] = []

    async def list_interactions(
        self,
        workspace_id: UUID,
        run_id: UUID,
    ) -> tuple[HumanInteraction, ...]:
        _ = workspace_id, run_id
        return self.items

    async def respond(
        self,
        workspace_id: UUID,
        run_id: UUID,
        response: InteractionResponse,
    ) -> FeedbackReceipt:
        _ = workspace_id
        self.responses.append(response)
        return FeedbackReceipt(
            request_id=response.request_id,
            interaction_id=response.interaction_id,
            run_id=run_id,
            decision=response.decision,
            run_status=RunStatus.QUEUED,
            interaction_status=InteractionStatus.ANSWERED,
            state_version=1,
            recorded_at=NOW,
        )

    async def prepare(self, fence: Any, draft: Any) -> Any:
        _ = fence, draft
        raise AssertionError("not used")

    async def latest_answered_plan_review(
        self,
        workspace_id: UUID,
        run_id: UUID,
        revision: int,
    ) -> None:
        _ = workspace_id, run_id, revision
        return None


class FakePlans:
    def __init__(self, views: dict[UUID, ManualPlanView] | None = None) -> None:
        self.views = views or {}

    async def read(self, workspace_id: UUID, plan_id: UUID) -> ManualPlanView | None:
        _ = workspace_id
        return self.views.get(plan_id)

    async def read_version(
        self,
        workspace_id: UUID,
        plan_ref: ArtifactRef,
    ) -> ManualPlanView | None:
        _ = workspace_id
        return next((view for view in self.views.values() if view.plan_ref == plan_ref), None)

    async def stage(self, *args: object, **kwargs: object) -> Any:
        _ = args, kwargs
        raise AssertionError("not used")


class FakePlanningInputs:
    def __init__(self, current: Any = None) -> None:
        self.current = current
        self.profiles: list[object] = []

    async def resolve_current(self, workspace_id: UUID) -> Any:
        _ = workspace_id
        return self.current

    async def get_pool(self, workspace_id: UUID) -> Any:
        _ = workspace_id
        return None if self.current is None else self.current.pool

    async def get_current_profile(self, workspace_id: UUID) -> Any:
        _ = workspace_id
        return None if self.current is None else self.current.profile

    async def get_current_policy(self, workspace_id: UUID) -> Any:
        _ = workspace_id
        return None if self.current is None else self.current.policy

    async def get_refs(self, workspace_id: UUID) -> Any:
        _ = workspace_id
        return None

    async def get_pool_and_refs(self, workspace_id: UUID) -> Any:
        _ = workspace_id
        if self.current is None:
            return None, None
        return self.current.pool, None

    async def refresh_venue_rules(
        self, workspace_id: UUID, product: Any, *, request_id: UUID
    ) -> Any:
        _ = workspace_id, product, request_id
        if self.current is None or self.current.venue_rules is None:
            raise AssertionError("no synthetic venue rules")
        return self.current.venue_rules


class FakeFeedback:
    def __init__(self) -> None:
        self.items: tuple[ExecutionFeedback, ...] = ()

    async def list(
        self,
        workspace_id: UUID,
        plan_id: UUID,
    ) -> tuple[ExecutionFeedback, ...]:
        _ = workspace_id, plan_id
        return self.items

    async def record(
        self,
        workspace_id: UUID,
        feedback: ExecutionFeedback,
    ) -> PlanningFeedbackReceipt:
        _ = workspace_id
        return PlanningFeedbackReceipt(
            request_id=feedback.request_id,
            feedback_id=uuid4(),
            plan_id=uuid4(),
            plan_ref=feedback.plan_ref,
            executed=feedback.executed,
            net_profit=None,
            partial_fill=feedback.is_partial,
            remaining_risk_retained=feedback.is_partial,
            pool_generation=feedback.expected_pool_generation,
            recorded_at=NOW,
        )


class FakeCommitments:
    def __init__(self) -> None:
        self.items: list[CommitmentResolution] = []

    async def resolve(
        self,
        workspace_id: UUID,
        resolution: CommitmentResolution,
    ) -> CommitmentResolutionReceipt:
        _ = workspace_id
        self.items.append(resolution)
        return CommitmentResolutionReceipt(
            request_id=resolution.request_id,
            plan_id=uuid4(),
            commitment_id=uuid4(),
            kind=resolution.kind,
            state=PlanCommitmentState.RELEASED_UNEXECUTED,
            pool_generation=resolution.expected_pool_generation + 1,
            remaining_risk=False,
            recorded_at=NOW,
        )


class FakeCatalog:
    def __init__(self) -> None:
        self.archived: list[UUID] = []

    async def list_versions(self, workspace_id: UUID, query: Any) -> VersionPage[Any]:
        _ = workspace_id, query
        return VersionPage(items=(), page=1, page_size=20, total=0)

    async def archive(
        self,
        workspace_id: UUID,
        strategy_id: UUID,
        *,
        expected_version: int,
        request_id: UUID,
    ) -> None:
        _ = workspace_id, expected_version, request_id
        self.archived.append(strategy_id)

    async def get_published(self, *args: object, **kwargs: object) -> Any:
        _ = args, kwargs
        raise AssertionError("not used")

    async def create_draft(self, *args: object, **kwargs: object) -> Any:
        _ = args, kwargs
        raise AssertionError("not used")

    async def update_draft(self, *args: object, **kwargs: object) -> Any:
        _ = args, kwargs
        raise AssertionError("not used")

    async def publish(self, *args: object, **kwargs: object) -> Any:
        _ = args, kwargs
        raise AssertionError("not used")


class FakeKnowledge:
    def __init__(self, version: Any = None) -> None:
        self.version = version

    async def list_versions(self, workspace_id: UUID, query: Any) -> VersionPage[Any]:
        _ = workspace_id, query
        return VersionPage(items=(), page=1, page_size=20, total=0)

    async def get_version(self, workspace_id: UUID, ref: Any) -> Any:
        _ = workspace_id, ref
        return self.version

    async def publish(self, *args: Any, **kwargs: Any) -> Any:
        _ = args, kwargs
        raise AssertionError("not used")

    async def archive(self, *args: Any, **kwargs: Any) -> None:
        _ = args, kwargs
        raise AssertionError("not used")


class FakeWorker:
    def __init__(self) -> None:
        self.started = False
        self.stopped = False

    async def run_forever(self, stop: Any) -> None:
        self.started = True
        await stop.wait()
        self.stopped = True


# 构造可直接注入 create_app 的组件；默认没有任何数据，避免占位成功。
def components(
    *,
    runs: FakeRuns | None = None,
    plans: FakePlans | None = None,
    worker: FakeWorker | None = None,
) -> InteractiveComponents:
    sessions = AgentSessionManager(
        allowed_origins=(ORIGIN,),
        workspace_id=WORKSPACE,
        clock=lambda: NOW,
    )
    run_repo = runs or FakeRuns()
    message_repo = FakeMessageWriter()
    planning_repo = FakePlanningInputs()
    return InteractiveComponents(
        session_manager=sessions,
        runs=run_repo,
        run_service=AgentRunService(run_repo),
        messages=FakeMessages(),
        message_repository=cast(Any, message_repo),
        message_service=cast(MessageService, FakeMessageService()),
        interactions=cast(InteractionService, FakeInteractions()),
        plans=cast(ManualPlanRepository, plans or FakePlans()),
        artifacts=run_repo,
        plan_reviews=cast(Any, FakeInteractions()),
        strategies=cast(StrategyCatalog, FakeCatalog()),
        knowledge=cast(KnowledgeService, FakeKnowledge()),
        planning_inputs=cast(PlanningInputService, planning_repo),
        planning_input_repository=cast(PlanningInputRepository, planning_repo),
        feedback=cast(FeedbackService, FakeFeedback()),
        commitments=cast(CommitmentService, FakeCommitments()),
        planning_products=(),
        model_available=True,
        mcp_available=False,
        planning_enabled=True,
        worker=worker,
    )


__all__ = [
    "NOW",
    "ORIGIN",
    "WORKSPACE",
    "FakeCatalog",
    "FakeCommitments",
    "FakeFeedback",
    "FakeInteractions",
    "FakeKnowledge",
    "FakeMessageService",
    "FakeMessageWriter",
    "FakeMessages",
    "FakePlanningInputs",
    "FakePlans",
    "FakeRuns",
    "FakeWorker",
    "components",
    "plan_view",
    "snapshot",
]
