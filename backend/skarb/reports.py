"""Totals of income and spending. Transfers and balance corrections are not included."""

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from skarb.accounts import MONEY_ACCOUNT_TYPES, get_account
from skarb.balances import CORRECTION_SOURCE
from skarb.categories import CATEGORY_TYPES
from skarb.models import (
    Account,
    AccountPurpose,
    AccountType,
    Counterparty,
    Posting,
    Transaction,
)
from skarb.money import BASE_CURRENCY
from skarb.periods import last_months
from skarb.search import not_reimbursed
from skarb.valuation import Converter, ReportCurrency


@dataclass(frozen=True)
class CategoryTotal:
    category_id: int
    # In minor units of the report currency. Positive for ordinary spending and for ordinary income.
    amount: int
    transactions: int


@dataclass(frozen=True)
class Expense:
    """A transaction, with the category that most of its amount went to."""

    transaction_id: int
    date: dt.date
    amount: int
    category_id: int
    counterparty: str | None
    note: str


@dataclass
class Summary:
    spent: int = 0
    earned: int = 0
    # Without the subcategories: a parent holds only what was recorded on it directly.
    categories: list[CategoryTotal] = field(default_factory=list)
    # Spending by the person it was for. None: not specified.
    people: dict[int | None, int] = field(default_factory=dict)


@dataclass
class MonthTotal:
    month: dt.date
    spent: int = 0
    earned: int = 0


@dataclass(frozen=True)
class AccountMonth:
    """opening + received + sent + corrections = closing, in the currency of the account."""

    month: dt.date
    opening: int
    received: int
    # Negative.
    sent: int
    # What balance checks added or took away.
    corrections: int
    closing: int


@dataclass(frozen=True)
class CashFlow:
    """opening + earned - spent - reimbursed - invested - debts + other = closing"""

    # Money on everyday accounts, less what is owed on credit cards.
    opening: int
    closing: int
    earned: int
    # Without what someone else pays back.
    spent: int
    reimbursed: int
    # Moved to investments, less what came back.
    invested: int
    # Paid off or lent, less what was borrowed or returned.
    debts: int
    # Changes in exchange rates, balance corrections and anything else.
    other: int


def cash_flow(
    session: Session,
    user_id: int,
    date_from: dt.date,
    date_to: dt.date,
    currency: ReportCurrency = BASE_CURRENCY,
) -> CashFlow:
    opening = _everyday_money(session, user_id, date_from - dt.timedelta(days=1), currency)
    closing = _everyday_money(session, user_id, date_to, currency)
    everything, own = (
        summarize(session, user_id, date_from, date_to, reimbursed=reimbursed, currency=currency)
        for reimbursed in (True, False)
    )
    rows = session.execute(
        select(Account.purpose, Transaction.date, func.sum(Posting.base_amount))
        .join(Account, Posting.account_id == Account.id)
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .where(
            Transaction.user_id == user_id,
            Transaction.date.between(date_from, date_to),
            Transaction.source != CORRECTION_SOURCE,
            Account.type.in_(MONEY_ACCOUNT_TYPES),
        )
        .group_by(Account.purpose, Transaction.date)
    )
    moved = Converter(session, currency).total((p, date, amount) for p, date, amount in rows)
    invested = moved.get(AccountPurpose.INVESTMENT, 0)
    debts = moved.get(AccountPurpose.DEBT, 0)
    expected = opening + everything.earned - everything.spent - invested - debts
    return CashFlow(
        opening=opening,
        closing=closing,
        earned=everything.earned,
        spent=own.spent,
        reimbursed=everything.spent - own.spent,
        invested=invested,
        debts=debts,
        other=closing - expected,
    )


def _everyday_money(session: Session, user_id: int, date: dt.date, currency: ReportCurrency) -> int:
    """At the end of a day, at the rates of that day."""
    balances = session.execute(
        select(Account.currency, func.sum(Posting.amount))
        .join(Account, Posting.account_id == Account.id)
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .where(
            Transaction.user_id == user_id,
            Transaction.date <= date,
            Account.type.in_(MONEY_ACCOUNT_TYPES),
            Account.purpose == AccountPurpose.EVERYDAY,
        )
        .group_by(Account.currency)
    )
    converter = Converter(session, currency)
    total = Decimal()
    for held, amount in balances:
        assert held is not None  # noqa: S101
        total += converter.value(amount, held, date)
    return round(total)


def summarize(
    session: Session,
    user_id: int,
    date_from: dt.date,
    date_to: dt.date,
    *,
    reimbursed: bool = True,
    currency: ReportCurrency = BASE_CURRENCY,
) -> Summary:
    period = [Transaction.user_id == user_id, Transaction.date.between(date_from, date_to)]
    if not reimbursed:
        period.append(not_reimbursed())
    rows = session.execute(
        select(
            Account.id,
            Account.type,
            Posting.person_id,
            Transaction.date,
            func.sum(Posting.base_amount),
        )
        .join(Account, Posting.account_id == Account.id)
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .where(*period, Account.type.in_(CATEGORY_TYPES))
        .group_by(Account.id, Account.type, Posting.person_id, Transaction.date)
    )
    counts = {
        category_id: count
        for category_id, count in session.execute(
            select(Posting.account_id, func.count(Posting.transaction_id.distinct()))
            .join(Transaction, Posting.transaction_id == Transaction.id)
            .where(*period)
            .group_by(Posting.account_id)
        )
    }

    summary = Summary()
    categories: defaultdict[int, int] = defaultdict(int)
    people: defaultdict[int | None, int] = defaultdict(int)
    totals = Converter(session, currency).total(
        ((category_id, kind, person_id), date, amount)
        for category_id, kind, person_id, date, amount in rows
    )
    for (category_id, kind, person_id), total in totals.items():
        if kind is AccountType.EXPENSE:
            categories[category_id] += total
            people[person_id] += total
            summary.spent += total
        else:
            categories[category_id] -= total
            summary.earned -= total
    summary.categories = [
        CategoryTotal(category_id, amount, counts[category_id])
        for category_id, amount in sorted(categories.items(), key=lambda item: -item[1])
    ]
    summary.people = dict(sorted(people.items(), key=lambda item: -item[1]))
    return summary


def largest_expenses(
    session: Session,
    user_id: int,
    date_from: dt.date,
    date_to: dt.date,
    limit: int,
    currency: ReportCurrency = BASE_CURRENCY,
) -> list[Expense]:
    """Purchases: no taxes, balance corrections or expenses that someone else pays back."""
    rows = session.execute(
        select(
            Transaction.id,
            Transaction.date,
            Counterparty.name,
            Transaction.note,
            Account.id,
            func.sum(Posting.base_amount),
        )
        .join(Posting, Posting.transaction_id == Transaction.id)
        .join(Account, Posting.account_id == Account.id)
        .outerjoin(Counterparty, Transaction.counterparty_id == Counterparty.id)
        .where(
            Transaction.user_id == user_id,
            Transaction.date.between(date_from, date_to),
            Account.type == AccountType.EXPENSE,
            Account.tax_kind.is_(None),
            Transaction.source != CORRECTION_SOURCE,
            not_reimbursed(),
        )
        .group_by(Transaction.id, Account.id)
    ).all()
    lines: defaultdict[int, list[tuple[int, int]]] = defaultdict(list)
    for transaction_id, _, _, _, category_id, amount in rows:
        lines[transaction_id].append((amount, category_id))
    totals = Converter(session, currency).total((row[0], row[1], row[5]) for row in rows)
    found = {
        transaction_id: Expense(
            transaction_id=transaction_id,
            date=date,
            amount=totals[transaction_id],
            category_id=max(lines[transaction_id])[1],
            counterparty=counterparty,
            note=note,
        )
        for transaction_id, date, counterparty, note, _, _ in rows
        if totals[transaction_id] > 0
    }
    return sorted(found.values(), key=lambda row: (-row.amount, row.transaction_id))[:limit]


def by_month(
    session: Session,
    user_id: int,
    last: dt.date,
    months: int,
    category_id: int | None = None,
    *,
    reimbursed: bool = True,
    currency: ReportCurrency = BASE_CURRENCY,
) -> list[MonthTotal]:
    """Every month up to the one with `last`, including empty ones."""
    totals = {f"{first:%Y-%m}": MonthTotal(first) for first in last_months(last, months)}
    month = func.strftime("%Y-%m", Transaction.date)
    query = (
        select(month, Account.type, Transaction.date, func.sum(Posting.base_amount))
        .join(Account, Posting.account_id == Account.id)
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .where(
            Transaction.user_id == user_id,
            Account.type.in_(CATEGORY_TYPES),
            month.between(min(totals), max(totals)),
        )
        .group_by(Account.type, Transaction.date)
    )
    if not reimbursed:
        query = query.where(not_reimbursed())
    if category_id is not None:
        query = query.where(or_(Account.id == category_id, Account.parent_id == category_id))
    rows = (((key, kind), date, amount) for key, kind, date, amount in session.execute(query))
    for (key, kind), total in Converter(session, currency).total(rows).items():
        if kind is AccountType.EXPENSE:
            totals[key].spent = total
        else:
            totals[key].earned = -total
    return list(totals.values())


def account_months(
    session: Session, user_id: int, account_id: int, last: dt.date, months: int
) -> list[AccountMonth]:
    """How the balance of one account changed, for every month up to the one with `last`."""
    account = get_account(session, user_id, account_id)
    firsts = last_months(last, months)
    corrected = Transaction.source == CORRECTION_SOURCE
    month = func.strftime("%Y-%m", Transaction.date)
    moves = select(Posting.amount).join(Transaction, Posting.transaction_id == Transaction.id)
    moves = moves.where(Posting.account_id == account.id)
    balance = (
        session.scalar(
            moves.with_only_columns(func.sum(Posting.amount)).where(Transaction.date < firsts[0])
        )
        or 0
    )
    rows = session.execute(
        moves.with_only_columns(
            month,
            func.sum(case((~corrected & (Posting.amount > 0), Posting.amount), else_=0)),
            func.sum(case((~corrected & (Posting.amount < 0), Posting.amount), else_=0)),
            func.sum(case((corrected, Posting.amount), else_=0)),
        )
        .where(Transaction.date >= firsts[0])
        .group_by(month)
    )
    changes = {key: (received, sent, fixed) for key, received, sent, fixed in rows}
    result = []
    for first in firsts:
        received, sent, fixed = changes.get(f"{first:%Y-%m}", (0, 0, 0))
        closing = balance + received + sent + fixed
        result.append(AccountMonth(first, balance, received, sent, fixed, closing))
        balance = closing
    return result
