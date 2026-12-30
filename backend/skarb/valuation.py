"""Showing UAH totals in another currency, each day at its own NBU rate."""

import datetime as dt
from collections import defaultdict
from collections.abc import Hashable, Iterable
from decimal import Decimal
from typing import Literal

from sqlalchemy.orm import Session

from skarb.money import BASE_CURRENCY, Money
from skarb.rates import rate_on, to_base, today

type ReportCurrency = Literal["UAH", "USD"]


class Converter:
    def __init__(self, session: Session, currency: ReportCurrency = BASE_CURRENCY) -> None:
        self.currency = currency
        self._session = session
        self._rates: dict[dt.date, Decimal] = {}

    def convert(self, minor: int | Decimal, date: dt.date) -> Decimal:
        """From UAH minor units to minor units of the currency, not rounded yet."""
        if self.currency == BASE_CURRENCY:
            return Decimal(minor)
        # There are no rates for the future.
        date = min(date, today())
        if date not in self._rates:
            self._rates[date] = rate_on(self._session, self.currency, date)
        return minor / self._rates[date]

    def value(self, amount: int, held: str, date: dt.date) -> Decimal:
        """From minor units of any currency, at the rates of that day. Not rounded yet."""
        if held == self.currency or not amount:
            return Decimal(amount)
        # There are no rates for the future.
        date = min(date, today())
        return self.convert(to_base(self._session, Money(amount, held), date).minor, date)

    def total[K: Hashable](self, rows: Iterable[tuple[K, dt.date, int]]) -> dict[K, int]:
        """Sum amounts by key. Rounds once, at the end."""
        sums: defaultdict[K, Decimal] = defaultdict(Decimal)
        for key, date, minor in rows:
            sums[key] += self.convert(minor, date)
        return {key: round(value) for key, value in sums.items()}

    def show(self, minor: int) -> Decimal:
        return Money(minor, self.currency).to_decimal()
