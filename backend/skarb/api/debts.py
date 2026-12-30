import datetime as dt
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from skarb import debts
from skarb.accounts import get_account
from skarb.api.deps import ERROR_RESPONSES, SessionDep, UserId
from skarb.errors import DomainError
from skarb.models import LoanTerms
from skarb.money import Money
from skarb.valuation import ReportCurrency

router = APIRouter(prefix="/debts", tags=["debts"], responses=ERROR_RESPONSES)

type Rate = Annotated[Decimal, Field(ge=0, le=1000, description="Percent a year")]
type Amount = Annotated[Decimal, Field(gt=0, max_digits=18)]


class LoanPayment(BaseModel):
    date: dt.date
    principal: Decimal
    interest: Decimal
    extra: Decimal = Field(description="Insurance or another yearly cost on top of the payment")
    left: Decimal = Field(description="Owed after the payment")


class DebtRead(BaseModel):
    """opening - paid + borrowed + other = closing, in the currency of the report."""

    account_id: int
    name: str
    owed_to_me: bool = Field(description="Someone else is to pay it back")
    opening: Decimal
    paid: Decimal
    borrowed: Decimal
    other: Decimal = Field(description="Exchange rates and balance corrections")
    closing: Decimal
    interest: Decimal = Field(description="Paid in the period on top of the debt itself")
    currency: str = Field(description="Of the fields below")
    held: Decimal = Field(description="Owed at the end of the period")
    left: Decimal = Field(description="Owed now")
    peak: Decimal = Field(description="The most that was ever owed")
    next_payment: LoanPayment | None = Field(description="When the terms of the loan are known")
    last_payment: dt.date | None
    interest_left: Decimal
    extra_left: Decimal


class OwedInMonth(BaseModel):
    month: dt.date
    owed: Decimal


class DebtReport(BaseModel):
    debts: list[DebtRead]
    months: list[OwedInMonth] = Field(description="Owed to others at the end of each month")


class LoanTermsWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payment: Amount = Field(description="Monthly, with interest")
    payment_day: int = Field(ge=1, le=28)
    rate: Rate
    later_rate: Rate | None = None
    later_rate_from: dt.date | None = None
    yearly_cost: Amount | None = Field(None, description="Such as insurance the loan requires")
    yearly_cost_from: dt.date | None = Field(None, description="When it is paid next")


class LoanRead(BaseModel):
    terms: LoanTermsWrite | None
    payments: list[LoanPayment] = Field(description="Still to come, from what is owed now")


@router.get("")
def get_debts(
    session: SessionDep,
    user_id: UserId,
    date_from: dt.date,
    date_to: dt.date,
    last: Annotated[dt.date, Query(description="Any day of the last of the 12 months")],
    currency: ReportCurrency = "UAH",
) -> DebtReport:
    if date_from > date_to:
        raise DomainError("The period ends before it starts")

    def show(minor: int) -> Decimal:
        return Money(minor, currency).to_decimal()

    rows = []
    for row in debts.report(session, user_id, date_from, date_to, currency):
        account = get_account(session, user_id, row.account_id)
        assert account.currency is not None  # noqa: S101
        held = account.currency
        payments = [_read_payment(payment, held) for payment in row.schedule]
        zero = Money(0, held).to_decimal()
        rows.append(
            DebtRead(
                account_id=account.id,
                name=account.name,
                owed_to_me=row.owed_to_me,
                opening=show(row.opening),
                paid=show(row.paid),
                borrowed=show(row.borrowed),
                other=show(row.other),
                closing=show(row.closing),
                interest=show(row.interest),
                currency=held,
                held=Money(row.held, held).to_decimal(),
                left=Money(row.left, held).to_decimal(),
                peak=Money(row.peak, held).to_decimal(),
                next_payment=payments[0] if payments else None,
                last_payment=payments[-1].date if payments else None,
                interest_left=sum((p.interest for p in payments), zero),
                extra_left=sum((p.extra for p in payments), zero),
            )
        )
    months = debts.owed_by_month(session, user_id, last, currency)
    return DebtReport(
        debts=rows, months=[OwedInMonth(month=month, owed=show(owed)) for month, owed in months]
    )


@router.get("/{account_id}/loan")
def get_loan(session: SessionDep, user_id: UserId, account_id: int) -> LoanRead:
    return _read_loan(session, user_id, account_id)


@router.put("/{account_id}/loan")
def set_loan(
    session: SessionDep, user_id: UserId, account_id: int, body: LoanTermsWrite
) -> LoanRead:
    currency = _currency(session, user_id, account_id)

    def minor(amount: Decimal) -> int:
        try:
            return Money.from_decimal(amount, currency).minor
        except ValueError as error:
            raise DomainError(str(error)) from error

    terms = LoanTerms(
        account_id=account_id,
        payment=minor(body.payment),
        payment_day=body.payment_day,
        rate=body.rate,
        later_rate=body.later_rate,
        later_rate_from=body.later_rate_from,
        yearly_cost=None if body.yearly_cost is None else minor(body.yearly_cost),
        yearly_cost_from=body.yearly_cost_from,
    )
    debts.set_terms(session, user_id, terms)
    return _read_loan(session, user_id, account_id)


@router.delete("/{account_id}/loan", status_code=status.HTTP_204_NO_CONTENT)
def delete_loan(session: SessionDep, user_id: UserId, account_id: int) -> None:
    debts.delete_terms(session, user_id, account_id)


def _currency(session: Session, user_id: int, account_id: int) -> str:
    currency = get_account(session, user_id, account_id).currency
    assert currency is not None  # noqa: S101
    return currency


def _read_payment(payment: debts.LoanPayment, currency: str) -> LoanPayment:
    def show(minor: int) -> Decimal:
        return Money(minor, currency).to_decimal()

    return LoanPayment(
        date=payment.date,
        principal=show(payment.principal),
        interest=show(payment.interest),
        extra=show(payment.extra),
        left=show(payment.left),
    )


def _read_loan(session: Session, user_id: int, account_id: int) -> LoanRead:
    currency = _currency(session, user_id, account_id)
    terms = debts.get_terms(session, user_id, account_id)
    if terms is None:
        return LoanRead(terms=None, payments=[])
    account = get_account(session, user_id, account_id)
    cost = terms.yearly_cost
    return LoanRead(
        terms=LoanTermsWrite(
            payment=Money(terms.payment, currency).to_decimal(),
            payment_day=terms.payment_day,
            rate=terms.rate,
            later_rate=terms.later_rate,
            later_rate_from=terms.later_rate_from,
            yearly_cost=None if cost is None else Money(cost, currency).to_decimal(),
            yearly_cost_from=terms.yearly_cost_from,
        ),
        payments=[_read_payment(row, currency) for row in debts.schedule(session, account)],
    )
