"""Recording, changing and deleting operations with securities.

The money moved to a broker and back is a usual transfer. See skarb.investments for what it earns.
"""

import datetime as dt
import re
from collections import defaultdict
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from skarb.accounts import get_account
from skarb.errors import DomainError, NotFoundError
from skarb.models import Security, SecurityEvent, SecurityKind
from skarb.models import SecurityEventKind as Kind
from skarb.money import BASE_CURRENCY, Money
from skarb.operations import Command
from skarb.rates import today

TRADES = (Kind.BUY, Kind.SELL)
MOVES_SECURITIES = (*TRADES, Kind.GIFT)
MONEY_OUT = (Kind.BUY, Kind.TAX)
# A broker can report an operation a few days later than it was.
SIMILAR_WITHIN = dt.timedelta(days=3)

# IDs in the charts of Inzhur. The offer page of a fund has it as "assetId".
INZHUR_FUNDS = {"inzhur energy": 13, "inzhur reit": 21, "inzhur miltech": 48}
BOND = re.compile(r"\bUA\d{10}\b", re.IGNORECASE)


class Trade(Command):
    """What happened to a security at a broker. Topping up the account is a transfer."""

    kind: Literal["buy", "sell", "gift", "dividend", "coupon", "tax"] = Field(
        description="dividend and coupon: before tax. tax: what the broker withheld"
    )
    date: dt.date
    account_id: int = Field(description="An account that holds securities")
    security: str = Field(
        min_length=1,
        max_length=200,
        description="Name. A new one is added. Government bonds of Ukraine are found by ISIN",
    )
    quantity: Annotated[Decimal, Field(ge=0, max_digits=18)] = Field(
        Decimal(), description="How many were bought, sold or given. Otherwise zero"
    )
    amount: Annotated[Decimal, Field(ge=0, max_digits=18)] = Field(
        Decimal(), description="In the currency of the account, with commission. Zero for a gift"
    )


def record(
    session: Session, user_id: int, trade: Trade, *, external_id: str | None = None
) -> SecurityEvent:
    event = SecurityEvent(user_id=user_id, external_id=external_id)
    _fill(session, user_id, event, trade)
    session.add(event)
    session.flush()
    _check_quantities(session, user_id)
    return event


def change(session: Session, user_id: int, event_id: int, trade: Trade) -> SecurityEvent:
    event = _get(session, user_id, event_id)
    _fill(session, user_id, event, trade)
    session.flush()
    _check_quantities(session, user_id)
    _forget_unused(session, user_id)
    return event


def remove(session: Session, user_id: int, event_id: int) -> None:
    session.delete(_get(session, user_id, event_id))
    session.flush()
    _check_quantities(session, user_id)
    _forget_unused(session, user_id)


def validate(session: Session, user_id: int, trade: Trade) -> None:
    """Everything but the quantities, since those depend on what else gets recorded."""
    account = get_account(session, user_id, trade.account_id)
    if not account.holds_securities:
        raise DomainError(f"{account.name} does not hold securities. Change that in its settings")
    if trade.date > today():
        raise DomainError("An operation cannot be in the future")
    if not security_name(trade.security):
        raise DomainError("Name the security")
    kind = Kind(trade.kind)
    if (kind in MOVES_SECURITIES) != bool(trade.quantity):
        raise DomainError(
            "Enter how many securities it was"
            if kind in MOVES_SECURITIES
            else "Only a purchase, sale or gift has a quantity"
        )
    if (kind is Kind.GIFT) == bool(trade.amount):
        raise DomainError(
            "A gift costs nothing" if kind is Kind.GIFT else "The amount must be positive"
        )
    _minor(trade.amount)


def find_similar(session: Session, user_id: int, trade: Trade) -> list[SecurityEvent]:
    """Recorded already, possibly the same."""
    security = _find(session, user_id, security_name(trade.security))
    if security is None:
        return []
    start = dt.datetime.combine(trade.date, dt.time())
    return list(
        session.scalars(
            select(SecurityEvent)
            .where(
                SecurityEvent.account_id == trade.account_id,
                SecurityEvent.security_id == security.id,
                SecurityEvent.kind == Kind(trade.kind),
                SecurityEvent.amount == _signed_amount(trade),
                SecurityEvent.time >= start - SIMILAR_WITHIN,
                SecurityEvent.time < start + SIMILAR_WITHIN + dt.timedelta(days=1),
            )
            .order_by(SecurityEvent.time, SecurityEvent.id)
        )
    )


def security_name(text: str) -> str:
    """One name for one security, however it was written."""
    if match := BOND.search(text):
        return f"ОВДП {match[0].upper()}"
    return " ".join(text.split())


def chronological(event: SecurityEvent) -> tuple[dt.date, bool, dt.datetime, int]:
    """Not every source gives the time, so within a day nothing is sold before it is bought."""
    return event.time.date(), event.quantity < 0, event.time, event.id


def _fill(session: Session, user_id: int, event: SecurityEvent, trade: Trade) -> None:
    validate(session, user_id, trade)
    name = security_name(trade.security)
    security = _find(session, user_id, name)
    if security is None:
        security = _new_security(user_id, name)
        session.add(security)
    event.account_id = trade.account_id
    event.security = security
    event.kind = Kind(trade.kind)
    if event.time is None or event.time.date() != trade.date:
        event.time = dt.datetime.combine(trade.date, dt.time())
    event.quantity = -trade.quantity if event.kind is Kind.SELL else trade.quantity
    event.amount = _signed_amount(trade)


def _new_security(user_id: int, name: str) -> Security:
    bond = BOND.search(name)
    fund = INZHUR_FUNDS.get(name.casefold())
    return Security(
        user_id=user_id,
        name=name,
        kind=SecurityKind.BOND if bond else SecurityKind.FUND,
        currency=BASE_CURRENCY,
        quote_code=f"nbu:{bond[0]}" if bond else f"inzhur:{fund}" if fund else None,
    )


def _find(session: Session, user_id: int, name: str) -> Security | None:
    rows = session.scalars(select(Security).where(Security.user_id == user_id))
    return next((row for row in rows if row.name.casefold() == name.casefold()), None)


def _get(session: Session, user_id: int, event_id: int) -> SecurityEvent:
    event = session.get(SecurityEvent, event_id)
    if event is None or event.user_id != user_id:
        raise NotFoundError(f"Operation {event_id} does not exist")
    return event


def _minor(amount: Decimal) -> int:
    try:
        return Money.from_decimal(amount, BASE_CURRENCY).minor
    except ValueError as error:
        raise DomainError(str(error)) from error


def _signed_amount(trade: Trade) -> int:
    amount = _minor(trade.amount)
    return -amount if Kind(trade.kind) in MONEY_OUT else amount


def _check_quantities(session: Session, user_id: int) -> None:
    held: defaultdict[tuple[int, int], Decimal] = defaultdict(Decimal)
    events = session.scalars(select(SecurityEvent).where(SecurityEvent.user_id == user_id))
    for event in sorted(events, key=chronological):
        key = event.account_id, event.security_id
        held[key] += event.quantity
        if held[key] < 0:
            raise DomainError(
                f"By {event.time.date()} more {event.security.name} would be sold than bought"
            )


def _forget_unused(session: Session, user_id: int) -> None:
    """A misspelt name must not stay in the list."""
    used = select(SecurityEvent.id).where(SecurityEvent.security_id == Security.id).exists()
    for security in session.scalars(select(Security).where(Security.user_id == user_id, ~used)):
        session.delete(security)
    session.flush()
