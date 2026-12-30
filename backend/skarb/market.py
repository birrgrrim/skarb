"""Market figures, and what the money put into investments would have become elsewhere."""

import datetime as dt
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from itertools import pairwise

from sqlalchemy import select
from sqlalchemy.orm import Session

from skarb.errors import DomainError
from skarb.investments import list_moves, money_weighted_return, total_value
from skarb.market_sources import Series
from skarb.models import FxRate, MarketValue, TaxRule
from skarb.money import BASE_CURRENCY
from skarb.periods import shift_month
from skarb.rates import today
from skarb.valuation import Converter, ReportCurrency

DAY = dt.timedelta(days=1)

type Points = list[tuple[dt.date, Decimal]]


class Indicator(StrEnum):
    USD = "usd"
    EUR = "eur"
    KEY_RATE = "key_rate"
    INFLATION = "inflation"
    DEPOSIT = "deposit"
    SP500 = "sp500"
    GOLD = "gold"


@dataclass(frozen=True)
class Reading:
    indicator: Indicator
    date: dt.date
    value: Decimal
    # A year before that date, when it is known.
    year_ago: Decimal | None


class Alternative(StrEnum):
    # What was really done with the money.
    OWN = "own"
    USD = "usd"
    DEPOSIT = "deposit"
    SP500 = "sp500"
    GOLD = "gold"
    # Not an investment: how much is needed to buy as much as before.
    INFLATION = "inflation"


@dataclass(frozen=True)
class Outcome:
    alternative: Alternative
    # In minor units of the report currency.
    value: int
    profit: int
    yearly_return: float | None


@dataclass(frozen=True)
class Comparison:
    since: dt.date
    put_in: int
    # Best first.
    outcomes: list[Outcome]
    # Later prices are not published yet, and count as unchanged.
    inflation_until: dt.date | None


def readings(session: Session) -> list[Reading]:
    """The latest value of every indicator that is known."""
    result = []
    for indicator in Indicator:
        if points := history(session, indicator):
            date, value = points[-1]
            if indicator is Indicator.KEY_RATE:
                # Since when it is what it is.
                date = _stored(session, Series.KEY_RATE)[-1][0]
            year_ago = _latest(
                points,
                shift_month(points[-1][0].replace(day=1), -12) + (points[-1][0].day - 1) * DAY,
            )
            result.append(Reading(indicator, date, value, year_ago))
    return result


def history(session: Session, indicator: Indicator) -> Points:
    """Oldest first. Currencies in UAH, gold in USD per troy ounce, rates in percent."""
    match indicator:
        case Indicator.USD | Indicator.EUR:
            return _fx(session, indicator.value.upper())
        case Indicator.GOLD:
            usd = dict(_fx(session, "USD"))
            return [
                (day, round(price / usd[day], 2))
                for day, price in _stored(session, Series.GOLD)
                if day in usd
            ]
        case Indicator.INFLATION:
            return _over_12_months(_stored(session, Series.INFLATION))
        case Indicator.DEPOSIT:
            return [(_month_end(day), rate) for day, rate in _stored(session, Series.DEPOSIT)]
        case Indicator.KEY_RATE:
            changes = _stored(session, Series.KEY_RATE)
            # Steps instead of slopes between the changes.
            steps = [
                point
                for (day, rate), (next_day, _) in pairwise(changes)
                for point in ((day, rate), (next_day - DAY, rate))
            ]
            return [*steps, *changes[-1:], *((today(), rate) for _, rate in changes[-1:])]
        case Indicator.SP500:
            return _stored(session, Series.SP500)


def compare(
    session: Session, user_id: int, currency: ReportCurrency = BASE_CURRENCY
) -> Comparison | None:
    """The same amounts on the same days, but put somewhere else. None without investments."""
    moves = list_moves(session, user_id)
    if not moves:
        return None
    now = today()
    converter = Converter(session, currency)
    flows: defaultdict[dt.date, Decimal] = defaultdict(Decimal)
    for move in moves:
        flows[move.date] += move.amount
    put_in = sum((converter.convert(amount, day) for day, amount in flows.items()), Decimal())

    def outcome(alternative: Alternative, value_in_uah: Decimal) -> Outcome:
        value = converter.convert(value_in_uah, now)
        spent = {day: -float(converter.convert(amount, day)) for day, amount in flows.items()}
        spent[now] = spent.get(now, 0.0) + float(value)
        return Outcome(
            alternative, round(value), round(value - put_in), money_weighted_return(spent)
        )

    outcomes = [outcome(Alternative.OWN, total_value(session, user_id))]
    for alternative, level in _levels(session).items():
        latest = level(now)
        levels = {day: level(day) for day in flows}
        if latest is None or not all(levels.values()):
            # Not everything is loaded yet.
            continue
        grown = sum((flows[day] * latest / (levels[day] or 1) for day in flows), Decimal())
        outcomes.append(outcome(alternative, grown))
    prices = _stored(session, Series.INFLATION)
    return Comparison(
        since=min(flows),
        put_in=round(put_in),
        outcomes=sorted(outcomes, key=lambda row: -row.value),
        inflation_until=_month_end(prices[-1][0]) if prices else None,
    )


type _Level = Callable[[dt.date], Decimal | None]


def _levels(session: Session) -> dict[Alternative, _Level]:
    """How the hryvnia value of each alternative changes. Only the ratio of two days matters."""
    usd = _fx(session, "USD")
    sp500 = _stored(session, Series.SP500)
    gold = _stored(session, Series.GOLD)
    rules = list(session.scalars(select(TaxRule).order_by(TaxRule.valid_from)))
    if not rules:
        raise DomainError("There are no tax rules")

    def after_tax(month: dt.date, rate: Decimal) -> Decimal:
        # The first rule also covers what was before it.
        rule = next((r for r in reversed(rules) if r.valid_from <= month), rules[0])
        return rate / 12 * (1 - rule.interest_tax_rate)

    deposit = {day: after_tax(day, rate) for day, rate in _stored(session, Series.DEPOSIT)}
    # A deposit goes on earning while the rate of this month is not published.
    if deposit:
        last = max(deposit)
        while last < today().replace(day=1):
            deposit[shift_month(last, 1)] = deposit[last]
            last = shift_month(last, 1)

    def index_in_uah(day: dt.date) -> Decimal | None:
        points, rate = _latest(sp500, day), _latest(usd, day)
        return points * rate if points and rate else None

    return {
        Alternative.USD: lambda day: _latest(usd, day),
        Alternative.DEPOSIT: _compound(deposit),
        Alternative.SP500: index_in_uah,
        Alternative.GOLD: lambda day: _latest(gold, day),
        Alternative.INFLATION: _compound(dict(_stored(session, Series.INFLATION))),
    }


def _compound(growth: dict[dt.date, Decimal]) -> _Level:
    """From percent by month. Inside a month it grows evenly, after the last one it stands still."""
    starts: Points = []
    level = Decimal(1)
    for month in sorted(growth):
        starts.append((month, level))
        level *= 1 + growth[month] / 100
    end = level

    def on(day: dt.date) -> Decimal | None:
        position = bisect_right(starts, day, key=lambda point: point[0])
        if not position:
            return None
        month, start = starts[position - 1]
        following = shift_month(month, 1)
        if day >= following:
            return end if position == len(starts) else starts[position][1]
        part = Decimal((day - month).days) / (following - month).days
        return start * (1 + growth[month] / 100 * part)

    return on


def _over_12_months(monthly: Points) -> Points:
    result = []
    for i in range(12, len(monthly) + 1):
        level = Decimal(1)
        for _, change in monthly[i - 12 : i]:
            level *= 1 + change / 100
        result.append((_month_end(monthly[i - 1][0]), round((level - 1) * 100, 1)))
    return result


def _stored(session: Session, series: Series) -> Points:
    rows = session.execute(
        select(MarketValue.date, MarketValue.value)
        .where(MarketValue.series == series)
        .order_by(MarketValue.date)
    )
    return [(day, value) for day, value in rows]


def _fx(session: Session, currency: str) -> Points:
    rows = session.execute(
        select(FxRate.date, FxRate.rate).where(FxRate.currency == currency).order_by(FxRate.date)
    )
    return [(day, rate) for day, rate in rows]


def _latest(points: Points, day: dt.date) -> Decimal | None:
    position = bisect_right(points, day, key=lambda point: point[0])
    return points[position - 1][1] if position else None


def _month_end(first: dt.date) -> dt.date:
    return shift_month(first, 1) - DAY
