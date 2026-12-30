"""What investments are worth and what they have earned.

The events of broker statements are kept apart from the ledger, which only knows how much money
was moved to the broker. The value of an account is that money plus everything it earned since.
"""

import datetime as dt
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from skarb.accounts import get_account
from skarb.errors import DomainError, NotFoundError
from skarb.models import AccountType, Security, SecurityEvent, SecurityPrice
from skarb.models import SecurityEventKind as Kind
from skarb.money import BASE_CURRENCY, Money
from skarb.rates import today
from skarb.statements import read_inzhur
from skarb.valuation import Converter, ReportCurrency

TRADES = (Kind.BUY, Kind.SELL)
INCOME = (Kind.DIVIDEND, Kind.COUPON)
OWN_MONEY = (Kind.DEPOSIT, Kind.PAYOUT)
# A yearly rate from a few days would only be noise.
MIN_DAYS_FOR_RETURN = 60


@dataclass(frozen=True)
class ImportResult:
    added: int
    known: int


@dataclass
class Position:
    """Amounts are in minor units of the report currency, not rounded yet."""

    security: Security
    quantity: Decimal = Decimal()
    # Of what is still held, first in, first out.
    cost: Decimal = Decimal()
    value: Decimal = Decimal()
    # Dividends and coupons before tax.
    income: Decimal = Decimal()
    tax: Decimal = Decimal()
    realized: Decimal = Decimal()
    price: Decimal | None = None
    price_date: dt.date | None = None
    # False when no price is published and the price of the last trade is used.
    is_quoted: bool = False
    yearly_return: float | None = None

    @property
    def profit(self) -> Decimal:
        return self.value - self.cost + self.realized + self.income - self.tax


@dataclass
class MonthEarnings:
    month: dt.date
    # Dividends and coupons after tax.
    income: Decimal = Decimal()
    # Including what was gained on sales.
    price_change: Decimal = Decimal()
    # Of the securities at the end of the month, or now.
    value: Decimal = Decimal()


@dataclass
class AssetPeriod:
    """opening + bought - sold + price_change = closing"""

    security: Security
    opening: Decimal
    closing: Decimal
    bought: Decimal = Decimal()
    sold: Decimal = Decimal()
    # Dividends and coupons after tax.
    income: Decimal = Decimal()

    @property
    def price_change(self) -> Decimal:
        return self.closing - self.opening - self.bought + self.sold

    @property
    def earned(self) -> Decimal:
        return self.price_change + self.income


@dataclass
class PeriodReport:
    """opening + put_in - taken_out + earned = closing, together with the cash at the broker."""

    opening: Decimal
    closing: Decimal
    # Part of the closing value.
    cash: Decimal
    put_in: Decimal = Decimal()
    taken_out: Decimal = Decimal()
    assets: list[AssetPeriod] = field(default_factory=list)

    @property
    def earned(self) -> Decimal:
        return self.closing - self.opening - self.put_in + self.taken_out


@dataclass
class Asset:
    position: Position
    months: list[MonthEarnings]
    # Of one security in the report currency, for every day with a published price.
    prices: list[tuple[dt.date, Decimal]]
    first_bought: dt.date
    # Not yearly rates. None when it was not held for so long.
    last_30_days: float | None
    last_365_days: float | None


@dataclass
class Portfolio:
    positions: list[Position] = field(default_factory=list)
    months: list[MonthEarnings] = field(default_factory=list)
    yearly_return: float | None = None


def import_statement(
    session: Session, user_id: int, account_id: int, content: bytes
) -> ImportResult:
    """Add what is not known yet, so statements may overlap."""
    account = get_account(session, user_id, account_id)
    if account.type is not AccountType.ASSET or account.currency != BASE_CURRENCY:
        raise DomainError("Choose the investment account in UAH that the statement is about")
    events = read_inzhur(content)
    known = set(
        session.scalars(
            select(SecurityEvent.external_id).where(SecurityEvent.account_id == account_id)
        )
    )
    securities = {
        row.name: row
        for row in session.scalars(select(Security).where(Security.user_id == user_id))
    }
    new = [event for event in events if event.external_id not in known]
    for event in new:
        security = None
        if event.security:
            security = securities.get(event.security.name)
            if security is None:
                security = Security(
                    user_id=user_id,
                    name=event.security.name,
                    kind=event.security.kind,
                    currency=BASE_CURRENCY,
                    quote_code=event.security.quote_code,
                )
                session.add(security)
                securities[security.name] = security
        session.add(
            SecurityEvent(
                user_id=user_id,
                account_id=account_id,
                security=security,
                time=event.time,
                kind=event.kind,
                quantity=event.quantity,
                amount=Money.from_decimal(event.amount, BASE_CURRENCY).minor,
                external_id=event.external_id,
            )
        )
    session.flush()
    _check_quantities(_load_events(session, user_id))
    return ImportResult(added=len(new), known=len(events) - len(new))


def account_gains(session: Session, user_id: int) -> dict[int, int]:
    """By account with securities: how much more it is worth than the money moved to it."""
    events = _load_events(session, user_id)
    prices = _Prices(session, events)
    now = today()
    gains: defaultdict[int, Decimal] = defaultdict(Decimal)
    held: defaultdict[tuple[int, int], Decimal] = defaultdict(Decimal)
    for event in events:
        # Deposits are transfers in the ledger. A payout went straight to a bank card.
        gains[event.account_id] += 0 if event.kind is Kind.DEPOSIT else event.amount
        if event.security_id is not None:
            held[event.account_id, event.security_id] += event.quantity
    for (account_id, security_id), quantity in held.items():
        gains[account_id] += prices.value(security_id, quantity, now)
    return {account_id: round(gain) for account_id, gain in gains.items()}


def portfolio(
    session: Session, user_id: int, currency: ReportCurrency = BASE_CURRENCY
) -> Portfolio:
    """Every amount is converted at the NBU rate of its own day."""
    events = [event for event in _load_events(session, user_id) if event.security_id is not None]
    if not events:
        return Portfolio()
    prices = _Prices(session, events)
    converter = Converter(session, currency)
    now = today()

    by_security: defaultdict[int, list[SecurityEvent]] = defaultdict(list)
    for event in events:
        assert event.security_id is not None  # noqa: S101
        by_security[event.security_id].append(event)
    positions = [_valued_position(own, prices, converter, now) for own in by_security.values()]

    total = sum((p.value for p in positions), Decimal())
    return Portfolio(
        positions=sorted(positions, key=lambda p: (-p.value, p.security.name)),
        months=_months(by_security, prices, converter, now),
        yearly_return=_yearly_return(events, total, now, converter),
    )


def period(
    session: Session,
    user_id: int,
    date_from: dt.date,
    date_to: dt.date,
    currency: ReportCurrency = BASE_CURRENCY,
) -> PeriodReport:
    """How everything at the brokers changed. A period still going on is counted up to now."""
    now = today()
    last = min(date_to, now)
    before = min(date_from - dt.timedelta(days=1), now)
    events = _load_events(session, user_id)
    prices = _Prices(session, events)
    converter = Converter(session, currency)

    def cash(day: dt.date) -> Decimal:
        return converter.convert(sum(e.amount for e in events if e.time.date() <= day), day)

    inside = [event for event in events if before < event.time.date() <= last]
    report = PeriodReport(opening=cash(before), closing=cash(last), cash=cash(last))
    by_security: defaultdict[int, list[SecurityEvent]] = defaultdict(list)
    for event in events:
        if event.security_id is not None:
            by_security[event.security_id].append(event)
    for own in by_security.values():
        assert own[0].security is not None  # noqa: S101
        asset = AssetPeriod(
            own[0].security,
            opening=_worth(own, prices, converter, before),
            closing=_worth(own, prices, converter, last),
        )
        changes = [event for event in own if before < event.time.date() <= last]
        for event in changes:
            amount = converter.convert(event.amount, event.time.date())
            if event.kind is Kind.BUY:
                asset.bought -= amount
            elif event.kind is Kind.SELL:
                asset.sold += amount
            else:
                asset.income += amount
        report.opening += asset.opening
        report.closing += asset.closing
        if asset.opening or asset.closing or changes:
            report.assets.append(asset)
    for event in inside:
        amount = converter.convert(event.amount, event.time.date())
        if event.kind is Kind.DEPOSIT:
            report.put_in += amount
        elif event.kind is Kind.PAYOUT:
            report.taken_out -= amount
    report.assets.sort(key=lambda asset: (-asset.closing, asset.security.name))
    return report


def asset(
    session: Session, user_id: int, security_id: int, currency: ReportCurrency = BASE_CURRENCY
) -> Asset:
    """Everything about one security."""
    events = [e for e in _load_events(session, user_id) if e.security_id == security_id]
    if not events:
        raise NotFoundError(f"Asset {security_id} does not exist")
    prices = _Prices(session, events)
    converter = Converter(session, currency)
    now = today()

    def last_days(days: int) -> float | None:
        return _return_since(events, prices, converter, now - dt.timedelta(days=days), now)

    return Asset(
        position=_valued_position(events, prices, converter, now),
        months=_months({security_id: events}, prices, converter, now),
        prices=[
            (day, converter.convert(price, day)) for day, price in prices.published(security_id)
        ],
        first_bought=events[0].time.date(),
        last_30_days=last_days(30),
        last_365_days=last_days(365),
    )


def list_events(
    session: Session,
    user_id: int,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
    security_id: int | None = None,
) -> list[SecurityEvent]:
    """Newest first."""
    return [
        event
        for event in reversed(_load_events(session, user_id))
        if (date_from is None or event.time.date() >= date_from)
        and (date_to is None or event.time.date() <= date_to)
        and (security_id is None or event.security_id == security_id)
    ]


def _worth(
    events: Sequence[SecurityEvent], prices: "_Prices", converter: Converter, day: dt.date
) -> Decimal:
    """Of one security at the end of a day."""
    quantity = sum((e.quantity for e in events if e.time.date() <= day), Decimal())
    security_id = events[0].security_id
    assert security_id is not None  # noqa: S101
    # There may be no exchange rate so long ago.
    if not quantity:
        return Decimal()
    return converter.convert(prices.value(security_id, quantity, day), day)


def _return_since(
    events: Sequence[SecurityEvent],
    prices: "_Prices",
    converter: Converter,
    start: dt.date,
    now: dt.date,
) -> float | None:
    """Gain over the money that was at work, weighted by time (modified Dietz)."""
    opening = _worth(events, prices, converter, start)
    closing = _worth(events, prices, converter, now)
    if not opening or not closing:
        return None
    gain, base = closing - opening, opening
    for event in events:
        day = event.time.date()
        if start < day <= now:
            amount = converter.convert(event.amount, day)
            gain += amount
            if event.kind in TRADES:
                base -= amount * (now - day).days / (now - start).days
    return round(float(gain / base), 4) if base > 0 else None


def _load_events(session: Session, user_id: int) -> list[SecurityEvent]:
    return list(
        session.scalars(
            select(SecurityEvent)
            .where(SecurityEvent.user_id == user_id)
            .order_by(SecurityEvent.time, SecurityEvent.id)
        )
    )


def _check_quantities(events: Sequence[SecurityEvent]) -> None:
    held: defaultdict[int | None, Decimal] = defaultdict(Decimal)
    for event in events:
        held[event.security_id] += event.quantity
        if held[event.security_id] < 0:
            name = event.security.name if event.security else ""
            raise DomainError(
                f"More {name} sold than bought. Use a statement from the first purchase on"
            )


def _valued_position(
    events: Sequence[SecurityEvent], prices: "_Prices", converter: Converter, now: dt.date
) -> Position:
    position = _position(events, converter)
    position.value = _worth(events, prices, converter, now)
    if position.quantity and (quote := prices.latest(position.security.id, now)):
        position.price_date, position.price, position.is_quoted = quote
    position.yearly_return = _yearly_return(events, position.value, now, converter)
    return position


def _position(events: Sequence[SecurityEvent], converter: Converter) -> Position:
    assert events[0].security is not None  # noqa: S101
    position = Position(events[0].security)
    lots: list[tuple[Decimal, Decimal]] = []
    for event in events:
        amount = converter.convert(event.amount, event.time.date())
        position.quantity += event.quantity
        if event.quantity > 0:
            lots.append((event.quantity, -amount))
        elif event.quantity < 0:
            position.realized += amount - _take(lots, -event.quantity)
        elif event.kind in INCOME:
            position.income += amount
        elif event.kind is Kind.TAX:
            position.tax -= amount
    position.cost = sum((cost for _, cost in lots), Decimal())
    return position


def _take(lots: list[tuple[Decimal, Decimal]], quantity: Decimal) -> Decimal:
    """Remove the oldest securities and return what they cost."""
    taken = Decimal()
    while quantity:
        size, cost = lots.pop(0)
        if size > quantity:
            part = cost * quantity / size
            lots.insert(0, (size - quantity, cost - part))
            return taken + part
        taken += cost
        quantity -= size
    return taken


def _months(
    by_security: dict[int, list[SecurityEvent]],
    prices: "_Prices",
    converter: Converter,
    now: dt.date,
) -> list[MonthEarnings]:
    """Together they add up to the profit of all positions."""
    first = min(events[0].time.date() for events in by_security.values())
    count = (now.year - first.year) * 12 + now.month - first.month + 1
    index = first.year * 12 + first.month - 1
    starts = [dt.date(i // 12, i % 12 + 1, 1) for i in range(index, index + count + 1)]
    months = [MonthEarnings(start) for start in starts[:-1]]
    for events in by_security.values():
        before = Decimal()
        for i, month in enumerate(months):
            end = min(starts[i + 1] - dt.timedelta(days=1), now)
            value = _worth(events, prices, converter, end)
            month.price_change += value - before
            month.value += value
            before = value
            for event in events:
                day = event.time.date()
                if not month.month <= day <= end:
                    continue
                amount = converter.convert(event.amount, day)
                if event.kind in TRADES:
                    month.price_change += amount
                elif event.kind not in OWN_MONEY:
                    month.income += amount
    return months


def _yearly_return(
    events: Sequence[SecurityEvent], value: Decimal, now: dt.date, converter: Converter
) -> float | None:
    """Money-weighted (XIRR), after withheld taxes. 0.1 is 10% a year."""
    flows: defaultdict[dt.date, float] = defaultdict(float)
    for event in events:
        if event.kind not in OWN_MONEY:
            day = event.time.date()
            flows[day] += float(converter.convert(event.amount, day))
    flows[now] += float(value)
    first = min(flows)
    # For something already sold, what counts is how long it was held.
    if (max(day for day, flow in flows.items() if flow) - first).days < MIN_DAYS_FOR_RETURN:
        return None

    def present_value(rate: float) -> float:
        return sum(
            float(flow * (1 + rate) ** (-(day - first).days / 365)) for day, flow in flows.items()
        )

    low, high = -0.99, 10.0
    if present_value(low) <= 0 or present_value(high) >= 0:
        return None
    for _ in range(60):
        middle = (low + high) / 2
        if present_value(middle) > 0:
            low = middle
        else:
            high = middle
    return round(low, 4)


class _Prices:
    """The latest known price on any day. A day without a published one uses own trades."""

    def __init__(self, session: Session, events: Sequence[SecurityEvent]) -> None:
        known: defaultdict[int, dict[dt.date, tuple[Decimal, bool]]] = defaultdict(dict)
        codes: dict[str, int] = {}
        for event in events:
            if event.security is None:
                continue
            if event.security.quote_code:
                codes[event.security.quote_code] = event.security.id
            if event.kind in TRADES:
                price = abs(Money(event.amount, event.security.currency).to_decimal())
                known[event.security.id][event.time.date()] = price / abs(event.quantity), False
        for row in session.scalars(
            select(SecurityPrice).where(SecurityPrice.quote_code.in_(codes))
        ):
            known[codes[row.quote_code]][row.date] = row.price, True
        self._known = known
        self._days = {security_id: sorted(days) for security_id, days in known.items()}

    def latest(self, security_id: int, day: dt.date) -> tuple[dt.date, Decimal, bool] | None:
        days = self._days.get(security_id, [])
        position = bisect_right(days, day)
        if not position:
            return None
        date = days[position - 1]
        return date, *self._known[security_id][date]

    def published(self, security_id: int) -> list[tuple[dt.date, Decimal]]:
        known = self._known[security_id]
        return [(day, known[day][0]) for day in self._days.get(security_id, []) if known[day][1]]

    def value(self, security_id: int, quantity: Decimal, day: dt.date) -> Decimal:
        """In minor units. All prices so far are in UAH."""
        quote = self.latest(security_id, day)
        return quantity * quote[1] * 100 if quote and quantity else Decimal()
