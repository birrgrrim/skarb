import datetime as dt
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from skarb import reports
from skarb.api.deps import ERROR_RESPONSES, REIMBURSED, SessionDep, UserId
from skarb.money import BASE_CURRENCY, Money

router = APIRouter(prefix="/reports", tags=["reports"], responses=ERROR_RESPONSES)


class CategoryTotal(BaseModel):
    category_id: int
    amount_uah: Decimal
    transactions: int


class PersonTotal(BaseModel):
    person_id: int | None
    spent_uah: Decimal


class ReportSummary(BaseModel):
    spent_uah: Decimal
    earned_uah: Decimal
    categories: list[CategoryTotal] = Field(
        description="Income and expense, largest first. Subcategories are not added to parents"
    )
    people: list[PersonTotal]


class MonthTotal(BaseModel):
    month: dt.date = Field(description="The first day")
    spent_uah: Decimal
    earned_uah: Decimal


def _uah(minor: int) -> Decimal:
    return Money(minor, BASE_CURRENCY).to_decimal()


@router.get("/summary")
def get_summary(
    session: SessionDep,
    user_id: UserId,
    date_from: dt.date,
    date_to: dt.date,
    reimbursed: Annotated[bool, Query(description=REIMBURSED)] = True,
) -> ReportSummary:
    summary = reports.summarize(session, user_id, date_from, date_to, reimbursed=reimbursed)
    return ReportSummary(
        spent_uah=_uah(summary.spent),
        earned_uah=_uah(summary.earned),
        categories=[
            CategoryTotal(
                category_id=row.category_id,
                amount_uah=_uah(row.amount),
                transactions=row.transactions,
            )
            for row in summary.categories
        ],
        people=[
            PersonTotal(person_id=person_id, spent_uah=_uah(amount))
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
) -> list[MonthTotal]:
    rows = reports.by_month(session, user_id, last, months, category_id, reimbursed=reimbursed)
    return [
        MonthTotal(month=row.month, spent_uah=_uah(row.spent), earned_uah=_uah(row.earned))
        for row in rows
    ]
