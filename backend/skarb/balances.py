"""Balance checks: what an account really held, and corrections that explain the difference.

A check is a fact. The correction is derived from it and shrinks by itself when missing
transactions are entered later.
"""

import datetime as dt
from collections.abc import Iterable, Sequence
from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from skarb import ledger
from skarb.accounts import get_account
from skarb.categories import get_category
from skarb.errors import DomainError, NotFoundError
from skarb.ledger import PostingData, TransactionData
from skarb.models import (
    Account,
    AccountType,
    BalanceCheck,
    Posting,
    SecurityEvent,
    Transaction,
)
from skarb.money import Money
from skarb.rates import KYIV, to_base

CORRECTION_SOURCE = "balance-check"
EQUITY_NAME = "Balance corrections"


def list_checks(session: Session, user_id: int, account_id: int) -> Sequence[BalanceCheck]:
    """Newest first."""
    account = get_account(session, user_id, account_id)
    return session.scalars(
        select(BalanceCheck)
        .where(BalanceCheck.account_id == account.id)
        .order_by(BalanceCheck.date.desc())
    ).all()


def last_check_dates(session: Session, user_id: int) -> dict[int, dt.date]:
    rows = session.execute(
        select(BalanceCheck.account_id, func.max(BalanceCheck.date))
        .join(Account, BalanceCheck.account_id == Account.id)
        .where(Account.user_id == user_id)
        .group_by(BalanceCheck.account_id)
    )
    return {account_id: date for account_id, date in rows}


def set_balance(
    session: Session,
    user_id: int,
    account_id: int,
    date: dt.date,
    balance: Decimal,
    category_id: int | None = None,
) -> BalanceCheck:
    """Record the real balance at the end of a day, replacing an earlier check of that day.

    With a category the difference counts as spending, otherwise it only corrects the balance.
    """
    account = get_account(session, user_id, account_id)
    assert account.currency is not None  # noqa: S101
    if date > dt.datetime.now(KYIV).date():
        raise DomainError("A balance cannot be checked in the future")
    if session.scalar(
        select(SecurityEvent.id).where(SecurityEvent.account_id == account.id).limit(1)
    ):
        raise DomainError("The value of this account is calculated from its securities")
    if category_id is not None:
        get_category(session, user_id, category_id)
    try:
        amount = Money.from_decimal(balance, account.currency).minor
    except ValueError as error:
        raise DomainError(str(error)) from error

    last_transaction_id = session.scalar(select(func.max(Transaction.id))) or 0
    check = _find(session, account.id, date)
    if check is None:
        check = BalanceCheck(account_id=account.id, date=date)
        session.add(check)
    check.amount = amount
    check.category_id = category_id
    check.last_transaction_id = last_transaction_id
    session.flush()
    refresh_corrections(session, user_id, [account.id])
    return check


def delete_check(session: Session, user_id: int, account_id: int, date: dt.date) -> None:
    account = get_account(session, user_id, account_id)
    check = _find(session, account.id, date)
    if check is None:
        raise NotFoundError(f"There is no balance check on {date}")
    _remove_correction(session, user_id, check)
    session.delete(check)
    session.flush()
    refresh_corrections(session, user_id, [account.id])


def refresh_corrections(session: Session, user_id: int, account_ids: Iterable[int]) -> None:
    """Make every check of these accounts true again. Call after changing their transactions."""
    checks = session.scalars(
        select(BalanceCheck)
        .where(BalanceCheck.account_id.in_(set(account_ids)))
        # Later corrections depend on earlier ones.
        .order_by(BalanceCheck.account_id, BalanceCheck.date)
    ).all()
    for check in checks:
        _refresh(session, user_id, check)


def difference(check: BalanceCheck) -> int:
    """The part of the balance no transaction explains, in minor units."""
    if check.correction is None:
        return 0
    return next(p.amount for p in check.correction.postings if p.account_id == check.account_id)


def _refresh(session: Session, user_id: int, check: BalanceCheck) -> None:
    missing = check.amount - _calculated(session, check)
    if missing == 0:
        _remove_correction(session, user_id, check)
        return
    offset_id = check.category_id or _equity_account(session, user_id).id
    correction = check.correction
    if (
        correction is not None
        and difference(check) == missing
        and offset_id in {p.account_id for p in correction.postings}
    ):
        return

    currency = check.account.currency
    assert currency is not None  # noqa: S101
    money = Money(missing, currency)
    base = to_base(session, money, check.date).minor
    data = TransactionData(
        date=check.date,
        postings=[
            PostingData(check.account_id, money, base),
            PostingData(offset_id, Money(-missing, currency), -base),
        ],
    )
    if correction is None:
        check.correction = ledger.create_transaction(
            session, user_id, data, source=CORRECTION_SOURCE
        )
    else:
        ledger.update_transaction(session, user_id, correction.id, data)
    session.flush()


def _calculated(session: Session, check: BalanceCheck) -> int:
    """The balance according to transactions, without the check's own correction.

    Of the transactions on the day itself, those entered after the check happened after it.
    """
    query = (
        select(func.coalesce(func.sum(Posting.amount), 0))
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .where(
            Posting.account_id == check.account_id,
            or_(
                Transaction.date < check.date,
                and_(
                    Transaction.date == check.date,
                    Transaction.id <= check.last_transaction_id,
                ),
            ),
        )
    )
    if check.correction_id is not None:
        query = query.where(Transaction.id != check.correction_id)
    return session.scalar(query) or 0


def _remove_correction(session: Session, user_id: int, check: BalanceCheck) -> None:
    correction = check.correction
    if correction is None:
        return
    check.correction = None
    session.flush()
    ledger.delete_transaction(session, user_id, correction.id)


def _find(session: Session, account_id: int, date: dt.date) -> BalanceCheck | None:
    return session.scalar(
        select(BalanceCheck).where(BalanceCheck.account_id == account_id, BalanceCheck.date == date)
    )


def _equity_account(session: Session, user_id: int) -> Account:
    account = session.scalar(
        select(Account).where(
            Account.user_id == user_id,
            Account.type == AccountType.EQUITY,
            Account.name == EQUITY_NAME,
        )
    )
    if account is None:
        account = Account(user_id=user_id, type=AccountType.EQUITY, name=EQUITY_NAME)
        session.add(account)
        session.flush()
    return account
