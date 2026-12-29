"""The only place that writes transactions. Every write is validated here."""

import datetime as dt
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from skarb.errors import DomainError, NotFoundError
from skarb.models import Account, Counterparty, Person, Posting, Tag, Transaction
from skarb.money import BASE_CURRENCY, Money


class LedgerError(DomainError):
    """The requested change would break the books."""


@dataclass(frozen=True)
class PostingData:
    account_id: int
    amount: Money
    # Value in UAH minor units on the transaction date.
    base_amount: int
    person_id: int | None = None


@dataclass(frozen=True)
class TransactionData:
    date: dt.date
    postings: Sequence[PostingData]
    counterparty_id: int | None = None
    note: str = ""
    tag_ids: Collection[int] = ()


def create_transaction(
    session: Session,
    user_id: int,
    data: TransactionData,
    *,
    source: str = "manual",
    external_id: str | None = None,
) -> Transaction:
    transaction = Transaction(user_id=user_id, source=source, external_id=external_id)
    _apply(session, transaction, data)
    session.add(transaction)
    session.flush()
    return transaction


def update_transaction(
    session: Session, user_id: int, transaction_id: int, data: TransactionData
) -> Transaction:
    """Replace everything the user can edit. The source and external ID stay."""
    transaction = get_transaction(session, user_id, transaction_id)
    _apply(session, transaction, data)
    session.flush()
    return transaction


def delete_transaction(session: Session, user_id: int, transaction_id: int) -> None:
    session.delete(get_transaction(session, user_id, transaction_id))
    session.flush()


def get_transaction(session: Session, user_id: int, transaction_id: int) -> Transaction:
    transaction = session.get(Transaction, transaction_id)
    if transaction is None or transaction.user_id != user_id:
        raise NotFoundError(f"Transaction {transaction_id} does not exist")
    return transaction


def validate(session: Session, user_id: int, data: TransactionData) -> list[Tag]:
    """Raise LedgerError if the transaction cannot be recorded. Returns its tags."""
    _check_amounts(data.postings)

    accounts = _load(session, Account, user_id, {p.account_id for p in data.postings})
    for posting in data.postings:
        account = accounts[posting.account_id]
        if account.currency not in (None, posting.amount.currency):
            raise LedgerError(
                f"Account {account.id} is in {account.currency}, not {posting.amount.currency}"
            )
    _load(session, Person, user_id, {p.person_id for p in data.postings if p.person_id})
    if data.counterparty_id is not None:
        _load(session, Counterparty, user_id, {data.counterparty_id})
    return list(_load(session, Tag, user_id, set(data.tag_ids)).values())


def _apply(session: Session, transaction: Transaction, data: TransactionData) -> None:
    """Validate fully before changing anything."""
    tags = validate(session, transaction.user_id, data)
    transaction.date = data.date
    transaction.counterparty_id = data.counterparty_id
    transaction.note = data.note
    transaction.tags = tags
    transaction.postings = [
        Posting(
            account_id=p.account_id,
            amount=p.amount.minor,
            currency=p.amount.currency,
            base_amount=p.base_amount,
            person_id=p.person_id,
        )
        for p in data.postings
    ]


def _check_amounts(postings: Sequence[PostingData]) -> None:
    if len(postings) < 2:
        raise LedgerError("A transaction needs at least two postings")

    for posting in postings:
        amount, base = posting.amount.minor, posting.base_amount
        if amount == 0:
            raise LedgerError("A posting amount cannot be zero")
        if posting.amount.currency == BASE_CURRENCY and base != amount:
            raise LedgerError(f"The base amount of a {BASE_CURRENCY} posting must equal its amount")
        # The base amount may round to zero, but must never have the opposite sign.
        if amount * base < 0:
            raise LedgerError("The amount and base amount must have the same sign")

    base_total = sum(p.base_amount for p in postings)
    if base_total != 0:
        raise LedgerError(f"Postings must sum to zero in {BASE_CURRENCY}, not {base_total}")
    currencies = {p.amount.currency for p in postings}
    if len(currencies) == 1 and sum(p.amount.minor for p in postings) != 0:
        raise LedgerError("Postings in a single currency must sum to zero in that currency")


def _load[T: (Account, Person, Counterparty, Tag)](
    session: Session, model: type[T], user_id: int, ids: Collection[int]
) -> dict[int, T]:
    """Fetch rows by ID, refusing any that are missing or belong to another user."""
    rows = session.scalars(select(model).where(model.id.in_(ids), model.user_id == user_id))
    found = {row.id: row for row in rows}
    if missing := set(ids) - found.keys():
        raise LedgerError(f"{model.__name__} {sorted(missing)} does not exist")
    return found
