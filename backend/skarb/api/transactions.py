import datetime as dt
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, Field

from skarb import ledger, search
from skarb.api.deps import ERROR_RESPONSES, SessionDep, UserId
from skarb.models import Transaction
from skarb.money import BASE_CURRENCY, Money
from skarb.operations import Operation, build_transaction

router = APIRouter(prefix="/transactions", tags=["transactions"], responses=ERROR_RESPONSES)


class PostingRead(BaseModel):
    account_id: int = Field(description="An account or a category")
    amount: Decimal = Field(description="Positive: money arrived, or was spent on a category")
    currency: str
    amount_uah: Decimal
    person_id: int | None


class TransactionRead(BaseModel):
    id: int
    date: dt.date
    counterparty_id: int | None
    note: str
    tag_ids: list[int]
    source: str
    postings: list[PostingRead]


class TransactionPage(BaseModel):
    items: list[TransactionRead]
    total: int
    spent_uah: Decimal = Field(description="Over all matches, not only this page")
    earned_uah: Decimal


def _read(transaction: Transaction) -> TransactionRead:
    return TransactionRead(
        id=transaction.id,
        date=transaction.date,
        counterparty_id=transaction.counterparty_id,
        note=transaction.note,
        tag_ids=[tag.id for tag in transaction.tags],
        source=transaction.source,
        postings=[
            PostingRead(
                account_id=posting.account_id,
                amount=Money(posting.amount, posting.currency).to_decimal(),
                currency=posting.currency,
                amount_uah=Money(posting.base_amount, BASE_CURRENCY).to_decimal(),
                person_id=posting.person_id,
            )
            for posting in transaction.postings
        ],
    )


@router.get("")
def list_transactions(
    session: SessionDep,
    user_id: UserId,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
    account_id: Annotated[list[int], Query()] = [],  # noqa: B006
    category_id: Annotated[int | None, Query(description="Includes its subcategories")] = None,
    person_id: int | None = None,
    counterparty_id: int | None = None,
    tag_id: int | None = None,
    text: Annotated[str, Query(description="Words from the note or counterparty")] = "",
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TransactionPage:
    filters = search.TransactionFilter(
        date_from=date_from,
        date_to=date_to,
        account_ids=account_id,
        category_id=category_id,
        person_id=person_id,
        counterparty_id=counterparty_id,
        tag_id=tag_id,
        text=text,
    )
    page = search.find_transactions(session, user_id, filters, limit=limit, offset=offset)
    return TransactionPage(
        items=[_read(row) for row in page.items],
        total=page.total,
        spent_uah=Money(page.spent, BASE_CURRENCY).to_decimal(),
        earned_uah=Money(page.earned, BASE_CURRENCY).to_decimal(),
    )


@router.get("/{transaction_id}")
def get_transaction(session: SessionDep, user_id: UserId, transaction_id: int) -> TransactionRead:
    return _read(ledger.get_transaction(session, user_id, transaction_id))


@router.post("", status_code=status.HTTP_201_CREATED)
def create_transaction(session: SessionDep, user_id: UserId, body: Operation) -> TransactionRead:
    data = build_transaction(session, user_id, body)
    return _read(ledger.create_transaction(session, user_id, data))


@router.put("/{transaction_id}")
def update_transaction(
    session: SessionDep, user_id: UserId, transaction_id: int, body: Operation
) -> TransactionRead:
    data = build_transaction(session, user_id, body)
    return _read(ledger.update_transaction(session, user_id, transaction_id, data))


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(session: SessionDep, user_id: UserId, transaction_id: int) -> None:
    ledger.delete_transaction(session, user_id, transaction_id)
