# C1 DecimalText 边界回归：验证后端解析使用高精度比较，且负零统一序列化为 "0"。
# 这些测试只覆盖共享十进制契约，不依赖数据库、Agent、模型或交易执行。
from decimal import Decimal

import pytest

from app.shared.agent_types import parse_decimal_text, serialize_decimal_text


def test_decimal_text_accepts_21_integer_and_18_fraction_digits() -> None:
    # 21+18 位是 T14 DTO 的合法线格式；不能因前端旧的总位数规则被拒绝。
    value = "123456789012345678901.123456789012345678"

    parsed = parse_decimal_text(value)

    assert serialize_decimal_text(parsed) == value


def test_decimal_text_accepts_exact_absolute_upper_bound() -> None:
    value = "1" * 30

    assert parse_decimal_text(value) == Decimal(value)


@pytest.mark.parametrize(
    "value",
    [
        "1" * 30 + ".1",  # 默认 28 位上下文曾把该超限值舍入为边界内
        "9" * 30,
        "1" * 31,
        "1." + "0" * 19,
    ],
)
def test_decimal_text_rejects_values_beyond_contract(value: str) -> None:
    with pytest.raises(ValueError):
        parse_decimal_text(value)


def test_decimal_text_serializes_negative_zero_as_zero() -> None:
    # API/前端契约只接受规范零；-0/-0.0 不能作为金额输出。
    assert serialize_decimal_text(Decimal("-0")) == "0"
    assert serialize_decimal_text(Decimal("-0.000")) == "0"
