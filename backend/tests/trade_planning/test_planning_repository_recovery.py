# 规划仓储读取回归：领域 legacy 错误不能被包装成 503；旧政策不能掩盖缺失成本。
# 使用真实仓储方法和合成行/替身会话，不连接 PostgreSQL，不访问网络或账户。
# pyright: reportPrivateUsage=false
from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID, uuid4

import pytest

from app.infrastructure.persistence.planning_input_repository import (
    SqlAlchemyPlanningInputRepository,
)
from app.trade_planning.inputs import (
    PlanningIntegrityError,
    PlanningLegacySnapshotError,
)
from tests.trade_planning.planning_fixtures import build_request
from tests.trade_planning.test_legacy_snapshot_read import (
    _policy_row as legacy_policy_row,
)
from tests.trade_planning.test_legacy_snapshot_read import (
    _profile_fixture_row,
    _reseal,
    _rule_fixture_row,
)

WORKSPACE_ID = UUID("00000000-0000-4000-8000-000000000010")


class _FakeSession:
    def __init__(self, rows: list[object], cost: object | None = None) -> None:
        self.rows = list(rows)
        self.cost = cost
        self.get_calls = 0

    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    def begin(self) -> _FakeSession:
        return self

    async def scalar(self, _statement: object) -> object | None:
        return self.rows.pop(0)

    async def get(self, _model: object, _key: object) -> object | None:
        self.get_calls += 1
        return self.cost


@dataclass
class _FakeFactory:
    sessions: list[_FakeSession]

    def __call__(self) -> _FakeSession:
        return self.sessions.pop(0)


def _repository(session: _FakeSession) -> SqlAlchemyPlanningInputRepository:
    return SqlAlchemyPlanningInputRepository(cast(Any, _FakeFactory([session])))


def _profile_row() -> SimpleNamespace:
    request = build_request()
    profile = request.profile
    return SimpleNamespace(
        document=profile.model_dump(mode="json", by_alias=False),
        id=profile.ref.version_id,
        sha256=profile.ref.sha256,
        workspace_id=WORKSPACE_ID,
        pool_id=profile.pool_id,
        pool_generation=profile.pool_generation,
        declared_at=profile.declared_at,
        expires_at=profile.expires_at,
    )


def _cost_row() -> SimpleNamespace:
    request = build_request()
    cost = request.costs
    return SimpleNamespace(
        document=cost.model_dump(mode="json", by_alias=False),
        id=cost.ref.version_id,
        sha256=cost.ref.sha256,
        workspace_id=WORKSPACE_ID,
        declared_at=cost.declared_at,
        expires_at=cost.expires_at,
    )


def _pool_row() -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        workspace_id=WORKSPACE_ID,
        generation=2,
    )


@pytest.mark.asyncio
async def test_current_policy_get_preserves_legacy_domain_error() -> None:
    session = _FakeSession([legacy_policy_row(max_daily_loss="-0")])
    repository = _repository(session)

    with pytest.raises(PlanningLegacySnapshotError) as caught:
        await repository.get_current_policy(WORKSPACE_ID)
    assert caught.value.code == "planning_legacy_snapshot"


@pytest.mark.asyncio
async def test_current_profile_get_preserves_legacy_domain_error() -> None:
    row = _profile_fixture_row()
    row.document["available_margin"] = "-0"
    _reseal(row)
    repository = _repository(_FakeSession([row]))

    with pytest.raises(PlanningLegacySnapshotError) as caught:
        await repository.get_current_profile(WORKSPACE_ID)
    assert caught.value.code == "planning_legacy_snapshot"


@pytest.mark.asyncio
async def test_current_policy_get_still_blocks_integrity_error() -> None:
    row = legacy_policy_row(max_daily_loss="-0")
    row.document["max_daily_loss"] = "999"
    repository = _repository(_FakeSession([row]))

    with pytest.raises(PlanningIntegrityError):
        await repository.get_current_policy(WORKSPACE_ID)


@pytest.mark.asyncio
async def test_legacy_policy_does_not_mask_missing_referenced_cost() -> None:
    profile_row = _profile_row()
    policy_row = legacy_policy_row(max_daily_loss="-0")
    rule_row = _rule_fixture_row()
    session = _FakeSession([_pool_row(), profile_row, policy_row, rule_row], cost=None)
    repository = _repository(session)

    with pytest.raises(PlanningIntegrityError):
        await repository.resolve_current_view(WORKSPACE_ID)
    assert session.get_calls == 1


@pytest.mark.asyncio
async def test_legacy_policy_does_not_mask_tampered_referenced_cost() -> None:
    profile_row = _profile_row()
    policy_row = legacy_policy_row(max_daily_loss="-0")
    rule_row = _rule_fixture_row()
    cost_row = _cost_row()
    cost_row.document["entry_fee_rate"] = "0.002"
    session = _FakeSession(
        [_pool_row(), profile_row, policy_row, rule_row],
        cost=cost_row,
    )
    repository = _repository(session)

    with pytest.raises(PlanningIntegrityError):
        await repository.resolve_current_view(WORKSPACE_ID)
    assert session.get_calls == 1


@pytest.mark.asyncio
async def test_legacy_policy_with_valid_cost_returns_legacy_view() -> None:
    profile_row = _profile_row()
    policy_row = legacy_policy_row(max_daily_loss="-0")
    rule_row = _rule_fixture_row()
    session = _FakeSession(
        [_pool_row(), profile_row, policy_row, rule_row],
        cost=_cost_row(),
    )
    repository = _repository(session)

    view = await repository.resolve_current_view(WORKSPACE_ID)

    assert view.legacy is True
    assert view.pool is not None
    assert view.pool.generation == 2
    assert view.current is None
    assert session.get_calls == 1
