# 验证 T13 手动执行反馈：未知不补零、部分成交保留剩余风险、只有完整闭合样本计算成本后收益。
# 测试使用合成计划引用和成交资料；不访问数据库、模型、私有账户或订单服务。
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.research.strategies.contracts import StrategyDirection
from app.shared.agent_types import ArtifactRef
from app.trade_planning.feedback import (
    ExecutionFeedback,
    FeedbackDeviation,
    calculate_net_profit,
)
from tests.trade_planning.planning_fixtures import NOW


def _artifact() -> ArtifactRef:
    return ArtifactRef(artifact_id=uuid4(), sha256="a" * 64)


def _feedback(**overrides: object) -> ExecutionFeedback:
    payload: dict[str, object] = {
        "request_id": uuid4(),
        "plan_ref": _artifact(),
        "expected_pool_generation": 1,
        "executed": True,
        "entry_quantity": "1",
        "entry_price": "100",
        "entry_fee": "0.1",
        "exit_quantity": "1",
        "exit_price": "110",
        "exit_fee": "0.1",
        "funding_fee": "0.05",
        "other_fee": "0.05",
        "entry_at": NOW,
        "exit_at": NOW + timedelta(hours=1),
        "deviations": (),
    }
    payload.update(overrides)
    return ExecutionFeedback.model_validate(payload)


def test_complete_closed_long_trade_computes_cost_after_profit() -> None:
    feedback = _feedback()

    assert calculate_net_profit(feedback, StrategyDirection.LONG) == Decimal("9.70")
    assert feedback.is_partial is False
    assert feedback.remaining_quantity is None


def test_complete_closed_short_trade_uses_inverse_price_direction() -> None:
    feedback = _feedback(entry_price="100", exit_price="90")

    assert calculate_net_profit(feedback, StrategyDirection.SHORT) == Decimal("9.70")
    assert calculate_net_profit(feedback, StrategyDirection.LONG) == Decimal("-10.30")


def test_net_profit_includes_contract_multiplier() -> None:
    feedback = _feedback()

    assert calculate_net_profit(
        feedback,
        StrategyDirection.LONG,
        contract_multiplier=Decimal("10"),
    ) == Decimal("99.70")


def test_incomplete_closed_trade_net_profit_is_none() -> None:
    missing_exit = _feedback(exit_quantity=None, exit_price=None, exit_fee=None)

    assert calculate_net_profit(missing_exit, StrategyDirection.LONG) is None
    assert missing_exit.is_partial is False


def test_partial_fill_retains_remaining_risk_and_does_not_report_closed_profit() -> None:
    feedback = _feedback(exit_quantity="0.4", exit_price="110")

    assert feedback.is_partial is True
    assert feedback.remaining_quantity == Decimal("0.6")
    assert calculate_net_profit(feedback, StrategyDirection.LONG) is None


def test_unknown_execution_is_not_treated_as_zero_or_unexecuted() -> None:
    feedback = _feedback(
        executed=None,
        entry_quantity=None,
        entry_price=None,
        entry_fee=None,
        exit_quantity=None,
        exit_price=None,
        exit_fee=None,
        funding_fee=None,
        other_fee=None,
        entry_at=None,
        exit_at=None,
    )

    assert feedback.executed is None
    assert calculate_net_profit(feedback, StrategyDirection.LONG) is None
    assert feedback.is_partial is False


def test_missing_any_cost_prevents_profit_claim() -> None:
    for field in ("entry_fee", "exit_fee", "funding_fee", "other_fee"):
        feedback = _feedback(**{field: None})
        assert calculate_net_profit(feedback, StrategyDirection.LONG) is None, field


def test_unexecuted_feedback_cannot_carry_fills() -> None:
    with pytest.raises(ValidationError):
        _feedback(executed=False, entry_quantity="1")


def test_feedback_rejects_overfill_negative_fees_and_inverted_times() -> None:
    with pytest.raises(ValidationError):
        _feedback(exit_quantity="1.1")
    with pytest.raises(ValidationError):
        _feedback(entry_fee="-0.1")
    with pytest.raises(ValidationError):
        _feedback(exit_at=NOW - timedelta(minutes=1))


def test_feedback_deviation_is_bounded_and_labeled() -> None:
    deviation = FeedbackDeviation(
        field="entry_price",
        planned_value="100",
        actual_value="100.5",
    )
    feedback = _feedback(deviations=(deviation,))

    assert feedback.deviations[0].field == "entry_price"
    assert feedback.source_type == "user_reported"
