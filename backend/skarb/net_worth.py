"""Everything owned less everything owed, and why it changed."""

import datetime as dt
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from skarb import investments, reports
from skarb.accounts import MONEY_ACCOUNT_TYPES
from skarb.models import Account, AccountPurpose, AccountType, BalanceCheck, Posting, Transaction
from skarb.money import BASE_CURRENCY
from skarb.periods import last_months, shift_month
from skarb.rates import today
from skarb.valuation import Converter, ReportCurrency

DAY = dt.timedelta(days=1)


@dataclass(frozen=True)
class Parts:
    """They add up to the net worth."""

    # Everyday accounts, less what is owed on credit cards.
    money: int
    # With the gains, not only the money put in.
    investments: int
    owed_to_me: int
    # Negative.
    owed: int

    @property
    def total(self) -> int:
        return self.money + self.investments + self.owed_to_me + self.owed


@dataclass(frozen=True)
class NetWorth:
    """opening + earned - spent + gained + other = closing"""

    # Later than asked when the books do not go back so far.
    date_from: dt.date
    date_to: dt.date
    opening: int
    earned: int
    spent: int
    # On investments: interest, dividends and changes in prices.
    gained: int
    # Exchange rates and balance corrections.
    other: int
    parts: Parts
    # At the end of every month. The current one is as of today.
    months: list[tuple[dt.date, int]]

    @property
    def closing(self) -> int:
        return self.parts.total


def report(
    session: Session,
    user_id: int,
    date_from: dt.date,
    date_to: dt.date,
    currency: ReportCurrency = BASE_CURRENCY,
    months: int = 12,
) -> NetWorth | None:
    """None when the balances of that time are not known."""
    known = known_from(session, user_id)
    date_to = min(date_to, today())
    if known is None or date_to < known:
        return None
    before = max(date_from - DAY, known)
    ends = {
        first: min(shift_month(first, 1) - DAY, today()) for first in last_months(date_to, months)
    }
    ends = {first: end for first, end in ends.items() if end >= known}
    worth = _worth(session, user_id, {before, date_to, *ends.values()}, currency)

    summary = reports.summarize(session, user_id, before + DAY, date_to, currency=currency)
    grown = investments.period(session, user_id, before + DAY, date_to, currency)
    opening, closing = worth[before].total, worth[date_to].total
    gained = round(grown.earned)
    return NetWorth(
        date_from=before + DAY,
        date_to=date_to,
        opening=opening,
        earned=summary.earned,
        spent=summary.spent,
        gained=gained,
        other=closing - opening - summary.earned + summary.spent - gained,
        parts=worth[date_to],
        months=[(first, worth[end].total) for first, end in ends.items()],
    )


def known_from(session: Session, user_id: int) -> dt.date | None:
    """The end of the month in which a balance was first checked.

    Older transactions, such as income kept for taxes, do not make up the whole picture.
    """
    first = session.scalar(
        select(func.min(BalanceCheck.date))
        .join(Account, BalanceCheck.account_id == Account.id)
        .where(Account.user_id == user_id)
    )
    if first is None:
        return None
    return min(shift_month(first.replace(day=1), 1) - DAY, today())


def _worth(
    session: Session, user_id: int, days: Iterable[dt.date], currency: ReportCurrency
) -> dict[dt.date, Parts]:
    """At the end of each day, at the rates and prices of that day."""
    days = sorted(days)
    rows = session.execute(
        select(
            Account.purpose,
            Account.type,
            Account.currency,
            Transaction.date,
            func.sum(Posting.amount),
        )
        .join(Account, Posting.account_id == Account.id)
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .where(Account.user_id == user_id, Account.type.in_(MONEY_ACCOUNT_TYPES))
        .group_by(Account.purpose, Account.type, Account.currency, Transaction.date)
    ).all()
    gains = investments.gains_on(session, user_id, days)
    converter = Converter(session, currency)
    result = {}
    for day in days:
        held: defaultdict[tuple[str, str], int] = defaultdict(int)
        for purpose, kind, unit, date, amount in rows:
            assert unit is not None  # noqa: S101
            if date <= day:
                held[_part(purpose, kind), unit] += amount
        sums: defaultdict[str, Decimal] = defaultdict(Decimal)
        for (part, unit), amount in held.items():
            sums[part] += converter.value(amount, unit, day)
        sums["investments"] += converter.convert(gains[day], day)
        result[day] = Parts(
            **{name: round(sums[name]) for name in ("money", "investments", "owed_to_me", "owed")}
        )
    return result


def _part(purpose: AccountPurpose, kind: AccountType) -> str:
    if purpose is AccountPurpose.DEBT:
        return "owed_to_me" if kind is AccountType.ASSET else "owed"
    return "investments" if purpose is AccountPurpose.INVESTMENT else "money"
