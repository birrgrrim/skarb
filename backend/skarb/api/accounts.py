import datetime as dt
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from skarb import accounts, balances, investments
from skarb.api.deps import ERROR_RESPONSES, SessionDep, UserId
from skarb.models import Account, AccountPurpose, AccountType, BalanceCheck
from skarb.money import BASE_CURRENCY, Money
from skarb.rates import today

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
    purpose: AccountPurpose = AccountPurpose.EVERYDAY
    holds_securities: bool = Field(False, description="An account at a broker")


class AccountUpdate(BaseModel):
    """Only the fields that are present are changed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: AccountName = ""
    institution: str | None = None
    holder_id: int | None = None
    is_business: bool = False
    purpose: AccountPurpose = AccountPurpose.EVERYDAY
    holds_securities: bool = Field(False, description="An account at a broker")


class AccountRead(BaseModel):
    id: int
    type: AccountType
    currency: str
    name: str
    institution: str | None
    holder_id: int | None
    is_business: bool
    purpose: AccountPurpose
    holds_securities: bool
    archived: bool
    balance: Decimal = Field(description="By the ledger. Negative for a debt")
    value: Decimal | None = Field(
        description="What the account is worth, when it holds securities. The balance is then only"
        " the money moved to it"
    )
    balance_uah: Decimal | None = Field(
        description="Of the value or the balance, at today's rate, if it is known"
    )
    balance_usd: Decimal | None = Field(
        description="Of the value or the balance, at today's rate, if it is known"
    )
    last_checked: dt.date | None = Field(description="When the real balance was last entered")


class BalanceCheckWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    balance: Decimal = Field(max_digits=18, description="Negative for a debt")
    category_id: int | None = Field(
        None, description="Count the difference here. Otherwise it only corrects the balance"
    )


class BalanceCheckRead(BaseModel):
    date: dt.date
    balance: Decimal
    difference: Decimal = Field(description="The part no transaction explains")
    category_id: int | None


def _read(
    session: Session,
    account: Account,
    balance: int,
    last_checked: dt.date | None,
    gain: int | None,
) -> AccountRead:
    assert account.currency is not None  # noqa: S101
    money = Money(balance, account.currency)
    worth = Money(balance + (gain or 0), account.currency)
    value = accounts.value_on(session, worth, BASE_CURRENCY, today())
    in_usd = accounts.value_on(session, worth, "USD", today())
    return AccountRead(
        id=account.id,
        type=account.type,
        currency=account.currency,
        name=account.name,
        institution=account.institution,
        holder_id=account.holder_id,
        is_business=account.is_business,
        purpose=account.purpose,
        holds_securities=account.holds_securities,
        archived=account.archived_at is not None,
        balance=money.to_decimal(),
        value=None if gain is None else worth.to_decimal(),
        balance_uah=value.to_decimal() if value else None,
        balance_usd=in_usd.to_decimal() if in_usd else None,
        last_checked=last_checked,
    )


def _read_one(session: Session, user_id: int, account: Account) -> AccountRead:
    return _read(
        session,
        account,
        accounts.account_balances(session, user_id).get(account.id, 0),
        balances.last_check_dates(session, user_id).get(account.id),
        investments.account_gains(session, user_id).get(account.id),
    )


def _read_check(check: BalanceCheck) -> BalanceCheckRead:
    currency = check.account.currency
    assert currency is not None  # noqa: S101
    return BalanceCheckRead(
        date=check.date,
        balance=Money(check.amount, currency).to_decimal(),
        difference=Money(balances.difference(check), currency).to_decimal(),
        category_id=check.category_id,
    )


@router.get("")
def list_accounts(
    session: SessionDep, user_id: UserId, include_archived: Annotated[bool, Query()] = False
) -> list[AccountRead]:
    totals = accounts.account_balances(session, user_id)
    checked = balances.last_check_dates(session, user_id)
    rows = accounts.list_accounts(session, user_id, include_archived=include_archived)
    gains = investments.account_gains(session, user_id)
    return [
        _read(session, row, totals.get(row.id, 0), checked.get(row.id), gains.get(row.id))
        for row in rows
    ]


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


@router.get("/{account_id}/balance-checks")
def list_balance_checks(
    session: SessionDep, user_id: UserId, account_id: int
) -> list[BalanceCheckRead]:
    return [_read_check(row) for row in balances.list_checks(session, user_id, account_id)]


@router.put("/{account_id}/balance-checks/{date}")
def set_balance(
    session: SessionDep, user_id: UserId, account_id: int, date: dt.date, body: BalanceCheckWrite
) -> BalanceCheckRead:
    check = balances.set_balance(session, user_id, account_id, date, body.balance, body.category_id)
    return _read_check(check)


@router.delete("/{account_id}/balance-checks/{date}", status_code=status.HTTP_204_NO_CONTENT)
def delete_balance_check(
    session: SessionDep, user_id: UserId, account_id: int, date: dt.date
) -> None:
    balances.delete_check(session, user_id, account_id, date)
