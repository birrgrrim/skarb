import datetime as dt
from dataclasses import asdict
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from skarb import accounts, reports
from skarb.api.deps import ERROR_RESPONSES, REIMBURSED, SessionDep, UserId
from skarb.money import Money
from skarb.valuation import Converter, ReportCurrency

router = APIRouter(prefix="/reports", tags=["reports"], responses=ERROR_RESPONSES)


class CategoryTotal(BaseModel):
    category_id: int
    amount: Decimal
    transactions: int


class PersonTotal(BaseModel):
    person_id: int | None
    spent: Decimal


class ReportSummary(BaseModel):
    spent: Decimal
    earned: Decimal
    categories: list[CategoryTotal] = Field(
        description="Income and expense, largest first. Subcategories are not added to parents"
    )
    people: list[PersonTotal]


class MonthTotal(BaseModel):
    month: dt.date = Field(description="The first day")
    spent: Decimal
    earned: Decimal


class AccountMonth(BaseModel):
    """opening + received + sent + corrections = closing, in the currency of the account."""

    month: dt.date = Field(description="The first day")
    opening: Decimal
    received: Decimal
    sent: Decimal = Field(description="Negative")
    corrections: Decimal = Field(description="Made by balance checks")
    closing: Decimal


class CashFlow(BaseModel):
    """opening + earned - spent - reimbursed - invested - debts + other = closing"""

    opening: Decimal = Field(description="Everyday accounts, less what is owed on credit cards")
    closing: Decimal
    earned: Decimal
    spent: Decimal = Field(description="Without what someone else pays back")
    reimbursed: Decimal
    invested: Decimal = Field(description="Moved to investments, less what came back")
    debts: Decimal = Field(description="Paid off or lent, less what was borrowed or returned")
    other: Decimal = Field(description="Exchange rates, balance corrections and anything else")


type Currency = Annotated[
    ReportCurrency, Query(description="Every day is converted at its own NBU rate")
]


@router.get("/cash-flow")
def get_cash_flow(
    session: SessionDep,
    user_id: UserId,
    date_from: dt.date,
    date_to: dt.date,
    currency: Currency = "UAH",
) -> CashFlow:
    flow = reports.cash_flow(session, user_id, date_from, date_to, currency)
    show = Converter(session, currency).show
    return CashFlow(**{name: show(minor) for name, minor in asdict(flow).items()})


@router.get("/summary")
def get_summary(
    session: SessionDep,
    user_id: UserId,
    date_from: dt.date,
    date_to: dt.date,
    reimbursed: Annotated[bool, Query(description=REIMBURSED)] = True,
    currency: Currency = "UAH",
) -> ReportSummary:
    summary = reports.summarize(
        session, user_id, date_from, date_to, reimbursed=reimbursed, currency=currency
    )
    show = Converter(session, currency).show
    return ReportSummary(
        spent=show(summary.spent),
        earned=show(summary.earned),
        categories=[
            CategoryTotal(
                category_id=row.category_id,
                amount=show(row.amount),
                transactions=row.transactions,
            )
            for row in summary.categories
        ],
        people=[
            PersonTotal(person_id=person_id, spent=show(amount))
            for person_id, amount in summary.people.items()
        ],
    )


@router.get("/months")
def get_months(
    session: SessionDep,
    user_id: UserId,
    last: Annotated[dt.date, Query(description="Any day of the last month")],
    months: Annotated[int, Query(ge=1, le=60)] = 12,
    category_id: Annotated[int | None, Query(description="Includes its subcategories")] = None,
    reimbursed: Annotated[bool, Query(description=REIMBURSED)] = True,
    currency: Currency = "UAH",
) -> list[MonthTotal]:
    rows = reports.by_month(
        session, user_id, last, months, category_id, reimbursed=reimbursed, currency=currency
    )
    show = Converter(session, currency).show
    return [
        MonthTotal(month=row.month, spent=show(row.spent), earned=show(row.earned)) for row in rows
    ]


@router.get("/accounts/{account_id}/months")
def get_account_months(
    session: SessionDep,
    user_id: UserId,
    account_id: int,
    last: Annotated[dt.date, Query(description="Any day of the last month")],
    months: Annotated[int, Query(ge=1, le=60)] = 12,
) -> list[AccountMonth]:
    currency = accounts.get_account(session, user_id, account_id).currency
    assert currency is not None  # noqa: S101
    return [
        AccountMonth(
            month=row.month,
            **{
                name: Money(getattr(row, name), currency).to_decimal()
                for name in ("opening", "received", "sent", "corrections", "closing")
            },
        )
        for row in reports.account_months(session, user_id, account_id, last, months)
    ]
