"""Everyday operations, translated into balanced postings.

Amounts are positive decimals. A `rate` always means UAH per one unit of the foreign
currency, whichever way the money moves. Without one, the NBU rate of the day is used.
"""

import datetime as dt
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from skarb.accounts import MONEY_ACCOUNT_TYPES
from skarb.categories import CATEGORY_TYPES
from skarb.errors import DomainError
from skarb.ledger import PostingData, TransactionData
from skarb.models import Account, AccountType
from skarb.money import BASE_CURRENCY, Money, allocate
from skarb.rates import to_base

type Amount = Annotated[Decimal, Field(gt=0, max_digits=18)]
type SignedAmount = Annotated[Decimal, Field(max_digits=18)]
type Rate = Annotated[Decimal, Field(gt=0, max_digits=18)]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Fee(Command):
    category_id: int
    amount: Amount
    person_id: int | None = Field(None, description="Who it was for")


class Line(Command):
    category_id: int
    amount: SignedAmount = Field(
        description="Negative for a part that was deducted. The total must be positive"
    )
    person_id: int | None = Field(None, description="Who it was for")


class OperationBase(Command):
    date: dt.date
    counterparty_id: int | None = None
    note: str = ""
    tag_ids: list[int] = []
    rate: Rate | None = Field(
        None, description="UAH per unit of the foreign currency, if not the NBU rate"
    )


class CategorizedOperation(OperationBase):
    account_id: int
    lines: list[Line] = Field(min_length=1)
    currency: str | None = Field(
        None, description="Currency of the lines, if not that of the account"
    )
    account_amount: Amount | None = Field(
        None, description="What the account was charged or credited, if in another currency"
    )


class Expense(CategorizedOperation):
    kind: Literal["expense"]


class Income(CategorizedOperation):
    kind: Literal["income"]


class Transfer(OperationBase):
    """Between own accounts, including currency exchange and paying off a credit card."""

    kind: Literal["transfer"]
    from_account_id: int
    to_account_id: int
    amount: Amount = Field(description="In the source currency, without the fee")
    received_amount: Amount | None = Field(
        None, description="What arrives, in the target currency, if it is different"
    )
    fee: Fee | None = Field(None, description="Charged on top, in the source currency")


type Operation = Annotated[Expense | Income | Transfer, Field(discriminator="kind")]


def build_transaction(session: Session, user_id: int, operation: Operation) -> TransactionData:
    if isinstance(operation, Transfer):
        postings = _transfer_postings(session, user_id, operation)
    else:
        postings = _categorized_postings(session, user_id, operation)
    return TransactionData(
        date=operation.date,
        postings=postings,
        counterparty_id=operation.counterparty_id,
        note=operation.note.strip(),
        tag_ids=operation.tag_ids,
    )


def _categorized_postings(
    session: Session, user_id: int, operation: Expense | Income
) -> list[PostingData]:
    account_currency = _money_account_currency(session, user_id, operation.account_id)
    currency = operation.currency or account_currency
    kind = AccountType(operation.kind)
    for line in operation.lines:
        _check_category(session, user_id, line.category_id, kind)
    amounts = [_money(line.amount, currency) for line in operation.lines]
    total = Money(sum(amount.minor for amount in amounts), currency)
    if total.minor <= 0:
        raise DomainError("The total must be positive")

    if currency == account_currency:
        if operation.account_amount is not None:
            raise DomainError("The account amount is only for a different currency")
        in_account = total
    else:
        in_account = _exchange(total, account_currency, operation.account_amount, operation.rate)
    # A UAH side is the exact value. Otherwise the amount has to be valued at a rate.
    if currency == BASE_CURRENCY:
        base = total.minor
    else:
        custom_rate = operation.rate if currency == account_currency else None
        base = to_base(session, in_account, operation.date, custom_rate).minor
    if currency == account_currency == BASE_CURRENCY and operation.rate is not None:
        raise DomainError(f"A rate makes no sense for an operation in {BASE_CURRENCY}")

    sign = 1 if kind is AccountType.EXPENSE else -1
    bases = allocate(base, [amount.minor for amount in amounts])
    return [
        PostingData(
            operation.account_id, Money(-sign * in_account.minor, account_currency), -sign * base
        ),
        *(
            PostingData(
                line.category_id, Money(sign * amount.minor, currency), sign * part, line.person_id
            )
            for line, amount, part in zip(operation.lines, amounts, bases, strict=True)
        ),
    ]


def _transfer_postings(session: Session, user_id: int, operation: Transfer) -> list[PostingData]:
    if operation.from_account_id == operation.to_account_id:
        raise DomainError("Cannot transfer to the same account")
    source = _money_account_currency(session, user_id, operation.from_account_id)
    target = _money_account_currency(session, user_id, operation.to_account_id)
    sent = _money(operation.amount, source)

    if source == target:
        if operation.received_amount is not None:
            raise DomainError("Record a difference in the same currency as a fee")
        if operation.rate is not None and source == BASE_CURRENCY:
            raise DomainError(f"A rate makes no sense for an operation in {BASE_CURRENCY}")
        received = sent
    else:
        received = _exchange(sent, target, operation.received_amount, operation.rate)
    custom_rate = operation.rate if source == target else None
    if target == BASE_CURRENCY:
        base = received.minor
    else:
        base = to_base(session, sent, operation.date, custom_rate).minor

    fee_minor = fee_base = 0
    postings = [PostingData(operation.to_account_id, received, base)]
    if operation.fee is not None:
        _check_category(session, user_id, operation.fee.category_id, AccountType.EXPENSE)
        fee = _money(operation.fee.amount, source)
        fee_minor = fee.minor
        fee_base = to_base(session, fee, operation.date, operation.rate).minor
        postings.append(
            PostingData(operation.fee.category_id, fee, fee_base, operation.fee.person_id)
        )
    paid = PostingData(
        operation.from_account_id, Money(-sent.minor - fee_minor, source), -base - fee_base
    )
    return [paid, *postings]


def _exchange(money: Money, currency: str, exact: Decimal | None, rate: Decimal | None) -> Money:
    """The other side of an exchange: either the exact amount or one calculated at a rate."""
    if (exact is None) == (rate is None):
        raise DomainError("An exchange needs either the amount in the other currency or a rate")
    if exact is not None:
        return _money(exact, currency)
    assert rate is not None  # noqa: S101
    if currency == BASE_CURRENCY:
        result = money.convert(rate)
    elif money.currency == BASE_CURRENCY:
        result = money.convert_from_base(rate, currency)
    else:
        raise DomainError("Enter both amounts to exchange one foreign currency for another")
    if result.minor == 0:
        raise DomainError("The amount is too small to exchange")
    return result


def _money(value: Decimal, currency: str) -> Money:
    try:
        return Money.from_decimal(value, currency)
    except ValueError as error:
        raise DomainError(str(error)) from error


def _own_account(session: Session, user_id: int, account_id: int) -> Account:
    account = session.get(Account, account_id)
    if account is None or account.user_id != user_id:
        raise DomainError(f"Account {account_id} does not exist")
    return account


def _money_account_currency(session: Session, user_id: int, account_id: int) -> str:
    account = _own_account(session, user_id, account_id)
    if account.type not in MONEY_ACCOUNT_TYPES or account.currency is None:
        raise DomainError(f"{account.name!r} is not an account that holds money")
    return account.currency


def _check_category(session: Session, user_id: int, category_id: int, kind: AccountType) -> None:
    account = _own_account(session, user_id, category_id)
    if account.type not in CATEGORY_TYPES or account.type != kind:
        raise DomainError(f"{account.name!r} is not an {kind} category")
