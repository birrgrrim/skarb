import datetime as dt
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Path, status
from pydantic import BaseModel, ConfigDict, Field

from skarb import taxes
from skarb.api.deps import ERROR_RESPONSES, SessionDep, UserId
from skarb.models import TaxKind, User
from skarb.money import BASE_CURRENCY, Money

router = APIRouter(prefix="/taxes", tags=["taxes"], responses=ERROR_RESPONSES)


class TaxIncome(BaseModel):
    transaction_id: int
    date: dt.date
    account: str
    bank: str | None
    client: str | None
    amount: Decimal
    currency: str
    amount_uah: Decimal
    note: str


class TaxDue(BaseModel):
    kind: TaxKind
    rate: Decimal | None = Field(description="Share of income. None for a fixed amount")
    accrued_uah: Decimal
    accrued_year_uah: Decimal = Field(description="From the start of the year")
    paid_uah: Decimal
    remaining_uah: Decimal
    deadline: dt.date


class TaxQuarter(BaseModel):
    number: int
    income_uah: Decimal
    income_year_uah: Decimal = Field(description="From the start of the year")
    incomes: list[TaxIncome]
    dues: list[TaxDue]
    declaration_deadline: dt.date
    end: dt.date
    settled: bool = Field(description="Marked as paid by the user")


class TaxPrepaid(BaseModel):
    kind: TaxKind
    amount_uah: Decimal


class TaxYear(BaseModel):
    year: int
    quarters: list[TaxQuarter]
    prepaid: list[TaxPrepaid]
    settled_until: dt.date | None
    income_limit_uah: Decimal
    rates_verified: bool = Field(
        description="False if not checked against the law, or not known yet"
    )


class TaxSettlement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    until: dt.date | None = Field(description="The last day of a quarter")


def _uah(minor: int) -> Decimal:
    return Money(minor, BASE_CURRENCY).to_decimal()


def _quarter(report: taxes.QuarterReport) -> TaxQuarter:
    rates = {TaxKind.SINGLE: report.rule.single_rate, TaxKind.LEVY: report.rule.levy_rate}
    return TaxQuarter(
        number=report.quarter.number,
        income_uah=_uah(report.income),
        income_year_uah=_uah(report.income_year),
        incomes=[
            TaxIncome(
                transaction_id=row.transaction_id,
                date=row.date,
                account=row.account,
                bank=row.bank,
                client=row.client,
                amount=row.amount.to_decimal(),
                currency=row.amount.currency,
                amount_uah=_uah(row.base_amount),
                note=row.note,
            )
            for row in report.incomes
        ],
        dues=[
            TaxDue(
                kind=due.kind,
                rate=rates.get(due.kind),
                accrued_uah=_uah(due.accrued),
                accrued_year_uah=_uah(due.accrued_year),
                paid_uah=_uah(due.paid),
                remaining_uah=_uah(due.remaining),
                deadline=due.deadline,
            )
            for due in report.dues
        ],
        declaration_deadline=report.declaration_deadline,
        end=report.quarter.end,
        settled=report.settled,
    )


@router.get("/{year}")
def get_taxes(
    session: SessionDep, user_id: UserId, year: Annotated[int, Path(ge=2000, le=2100)]
) -> TaxYear:
    report = taxes.year_report(session, user_id, year)
    rule = taxes.rule_on(session, dt.date(year, 1, 1))
    return TaxYear(
        year=year,
        quarters=[_quarter(row) for row in report.quarters],
        prepaid=[
            TaxPrepaid(kind=kind, amount_uah=_uah(amount))
            for kind, amount in report.prepaid.items()
        ],
        settled_until=session.get_one(User, user_id).taxes_settled_until,
        income_limit_uah=_uah(taxes.income_limit(rule)),
        # The minimum wage changes every year, so an older rule is only a guess.
        rates_verified=rule.verified and rule.valid_from.year == year,
    )


@router.put("/settled", status_code=status.HTTP_204_NO_CONTENT)
def settle_taxes(session: SessionDep, user_id: UserId, body: TaxSettlement) -> None:
    taxes.settle_until(session, user_id, body.until)
