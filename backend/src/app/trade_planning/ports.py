# 声明 T13 手动计划仓储、候选/报价读取端口和领域错误。
# 领域服务只依赖协议，不导入 SQLAlchemy、数据库模型或具体公开源客户端；
# 生产适配器负责在服务端构造输入、检查租约和持久化，模型不能提供最终数量或财务值。
from __future__ import annotations

from typing import Protocol
from uuid import UUID

from app.agent_runs.segments import ExecutionContext, RunFence
from app.research.strategies.contracts import PriceCandidate
from app.shared.agent_types import AgentContractError, ArtifactRef, ProductKey, VersionRef
from app.trade_planning.contracts import (
    ManualChecklist,
    ManualPlanView,
    ManualTradePlan,
    PlanningQuote,
    ValidationCheck,
)
from app.trade_planning.input_repository import PlanningPool
from app.trade_planning.inputs import (
    CostAssumptions,
    PlanningProfileSnapshot,
    PlanningRiskPolicy,
    VenueRuleSnapshot,
)


class ManualPlanError(AgentContractError):
    def __init__(self, message: str, *, code: str = "manual_plan_invalid") -> None:
        super().__init__(message, code=code)


class ManualPlanNotFoundError(ManualPlanError):
    def __init__(self, message: str = "手动计划不存在") -> None:
        super().__init__(message, code="manual_plan_not_found")


class ManualPlanFenceError(ManualPlanError):
    def __init__(self, message: str = "计划写入租约已失效") -> None:
        super().__init__(message, code="manual_plan_lease_lost")


class ManualPlanConflictError(ManualPlanError):
    def __init__(self, message: str, *, code: str = "manual_plan_conflict") -> None:
        super().__init__(message, code=code)


class ManualPlanStorageError(ManualPlanError):
    def __init__(self, message: str = "手动计划存储不可用") -> None:
        super().__init__(message, code="manual_plan_storage_unavailable")


# 规划服务只读输入端口；不要求实现写入方法，避免测试替身伪造资料创建能力。
class PlanningInputReader(Protocol):
    async def get_pool(self, workspace_id: UUID) -> PlanningPool | None: ...

    async def get_profile(
        self,
        workspace_id: UUID,
        ref: VersionRef,
    ) -> PlanningProfileSnapshot | None: ...

    async def get_policy(
        self,
        workspace_id: UUID,
        ref: VersionRef,
    ) -> PlanningRiskPolicy | None: ...

    async def get_venue_rules(
        self,
        workspace_id: UUID,
        ref: VersionRef,
    ) -> VenueRuleSnapshot | None: ...

    async def get_costs(
        self,
        workspace_id: UUID,
        ref: VersionRef,
    ) -> CostAssumptions | None: ...


# 计划草案/重验版本仓储；stage 必须校验 fence，采纳与占用只由协调器事务应用。
class ManualPlanRepository(Protocol):
    async def stage(
        self,
        fence: RunFence,
        plan: ManualTradePlan,
        checklist: ManualChecklist,
        checks: tuple[ValidationCheck, ...],
    ) -> ArtifactRef: ...

    # 重验专用写入：在版本同一事务内记录 run/revision 幂等标记；同一重验 run 重排或
    # 重领时直接复用已持久化版本，不再次取价或追加第二个检查版本。
    async def stage_revalidation(
        self,
        fence: RunFence,
        plan: ManualTradePlan,
        checklist: ManualChecklist,
        checks: tuple[ValidationCheck, ...],
    ) -> ArtifactRef: ...

    async def read(self, workspace_id: UUID, plan_id: UUID) -> ManualPlanView | None: ...

    async def read_version(
        self,
        workspace_id: UUID,
        plan_ref: ArtifactRef,
    ) -> ManualPlanView | None: ...


# 候选读取端口：服务按当前执行上下文的策略版本和候选标识读取已校验候选。
# 生产实现必须绑定当前修订/证据，不能接受模型直接提交的价格或候选内容。
class PlanningCandidateSource(Protocol):
    async def load_candidate(
        self,
        context: ExecutionContext,
        candidate_id: str,
    ) -> PriceCandidate: ...


# 报价读取端口：服务按当前执行上下文和产品读取短时公开报价；不读取私有账户或订单。
class PlanningQuoteSource(Protocol):
    async def load_quote(
        self,
        context: ExecutionContext,
        product: ProductKey,
    ) -> PlanningQuote: ...


__all__ = [
    "ManualPlanConflictError",
    "ManualPlanError",
    "ManualPlanFenceError",
    "ManualPlanNotFoundError",
    "ManualPlanRepository",
    "ManualPlanStorageError",
    "PlanningCandidateSource",
    "PlanningInputReader",
    "PlanningQuoteSource",
]
