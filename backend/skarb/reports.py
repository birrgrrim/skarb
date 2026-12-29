"""Totals of income and spending. Transfers and balance corrections are not included."""

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from skarb.categories import CATEGORY_TYPES
from skarb.models import Account, AccountType, Posting, Transaction
from skarb.search import not_reimbursed


@dataclass(frozen=True)
class CategoryTotal:
    category_id: int
    # In UAH minor units. Positive for ordinary spending and for ordinary income.
    amount: int
    transactions: int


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


def summarize(
    session: Session,
    user_id: int,
    date_from: dt.date,
    date_to: dt.date,
    *,
    reimbursed: bool = True,
) -> Summary:
    period = [Transaction.user_id == user_id, Transaction.date.between(date_from, date_to)]
    if not reimbursed:
        period.append(not_reimbursed())
    rows = session.execute(
        select(
            Account.id,
            Account.type,
            Posting.person_id,
            func.sum(Posting.base_amount),
        )
        .join(Account, Posting.account_id == Account.id)
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .where(*period, Account.type.in_(CATEGORY_TYPES))
        .group_by(Account.id, Account.type, Posting.person_id)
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
    for category_id, kind, person_id, total in rows:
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


def by_month(
    session: Session,
    user_id: int,
    last: dt.date,
    months: int,
    category_id: int | None = None,
    *,
    reimbursed: bool = True,
) -> list[MonthTotal]:
    """Every month up to the one with `last`, including empty ones."""
    index = last.year * 12 + last.month - 1
    totals = {
        f"{i // 12}-{i % 12 + 1:02}": MonthTotal(dt.date(i // 12, i % 12 + 1, 1))
        for i in range(index - months + 1, index + 1)
    }
    month = func.strftime("%Y-%m", Transaction.date)
    query = (
        select(month, Account.type, func.sum(Posting.base_amount))
        .join(Account, Posting.account_id == Account.id)
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .where(
            Transaction.user_id == user_id,
            Account.type.in_(CATEGORY_TYPES),
            month.between(min(totals), max(totals)),
        )
        .group_by(month, Account.type)
    )
    if not reimbursed:
        query = query.where(not_reimbursed())
    if category_id is not None:
        query = query.where(or_(Account.id == category_id, Account.parent_id == category_id))
    for key, kind, total in session.execute(query):
        if kind is AccountType.EXPENSE:
            totals[key].spent = total
        else:
            totals[key].earned = -total
    return list(totals.values())
