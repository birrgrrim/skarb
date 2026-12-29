"""Exact money arithmetic. Amounts are integers in minor units, never floats."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Final

BASE_CURRENCY: Final = "UAH"

# Supported currencies and their number of decimal places.
CURRENCY_DECIMALS = {
    "UAH": 2,
    "USD": 2,
    "EUR": 2,
    "GBP": 2,
    "PLN": 2,
    "CHF": 2,
    "CZK": 2,
    "JPY": 0,
}


@dataclass(frozen=True)
class Money:
    minor: int
    currency: str

    def __post_init__(self) -> None:
        if self.currency not in CURRENCY_DECIMALS:
            raise ValueError(f"Unsupported currency: {self.currency}")

    @classmethod
    def from_decimal(cls, value: Decimal, currency: str) -> "Money":
        """Convert an entered amount. Extra decimal places are an error, not rounded away."""
        if currency not in CURRENCY_DECIMALS:
            raise ValueError(f"Unsupported currency: {currency}")
        if not value.is_finite():
            raise ValueError(f"Not a valid amount: {value}")
        minor = value.scaleb(CURRENCY_DECIMALS[currency])
        if minor != minor.to_integral_value():
            raise ValueError(f"Too many decimal places for {currency}: {value}")
        return cls(int(minor), currency)

    def to_decimal(self) -> Decimal:
        return Decimal(self.minor).scaleb(-CURRENCY_DECIMALS[self.currency])

    def convert(self, rate: Decimal, currency: str = BASE_CURRENCY) -> "Money":
        """Convert at `rate` units of `currency` per one unit of this one, rounding half up."""
        if not rate.is_finite() or rate <= 0:
            raise ValueError(f"Exchange rate must be positive: {rate}")
        if currency not in CURRENCY_DECIMALS:
            raise ValueError(f"Unsupported currency: {currency}")
        minor = (self.to_decimal() * rate).scaleb(CURRENCY_DECIMALS[currency])
        return Money(int(minor.quantize(Decimal(1), rounding=ROUND_HALF_UP)), currency)

    def convert_from_base(self, rate: Decimal, currency: str) -> "Money":
        """Convert UAH at `rate` UAH per one unit of `currency`, rounding half up."""
        if self.currency != BASE_CURRENCY:
            raise ValueError(f"Expected {BASE_CURRENCY}, got {self.currency}")
        if not rate.is_finite() or rate <= 0:
            raise ValueError(f"Exchange rate must be positive: {rate}")
        if currency not in CURRENCY_DECIMALS:
            raise ValueError(f"Unsupported currency: {currency}")
        minor = (self.to_decimal() / rate).scaleb(CURRENCY_DECIMALS[currency])
        return Money(int(minor.quantize(Decimal(1), rounding=ROUND_HALF_UP)), currency)


def allocate(total: int, weights: Sequence[int]) -> list[int]:
    """Split `total` in proportion to `weights` so that the parts add up exactly.

    Leftover units go to the parts that lost the most to rounding, earlier ones first.
    """
    weight_sum = sum(weights)
    if weight_sum <= 0 or min(weights) < 0:
        raise ValueError("Weights must not be negative and must have a positive sum")
    sign = -1 if total < 0 else 1
    shares = [divmod(abs(total) * weight, weight_sum) for weight in weights]
    parts = [quotient for quotient, _ in shares]
    by_remainder = sorted(range(len(shares)), key=lambda i: shares[i][1], reverse=True)
    for i in by_remainder[: abs(total) - sum(parts)]:
        parts[i] += 1
    return [sign * part for part in parts]
