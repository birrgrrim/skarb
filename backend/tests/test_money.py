from decimal import Decimal

import pytest

from skarb.money import Money, allocate


@pytest.mark.parametrize(
    ("value", "currency", "minor"),
    [("0.1", "UAH", 10), ("-20.05", "USD", -2005), ("1500", "JPY", 1500), ("1.50", "EUR", 150)],
)
def test_decimal_round_trip(value: str, currency: str, minor: int) -> None:
    money = Money.from_decimal(Decimal(value), currency)

    assert money == Money(minor, currency)
    assert money.to_decimal() == Decimal(value)


@pytest.mark.parametrize(
    ("value", "currency"),
    [("0.001", "UAH"), ("0.5", "JPY"), ("NaN", "UAH"), ("Infinity", "UAH"), ("1", "XXX")],
)
def test_invalid_amounts_are_rejected(value: str, currency: str) -> None:
    with pytest.raises(ValueError):
        Money.from_decimal(Decimal(value), currency)


@pytest.mark.parametrize(
    ("minor", "rate", "expected"),
    [
        (100, "41.2345", 4123),  # 41.2345 rounds down
        (100, "41.235", 4124),  # an exact half rounds up
        (-100, "41.235", -4124),  # and symmetrically for negative amounts
        (1, "0.4", 0),
    ],
)
def test_conversion_rounds_half_up(minor: int, rate: str, expected: int) -> None:
    assert Money(minor, "USD").convert(Decimal(rate)) == Money(expected, "UAH")


def test_conversion_between_different_decimal_places() -> None:
    assert Money(1000, "JPY").convert(Decimal("0.2755")) == Money(27550, "UAH")


@pytest.mark.parametrize("rate", ["0", "-1", "NaN"])
def test_invalid_rates_are_rejected(rate: str) -> None:
    with pytest.raises(ValueError):
        Money(100, "USD").convert(Decimal(rate))


@pytest.mark.parametrize(
    ("total", "weights", "expected"),
    [
        (100, [1, 1, 1], [34, 33, 33]),
        (-100, [1, 1, 1], [-34, -33, -33]),
        (10, [1, 2], [3, 7]),
        (1, [0, 5], [0, 1]),
        (0, [1, 2], [0, 0]),
        (10, [3, -1], [15, -5]),
        (100, [4, -1], [133, -33]),
    ],
)
def test_allocation_is_exact(total: int, weights: list[int], expected: list[int]) -> None:
    parts = allocate(total, weights)

    assert parts == expected
    assert sum(parts) == total


@pytest.mark.parametrize("weights", [[], [0, 0], [-2, 1]])
def test_invalid_weights_are_rejected(weights: list[int]) -> None:
    with pytest.raises(ValueError):
        allocate(100, weights)
