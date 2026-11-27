# 历史规划快照读取回归：旧版合法指纹可被识别为受控恢复，篡改仍按完整性错误拒绝。
# 使用合成行与真实领域模型，不连接数据库；覆盖 DecimalText 负零规范化和旧上界值。
# pyright: reportPrivateUsage=false
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from pydantic import JsonValue

from app.infrastructure.persistence.models.planning_inputs import (
    PlanningCostRecord,
    PlanningProfileRecord,
    PlanningRiskPolicyRecord,
    PlanningVenueRuleRecord,
)
from app.infrastructure.persistence.planning_input_repository import (
    _cost_from_row,
    _policy_from_row,
    _profile_from_row,
    _rule_from_row,
)
from app.shared.agent_types import sha256_json
from app.trade_planning.inputs import (
    PlanningIntegrityError,
    PlanningLegacySnapshotError,
)
from tests.trade_planning.planning_fixtures import build_request

POOL_ID = UUID("00000000-0000-4000-8000-000000000001")
VERSION_ID = UUID("00000000-0000-4000-8000-000000000002")
DECLARED_AT = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


def _policy_row(
    *,
    max_daily_loss: str = "0",
    max_risk_per_trade: str = "1",
    complete: bool = True,
) -> SimpleNamespace:
    content: dict[str, object] = {
        "pool_id": str(POOL_ID),
        "pool_generation": 0,
        "declared_at": DECLARED_AT.isoformat().replace("+00:00", "Z"),
        "source": "user_declared",
        "max_daily_loss": max_daily_loss,
        "max_risk_per_trade": max_risk_per_trade,
    }
    if complete:
        content.update(
            {
                "max_notional": None,
                "max_quantity": None,
                "max_leverage": None,
                "min_reward_risk_ratio": None,
                "max_portfolio_risk": None,
                "stop_loss_required": None,
                "enforce_cooldown": None,
                "enforce_circuit_breaker": None,
            }
        )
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


def _reseal(row: SimpleNamespace) -> None:
    content = {key: value for key, value in row.document.items() if key != "ref"}
    digest = sha256_json(cast(JsonValue, content))
    row.document["ref"]["sha256"] = digest
    row.sha256 = digest


def _profile_fixture_row() -> SimpleNamespace:
    path = Path(__file__).resolve().parents[1] / "fixtures" / "v1_planning_profile.json"
    fixture = json.loads(path.read_text(encoding="utf-8"))
    payload = cast(dict[str, object], fixture["payload"])
    return SimpleNamespace(
        document=payload,
        id=UUID(cast(str, cast(dict[str, object], payload["ref"])["version_id"])),
        sha256=fixture["sha256"],
        pool_id=UUID(cast(str, payload["pool_id"])),
        pool_generation=cast(int, payload["pool_generation"]),
        declared_at=datetime.fromisoformat(
            cast(str, payload["declared_at"]).replace("Z", "+00:00")
        ),
        expires_at=datetime.fromisoformat(cast(str, payload["expires_at"]).replace("Z", "+00:00")),
    )


def _rule_fixture_row(source: str = "-0") -> SimpleNamespace:
    request = build_request(rules_overrides={"source": source})
    rules = request.rules
    return SimpleNamespace(
        document=rules.model_dump(mode="json", by_alias=False),
        id=rules.ref.version_id,
        sha256=rules.ref.sha256,
        venue=rules.product.venue,
        symbol=str(rules.product.symbol),
        observed_at=rules.observed_at,
        expires_at=rules.expires_at,
        pool_generation=request.refs.pool_generation,
    )


def _cost_fixture_row() -> SimpleNamespace:
    request = build_request()
    cost = request.costs
    return SimpleNamespace(
        document=cost.model_dump(mode="json", by_alias=False),
        id=cost.ref.version_id,
        sha256=cost.ref.sha256,
        workspace_id=uuid4(),
        declared_at=cost.declared_at,
        expires_at=cost.expires_at,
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


def test_legacy_recovery_rejects_replaced_ref_version_id() -> None:
    row = _policy_row(max_daily_loss="-0")
    row.document["ref"]["version_id"] = str(uuid4())

    with pytest.raises(PlanningIntegrityError):
        _policy_from_row(cast(PlanningRiskPolicyRecord, row))


def test_legacy_recovery_rejects_mismatched_row_index() -> None:
    row = _policy_row(max_daily_loss="-0")
    row.pool_generation = 1

    with pytest.raises(PlanningIntegrityError):
        _policy_from_row(cast(PlanningRiskPolicyRecord, row))


def test_legacy_recovery_rejects_unrelated_contract_error() -> None:
    row = _policy_row(max_daily_loss="-0")
    row.document["stop_loss_required"] = "not-a-bool"
    _reseal(row)

    with pytest.raises(PlanningIntegrityError):
        _policy_from_row(cast(PlanningRiskPolicyRecord, row))


def test_legacy_recovery_rejects_extra_ref_fields() -> None:
    row = _policy_row(max_daily_loss="-0")
    row.document["ref"]["unexpected"] = "not-allowed"

    with pytest.raises(PlanningIntegrityError):
        _policy_from_row(cast(PlanningRiskPolicyRecord, row))


def test_rule_text_looking_like_negative_zero_is_not_legacy() -> None:
    row = _rule_fixture_row(source="-0")
    row.document["ref"]["unexpected"] = "not-allowed"

    with pytest.raises(PlanningIntegrityError):
        _rule_from_row(cast(PlanningVenueRuleRecord, row))


def test_rule_with_plain_negative_zero_source_reads_normally() -> None:
    row = _rule_fixture_row(source="-0")

    result = _rule_from_row(cast(PlanningVenueRuleRecord, row))

    assert result.source == "-0"


def test_legacy_rule_upper_bound_preserves_valid_interval() -> None:
    row = _rule_fixture_row(source="synthetic")
    row.document["min_price"] = "2"
    row.document["max_price"] = "1" * 30 + ".1"
    _reseal(row)

    with pytest.raises(PlanningLegacySnapshotError):
        _rule_from_row(cast(PlanningVenueRuleRecord, row))


def test_legacy_rule_invalid_historical_interval_is_rejected() -> None:
    row = _rule_fixture_row(source="synthetic")
    row.document["min_price"] = "1" * 30 + ".1"
    row.document["max_price"] = "2"
    _reseal(row)

    with pytest.raises(PlanningIntegrityError):
        _rule_from_row(cast(PlanningVenueRuleRecord, row))


@pytest.mark.parametrize(
    ("min_price", "max_price", "recoverable"),
    [
        ("1" * 30 + ".2", "1" * 30 + ".1", False),
        ("1" * 30 + ".1", "1" * 30, False),
        ("1" * 30 + ".1", "1" * 30 + ".1", True),
        ("1" * 30, "1" * 30 + ".1", True),
    ],
)
def test_legacy_rule_interval_mapping_preserves_original_order(
    min_price: str,
    max_price: str,
    recoverable: bool,
) -> None:
    row = _rule_fixture_row(source="synthetic")
    row.document["min_price"] = min_price
    row.document["max_price"] = max_price
    _reseal(row)

    expected = PlanningLegacySnapshotError if recoverable else PlanningIntegrityError
    with pytest.raises(expected):
        _rule_from_row(cast(PlanningVenueRuleRecord, row))


@pytest.mark.parametrize("field", ["order_types", "time_in_force"])
def test_legacy_rule_scalar_list_field_is_rejected(field: str) -> None:
    row = _rule_fixture_row(source="synthetic")
    row.document["max_price"] = "1" * 30 + ".1"
    row.document[field] = "LIMIT" if field == "order_types" else "GTC"
    _reseal(row)

    with pytest.raises(PlanningIntegrityError):
        _rule_from_row(cast(PlanningVenueRuleRecord, row))


def test_legacy_rule_accepts_historical_value_above_new_limit() -> None:
    row = _rule_fixture_row(source="synthetic")
    row.document["min_price"] = "2"
    row.document["max_price"] = "1" * 29 + "3"  # M + 2
    _reseal(row)

    with pytest.raises(PlanningLegacySnapshotError):
        _rule_from_row(cast(PlanningVenueRuleRecord, row))


def test_legacy_rule_accepts_tiny_historical_price_tick() -> None:
    row = _rule_fixture_row(source="synthetic")
    row.document["max_price"] = "1" * 30 + ".1"
    row.document["price_tick"] = "0.000000000000000001"
    _reseal(row)

    with pytest.raises(PlanningLegacySnapshotError):
        _rule_from_row(cast(PlanningVenueRuleRecord, row))


def test_legacy_rule_rejects_one_e18_inverted_prices() -> None:
    row = _rule_fixture_row(source="synthetic")
    base = "1" * 30 + ".10000000000000000"
    row.document["min_price"] = base + "2"
    row.document["max_price"] = base + "1"
    _reseal(row)

    with pytest.raises(PlanningIntegrityError):
        _rule_from_row(cast(PlanningVenueRuleRecord, row))


@pytest.mark.parametrize(
    "min_price",
    ["1e1", "2.0000000000000000001"],
)
def test_legacy_rule_rejects_non_historical_decimal_format(min_price: str) -> None:
    row = _rule_fixture_row(source="synthetic")
    row.document["min_price"] = min_price
    row.document["max_price"] = "1" * 30 + ".1"
    _reseal(row)

    with pytest.raises(PlanningIntegrityError):
        _rule_from_row(cast(PlanningVenueRuleRecord, row))


def test_legacy_rule_rejects_noncanonical_decimal_body() -> None:
    row = _rule_fixture_row(source="synthetic")
    row.document["max_price"] = "1" * 30 + ".1"
    row.document["min_price"] = "02.00"
    _reseal(row)

    with pytest.raises(PlanningIntegrityError):
        _rule_from_row(cast(PlanningVenueRuleRecord, row))


def test_legacy_rule_rejects_noncanonical_source_body() -> None:
    row = _rule_fixture_row(source="synthetic")
    row.document["max_price"] = "1" * 30 + ".1"
    row.document["source"] = " synthetic "
    _reseal(row)

    with pytest.raises(PlanningIntegrityError):
        _rule_from_row(cast(PlanningVenueRuleRecord, row))


def test_legacy_profile_accepts_tiny_planning_capital() -> None:
    row = _profile_fixture_row()
    row.document["available_margin"] = "-0"
    row.document["planning_capital"] = "0.000000000000000001"
    _reseal(row)

    with pytest.raises(PlanningLegacySnapshotError):
        _profile_from_row(cast(PlanningProfileRecord, row))


def test_legacy_profile_accepts_historical_capital_above_limit() -> None:
    row = _profile_fixture_row()
    row.document["available_margin"] = "-0"
    row.document["planning_capital"] = "1" * 29 + "3"
    _reseal(row)

    with pytest.raises(PlanningLegacySnapshotError):
        _profile_from_row(cast(PlanningProfileRecord, row))


def test_legacy_profile_rejects_scientific_notation() -> None:
    row = _profile_fixture_row()
    row.document["available_margin"] = "-0"
    row.document["planning_capital"] = "1e1"
    _reseal(row)

    with pytest.raises(PlanningIntegrityError):
        _profile_from_row(cast(PlanningProfileRecord, row))


def test_legacy_cost_rejects_rate_above_one() -> None:
    row = _cost_fixture_row()
    row.document["entry_fee_rate"] = "-0"
    row.document["stop_exit_fee_rate"] = "1.000000000000000001"
    _reseal(row)

    with pytest.raises(PlanningIntegrityError):
        _cost_from_row(cast(PlanningCostRecord, row))


@pytest.mark.parametrize("evidence_leverage", ["1" * 30, "1" * 29 + "2"])
def test_legacy_profile_rejects_leverage_mismatch(
    evidence_leverage: str,
) -> None:
    row = _profile_fixture_row()
    row.document["leverage"] = "1" * 29 + "3"  # M + 2
    evidence = cast(dict[str, object], row.document["margin_evidence"])
    evidence["leverage"] = evidence_leverage
    _reseal(row)

    with pytest.raises(PlanningIntegrityError):
        _profile_from_row(cast(PlanningProfileRecord, row))


def test_legacy_profile_accepts_matching_historical_leverage() -> None:
    row = _profile_fixture_row()
    row.document["leverage"] = "1" * 29 + "3"
    evidence = cast(dict[str, object], row.document["margin_evidence"])
    evidence["leverage"] = "1" * 29 + "3"
    _reseal(row)

    with pytest.raises(PlanningLegacySnapshotError):
        _profile_from_row(cast(PlanningProfileRecord, row))


def test_legacy_cost_rejects_noncanonical_source_body() -> None:
    row = _cost_fixture_row()
    row.document["entry_fee_rate"] = "-0"
    row.document["source"] = " synthetic "
    _reseal(row)

    with pytest.raises(PlanningIntegrityError):
        _cost_from_row(cast(PlanningCostRecord, row))


def test_legacy_policy_omitting_default_fields_is_rejected() -> None:
    row = _policy_row(max_daily_loss="-0", complete=False)

    with pytest.raises(PlanningIntegrityError):
        _policy_from_row(cast(PlanningRiskPolicyRecord, row))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("stop_loss_required", 1),
        ("enforce_cooldown", "true"),
        ("pool_generation", False),
        ("pool_generation", 0.0),
    ],
)
def test_legacy_policy_rejects_noncanonical_json_types(
    field: str,
    value: object,
) -> None:
    row = _policy_row(max_daily_loss="-0")
    row.document[field] = value
    _reseal(row)

    with pytest.raises(PlanningIntegrityError):
        _policy_from_row(cast(PlanningRiskPolicyRecord, row))


def test_legacy_policy_accepts_canonical_boolean() -> None:
    row = _policy_row(max_daily_loss="-0")
    row.document["stop_loss_required"] = True
    _reseal(row)

    with pytest.raises(PlanningLegacySnapshotError):
        _policy_from_row(cast(PlanningRiskPolicyRecord, row))


def test_legacy_profile_active_cooldown_without_deadline_is_rejected() -> None:
    row = _profile_fixture_row()
    row.document["available_margin"] = "-0"
    row.document["cooldown_status"] = "active"
    row.document["cooldown_until"] = None
    _reseal(row)

    with pytest.raises(PlanningIntegrityError):
        _profile_from_row(cast(PlanningProfileRecord, row))


def test_legacy_cost_with_legal_negative_zero_recovers() -> None:
    row = _cost_fixture_row()
    row.document["entry_fee_rate"] = "-0"
    _reseal(row)

    with pytest.raises(PlanningLegacySnapshotError):
        _cost_from_row(cast(PlanningCostRecord, row))


def test_legacy_cost_expiry_beyond_local_limit_is_rejected() -> None:
    row = _cost_fixture_row()
    row.document["entry_fee_rate"] = "-0"
    expires_at = cast(datetime, row.declared_at) + timedelta(hours=24)
    row.document["expires_at"] = expires_at.isoformat().replace("+00:00", "Z")
    row.expires_at = expires_at
    _reseal(row)

    with pytest.raises(PlanningIntegrityError):
        _cost_from_row(cast(PlanningCostRecord, row))


def test_tampered_legacy_document_is_still_an_integrity_error() -> None:
    row = _policy_row(max_daily_loss="-0")
    row.document["max_daily_loss"] = "999"

    with pytest.raises(PlanningIntegrityError):
        _policy_from_row(cast(PlanningRiskPolicyRecord, row))


def test_current_zero_changed_to_negative_zero_with_original_fingerprint_is_rejected() -> None:
    row = _policy_row(max_daily_loss="0")
    row.document["max_daily_loss"] = "-0"

    with pytest.raises(PlanningIntegrityError):
        _policy_from_row(cast(PlanningRiskPolicyRecord, row))


def test_profile_zero_changed_to_negative_zero_with_original_fingerprint_is_rejected() -> None:
    row = _profile_fixture_row()
    row.document["planning_capital"] = "-0"

    with pytest.raises(PlanningIntegrityError):
        _profile_from_row(cast(PlanningProfileRecord, row))


@pytest.mark.parametrize(
    "reader",
    [
        _profile_from_row,
        _policy_from_row,
        _cost_from_row,
        _rule_from_row,
    ],
)
def test_each_row_reader_checks_raw_fingerprint_before_decoding(
    reader: Callable[[Any], object],
) -> None:
    row = SimpleNamespace(
        document={
            "ref": {"version_id": str(VERSION_ID), "sha256": "a" * 64},
            "value": "0",
        },
        id=VERSION_ID,
        sha256="a" * 64,
    )
    with pytest.raises(PlanningIntegrityError):
        reader(cast(Any, row))
