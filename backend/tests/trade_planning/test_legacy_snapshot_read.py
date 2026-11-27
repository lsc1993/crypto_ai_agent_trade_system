# 历史规划快照读取回归：旧版合法指纹可被识别为受控恢复，篡改仍按完整性错误拒绝。
# 使用合成行与真实领域模型，不连接数据库；覆盖 DecimalText 负零规范化和旧上界值。
# pyright: reportPrivateUsage=false
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import cast
from uuid import UUID

import pytest
from pydantic import JsonValue

from app.infrastructure.persistence.models.planning_inputs import (
    PlanningRiskPolicyRecord,
)
from app.infrastructure.persistence.planning_input_repository import (
    _policy_from_row,
)
from app.shared.agent_types import sha256_json
from app.trade_planning.inputs import (
    PlanningIntegrityError,
    PlanningLegacySnapshotError,
)

POOL_ID = UUID("00000000-0000-4000-8000-000000000001")
VERSION_ID = UUID("00000000-0000-4000-8000-000000000002")
DECLARED_AT = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


def _policy_row(
    *,
    max_daily_loss: str = "0",
    max_risk_per_trade: str = "1",
) -> SimpleNamespace:
    content = {
        "pool_id": str(POOL_ID),
        "pool_generation": 0,
        "declared_at": DECLARED_AT.isoformat().replace("+00:00", "Z"),
        "source": "user_declared",
        "max_daily_loss": max_daily_loss,
        "max_risk_per_trade": max_risk_per_trade,
    }
    digest = sha256_json(cast(JsonValue, content))
    document = {
        **content,
        "ref": {"version_id": str(VERSION_ID), "sha256": digest},
    }
    return SimpleNamespace(
        document=document,
        id=VERSION_ID,
        sha256=digest,
        pool_id=POOL_ID,
        pool_generation=0,
        declared_at=DECLARED_AT,
    )


def test_legacy_negative_zero_policy_is_verified_and_reports_recovery() -> None:
    row = _policy_row(max_daily_loss="-0")

    with pytest.raises(PlanningLegacySnapshotError) as caught:
        _policy_from_row(cast(PlanningRiskPolicyRecord, row))

    assert caught.value.code == "planning_legacy_snapshot"


def test_legacy_old_upper_bound_policy_is_verified_and_reports_recovery() -> None:
    row = _policy_row(max_risk_per_trade="1" * 30 + ".1")

    with pytest.raises(PlanningLegacySnapshotError) as caught:
        _policy_from_row(cast(PlanningRiskPolicyRecord, row))

    assert caught.value.code == "planning_legacy_snapshot"


def test_tampered_legacy_document_is_still_an_integrity_error() -> None:
    row = _policy_row(max_daily_loss="-0")
    row.document["max_daily_loss"] = "999"

    with pytest.raises(PlanningIntegrityError):
        _policy_from_row(cast(PlanningRiskPolicyRecord, row))
