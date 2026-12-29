"""Finding transactions."""

import datetime as dt
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from skarb.models import Account, Counterparty, Posting, Transaction, TransactionTag


@dataclass(frozen=True)
class TransactionFilter:
    date_from: dt.date | None = None
    date_to: dt.date | None = None
    # Accounts or categories. A category includes its subcategories.
    account_ids: Collection[int] = ()
    person_id: int | None = None
    counterparty_id: int | None = None
    tag_id: int | None = None
    text: str = ""


def find_transactions(
    session: Session, user_id: int, filters: TransactionFilter, *, limit: int, offset: int
) -> tuple[list[Transaction], int]:
    """One page, newest first, and the total number of matches."""
    query = select(Transaction).where(Transaction.user_id == user_id)
    if filters.date_from:
        query = query.where(Transaction.date >= filters.date_from)
    if filters.date_to:
        query = query.where(Transaction.date <= filters.date_to)
    if filters.account_ids:
        accounts = select(Account.id).where(
            or_(Account.id.in_(filters.account_ids), Account.parent_id.in_(filters.account_ids))
        )
        query = query.where(Transaction.postings.any(Posting.account_id.in_(accounts)))
    if filters.person_id is not None:
        query = query.where(Transaction.postings.any(Posting.person_id == filters.person_id))
    if filters.counterparty_id is not None:
        query = query.where(Transaction.counterparty_id == filters.counterparty_id)
    if filters.tag_id is not None:
        tagged = select(TransactionTag.transaction_id).where(
            TransactionTag.tag_id == filters.tag_id
        )
        query = query.where(Transaction.id.in_(tagged))
    if words := filters.text.casefold().split():
        query = query.outerjoin(Counterparty, Transaction.counterparty_id == Counterparty.id)
        for word in words:
            query = query.where(
                or_(
                    func.casefold(Transaction.note).contains(word, autoescape=True),
                    func.casefold(Counterparty.name).contains(word, autoescape=True),
                )
            )

    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    page = session.scalars(
        query.options(selectinload(Transaction.postings), selectinload(Transaction.tags))
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(page), total
