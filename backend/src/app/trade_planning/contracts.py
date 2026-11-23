# 定义 T12/T13 确定性手动交易规划的纯契约：规划请求、报价、数量结果、逐项检查、
# 人工实施清单、不可变计划、可实施状态、采纳/占用投影与模型安全投影。所有类型都是
# 不可变 Pydantic 模型，输入是已完成解析的 C3 资料、T01 价格候选和公开规则；
# 不查询数据库、不调用模型、不生成 TradeIntent 或订单。
# 财务值只进入受限规划域；检查、计划引用和模型投影只保存状态、来源和指纹，
# 不把账户或凭证写入日志。数量、费用、保证金使用 Decimal，时间统一为 UTC。
from __future__ import annotations

import re
from datetime import datetime, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, localcontext
from enum import StrEnum
from typing import Literal, Self, cast
from uuid import UUID

from pydantic import Field, JsonValue, field_validator, model_validator

from app.research.strategies.contracts import PriceCandidate, StrategyDirection
from app.shared.agent_types import (
    AgentContractError,
    AgentModel,
    ArtifactRef,
    DecimalText,
    JsonObject,
    ProductKey,
    UtcDateTime,
    VersionRef,
    is_sha256,
    parse_decimal_text,
    require_utc,
    serialize_decimal_text,
    sha256_json,
)
from app.trade_planning.inputs import (
    CostAssumptions,
    PlanningProfileSnapshot,
    PlanningRefs,
    PlanningRiskPolicy,
    QuantityUnit,
    VenueRuleSnapshot,
)

# 当前公开报价只允许作为采纳/重验的短时参考；计划有效期与核验有效期分开。
QUOTE_VALIDITY = timedelta(seconds=60)
# 计算精度远高于输入允许的 30+18 位，避免中间乘除被默认 28 位精度截断。
CALCULATION_PRECISION = 80
# 对外 DecimalText 固定 18 位小数；结算金额向上、收益向下，避免低估风险/高估收益。
SETTLEMENT_PLACES = Decimal("0.000000000000000001")
_MAX_ABS_DECIMAL = Decimal("1" * 30)
_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_CHECK_NAME_PATTERN = r"^[a-z][a-z0-9_]{0,63}$"


# 规划失败必须携带有限原因码；不把上游财务正文、异常栈或供应商细节放进原因。
class PlanningCalculationError(AgentContractError):
    def __init__(self, message: str, *, code: str = "planning_calculation_failed") -> None:
        super().__init__(message, code=code)


# 稳定原因码供检查、清单和后续 T13 readiness 映射；修改值需要同步消费者/测试。
class PlanningReason(StrEnum):
    INPUTS_INCOMPLETE = "planning_inputs_incomplete"
    PROFILE_INCOMPLETE = "profile_incomplete"
    POLICY_INCOMPLETE = "policy_incomplete"
    PROFILE_EXPIRED = "planning_profile_expired"
    COSTS_EXPIRED = "planning_costs_expired"
    RULES_EXPIRED = "planning_rules_expired"
    RULES_NOT_TRADING = "planning_rules_not_trading"
    QUOTE_EXPIRED = "planning_quote_expired"
    CANDIDATE_EXPIRED = "planning_candidate_expired"
    DAILY_RISK_STALE = "daily_risk_declaration_stale"
    COOLDOWN_ACTIVE = "cooldown_active"
    CIRCUIT_BREAKER_ACTIVE = "circuit_breaker_active"
    PRODUCT_UNSUPPORTED = "product_not_supported"
    MARGIN_MODE_UNSUPPORTED = "margin_mode_unsupported"
    POSITION_MODE_UNSUPPORTED = "position_mode_unsupported"
    EXPOSURE_UNKNOWN = "existing_exposure_unknown"
    EXISTING_POSITION_UNSUPPORTED = "existing_position_unsupported"
    OPEN_ORDERS_UNSUPPORTED = "open_orders_unsupported"
    ORDER_TYPE_UNSUPPORTED = "order_type_unsupported"
    TIME_IN_FORCE_UNSUPPORTED = "time_in_force_unsupported"
    LEVERAGE_EXCEEDS_POLICY = "leverage_exceeds_policy"
    PRICE_NOT_ON_TICK = "price_not_on_tick"
    PRICE_TOLERANCE_EXCEEDED = "price_tolerance_exceeded"
    PRICE_OUTSIDE_FILTERS = "price_outside_filters"
    PRICE_GEOMETRY_INVALID = "price_geometry_invalid"
    MARKET_PRICE_BOUND_MISSING = "market_price_bound_missing"
    MARKET_PRICE_BOUND_OUTSIDE_ENTRY = "market_price_bound_outside_entry"
    MARKET_PRICE_BOUND_INCONSISTENT = "market_price_bound_inconsistent"
    UNIT_INCONSISTENT = "quantity_unit_inconsistent"
    QUANTITY_NOT_SIZED = "quantity_not_sized"
    MIN_QUANTITY_NOT_MET = "min_quantity_not_met"
    MIN_NOTIONAL_NOT_MET = "min_notional_not_met"
    MAX_QUANTITY_EXCEEDED = "max_quantity_exceeded"
    MAX_NOTIONAL_EXCEEDED = "max_notional_exceeded"
    RISK_BUDGET_UNAVAILABLE = "risk_budget_unavailable"
    RISK_BUDGET_EXCEEDED = "risk_budget_exceeded"
    REWARD_NOT_POSITIVE = "target_net_reward_not_positive"
    LOSS_NOT_POSITIVE = "stop_path_loss_not_positive"
    REWARD_RISK_BELOW_MIN = "reward_risk_ratio_below_minimum"
    MARGIN_EXCEEDS_AVAILABLE = "initial_margin_exceeds_available"
    MARGIN_EVIDENCE_INCOMPLETE = "margin_evidence_incomplete"
    MARGIN_EVIDENCE_EXPIRED = "margin_evidence_expired"
    MARGIN_PREVIEW_NOT_APPLICABLE = "margin_preview_not_applicable"
    MARGIN_PREVIEW_MISMATCH = "margin_preview_mismatch"
    LIQUIDATION_DISTANCE_UNSAFE = "liquidation_distance_unsafe"
    EXIT_ALLOCATION_INCOMPLETE = "exit_allocation_incomplete"
    EXIT_ORDER_TYPE_UNSUPPORTED = "exit_order_type_unsupported"
    EXIT_QUANTITY_STEP_INVALID = "exit_quantity_step_invalid"
    SIZING_MATERIAL_MISMATCH = "sizing_material_mismatch"
    PRECISION_EXCEEDED = "planning_precision_exceeded"
    CALCULATION_FAILED = "planning_calculation_failed"


class SizingStatus(StrEnum):
    SIZED = "sized"
    BLOCKED = "blocked"


class OrderOperation(StrEnum):
    LIMIT = "limit"
    MARKET = "market"


class CheckStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"


class CheckBasis(StrEnum):
    DETERMINISTIC_CALCULATION = "deterministic_calculation"
    PUBLIC_SOURCE = "public_source"
    USER_DECLARED = "user_declared"


# 核对项来源分层：程序计算不等于交易所账户核实，用户声明也不等于公共 API 核实。
class ChecklistVerification(StrEnum):
    PROGRAM_VERIFIED = "program_verified"
    USER_DECLARED = "user_declared"
    MANUAL_CONFIRMATION_REQUIRED = "manual_confirmation_required"


# 计划可实施状态；由 readiness 纯函数按服务器时刻、代次、采纳与占用派生，
# 不是数据库中的永久 true 字段，也不能由模型输出直接设置。
class PlanReadiness(StrEnum):
    DRAFT = "draft"
    NEEDS_INPUTS = "needs_inputs"
    BLOCKED = "blocked"
    READY_FOR_REVIEW = "ready_for_review"
    READY_FOR_MANUAL_EXECUTION = "ready_for_manual_execution"
    NEEDS_REVALIDATION = "needs_revalidation"
    EXPIRED = "expired"


# 占用状态：active/unresolved 占用同一资金池唯一槽；resolved/released 是不可重开的终态。
class PlanCommitmentState(StrEnum):
    ACTIVE = "active"
    UNRESOLVED = "unresolved"
    RESOLVED_TO_DECLARATION = "resolved_to_declaration"
    RELEASED_UNEXECUTED = "released_unexecuted"
    RESOLVED_AFTER_EXECUTION = "resolved_after_execution"


# 检查名称是 T13/T14 消费的公共集合；新增/删除必须同步 risk_checks、清单完整性和
# 下游 readiness，不能只在一处增加一个“总是 pass”的检查。
PLANNING_CHECK_NAMES: tuple[str, ...] = (
    "profile_complete",
    "policy_complete",
    "profile_current",
    "costs_current",
    "rules_current",
    "quote_current",
    "candidate_current",
    "daily_risk_current",
    "cooldown_inactive",
    "circuit_breaker_inactive",
    "product_supported",
    "existing_exposure_supported",
    "leverage_within_policy",
    "price_grid_valid",
    "order_type_supported",
    "order_time_in_force_supported",
    "market_price_bound_supported",
    "sizing_material_matches",
    "exit_order_types_supported",
    "quantity_sized",
    "min_quantity_met",
    "min_notional_met",
    "max_quantity_respected",
    "max_notional_respected",
    "risk_within_budget",
    "reward_risk_ratio_met",
    "initial_margin_within_capital",
    "margin_evidence_current",
    "margin_evidence_complete",
    "margin_preview_matches",
    "liquidation_distance_safe",
    "stop_exit_quantity_valid",
    "target_exit_quantity_valid",
    "exit_allocation_complete",
)


# 把中间 Decimal 规范到 18 位；向上用于风险/保证金，向下用于收益/比率。
# 超出 C1 数值边界时拒绝，而不是悄悄截断成另一个金额。
def quantize_decimal(value: Decimal, *, direction: Literal["up", "down"]) -> Decimal:
    if not value.is_finite():
        raise PlanningCalculationError(
            "规划计算产生非有限数值",
            code=PlanningReason.PRECISION_EXCEEDED.value,
        )
    rounding = ROUND_CEILING if direction == "up" else ROUND_FLOOR
    try:
        with localcontext() as context:
            context.prec = 100
            quantized = value.quantize(SETTLEMENT_PLACES, rounding=rounding)
        parsed = parse_decimal_text(quantized)
    except (ArithmeticError, ValueError) as error:
        raise PlanningCalculationError(
            "规划计算超出十进制边界",
            code=PlanningReason.PRECISION_EXCEEDED.value,
        ) from error
    if abs(parsed) > _MAX_ABS_DECIMAL:
        raise PlanningCalculationError(
            "规划计算超出十进制边界",
            code=PlanningReason.PRECISION_EXCEEDED.value,
        )
    return parsed


# 解析结果的价格/数量必须为正；阻断结果由调用方显式填写零，不从 None 推断。
def _require_positive(value: Decimal | None, *, field: str) -> None:
    if value is not None and value <= 0:
        raise ValueError(f"{field} 必须大于零")


# 规划专用报价：引用不可变快照，保留观测/失效时刻和可选最大不利成交价。
# 当前价不是成交保证；市场单缺少明确上界时不得进入求解。
class PlanningQuote(AgentModel):
    artifact: ArtifactRef
    price: DecimalText
    observed_at: UtcDateTime
    expires_at: UtcDateTime
    source: str = Field(min_length=1, max_length=200)
    max_adverse_price: DecimalText | None = None

    @field_validator("observed_at", "expires_at")
    @classmethod
    def validate_times(cls, value: datetime) -> datetime:
        return require_utc(value)

    @field_validator("source")
    @classmethod
    def strip_source(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("报价来源不能为空")
        return normalized

    @model_validator(mode="after")
    def validate_quote(self) -> Self:
        _require_positive(self.price, field="报价")
        if self.expires_at <= self.observed_at:
            raise ValueError("报价有效期必须晚于观测时间")
        if self.expires_at > self.observed_at + QUOTE_VALIDITY:
            raise ValueError("报价有效期不能超过观测后 60 秒")
        _require_positive(self.max_adverse_price, field="最大不利成交价")
        return self


# 规划请求在一次评估时刻冻结全部已解析输入。它不是 API DTO：调用方必须先按
# VersionRef 读取并校验版本，不能让纯函数自行查库或读取“最新”版本。
class PlanningRequest(AgentModel):
    candidate: PriceCandidate
    strategy_ref: VersionRef
    refs: PlanningRefs
    profile: PlanningProfileSnapshot
    policy: PlanningRiskPolicy
    rules: VenueRuleSnapshot
    costs: CostAssumptions
    quote: PlanningQuote
    evaluated_at: UtcDateTime
    order_operation: OrderOperation = OrderOperation.LIMIT

    @field_validator("evaluated_at")
    @classmethod
    def validate_evaluated_at(cls, value: datetime) -> datetime:
        return require_utc(value)

    # 所有版本引用必须精确对应内嵌正文；把旧 ref 套到新资料会让指纹和审计失真。
    def _validate_ref_bindings(self) -> None:
        if self.refs.profile != self.profile.ref:
            raise ValueError("规划资料的版本引用与正文不一致")
        if self.refs.policy != self.policy.ref:
            raise ValueError("风险政策的版本引用与正文不一致")
        if self.refs.venue_rules != self.rules.ref:
            raise ValueError("市场规则的版本引用与正文不一致")
        if self.refs.costs != self.costs.ref:
            raise ValueError("成本资料的版本引用与正文不一致")
        if self.profile.costs_ref != self.costs.ref:
            raise ValueError("规划资料关联的成本版本不一致")
        if self.refs.pool_id != self.profile.pool_id or self.refs.pool_id != self.policy.pool_id:
            raise ValueError("规划引用与资料不属于同一资金池")
        # profile/policy 是分别写入的不可变版本，共享池代次会在二者之间/规则刷新时
        # 前进；refs 表示当前池代次，只要求不早于两个版本，不能要求三者完全相等。
        if (
            self.profile.pool_generation > self.refs.pool_generation
            or self.policy.pool_generation > self.refs.pool_generation
        ):
            raise ValueError("规划资料的创建代次不能晚于当前资金池代次")
        if self.rules.product != self.profile.product:
            raise ValueError("市场规则产品与规划资料产品不一致")
        if self.candidate.strategy_ref != self.strategy_ref:
            raise ValueError("价格候选与所选策略版本不一致")

    # 未来观测/声明不能冒充当前资料；这里拒绝明显的时间倒置，具体时效由检查判定。
    def _validate_no_future_inputs(self) -> None:
        if self.quote.observed_at > self.evaluated_at:
            raise ValueError("报价观测时间不能晚于评估时刻")
        if self.profile.declared_at > self.evaluated_at:
            raise ValueError("规划资料声明时间不能晚于评估时刻")
        if self.policy.declared_at > self.evaluated_at:
            raise ValueError("风险政策声明时间不能晚于评估时刻")
        if self.costs.declared_at > self.evaluated_at:
            raise ValueError("成本资料声明时间不能晚于评估时刻")
        if self.rules.observed_at > self.evaluated_at:
            raise ValueError("市场规则观测时间不能晚于评估时刻")
        if self.candidate.evidence_as_of > self.evaluated_at:
            raise ValueError("价格候选证据截止时间不能晚于评估时刻")

    @model_validator(mode="after")
    def validate_request(self) -> Self:
        self._validate_ref_bindings()
        self._validate_no_future_inputs()
        return self

    # 材料指纹绑定候选、精确版本引用、报价引用/时刻和操作选择；不内嵌原始财务值。
    # 评估时刻不是材料版本，刻意不进入指纹：同一报价/资料在有效期内重读应保持同一
    # 材料，T13 的时效由 derive_readiness 的 now 单独判断。
    def material_sha256(self) -> str:
        payload: JsonObject = {
            "candidateId": str(self.candidate.candidate_id),
            "strategyRef": self.strategy_ref.model_dump(mode="json", by_alias=False),
            "refs": self.refs.model_dump(mode="json", by_alias=False),
            "quoteArtifact": self.quote.artifact.model_dump(mode="json", by_alias=False),
            "quoteObservedAt": self.quote.observed_at.isoformat(),
            "quoteExpiresAt": self.quote.expires_at.isoformat(),
            "quotePrice": serialize_decimal_text(self.quote.price),
            "maxAdversePrice": (
                None
                if self.quote.max_adverse_price is None
                else serialize_decimal_text(self.quote.max_adverse_price)
            ),
            "orderOperation": self.order_operation.value,
        }
        return sha256_json(cast(JsonValue, payload))


# 止损/目标/入场价格和数量步长来自规则/候选的交叉结果；只含价格几何，不含金额。
class PriceGeometry(AgentModel):
    entry: DecimalText
    stop: DecimalText
    target: DecimalText
    entry_lower: DecimalText
    trigger: DecimalText
    entry_upper: DecimalText
    quantity_step: DecimalText
    price_tick: DecimalText

    @model_validator(mode="after")
    def validate_geometry(self) -> Self:
        for name in (
            "entry",
            "stop",
            "target",
            "entry_lower",
            "trigger",
            "entry_upper",
            "quantity_step",
            "price_tick",
        ):
            if cast(Decimal, getattr(self, name)) <= 0:
                raise ValueError("价格几何与步长必须为正")
        if not self.entry_lower <= self.trigger <= self.entry_upper:
            raise ValueError("触发价必须位于可执行入场区间")
        return self


# 数量求解结果。status=blocked 时 quantity=0，原因写入 reason_codes；
# 不以 None/默认值冒充已计算，也不让调用方从未完成的中间量继续生成清单。
class SizingResult(AgentModel):
    status: SizingStatus
    material_hash: str
    quantity: DecimalText
    notional: DecimalText
    initial_margin: DecimalText
    stop_path_loss: DecimalText
    target_net_reward: DecimalText
    net_reward_risk_ratio: DecimalText | None
    risk_budget: DecimalText | None
    entry_price: DecimalText | None
    stop_price: DecimalText | None
    target_price: DecimalText | None
    entry_lower: DecimalText | None
    trigger: DecimalText | None
    entry_upper: DecimalText | None
    stop_exit_quantity: DecimalText
    target_exit_quantity: DecimalText
    quantity_step: DecimalText
    price_tick: DecimalText
    expires_at: UtcDateTime
    calculation_version: Literal["manual_sizing_v1"] = "manual_sizing_v1"
    reason_codes: tuple[PlanningReason, ...] = ()

    @field_validator("expires_at")
    @classmethod
    def validate_expiry(cls, value: datetime) -> datetime:
        return require_utc(value)

    @field_validator("material_hash")
    @classmethod
    def validate_material_hash(cls, value: str) -> str:
        if not is_sha256(value):
            raise ValueError("数量结果材料指纹必须是 64 位小写十六进制")
        return value

    @model_validator(mode="after")
    def validate_sizing(self) -> Self:
        if len(set(self.reason_codes)) != len(self.reason_codes):
            raise ValueError("数量求解原因不能重复")
        if self.status is SizingStatus.SIZED:
            if self.quantity <= 0 or self.notional <= 0:
                raise ValueError("已求得数量必须为正")
            if self.stop_path_loss <= 0 or self.target_net_reward <= 0:
                raise ValueError("已求得风险与目标收益必须为正")
            if self.net_reward_risk_ratio is None or self.net_reward_risk_ratio <= 0:
                raise ValueError("已求得净盈亏比必须为正")
            if self.entry_price is None or self.stop_price is None or self.target_price is None:
                raise ValueError("已求得数量必须包含完整价格几何")
            if self.entry_lower is None or self.trigger is None or self.entry_upper is None:
                raise ValueError("已求得数量必须包含可执行入场区间")
            if self.reason_codes:
                raise ValueError("已求得数量不能携带阻断原因")
        else:
            if self.quantity != 0 or self.stop_path_loss != 0 or self.target_net_reward != 0:
                raise ValueError("阻断结果不能包含可执行数量或风险值")
            if not self.reason_codes:
                raise ValueError("阻断结果必须说明原因")
        return self


# 逐项检查只保存状态、来源、时刻和指纹，不复制完整财务载荷；T13 据此派生 readiness。
class ValidationCheck(AgentModel):
    name: str = Field(pattern=_CHECK_NAME_PATTERN)
    required: bool
    status: CheckStatus
    basis: CheckBasis
    source: str = Field(min_length=1, max_length=120)
    time: UtcDateTime | None = None
    material_hash: str
    expires_at: UtcDateTime | None = None
    reason_code: str | None = Field(default=None, pattern=_CODE_PATTERN.pattern)

    @field_validator("time", "expires_at")
    @classmethod
    def validate_times(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return require_utc(value)

    @field_validator("material_hash")
    @classmethod
    def validate_material_hash(cls, value: str) -> str:
        if not is_sha256(value):
            raise ValueError("检查材料指纹必须是 64 位小写十六进制")
        return value

    @model_validator(mode="after")
    def validate_reason(self) -> Self:
        if self.status is CheckStatus.PASS and self.reason_code is not None:
            raise ValueError("通过的检查不能携带失败原因")
        if self.status is not CheckStatus.PASS and self.reason_code is None:
            raise ValueError("未通过的检查必须说明原因")
        return self


# 人工清单条目：required 表示用户实施前必须核对，不等于系统已核验交易所账户。
class ManualChecklistItem(AgentModel):
    code: str = Field(pattern=_CHECK_NAME_PATTERN)
    verification: ChecklistVerification
    required: bool = True


# 异常/操作分支只是人工说明：系统不代用户发单、撤单或调整交易所参数。
class ManualExceptionBranch(AgentModel):
    code: str = Field(pattern=_CHECK_NAME_PATTERN)
    requires_user_action: bool = True
    automatic_order_action: Literal[False] = False
    recalculate_required: bool = False


# 完整手动清单绑定计划材料、数量/价格/保证金、检查结果和分支。
# execution_mode 固定 manual；不提供“可实施”布尔值，避免绕过 T13 的 adoption/时效。
class ManualChecklist(AgentModel):
    material_hash: str
    execution_mode: Literal["manual"] = "manual"
    direction: StrategyDirection
    order_operation: OrderOperation
    order_type: str = Field(pattern=r"^[A-Z][A-Z_]{1,31}$")
    time_in_force: str | None = Field(default=None, pattern=r"^[A-Z][A-Z_]{1,15}$")
    quantity_unit: QuantityUnit
    quantity: DecimalText
    notional: DecimalText
    initial_margin: DecimalText
    stop_path_loss: DecimalText
    target_net_reward: DecimalText
    entry_lower: DecimalText
    trigger: DecimalText
    entry_upper: DecimalText
    planned_entry: DecimalText
    stop_loss: DecimalText
    target: DecimalText
    expires_at: UtcDateTime
    items: tuple[ManualChecklistItem, ...]
    exception_branches: tuple[ManualExceptionBranch, ...]
    blocking_checks: tuple[str, ...]
    checks: tuple[ValidationCheck, ...]

    @field_validator("material_hash")
    @classmethod
    def validate_material_hash(cls, value: str) -> str:
        if not is_sha256(value):
            raise ValueError("清单材料指纹必须是 64 位小写十六进制")
        return value

    @field_validator("expires_at")
    @classmethod
    def validate_expiry(cls, value: datetime) -> datetime:
        return require_utc(value)

    @model_validator(mode="after")
    def validate_checklist(self) -> Self:
        item_codes = tuple(item.code for item in self.items)
        branch_codes = tuple(branch.code for branch in self.exception_branches)
        if len(set(item_codes)) != len(item_codes):
            raise ValueError("人工清单条目不能重复")
        if len(set(branch_codes)) != len(branch_codes):
            raise ValueError("异常分支不能重复")
        expected_blocking = {
            check.name
            for check in self.checks
            if check.required and check.status is not CheckStatus.PASS
        }
        if expected_blocking != set(self.blocking_checks):
            raise ValueError("阻断清单与逐项检查不一致")
        if not self.items or not self.exception_branches or not self.checks:
            raise ValueError("人工清单必须包含操作步骤、异常分支和逐项检查")
        if tuple(check.name for check in self.checks) != PLANNING_CHECK_NAMES:
            raise ValueError("人工清单必须携带完整、固定顺序的检查集合")
        for check in self.checks:
            if check.name == "order_time_in_force_supported":
                expected_required = self.order_operation is OrderOperation.LIMIT
            elif check.name == "market_price_bound_supported":
                expected_required = self.order_operation is OrderOperation.MARKET
            else:
                expected_required = True
            if check.required is not expected_required:
                raise ValueError("人工清单检查的必需性与操作类型不一致")
        if len(set(self.blocking_checks)) != len(self.blocking_checks):
            raise ValueError("阻断清单不能重复")
        return self


# 计划语义指纹：只绑定候选、策略、精确资料版本、操作和市价最大不利价，不绑定报价
# 观测/失效时刻。限价计划重验可以换新报价而不改变已审计划；市价上界属于语义材料。
def plan_material_sha256(
    *,
    candidate: PriceCandidate,
    strategy_ref: VersionRef,
    refs: PlanningRefs,
    order_operation: OrderOperation,
    max_adverse_price: Decimal | None,
    contract_multiplier: Decimal,
    calculation_version: str = "manual_sizing_v1",
) -> str:
    payload: JsonObject = {
        "candidate": cast(JsonValue, candidate.model_dump(mode="json", by_alias=False)),
        "strategyRef": cast(JsonValue, strategy_ref.model_dump(mode="json", by_alias=False)),
        "refs": cast(JsonValue, refs.model_dump(mode="json", by_alias=False)),
        "orderOperation": order_operation.value,
        "maxAdversePrice": (
            None if max_adverse_price is None else serialize_decimal_text(max_adverse_price)
        ),
        "contractMultiplier": serialize_decimal_text(contract_multiplier),
        "calculationVersion": calculation_version,
    }
    return sha256_json(payload)


# 不可变手动计划：保存已计算的完整财务/价格/风险字段，供所属工作台受限读取。
# 模型只接收 ModelPlanProjection，不接收本类型的数量、金额、保证金或风险值。
class ManualTradePlan(AgentModel):
    plan_id: UUID
    pool_id: UUID
    pool_generation: int = Field(ge=0)
    product: ProductKey
    strategy_ref: VersionRef
    candidate: PriceCandidate
    refs: PlanningRefs
    material_hash: str
    order_operation: OrderOperation
    order_type: str = Field(pattern=r"^[A-Z][A-Z_]{1,31}$")
    time_in_force: str | None = Field(default=None, pattern=r"^[A-Z][A-Z_]{1,15}$")
    quantity_unit: QuantityUnit
    contract_multiplier: DecimalText
    quantity: DecimalText
    notional: DecimalText
    initial_margin: DecimalText
    stop_path_loss: DecimalText
    target_net_reward: DecimalText
    net_reward_risk_ratio: DecimalText | None
    entry_price: DecimalText | None
    stop_price: DecimalText | None
    target_price: DecimalText | None
    entry_lower: DecimalText
    trigger: DecimalText
    entry_upper: DecimalText
    stop_exit_quantity: DecimalText
    target_exit_quantity: DecimalText
    quantity_step: DecimalText
    price_tick: DecimalText
    max_adverse_price: DecimalText | None = None
    calculation_version: Literal["manual_sizing_v1"] = "manual_sizing_v1"
    evaluated_at: UtcDateTime
    expires_at: UtcDateTime

    @field_validator("material_hash")
    @classmethod
    def validate_material_hash(cls, value: str) -> str:
        if not is_sha256(value):
            raise ValueError("计划材料指纹必须是 64 位小写十六进制")
        return value

    @field_validator("evaluated_at", "expires_at")
    @classmethod
    def validate_times(cls, value: datetime) -> datetime:
        return require_utc(value)

    @model_validator(mode="after")
    def validate_plan(self) -> Self:
        if self.refs.pool_id != self.pool_id:
            raise ValueError("计划资金池与引用不一致")
        if self.refs.pool_generation != self.pool_generation:
            raise ValueError("计划代次与引用不一致")
        if self.candidate.strategy_ref != self.strategy_ref:
            raise ValueError("计划候选与策略版本不一致")
        if self.order_operation is OrderOperation.MARKET:
            if self.max_adverse_price is None:
                raise ValueError("市价计划必须携带最大不利成交价")
        elif self.max_adverse_price is not None:
            raise ValueError("限价计划不能携带市价最大不利成交价")
        if self.material_hash != self.compute_material_hash():
            raise ValueError("计划材料指纹与内容不一致")
        if self.contract_multiplier <= 0:
            raise ValueError("合约乘数必须大于零")
        for name in (
            "quantity",
            "notional",
            "initial_margin",
            "stop_path_loss",
            "target_net_reward",
            "stop_exit_quantity",
            "target_exit_quantity",
            "quantity_step",
            "price_tick",
            "entry_lower",
            "trigger",
            "entry_upper",
        ):
            if cast(Decimal, getattr(self, name)) < 0:
                raise ValueError(f"计划字段 {name} 不能为负")
        return self

    # 重新计算语义指纹；数据库读取、重验和协调器采纳都用它核对计划未被拼接。
    def compute_material_hash(self) -> str:
        return plan_material_sha256(
            candidate=self.candidate,
            strategy_ref=self.strategy_ref,
            refs=self.refs,
            order_operation=self.order_operation,
            max_adverse_price=self.max_adverse_price,
            contract_multiplier=self.contract_multiplier,
            calculation_version=self.calculation_version,
        )

    # 由 T12 纯计算结果构造计划；拒绝材料不一致的数量或清单，避免拼接不同请求。
    @classmethod
    def build(
        cls,
        *,
        plan_id: UUID,
        request: PlanningRequest,
        size: SizingResult,
        checklist: ManualChecklist,
        evaluated_at: datetime,
    ) -> ManualTradePlan:
        material_hash = request.material_sha256()
        if size.material_hash != material_hash:
            raise PlanningCalculationError(
                "数量结果不属于当前规划材料",
                code=PlanningReason.SIZING_MATERIAL_MISMATCH.value,
            )
        if checklist.material_hash != material_hash:
            raise PlanningCalculationError(
                "人工清单不属于当前规划材料",
                code=PlanningReason.SIZING_MATERIAL_MISMATCH.value,
            )
        if checklist.expires_at != size.expires_at:
            raise PlanningCalculationError(
                "人工清单有效期与数量结果不一致",
                code=PlanningReason.CALCULATION_FAILED.value,
            )
        for name in (
            "quantity",
            "notional",
            "initial_margin",
            "stop_path_loss",
            "target_net_reward",
        ):
            if getattr(checklist, name) != getattr(size, name):
                raise PlanningCalculationError(
                    f"人工清单字段 {name} 与数量结果不一致",
                    code=PlanningReason.CALCULATION_FAILED.value,
                )
        max_adverse = (
            request.quote.max_adverse_price
            if request.order_operation is OrderOperation.MARKET
            else None
        )
        candidate = request.candidate
        return cls(
            plan_id=plan_id,
            pool_id=request.refs.pool_id,
            pool_generation=request.refs.pool_generation,
            product=request.profile.product,
            strategy_ref=request.strategy_ref,
            candidate=candidate,
            refs=request.refs,
            material_hash=plan_material_sha256(
                candidate=candidate,
                strategy_ref=request.strategy_ref,
                refs=request.refs,
                order_operation=request.order_operation,
                max_adverse_price=max_adverse,
                contract_multiplier=request.rules.contract_multiplier,
                calculation_version=size.calculation_version,
            ),
            order_operation=request.order_operation,
            order_type=checklist.order_type,
            time_in_force=checklist.time_in_force,
            quantity_unit=checklist.quantity_unit,
            contract_multiplier=request.rules.contract_multiplier,
            quantity=size.quantity,
            notional=size.notional,
            initial_margin=size.initial_margin,
            stop_path_loss=size.stop_path_loss,
            target_net_reward=size.target_net_reward,
            net_reward_risk_ratio=size.net_reward_risk_ratio,
            entry_price=size.entry_price,
            stop_price=size.stop_price,
            target_price=size.target_price,
            entry_lower=(
                size.entry_lower if size.entry_lower is not None else candidate.entry_lower
            ),
            trigger=size.trigger if size.trigger is not None else candidate.trigger,
            entry_upper=(
                size.entry_upper if size.entry_upper is not None else candidate.entry_upper
            ),
            stop_exit_quantity=size.stop_exit_quantity,
            target_exit_quantity=size.target_exit_quantity,
            quantity_step=size.quantity_step,
            price_tick=size.price_tick,
            max_adverse_price=max_adverse,
            calculation_version=size.calculation_version,
            evaluated_at=evaluated_at,
            expires_at=size.expires_at,
        )


# 采纳记录绑定计划版本、审核材料、资金池代次和交互；不可变，重验不重新采纳。
class PlanAdoption(AgentModel):
    plan_id: UUID
    plan_ref: ArtifactRef
    material_hash: str
    pool_id: UUID
    pool_generation: int = Field(ge=0)
    interaction_id: UUID
    run_id: UUID
    revision: int = Field(ge=1)
    adopted_at: UtcDateTime

    @field_validator("material_hash")
    @classmethod
    def validate_material_hash(cls, value: str) -> str:
        if not is_sha256(value):
            raise ValueError("采纳材料指纹必须是 64 位小写十六进制")
        return value

    @field_validator("adopted_at")
    @classmethod
    def validate_time(cls, value: datetime) -> datetime:
        return require_utc(value)

    @model_validator(mode="after")
    def validate_adoption(self) -> Self:
        if self.plan_ref.artifact_id.int == 0:
            raise ValueError("采纳引用不能使用全零标识")
        return self


# 本地资金池占用记录；不是 TradeIntent 或交易所订单，只用于防止同池重复待实施计划。
class PlanCommitment(AgentModel):
    commitment_id: UUID
    plan_id: UUID
    plan_ref: ArtifactRef
    pool_id: UUID
    pool_generation: int = Field(ge=0)
    state: PlanCommitmentState
    basis: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    created_at: UtcDateTime
    updated_at: UtcDateTime
    resolved_at: UtcDateTime | None = None
    # 已解决占用仍可能有其他独立成交的未协调风险；调用方不能只看 state。
    risk_hold: bool = False

    @field_validator("created_at", "updated_at", "resolved_at")
    @classmethod
    def validate_times(cls, value: datetime | None) -> datetime | None:
        return None if value is None else require_utc(value)

    @model_validator(mode="after")
    def validate_state(self) -> Self:
        occupying = self.state in {
            PlanCommitmentState.ACTIVE,
            PlanCommitmentState.UNRESOLVED,
        }
        if occupying and self.resolved_at is not None:
            raise ValueError("占用中的承诺不能已有解决时间")
        if not occupying and self.resolved_at is None:
            raise ValueError("已解决承诺必须携带解决时间")
        if self.updated_at < self.created_at:
            raise ValueError("承诺更新时间不能早于创建时间")
        return self


# 模型安全投影只含引用、检查和状态；不复制数量、金额、保证金、费率或财务输入。
class ModelCheckProjection(AgentModel):
    name: str = Field(pattern=_CHECK_NAME_PATTERN)
    required: bool
    status: CheckStatus
    reason_code: str | None = Field(default=None, pattern=_CODE_PATTERN.pattern)


class ModelPlanProjection(AgentModel):
    plan_id: UUID
    plan_ref: ArtifactRef
    strategy_ref: VersionRef
    candidate_id: UUID
    product: ProductKey
    direction: StrategyDirection
    order_operation: OrderOperation
    readiness: PlanReadiness
    checks: tuple[ModelCheckProjection, ...]
    expires_at: UtcDateTime

    @field_validator("expires_at")
    @classmethod
    def validate_expiry(cls, value: datetime) -> datetime:
        return require_utc(value)

    @model_validator(mode="after")
    def validate_checks(self) -> Self:
        if tuple(check.name for check in self.checks) != PLANNING_CHECK_NAMES:
            raise ValueError("模型投影必须携带完整、固定顺序的检查集合")
        return self


# 规划服务返回完整受限计划和模型安全投影；采纳/占用只读投影，不在此生效。
class PlanningResult(AgentModel):
    plan: ManualTradePlan
    plan_ref: ArtifactRef
    checks: tuple[ValidationCheck, ...]
    checklist: ManualChecklist
    readiness: PlanReadiness
    model_projection: ModelPlanProjection
    adoption: PlanAdoption | None = None
    commitment: PlanCommitment | None = None
    server_now: UtcDateTime

    @field_validator("server_now")
    @classmethod
    def validate_server_now(cls, value: datetime) -> datetime:
        return require_utc(value)

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if self.model_projection.plan_ref != self.plan_ref:
            raise ValueError("模型投影引用与计划不一致")
        if self.model_projection.plan_id != self.plan.plan_id:
            raise ValueError("模型投影计划标识与计划不一致")
        if self.model_projection.readiness is not self.readiness:
            raise ValueError("模型投影状态与规划结果不一致")
        if self.checklist.checks != self.checks:
            raise ValueError("规划结果清单与逐项检查不一致")
        if self.adoption is not None and self.adoption.plan_id != self.plan.plan_id:
            raise ValueError("采纳记录与计划不一致")
        if self.commitment is not None and self.commitment.plan_id != self.plan.plan_id:
            raise ValueError("占用记录与计划不一致")
        return self


# 授权完整计划视图：只经所属工作台受控读取返回，带服务器时刻与派生状态。
# 不包含私有账户、交易所凭证、可提交订单或自动执行入口。
class ManualPlanView(AgentModel):
    plan: ManualTradePlan
    plan_ref: ArtifactRef
    checklist: ManualChecklist
    checks: tuple[ValidationCheck, ...]
    adoption: PlanAdoption | None
    commitment: PlanCommitment | None
    readiness: PlanReadiness
    server_now: UtcDateTime
    pool_generation: int = Field(ge=0)
    checked_at: UtcDateTime | None
    expires_at: UtcDateTime

    @field_validator("server_now", "checked_at", "expires_at")
    @classmethod
    def validate_times(cls, value: datetime | None) -> datetime | None:
        return None if value is None else require_utc(value)

    @model_validator(mode="after")
    def validate_view(self) -> Self:
        if self.checklist.checks != self.checks:
            raise ValueError("计划视图清单与逐项检查不一致")
        if self.expires_at != self.plan.expires_at:
            raise ValueError("计划视图有效期与计划不一致")
        return self


__all__ = [
    "CALCULATION_PRECISION",
    "PLANNING_CHECK_NAMES",
    "QUOTE_VALIDITY",
    "SETTLEMENT_PLACES",
    "CheckBasis",
    "CheckStatus",
    "ChecklistVerification",
    "ManualChecklist",
    "ManualPlanView",
    "ManualTradePlan",
    "ModelCheckProjection",
    "ModelPlanProjection",
    "PlanAdoption",
    "PlanCommitment",
    "PlanCommitmentState",
    "PlanReadiness",
    "PlanningResult",
    "ManualChecklistItem",
    "ManualExceptionBranch",
    "OrderOperation",
    "PlanningCalculationError",
    "PlanningQuote",
    "PlanningReason",
    "PlanningRequest",
    "PriceGeometry",
    "SizingResult",
    "SizingStatus",
    "ValidationCheck",
    "plan_material_sha256",
    "quantize_decimal",
]
