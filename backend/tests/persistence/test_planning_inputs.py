# 验证 C3 规划资料的 PostgreSQL 实现：单池代次、请求幂等、并发写入、时效与不可变版本。
# 测试使用专用测试库的随机 schema，只写入合成资金/费率/保证金资料。
# 并发用例通过两个独立服务实例竞争同一工作台池，证明数据库锁与唯一约束而非 UI 防重。
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Protocol, cast
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.infrastructure.persistence.models.planning_inputs import (
    PlanningCostRecord,
    PlanningInputRequestRecord,
    PlanningPoolRecord,
    PlanningProfileRecord,
    PlanningRiskPolicyRecord,
    PlanningVenueRuleRecord,
)
from app.infrastructure.persistence.planning_input_repository import (
    SqlAlchemyPlanningInputRepository,
)
from app.research.strategies.contracts import (
    PriceCandidate,
    PriceRounding,
    StrategyCandidateState,
    StrategyDirection,
)
from app.shared.agent_types import ArtifactRef, ProductKey, VersionRef
from app.trade_planning.contracts import OrderOperation, PlanningQuote, PlanningRequest
from app.trade_planning.input_repository import PublicRuleReader
from app.trade_planning.input_service import PlanningInputService
from app.trade_planning.inputs import (
    CostAssumptions,
    CostAssumptionsDraft,
    MarginEvidenceDraft,
    PlanningGenerationConflictError,
    PlanningInputError,
    PlanningProfileDraft,
    PlanningProfileSnapshot,
    PlanningRequestConflictError,
    PlanningRiskPolicy,
    PlanningRiskPolicyDraft,
    PlanningRuleUnavailableError,
    VenueRuleSnapshot,
)
from app.trade_planning.sizing import calculate_size

NOW = datetime(2026, 11, 9, 12, tzinfo=UTC)


# 读取首轮 tip 实际生成的资料快照和请求结果；只用于历史兼容回归。
def _fixture(name: str) -> dict[str, object]:
    path = Path(__file__).resolve().parents[1] / "fixtures" / name
    return json.loads(path.read_text(encoding="utf-8"))


# 解析 fixture 中的 UTC ISO 时间，避免测试依赖本机时区。
def _fixture_time(value: object) -> datetime:
    assert isinstance(value, str)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# 写入首轮/第二轮实际生成的请求、结果、资金池、成本和资料行；返回重放所需引用。
async def _seed_request_fixture(
    database: Database,
    name: str,
) -> tuple[UUID, UUID, VersionRef, dict[str, object]]:
    fixture = _fixture(name)
    payload_value = fixture["result"]
    assert isinstance(payload_value, dict)
    payload = cast(dict[str, object], payload_value)
    draft_value = fixture["draft"]
    assert isinstance(draft_value, dict)
    draft = cast(dict[str, object], draft_value)
    cost_value = fixture["cost"]
    assert isinstance(cost_value, dict)
    cost_payload = cast(dict[str, object], cost_value)
    workspace_id = UUID(str(fixture["workspace_id"]))
    request_id = UUID(str(fixture["request_id"]))
    ref = VersionRef.model_validate(payload["ref"])
    pool_id = UUID(str(payload["pool_id"]))
    cost = CostAssumptions.model_validate(cost_payload)

    async with database.session_factory() as session, session.begin():
        session.add(
            PlanningPoolRecord(
                id=pool_id,
                workspace_id=workspace_id,
                generation=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            PlanningCostRecord(
                id=cost.ref.version_id,
                workspace_id=workspace_id,
                pool_id=pool_id,
                pool_generation=1,
                document=cost_payload,
                sha256=cost.ref.sha256,
                declared_at=cost.declared_at,
                expires_at=cost.expires_at,
                created_at=NOW,
            )
        )
        session.add(
            PlanningProfileRecord(
                id=ref.version_id,
                workspace_id=workspace_id,
                pool_id=pool_id,
                pool_generation=1,
                document=payload,
                sha256=str(fixture["profile_sha"]),
                declared_at=_fixture_time(payload["declared_at"]),
                expires_at=_fixture_time(payload["expires_at"]),
                created_at=NOW,
            )
        )
        session.add(
            PlanningInputRequestRecord(
                request_id=request_id,
                workspace_id=workspace_id,
                action="create_profile",
                request_sha256=str(fixture["request_sha"]),
                result=payload,
                created_at=NOW,
            )
        )
    return workspace_id, request_id, ref, draft


class Database(Protocol):
    session_factory: async_sessionmaker[AsyncSession]


# 可推进 UTC 时钟；资料过期与当日损益日期必须按服务端时钟判断。
@dataclass
class MutableClock:
    value: datetime = NOW

    def __call__(self) -> datetime:
        return self.value

    def advance(self, delta: timedelta) -> None:
        self.value += delta


# 构造首期支持产品；动态研究币种不会自动进入规划目录。
def _product(symbol: str = "BTCUSDT") -> ProductKey:
    return ProductKey(
        venue="binance_usdm",
        symbol=symbol,
        settlement="USDT",
        kind="linear_perpetual",
    )


# 构造完整合成费率草稿；调用方可覆盖费率以证明新 profile 使用新成本版本。
def _cost_draft(
    clock: MutableClock,
    *,
    entry_fee_rate: str = "0.0004",
) -> CostAssumptionsDraft:
    return CostAssumptionsDraft.model_validate(
        {
            "entry_fee_rate": entry_fee_rate,
            "stop_exit_fee_rate": "0.0004",
            "target_exit_fee_rate": "0.0004",
            "slippage_rate": "0.0005",
            "spread_rate": "0.0001",
            "holding_cost_rate": "0.0001",
            "slippage_upper_bound": "0.001",
            "spread_upper_bound": "0.0002",
            "holding_cost_upper_bound": "0.0002",
            "source": "合成费率资料",
            "valid_until": clock.value + timedelta(minutes=30),
        }
    )


# 构造完整合成保证金证据草稿；始终标记为用户声明而非 API 核实。
def _margin_draft(clock: MutableClock) -> MarginEvidenceDraft:
    return MarginEvidenceDraft.model_validate(
        {
            "margin_mode": "isolated",
            "leverage": "2",
            "applicable_notional": "5000",
            "maintenance_margin_rate": "0.005",
            "required_margin": "250",
            "liquidation_price_reference": "40000",
            "trigger_price_basis": "mark_price",
            "source": "合成交易所界面预览",
            "valid_until": clock.value + timedelta(minutes=30),
        }
    )


# 构造完整规划资料草稿；默认全部关键项显式，缺项测试单独覆盖。
def _profile_draft(
    clock: MutableClock,
    *,
    cost_entry_fee_rate: str = "0.0004",
    daily_risk_as_of: date | None = None,
    cooldown_status: str | None = "none",
    cooldown_until: datetime | None = None,
    include_costs: bool = True,
    include_margin: bool = True,
) -> PlanningProfileDraft:
    return PlanningProfileDraft.model_validate(
        {
            "product": _product().model_dump(mode="json"),
            "planning_capital": "10000",
            "available_margin": "5000",
            "remaining_single_trade_risk": "100",
            "remaining_daily_loss": "300",
            "remaining_portfolio_risk": "500",
            "existing_position_notional": "0",
            "existing_position_margin": "0",
            "existing_position_risk": "0",
            "open_order_notional": "0",
            "open_order_margin": "0",
            "open_order_risk": "0",
            "daily_risk_as_of": (
                clock.value.date() if daily_risk_as_of is None else daily_risk_as_of
            ),
            "cooldown_status": cooldown_status,
            "cooldown_until": cooldown_until,
            "circuit_breaker_active": False,
            "leverage": "2",
            "margin_mode": "isolated",
            "position_mode": "one_way",
            "margin_evidence": (
                _margin_draft(clock).model_dump(mode="json") if include_margin else None
            ),
            "costs": (
                _cost_draft(clock, entry_fee_rate=cost_entry_fee_rate).model_dump(mode="json")
                if include_costs
                else None
            ),
        }
    )


# 构造完整风险政策草稿；所有金额、比例和杠杆显式给出。
def _policy_draft() -> PlanningRiskPolicyDraft:
    return PlanningRiskPolicyDraft.model_validate(
        {
            "max_risk_per_trade": "100",
            "max_notional": "5000",
            "max_quantity": "2",
            "max_leverage": "3",
            "min_reward_risk_ratio": "1.5",
            "max_daily_loss": "300",
            "max_portfolio_risk": "500",
            "stop_loss_required": True,
            "enforce_cooldown": True,
            "enforce_circuit_breaker": True,
        }
    )


# 构造公开规则快照；tick 可覆盖以验证 resolve_refs 使用最新规则版本。
def _rule_snapshot(
    clock: MutableClock,
    *,
    price_tick: str = "0.10",
    product: ProductKey | None = None,
) -> VenueRuleSnapshot:
    observed_at = clock.value
    return VenueRuleSnapshot.build(
        version_id=uuid4(),
        product=product or _product(),
        contract_multiplier="1",
        quantity_unit="base_asset",
        price_tick=price_tick,
        min_price="556.80",
        max_price="4529764",
        quantity_step="0.001",
        min_quantity="0.001",
        max_quantity="1000",
        market_min_quantity="0.001",
        market_max_quantity="120",
        market_quantity_step="0.001",
        min_notional="100",
        trading_status="TRADING",
        order_types=("LIMIT", "MARKET", "STOP_MARKET", "TAKE_PROFIT_MARKET"),
        time_in_force=("GTC", "IOC", "FOK"),
        observed_at=observed_at,
        expires_at=observed_at + timedelta(minutes=60),
        source="binance_usdm_public_exchange_info",
    )


# 按顺序返回预置规则快照的替身读取器；不联网，也不模拟未声明私有接口。
@dataclass
class QueueRuleReader:
    clock: MutableClock
    ticks: list[str] = field(default_factory=lambda: ["0.10"])
    calls: int = 0

    async def load(self, product: ProductKey) -> VenueRuleSnapshot:
        index = min(self.calls, len(self.ticks) - 1)
        self.calls += 1
        return _rule_snapshot(self.clock, price_tick=self.ticks[index], product=product)


# 首次成功、之后上游不可用的替身；用于证明同键重放先于公开源重读。
@dataclass
class FailingAfterFirstReader:
    clock: MutableClock
    calls: int = 0

    async def load(self, product: ProductKey) -> VenueRuleSnapshot:
        self.calls += 1
        if self.calls > 1:
            raise PlanningRuleUnavailableError("合成上游不可用")
        return _rule_snapshot(self.clock, price_tick="0.10", product=product)


# 组装使用同一时钟的仓储与领域服务；规则读取器只用于 refresh 入口。
def _service(
    database: Database,
    clock: MutableClock,
    *,
    reader: PublicRuleReader | None = None,
) -> tuple[PlanningInputService, SqlAlchemyPlanningInputRepository]:
    repository = SqlAlchemyPlanningInputRepository(database.session_factory, clock=clock)
    service = PlanningInputService(
        repository,
        rule_reader=reader or QueueRuleReader(clock),
        clock=clock,
    )
    return service, repository


async def _prepare_complete_refs(
    database: Database,
    clock: MutableClock,
    *,
    reader: PublicRuleReader | None = None,
) -> tuple[
    PlanningInputService,
    SqlAlchemyPlanningInputRepository,
    UUID,
    PlanningProfileSnapshot,
    PlanningRiskPolicy,
    VenueRuleSnapshot,
]:
    service, repository = _service(database, clock, reader=reader)
    workspace_id = uuid4()
    profile = await service.create_profile(
        workspace_id,
        _profile_draft(clock),
        request_id=uuid4(),
        expected_generation=0,
    )
    policy = await service.create_policy(
        workspace_id,
        _policy_draft(),
        request_id=uuid4(),
        expected_generation=1,
    )
    rules = await service.refresh_venue_rules(
        workspace_id,
        _product(),
        request_id=uuid4(),
    )
    return service, repository, workspace_id, profile, policy, rules


@pytest.mark.asyncio
async def test_pool_and_refs_view_distinguishes_three_states_in_one_read(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    service, _ = _service(migrated_database, clock)
    workspace_id = uuid4()

    assert await service.get_pool_and_refs(workspace_id) == (None, None)

    # 只有资料/池、尚未补齐政策与规则时，仍要返回真实池代次和空 refs。
    profile = await service.create_profile(
        workspace_id,
        _profile_draft(clock),
        request_id=uuid4(),
        expected_generation=0,
    )
    pool, refs = await service.get_pool_and_refs(workspace_id)
    assert pool is not None and pool.generation == 1
    assert refs is None

    # 政策与规则补齐后，同一读取返回同代次的池与完整 refs。
    await service.create_policy(
        workspace_id,
        _policy_draft(),
        request_id=uuid4(),
        expected_generation=1,
    )
    await service.refresh_venue_rules(workspace_id, _product(), request_id=uuid4())
    completed_pool, completed_refs = await service.get_pool_and_refs(workspace_id)
    assert completed_pool is not None and completed_refs is not None
    assert completed_refs.profile == profile.ref
    assert completed_refs.pool_generation == completed_pool.generation


@pytest.mark.asyncio
async def test_profile_and_policy_versions_are_idempotent_and_advance_generation(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    service, repository = _service(migrated_database, clock)
    workspace_id = uuid4()
    draft = _profile_draft(clock)
    request_id = uuid4()

    profile = await service.create_profile(
        workspace_id,
        draft,
        request_id=request_id,
        expected_generation=0,
    )
    assert profile.pool_generation == 1
    assert profile.is_complete is True

    replay = await service.create_profile(
        workspace_id,
        draft,
        request_id=request_id,
        expected_generation=0,
    )
    assert replay.ref == profile.ref
    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 1

    policy_request = uuid4()
    policy = await service.create_policy(
        workspace_id,
        _policy_draft(),
        request_id=policy_request,
        expected_generation=1,
    )
    assert policy.pool_generation == 2
    policy_replay = await service.create_policy(
        workspace_id,
        _policy_draft(),
        request_id=policy_request,
        expected_generation=1,
    )
    assert policy_replay.ref == policy.ref
    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 2


@pytest.mark.asyncio
async def test_stale_generation_and_reused_request_id_are_rejected(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    service, repository = _service(migrated_database, clock)
    workspace_id = uuid4()
    first_request = uuid4()
    await service.create_profile(
        workspace_id,
        _profile_draft(clock),
        request_id=first_request,
        expected_generation=0,
    )

    with pytest.raises(PlanningGenerationConflictError):
        await service.create_profile(
            workspace_id,
            _profile_draft(clock),
            request_id=uuid4(),
            expected_generation=0,
        )

    # 同一请求键不能换成另一份资料；即使代次正确也拒绝。
    with pytest.raises(PlanningRequestConflictError):
        await service.create_profile(
            workspace_id,
            _profile_draft(clock, cost_entry_fee_rate="0.0005"),
            request_id=first_request,
            expected_generation=1,
        )

    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 1


@pytest.mark.asyncio
async def test_resolve_refs_requires_complete_current_versions(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    service, repository = _service(migrated_database, clock)
    workspace_id = uuid4()

    incomplete = await service.create_profile(
        workspace_id,
        _profile_draft(clock, include_costs=False, include_margin=False),
        request_id=uuid4(),
        expected_generation=0,
    )
    assert incomplete.is_complete is False
    policy = await service.create_policy(
        workspace_id,
        _policy_draft(),
        request_id=uuid4(),
        expected_generation=1,
    )
    rules = await service.refresh_venue_rules(
        workspace_id,
        _product(),
        request_id=uuid4(),
    )
    assert await service.resolve_refs(workspace_id) is None

    # 完整资料产生新 profile 和成本版本，四个引用齐备后才可组合 PlanningRefs。
    complete = await service.create_profile(
        workspace_id,
        _profile_draft(clock),
        request_id=uuid4(),
        expected_generation=3,
    )
    assert complete.is_complete is True
    refs = await service.resolve_refs(workspace_id)
    assert refs is not None
    assert refs.profile == complete.ref
    assert refs.policy == policy.ref
    assert refs.venue_rules == rules.ref
    assert refs.costs == complete.costs_ref
    assert refs.pool_generation == 4
    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 4


@pytest.mark.asyncio
async def test_legacy_profile_and_request_replay_are_version_aware(
    migrated_database: Database,
) -> None:
    profile_fixture = _fixture("v1_planning_profile.json")
    request_fixture = _fixture("v1_planning_request.json")
    payload_value = profile_fixture["payload"]
    assert isinstance(payload_value, dict)
    payload = cast(dict[str, object], payload_value)
    request_draft_value = request_fixture["draft"]
    assert isinstance(request_draft_value, dict)
    request_draft = cast(dict[str, object], request_draft_value)
    cost_payload_value = request_fixture["cost"]
    assert isinstance(cost_payload_value, dict)
    cost_payload = cast(dict[str, object], cost_payload_value)
    workspace_id = UUID(str(request_fixture["workspace_id"]))
    request_id = UUID(str(request_fixture["request_id"]))
    request_sha = str(request_fixture["request_sha"])
    profile_sha = str(request_fixture["profile_sha"])
    ref = VersionRef.model_validate(payload["ref"])
    pool_id = UUID(str(payload["pool_id"]))
    cost = CostAssumptions.model_validate(cost_payload)

    async with migrated_database.session_factory() as session, session.begin():
        session.add(
            PlanningPoolRecord(
                id=pool_id,
                workspace_id=workspace_id,
                generation=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        # 先显式写入资金池，满足成本/资料行的外键，不依赖 ORM 隐式排序。
        await session.flush()
        session.add(
            PlanningCostRecord(
                id=cost.ref.version_id,
                workspace_id=workspace_id,
                pool_id=pool_id,
                pool_generation=1,
                document=cost_payload,
                sha256=cost.ref.sha256,
                declared_at=cost.declared_at,
                expires_at=cost.expires_at,
                created_at=NOW,
            )
        )
        session.add(
            PlanningProfileRecord(
                id=ref.version_id,
                workspace_id=workspace_id,
                pool_id=pool_id,
                pool_generation=1,
                document=payload,
                sha256=profile_sha,
                declared_at=_fixture_time(payload["declared_at"]),
                expires_at=_fixture_time(payload["expires_at"]),
                created_at=NOW,
            )
        )
        session.add(
            PlanningInputRequestRecord(
                request_id=request_id,
                workspace_id=workspace_id,
                action="create_profile",
                request_sha256=request_sha,
                result=payload,
                created_at=NOW,
            )
        )

    clock = MutableClock()
    repository = SqlAlchemyPlanningInputRepository(migrated_database.session_factory, clock=clock)
    service = PlanningInputService(repository, clock=clock)
    stored = await repository.get_profile(workspace_id, ref)
    assert stored is not None
    assert stored.ref == ref
    assert stored.cooldown_status is None
    assert stored.is_complete is False

    current = await repository.resolve_current(workspace_id)
    assert current is not None
    assert current.profile.ref == ref
    assert current.profile.is_complete is False
    assert current.costs is not None and current.costs.ref == cost.ref
    assert await service.resolve_refs(workspace_id) is None

    # 旧请求指纹不含 cooldown_status；同键同参重放必须命中旧结果并保留 generation。
    replayed = await service.create_profile(
        workspace_id,
        PlanningProfileDraft.model_validate(request_draft),
        request_id=request_id,
        expected_generation=0,
    )
    assert replayed.ref == ref
    assert replayed.is_complete is False
    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 1


@pytest.mark.asyncio
async def test_v1_request_with_cooldown_deadline_replays_then_strictly_rejects_new_key(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    workspace_id, request_id, ref, draft_payload = await _seed_request_fixture(
        migrated_database,
        "v1_planning_request_with_cooldown.json",
    )
    service, repository = _service(migrated_database, clock)
    draft = PlanningProfileDraft.model_validate(draft_payload)

    # 已提交首轮请求必须绕过新版首次写入严格校验，按旧格式重放。
    replayed = await service.create_profile(
        workspace_id,
        draft,
        request_id=request_id,
        expected_generation=0,
    )
    assert replayed.ref == ref
    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 1

    # 同一旧载荷使用新请求键首次写入时，仍必须执行新版严格冷却校验。
    with pytest.raises(PlanningInputError):
        await service.create_profile(
            workspace_id,
            draft,
            request_id=uuid4(),
            expected_generation=1,
        )
    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 1


@pytest.mark.asyncio
async def test_v2_request_with_explicit_null_status_replays_and_conflicts(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    workspace_id, request_id, ref, draft_payload = await _seed_request_fixture(
        migrated_database,
        "v2_planning_request_null_cooldown.json",
    )
    service, repository = _service(migrated_database, clock)
    draft = PlanningProfileDraft.model_validate(draft_payload)
    assert draft.cooldown_status is None

    # 第二轮指纹显式包含 cooldown_status:null；不能按首轮缺字段格式误判冲突。
    replayed = await service.create_profile(
        workspace_id,
        draft,
        request_id=request_id,
        expected_generation=0,
    )
    assert replayed.ref == ref
    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 1

    # 财务值、嵌套资料或显式状态变化都改变请求参数，同键必须冲突。
    changed_financial = PlanningProfileDraft.model_validate(
        {**draft_payload, "planning_capital": "10001"}
    )
    with pytest.raises(PlanningRequestConflictError):
        await service.create_profile(
            workspace_id,
            changed_financial,
            request_id=request_id,
            expected_generation=0,
        )
    margin = draft_payload["margin_evidence"]
    assert isinstance(margin, dict)
    margin_payload = cast(dict[str, object], margin)
    changed_nested = PlanningProfileDraft.model_validate(
        {
            **draft_payload,
            "margin_evidence": {**margin_payload, "source": "改变后的合成来源"},
        }
    )
    with pytest.raises(PlanningRequestConflictError):
        await service.create_profile(
            workspace_id,
            changed_nested,
            request_id=request_id,
            expected_generation=0,
        )
    changed_status = PlanningProfileDraft.model_validate(
        {**draft_payload, "cooldown_status": "none"}
    )
    with pytest.raises(PlanningRequestConflictError):
        await service.create_profile(
            workspace_id,
            changed_status,
            request_id=request_id,
            expected_generation=0,
        )

    # 工作台或操作不同也必须拒绝，不能因 request_id 相同而串用。
    with pytest.raises(PlanningRequestConflictError):
        await service.create_profile(
            uuid4(),
            draft,
            request_id=request_id,
            expected_generation=0,
        )
    with pytest.raises(PlanningRequestConflictError):
        await service.create_policy(
            workspace_id,
            _policy_draft(),
            request_id=request_id,
            expected_generation=1,
        )

    # 相同载荷使用新请求键仍是合法的新版首次写入；未知状态保持不完整。
    new_profile = await service.create_profile(
        workspace_id,
        draft,
        request_id=uuid4(),
        expected_generation=1,
    )
    assert new_profile.ref != ref
    assert new_profile.is_complete is False
    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 2


@pytest.mark.asyncio
async def test_concurrent_identical_request_replay_keeps_single_commit(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    workspace_id, request_id, ref, draft_payload = await _seed_request_fixture(
        migrated_database,
        "v2_planning_request_null_cooldown.json",
    )
    service, repository = _service(migrated_database, clock)
    draft = PlanningProfileDraft.model_validate(draft_payload)
    results = await asyncio.gather(
        service.create_profile(
            workspace_id,
            draft,
            request_id=request_id,
            expected_generation=0,
        ),
        service.create_profile(
            workspace_id,
            draft,
            request_id=request_id,
            expected_generation=0,
        ),
        return_exceptions=True,
    )
    replayed = [item for item in results if isinstance(item, PlanningProfileSnapshot)]
    assert len(replayed) == 2
    assert all(item.ref == ref for item in replayed)
    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 1
    async with migrated_database.session_factory() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(PlanningInputRequestRecord)
            .where(PlanningInputRequestRecord.workspace_id == workspace_id)
        )
    assert count == 1


@pytest.mark.asyncio
async def test_unknown_cooldown_blocks_refs_until_explicitly_declared(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    service, _ = _service(migrated_database, clock)
    workspace_id = uuid4()
    unknown = await service.create_profile(
        workspace_id,
        _profile_draft(clock, cooldown_status=None),
        request_id=uuid4(),
        expected_generation=0,
    )
    assert unknown.cooldown_status is None
    assert unknown.is_complete is False
    await service.create_policy(
        workspace_id,
        _policy_draft(),
        request_id=uuid4(),
        expected_generation=1,
    )
    await service.refresh_venue_rules(
        workspace_id,
        _product(),
        request_id=uuid4(),
    )
    assert await service.resolve_refs(workspace_id) is None

    # 显式“无冷却”才形成完整资料；未知状态不能因 deadline 为空自动通过。
    complete = await service.create_profile(
        workspace_id,
        _profile_draft(clock, cooldown_status="none"),
        request_id=uuid4(),
        expected_generation=await _generation(service, workspace_id),
    )
    assert complete.is_complete is True
    assert await service.resolve_refs(workspace_id) is not None


@pytest.mark.asyncio
async def test_resolve_rejects_expired_profile_and_stale_daily_declaration(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    service, _, workspace_id, _, _, _ = await _prepare_complete_refs(migrated_database, clock)
    assert await service.resolve_refs(workspace_id) is not None

    clock.advance(timedelta(minutes=16))
    assert await service.resolve_refs(workspace_id) is None

    # 新资料即使未过期，昨日亏损声明也不能用于今日规划。
    stale = await service.create_profile(
        workspace_id,
        _profile_draft(
            clock,
            daily_risk_as_of=clock.value.date() - timedelta(days=1),
        ),
        request_id=uuid4(),
        expected_generation=await _generation(service, workspace_id),
    )
    assert stale.is_expired(clock.value) is False
    assert await service.resolve_refs(workspace_id) is None


@pytest.mark.asyncio
async def test_new_policy_invalidates_generation_and_latest_versions_are_used(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    service, repository, workspace_id, profile, first_policy, rules = await _prepare_complete_refs(
        migrated_database, clock
    )
    first_refs = await service.resolve_refs(workspace_id)
    assert first_refs is not None

    new_policy = await service.create_policy(
        workspace_id,
        _policy_draft(),
        request_id=uuid4(),
        expected_generation=3,
    )
    assert new_policy.ref != first_policy.ref
    refs = await service.resolve_refs(workspace_id)
    assert refs is not None
    assert refs.policy == new_policy.ref
    assert refs.profile == profile.ref
    assert refs.pool_generation == 4

    # 旧版本仍按引用读取，不被新政策覆盖；新 profile 关联新的成本版本。
    old_cost = await repository.get_costs(workspace_id, profile.costs_ref)
    assert old_cost is not None
    new_profile = await service.create_profile(
        workspace_id,
        _profile_draft(clock, cost_entry_fee_rate="0.0005"),
        request_id=uuid4(),
        expected_generation=4,
    )
    new_refs = await service.resolve_refs(workspace_id)
    assert new_refs is not None
    assert new_refs.profile == new_profile.ref
    assert new_refs.costs == new_profile.costs_ref
    assert new_refs.costs != profile.costs_ref
    new_cost = await repository.get_costs(workspace_id, new_profile.costs_ref)
    assert new_cost is not None
    assert new_cost.entry_fee_rate == Decimal("0.0005")
    assert old_cost.entry_fee_rate == Decimal("0.0004")
    assert rules.ref == first_refs.venue_rules


@pytest.mark.asyncio
async def test_venue_rule_versions_are_immutable_and_latest_is_used(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    reader = QueueRuleReader(clock, ticks=["0.10", "0.20", "0.50"])
    service, repository = _service(migrated_database, clock, reader=reader)
    workspace_id = uuid4()
    await service.create_profile(
        workspace_id,
        _profile_draft(clock),
        request_id=uuid4(),
        expected_generation=0,
    )
    await service.create_policy(
        workspace_id,
        _policy_draft(),
        request_id=uuid4(),
        expected_generation=1,
    )
    first = await service.refresh_venue_rules(
        workspace_id,
        _product(),
        request_id=uuid4(),
    )
    second = await service.refresh_venue_rules(
        workspace_id,
        _product(),
        request_id=uuid4(),
    )
    assert first.ref != second.ref
    assert first.price_tick == Decimal("0.10")
    assert second.price_tick == Decimal("0.20")

    refs = await service.resolve_refs(workspace_id)
    assert refs is not None
    assert refs.venue_rules == second.ref
    assert refs.pool_generation == 4
    stored_first = await repository.get_venue_rules(workspace_id, first.ref)
    assert stored_first is not None and stored_first.price_tick == Decimal("0.10")

    # 直接 UPDATE 规则版本必须被数据库触发器拒绝。
    async with migrated_database.session_factory() as session:
        with pytest.raises(DBAPIError, match="immutable"):
            await session.execute(
                update(PlanningVenueRuleRecord).values(document=PlanningVenueRuleRecord.document)
            )


@pytest.mark.asyncio
async def test_duplicate_rule_refresh_request_replays_first_snapshot(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    reader = QueueRuleReader(clock, ticks=["0.10", "0.20"])
    service, repository = _service(migrated_database, clock, reader=reader)
    workspace_id = uuid4()
    await service.create_profile(
        workspace_id,
        _profile_draft(clock),
        request_id=uuid4(),
        expected_generation=0,
    )
    await service.create_policy(
        workspace_id,
        _policy_draft(),
        request_id=uuid4(),
        expected_generation=1,
    )
    request_id = uuid4()
    first = await service.refresh_venue_rules(
        workspace_id,
        _product(),
        request_id=request_id,
    )
    replay = await service.refresh_venue_rules(
        workspace_id,
        _product(),
        request_id=request_id,
    )
    assert replay.ref == first.ref
    assert replay.price_tick == Decimal("0.10")
    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 3


@pytest.mark.asyncio
async def test_rule_refresh_replay_precedes_public_reader(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    reader = FailingAfterFirstReader(clock)
    service, repository = _service(migrated_database, clock, reader=reader)
    workspace_id = uuid4()
    await service.create_profile(
        workspace_id,
        _profile_draft(clock),
        request_id=uuid4(),
        expected_generation=0,
    )
    await service.create_policy(
        workspace_id,
        _policy_draft(),
        request_id=uuid4(),
        expected_generation=1,
    )
    request_id = uuid4()
    first = await service.refresh_venue_rules(
        workspace_id,
        _product(),
        request_id=request_id,
    )
    assert reader.calls == 1

    # 上游第二次不可用，但已提交请求必须先重放，不能重新采集。
    replay = await service.refresh_venue_rules(
        workspace_id,
        _product(),
        request_id=request_id,
    )
    assert replay.ref == first.ref
    assert reader.calls == 1
    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 3

    # 同键不同产品在读取公开源前按请求冲突拒绝。
    with pytest.raises(PlanningRequestConflictError):
        await service.refresh_venue_rules(
            workspace_id,
            _product("ETHUSDT"),
            request_id=request_id,
        )
    assert reader.calls == 1

    # 新请求键仍须真实刷新；上游失败时不写入版本或推进代次。
    with pytest.raises(PlanningRuleUnavailableError):
        await service.refresh_venue_rules(
            workspace_id,
            _product(),
            request_id=uuid4(),
        )
    assert reader.calls == 2
    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 3


@pytest.mark.asyncio
async def test_concurrent_same_key_rule_refresh_is_single_commit(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    reader = QueueRuleReader(clock, ticks=["0.10"])
    service, repository = _service(migrated_database, clock, reader=reader)
    workspace_id = uuid4()
    await service.create_profile(
        workspace_id,
        _profile_draft(clock),
        request_id=uuid4(),
        expected_generation=0,
    )
    await service.create_policy(
        workspace_id,
        _policy_draft(),
        request_id=uuid4(),
        expected_generation=1,
    )
    request_id = uuid4()
    results = await asyncio.gather(
        service.refresh_venue_rules(workspace_id, _product(), request_id=request_id),
        service.refresh_venue_rules(workspace_id, _product(), request_id=request_id),
        return_exceptions=True,
    )
    snapshots = [item for item in results if isinstance(item, VenueRuleSnapshot)]
    assert len(snapshots) == 2
    assert snapshots[0].ref == snapshots[1].ref
    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 3
    async with migrated_database.session_factory() as session:
        count = await session.scalar(select(func.count()).select_from(PlanningInputRequestRecord))
    assert count == 3


@pytest.mark.asyncio
async def test_concurrent_profile_creation_allows_one_generation_writer(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    service, repository = _service(migrated_database, clock)
    workspace_id = uuid4()
    draft = _profile_draft(clock)

    results = await asyncio.gather(
        service.create_profile(
            workspace_id,
            draft,
            request_id=uuid4(),
            expected_generation=0,
        ),
        service.create_profile(
            workspace_id,
            draft,
            request_id=uuid4(),
            expected_generation=0,
        ),
        return_exceptions=True,
    )
    successes = [item for item in results if isinstance(item, PlanningProfileSnapshot)]
    conflicts = [item for item in results if isinstance(item, PlanningGenerationConflictError)]
    assert len(successes) == 1
    assert len(conflicts) == 1

    pool = await repository.get_pool(workspace_id)
    assert pool is not None and pool.generation == 1
    async with migrated_database.session_factory() as session:
        profile_count = await session.scalar(
            select(func.count()).select_from(PlanningProfileRecord)
        )
        request_count = await session.scalar(
            select(func.count()).select_from(PlanningInputRequestRecord)
        )
    assert profile_count == 1
    assert request_count == 1


@pytest.mark.asyncio
async def test_planning_version_tables_reject_update_and_delete(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    service, _, workspace_id, _, _, _ = await _prepare_complete_refs(migrated_database, clock)
    assert await service.resolve_refs(workspace_id) is not None

    statements = (
        update(PlanningProfileRecord).values(document=PlanningProfileRecord.document),
        delete(PlanningProfileRecord),
        update(PlanningCostRecord).values(document=PlanningCostRecord.document),
        delete(PlanningRiskPolicyRecord),
        update(PlanningInputRequestRecord).values(result=PlanningInputRequestRecord.result),
    )
    for statement in statements:
        async with migrated_database.session_factory() as session:
            with pytest.raises(DBAPIError, match="immutable"):
                await session.execute(statement)


# 读取当前池代次作为下一次乐观并发写入的期望值；仅测试辅助，不替代生产 API。
async def _generation(service: PlanningInputService, workspace_id: UUID) -> int:
    pool = await service.get_pool(workspace_id)
    assert pool is not None
    return pool.generation


# R1 回归：T03 的 profile/policy 分别写入并刷新规则后，resolve_refs 返回的当前
# 池代次可以晚于两个版本的创建代次；T12 必须原样接受该引用，不能要求三者相等。
@pytest.mark.asyncio
async def test_t12_accepts_t03_resolved_refs_after_generation_advances(
    migrated_database: Database,
) -> None:
    clock = MutableClock()
    service, repository, workspace_id, profile, policy, rules = await _prepare_complete_refs(
        migrated_database, clock
    )
    refs = await service.resolve_refs(workspace_id)
    assert refs is not None
    assert profile.pool_generation == 1
    assert policy.pool_generation == 2
    assert refs.pool_generation == 3
    assert profile.costs_ref is not None
    costs = await repository.get_costs(workspace_id, profile.costs_ref)
    assert costs is not None

    strategy_ref = VersionRef(version_id=uuid4(), sha256="a" * 64)
    candidate = PriceCandidate.build(
        strategy_ref=strategy_ref,
        parameters_sha256="b" * 64,
        evaluator_id="technical_breakout_v1",
        evaluator_version="1.0.0",
        evidence_sha256="c" * 64,
        evidence_as_of=clock.value,
        direction=StrategyDirection.LONG,
        entry_lower=Decimal("600"),
        trigger=Decimal("600"),
        entry_upper=Decimal("600"),
        stop_loss=Decimal("590"),
        target=Decimal("620"),
        valid_until=clock.value + timedelta(minutes=20),
        state=StrategyCandidateState.TRIGGERED,
        price_rounding=PriceRounding.STRICT,
    )
    quote = PlanningQuote(
        artifact=ArtifactRef(artifact_id=uuid4(), sha256="d" * 64),
        price=Decimal("600"),
        observed_at=clock.value,
        expires_at=clock.value + timedelta(seconds=50),
        source="合成公开报价",
    )
    request = PlanningRequest(
        candidate=candidate,
        strategy_ref=strategy_ref,
        refs=refs,
        profile=profile,
        policy=policy,
        rules=rules,
        costs=costs,
        quote=quote,
        evaluated_at=clock.value,
        order_operation=OrderOperation.LIMIT,
    )

    assert request.refs == refs
    assert request.profile.pool_generation == 1
    assert request.policy.pool_generation == 2
    assert calculate_size(request).material_hash == request.material_sha256()
