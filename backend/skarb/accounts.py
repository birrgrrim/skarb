"""Accounts that hold money or debt, and their balances."""

import datetime as dt
from collections.abc import Mapping
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from skarb.errors import DomainError, NotFoundError
from skarb.models import Account, AccountType, Person, Posting, SecurityEvent
from skarb.money import BASE_CURRENCY, CURRENCY_DECIMALS, Money
from skarb.rates import RateNotFoundError, rate_on, to_base

MONEY_ACCOUNT_TYPES = (AccountType.ASSET, AccountType.LIABILITY)


def list_accounts(session: Session, user_id: int, *, include_archived: bool) -> list[Account]:
    query = select(Account).where(Account.user_id == user_id, Account.type.in_(MONEY_ACCOUNT_TYPES))
    if not include_archived:
        query = query.where(Account.archived_at.is_(None))
    return list(session.scalars(query.order_by(Account.id)))


def get_account(session: Session, user_id: int, account_id: int) -> Account:
    account = session.get(Account, account_id)
    if account is None or account.user_id != user_id or account.type not in MONEY_ACCOUNT_TYPES:
        raise NotFoundError(f"Account {account_id} does not exist")
    return account


def create_account(
    session: Session, user_id: int, kind: AccountType, currency: str, fields: Mapping[str, Any]
) -> Account:
    if currency not in CURRENCY_DECIMALS:
        raise DomainError(f"Unsupported currency: {currency}")
    account = Account(user_id=user_id, type=kind, currency=currency)
    _set_fields(session, account, fields)
    session.add(account)
    session.flush()
    return account


def update_account(
    session: Session, user_id: int, account_id: int, fields: Mapping[str, Any]
) -> Account:
    """Change descriptive fields. The type and currency are fixed, since history depends on them."""
    account = get_account(session, user_id, account_id)
    _set_fields(session, account, fields)
    session.flush()
    return account


def set_account_archived(
    session: Session, user_id: int, account_id: int, archived: bool
) -> Account:
    account = get_account(session, user_id, account_id)
    now = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    account.archived_at = (account.archived_at or now) if archived else None
    session.flush()
    return account


def delete_account(session: Session, user_id: int, account_id: int) -> None:
    account = get_account(session, user_id, account_id)
    if any(
        session.scalar(select(row.id).where(row.account_id == account.id).limit(1))
        for row in (Posting, SecurityEvent)
    ):
        raise DomainError("The account has transactions. Archive it instead")
    session.delete(account)
    session.flush()


def account_balances(session: Session, user_id: int) -> dict[int, int]:
    """Balance in minor units by account ID. A debt is negative."""
    rows = session.execute(
        select(Posting.account_id, func.sum(Posting.amount))
        .join(Account)
        .where(Account.user_id == user_id, Account.type.in_(MONEY_ACCOUNT_TYPES))
        .group_by(Posting.account_id)
    )
    return {account_id: total for account_id, total in rows}


def value_on(session: Session, money: Money, currency: str, date: dt.date) -> Money | None:
    """Value at the NBU rate, or None when there is no rate yet."""
    if money.currency == currency:
        return money
    try:
        value = to_base(session, money, date)
        if currency == BASE_CURRENCY:
            return value
        return value.convert_from_base(rate_on(session, currency, date), currency)
    except RateNotFoundError:
        return None


def _set_fields(session: Session, account: Account, fields: Mapping[str, Any]) -> None:
    holder_id = fields.get("holder_id")
    if holder_id is not None:
        holder = session.get(Person, holder_id)
        if holder is None or holder.user_id != account.user_id:
            raise DomainError(f"Person {holder_id} does not exist")
    for name, value in fields.items():
        setattr(account, name, value)
    if account.holds_securities:
        if account.type is not AccountType.ASSET or account.currency != BASE_CURRENCY:
            raise DomainError(f"Only an asset account in {BASE_CURRENCY} can hold securities")
    elif account.id and session.scalar(
        select(SecurityEvent.id).where(SecurityEvent.account_id == account.id).limit(1)
    ):
        raise DomainError("There are operations with securities on this account")
