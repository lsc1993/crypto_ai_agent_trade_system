# T14 受限 API 的输入/输出 DTO：统一 camelCase、精确字段和不可变安全投影。
# 输入 DTO 只接受服务端已定义的版本/运行/计划字段；输出不把 ORM 行或原始模型响应直接暴露。
# 财务字段只出现在授权 manual plan/资料视图；事件、产物和模型上下文使用不同投影。
from __future__ import annotations

from uuid import UUID

from pydantic import Field, model_validator

from app.agent_runs.contracts import RunInput, RunSnapshot
from app.agent_runs.events import RunEventPage
from app.agent_runs.messages import RecordedUserMessage
from app.market.contracts import MarketTimeframe
from app.market.symbols import ResearchSymbol
from app.reports.interactive import InteractiveArtifactView
from app.research.knowledge.contracts import KnowledgeImport, KnowledgeVersion
from app.research.strategies.contracts import (
    StrategyCapability,
    StrategyComponent,
    StrategyDraft,
    StrategyKind,
    StrategyVersion,
)
from app.shared.agent_types import (
    AgentModel,
    JsonObject,
    PageQuery,
    ProductKey,
    UtcDateTime,
    VersionRef,
)
from app.trade_planning.inputs import (
    PlanningProfileDraft,
    PlanningProfileSnapshot,
    PlanningRefs,
    PlanningRiskPolicy,
    PlanningRiskPolicyDraft,
    VenueRuleSnapshot,
)


# 实际可确认的模型/供应商信息不在此回显；只暴露可用性与不可用原因。
class AgentCapabilitiesView(AgentModel):
    enabled: bool
    model_available: bool
    mcp_available: bool
    planning_products: tuple[ProductKey, ...] = ()
    monitoring: bool = False
    unavailable_reasons: tuple[str, ...] = ()


# bootstrap 响应只含 CSRF 与到期时间；会话 ID 只存在 HttpOnly Cookie，不回数据库/日志。
class AgentSessionView(AgentModel):
    csrf_token: str = Field(min_length=16, max_length=512)
    expires_at: UtcDateTime


# 通用分页响应；items 的具体类型由各路径精确绑定，不通过未校验 JSON 透传。
class PageView[ItemT](AgentModel):
    items: tuple[ItemT, ...]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total: int = Field(ge=0)


class AgentRunPage(PageView[RunSnapshot]):
    pass


class MessagePage(PageView[RecordedUserMessage]):
    pass


class CancelAgentRunInput(AgentModel):
    request_id: UUID
    expected_version: int = Field(ge=0)


class ManualPlanRevalidationInput(AgentModel):
    request_id: UUID
    # 对应计划读取时的当前资金池 generation；不是计划版本号。
    expected_version: int = Field(ge=0)


# --- 策略目录 -----------------------------------------------------------------


# 草稿正文与 StrategyDraft 同字段；API 不接收草稿的 stateVersion 作为权威代次。
class StrategyDraftContent(AgentModel):
    strategy_id: UUID
    name: str = Field(min_length=1, max_length=200)
    method_text: str = Field(min_length=1, max_length=20_000)
    kind: StrategyKind
    components: tuple[StrategyComponent, ...] = Field(default=(), max_length=32)
    composition_rules: str | None = Field(default=None, max_length=5_000)
    parameter_schema: JsonObject
    supported_symbols: tuple[ResearchSymbol, ...] = Field(min_length=1, max_length=50)
    supported_timeframes: tuple[MarketTimeframe, ...] = Field(min_length=1, max_length=4)
    warmup_candles: int = Field(ge=0, le=10_000)
    evaluator_id: str = Field(pattern=r"[a-z][a-z0-9_]{2,63}$")
    capabilities: tuple[StrategyCapability, ...] = Field(min_length=1)
    risk_notes: str = Field(min_length=1, max_length=5_000)

    # 用同一内容构造领域草稿；draft_id/state_version 只能由服务端/仓储决定。
    def to_draft(self, *, draft_id: UUID, state_version: int) -> StrategyDraft:
        content = self.model_dump(
            mode="python",
            by_alias=False,
            include=set(StrategyDraftContent.model_fields),
        )
        return StrategyDraft(draft_id=draft_id, state_version=state_version, **content)


class StrategyDraftCreate(StrategyDraftContent):
    request_id: UUID
    draft_id: UUID


class StrategyDraftUpdate(StrategyDraftContent):
    request_id: UUID
    expected_version: int = Field(ge=0)


class StrategyPublishInput(AgentModel):
    request_id: UUID
    expected_version: int = Field(ge=0)


class CommandMeta(AgentModel):
    request_id: UUID
    expected_version: int = Field(ge=0)


# --- 知识库 -------------------------------------------------------------------


class KnowledgeImportInput(KnowledgeImport):
    request_id: UUID


class KnowledgePublishInput(AgentModel):
    request_id: UUID
    expected_version: int = Field(ge=0)
    ref: VersionRef


class KnowledgeArchiveInput(CommandMeta):
    pass


# --- 本地规划资料/政策 ---------------------------------------------------------


class PlanningProfileCreate(PlanningProfileDraft):
    request_id: UUID
    expected_generation: int = Field(ge=0)


class PlanningRiskPolicyCreate(PlanningRiskPolicyDraft):
    request_id: UUID
    expected_generation: int = Field(ge=0)


class PlanningProfileView(AgentModel):
    profile: PlanningProfileSnapshot | None
    pool_id: UUID
    pool_generation: int = Field(ge=0)


class PlanningRiskPolicyView(AgentModel):
    policy: PlanningRiskPolicy | None


# 当前池代次与完整 refs；首次无 pool 时 poolId 为 null、generation=0，客户端用 0 建首版。
class PlanningPoolView(AgentModel):
    pool_id: UUID | None
    generation: int = Field(ge=0)
    refs: PlanningRefs | None = None


class VenueRuleRefreshInput(AgentModel):
    request_id: UUID
    product: ProductKey


class VenueRuleView(AgentModel):
    rule: VenueRuleSnapshot


# --- 启动任务 -----------------------------------------------------------------


class StartAgentRun(RunInput):
    """浏览器启动任务；planning 引用必须是服务端已创建的 C3 精确版本。"""

    @model_validator(mode="after")
    def reject_browser_revalidation(self) -> StartAgentRun:
        # 重验只能通过受控 /manual-plans/{id}/revalidations 入口创建，普通任务不能伪装。
        if self.revalidate_plan_id is not None:
            raise ValueError("普通任务不能直接指定重验计划")
        return self


# 复用领域安全投影的响应别名；保留显式名称便于路由引用。
AgentRunView = RunSnapshot
InteractiveArtifactPage = tuple[InteractiveArtifactView, ...]
KnowledgeVersionView = KnowledgeVersion
StrategyVersionView = StrategyVersion
EventsPageView = RunEventPage
PageQueryView = PageQuery


__all__ = [
    "AgentCapabilitiesView",
    "AgentRunPage",
    "AgentRunView",
    "AgentSessionView",
    "CancelAgentRunInput",
    "CommandMeta",
    "EventsPageView",
    "InteractiveArtifactPage",
    "KnowledgeArchiveInput",
    "KnowledgeImportInput",
    "KnowledgePublishInput",
    "KnowledgeVersionView",
    "ManualPlanRevalidationInput",
    "MessagePage",
    "PageView",
    "PlanningProfileCreate",
    "PlanningProfileView",
    "PlanningPoolView",
    "PlanningRiskPolicyCreate",
    "PlanningRiskPolicyView",
    "StartAgentRun",
    "StrategyDraftCreate",
    "StrategyDraftUpdate",
    "StrategyPublishInput",
    "StrategyVersionView",
    "VenueRuleRefreshInput",
    "VenueRuleView",
]
