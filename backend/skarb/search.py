"""Finding transactions."""

import datetime as dt
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session, selectinload

from skarb.categories import CATEGORY_TYPES
from skarb.models import (
    Account,
    AccountType,
    Counterparty,
    Posting,
    Tag,
    Transaction,
    TransactionTag,
)
from skarb.money import BASE_CURRENCY
from skarb.valuation import Converter, ReportCurrency


@dataclass(frozen=True)
class TransactionFilter:
    date_from: dt.date | None = None
    date_to: dt.date | None = None
    account_ids: Collection[int] = ()
    # Includes its subcategories.
    category_id: int | None = None
    person_id: int | None = None
    counterparty_id: int | None = None
    tag_id: int | None = None
    reimbursed: bool = True
    text: str = ""


@dataclass(frozen=True)
class TransactionPage:
    items: list[Transaction]
    total: int
    # Over all matches, in minor units of the requested currency.
    # Limited to the chosen category and person.
    spent: int
    earned: int


def not_reimbursed() -> ColumnElement[bool]:
    """Leaves out transactions with a tag for expenses that someone else pays back."""
    return ~Transaction.tags.any(Tag.is_reimbursed)


def find_transactions(
    session: Session,
    user_id: int,
    filters: TransactionFilter,
    *,
    limit: int,
    offset: int,
    currency: ReportCurrency = BASE_CURRENCY,
) -> TransactionPage:
    """One page, newest first, with totals for everything that matches."""
    query = select(Transaction).where(Transaction.user_id == user_id)
    if filters.date_from:
        query = query.where(Transaction.date >= filters.date_from)
    if filters.date_to:
        query = query.where(Transaction.date <= filters.date_to)
    if filters.account_ids:
        query = query.where(Transaction.postings.any(Posting.account_id.in_(filters.account_ids)))
    categories = select(Account.id).where(
        or_(Account.id == filters.category_id, Account.parent_id == filters.category_id)
    )
    if filters.category_id is not None:
        query = query.where(Transaction.postings.any(Posting.account_id.in_(categories)))
    if filters.person_id is not None:
        query = query.where(Transaction.postings.any(Posting.person_id == filters.person_id))
    if filters.counterparty_id is not None:
        query = query.where(Transaction.counterparty_id == filters.counterparty_id)
    if filters.tag_id is not None:
        tagged = select(TransactionTag.transaction_id).where(
            TransactionTag.tag_id == filters.tag_id
        )
        query = query.where(Transaction.id.in_(tagged))
    if not filters.reimbursed:
        query = query.where(not_reimbursed())
    if words := filters.text.casefold().split():
        query = query.outerjoin(Counterparty, Transaction.counterparty_id == Counterparty.id)
        for word in words:
            query = query.where(
                or_(
                    func.casefold(Transaction.note).contains(word, autoescape=True),
                    func.casefold(Counterparty.name).contains(word, autoescape=True),
                )
            )

    matches = query.subquery()
    total = session.scalar(select(func.count()).select_from(matches)) or 0

    sums = (
        select(Account.type, Transaction.date, func.sum(Posting.base_amount))
        .join(Account, Posting.account_id == Account.id)
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .where(Posting.transaction_id.in_(select(matches.c.id)), Account.type.in_(CATEGORY_TYPES))
        .group_by(Account.type, Transaction.date)
    )
    if filters.category_id is not None:
        sums = sums.where(Posting.account_id.in_(categories))
    if filters.person_id is not None:
        sums = sums.where(Posting.person_id == filters.person_id)
    rows = ((kind, date, amount) for kind, date, amount in session.execute(sums))
    by_type = Converter(session, currency).total(rows)

    page = session.scalars(
        query.options(selectinload(Transaction.postings), selectinload(Transaction.tags))
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return TransactionPage(
        items=list(page),
        total=total,
        spent=by_type.get(AccountType.EXPENSE, 0),
        earned=-by_type.get(AccountType.INCOME, 0),
    )
