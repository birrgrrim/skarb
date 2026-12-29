import datetime as dt
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from skarb import accounts
from skarb.api.deps import ERROR_RESPONSES, SessionDep, UserId
from skarb.models import Account, AccountType
from skarb.money import Money
from skarb.rates import KYIV

router = APIRouter(prefix="/accounts", tags=["accounts"], responses=ERROR_RESPONSES)

type AccountName = Annotated[str, Field(min_length=1)]


class AccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    type: Literal["asset", "liability"] = Field(description="Credit cards and loans: liability")
    currency: str
    name: AccountName
    institution: str | None = None
    holder_id: int | None = None
    is_business: bool = False


class AccountUpdate(BaseModel):
    """Only the fields that are present are changed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: AccountName = ""
    institution: str | None = None
    holder_id: int | None = None
    is_business: bool = False


class AccountRead(BaseModel):
    id: int
    type: AccountType
    currency: str
    name: str
    institution: str | None
    holder_id: int | None
    is_business: bool
    archived: bool
    balance: Decimal = Field(description="Negative for a debt")
    balance_uah: Decimal | None = Field(description="At today's rate, if it is known")


def _read(session: Session, account: Account, balance: int) -> AccountRead:
    assert account.currency is not None  # noqa: S101
    money = Money(balance, account.currency)
    value = accounts.value_in_uah(session, money, dt.datetime.now(KYIV).date())
    return AccountRead(
        id=account.id,
        type=account.type,
        currency=account.currency,
        name=account.name,
        institution=account.institution,
        holder_id=account.holder_id,
        is_business=account.is_business,
        archived=account.archived_at is not None,
        balance=money.to_decimal(),
        balance_uah=value.to_decimal() if value else None,
    )


def _read_one(session: Session, user_id: int, account: Account) -> AccountRead:
    return _read(session, account, accounts.account_balances(session, user_id).get(account.id, 0))


@router.get("")
def list_accounts(
    session: SessionDep, user_id: UserId, include_archived: Annotated[bool, Query()] = False
) -> list[AccountRead]:
    balances = accounts.account_balances(session, user_id)
    rows = accounts.list_accounts(session, user_id, include_archived=include_archived)
    return [_read(session, row, balances.get(row.id, 0)) for row in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_account(session: SessionDep, user_id: UserId, body: AccountCreate) -> AccountRead:
    fields = body.model_dump(exclude={"type", "currency"})
    account = accounts.create_account(
        session, user_id, AccountType(body.type), body.currency, fields
    )
    return _read_one(session, user_id, account)


@router.patch("/{account_id}")
def update_account(
    session: SessionDep, user_id: UserId, account_id: int, body: AccountUpdate
) -> AccountRead:
    fields = body.model_dump(exclude_unset=True)
    account = accounts.update_account(session, user_id, account_id, fields)
    return _read_one(session, user_id, account)


@router.post("/{account_id}/archive")
def archive_account(session: SessionDep, user_id: UserId, account_id: int) -> AccountRead:
    account = accounts.set_account_archived(session, user_id, account_id, True)
    return _read_one(session, user_id, account)


@router.post("/{account_id}/restore")
def restore_account(session: SessionDep, user_id: UserId, account_id: int) -> AccountRead:
    account = accounts.set_account_archived(session, user_id, account_id, False)
    return _read_one(session, user_id, account)


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(session: SessionDep, user_id: UserId, account_id: int) -> None:
    accounts.delete_account(session, user_id, account_id)
