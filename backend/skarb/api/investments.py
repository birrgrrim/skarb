import datetime as dt
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Body, Query, Request
from pydantic import BaseModel, Field

from skarb import investments
from skarb.api.deps import ERROR_RESPONSES, SessionDep, UserId
from skarb.models import SecurityKind
from skarb.rates import today
from skarb.valuation import Converter, ReportCurrency

router = APIRouter(prefix="/investments", tags=["investments"], responses=ERROR_RESPONSES)

YEARLY = "Money-weighted yearly return after withheld taxes. 0.1 is 10%"


class Position(BaseModel):
    security_id: int
    name: str
    kind: SecurityKind
    quantity: Decimal = Field(description="Zero when everything is sold")
    cost: Decimal = Field(description="Of what is still held, first in, first out")
    value: Decimal
    income: Decimal = Field(description="Dividends and coupons before tax")
    tax: Decimal = Field(description="Withheld by the broker")
    realized: Decimal = Field(description="Gained on sales")
    profit: Decimal = Field(description="value - cost + realized + income - tax")
    yearly_return: float | None = Field(description=YEARLY)
    price: Decimal | None = Field(description="Of one security, in its own currency")
    price_currency: str
    price_date: dt.date | None
    is_quoted: bool = Field(description="False: no published price, the last trade is used")


class MonthEarnings(BaseModel):
    month: dt.date = Field(description="The first day")
    income: Decimal = Field(description="Dividends and coupons after withheld tax")
    price_change: Decimal = Field(description="Including gains on sales")
    total: Decimal


class Portfolio(BaseModel):
    cost: Decimal
    value: Decimal = Field(description="Securities only, without cash at the broker")
    profit: Decimal = Field(description="Since the first purchase")
    yearly_return: float | None = Field(description=YEARLY)
    positions: list[Position]
    months: list[MonthEarnings]


class StatementImport(BaseModel):
    added: int
    known: int = Field(description="Operations that were there before")


@router.get("")
def get_portfolio(
    session: SessionDep,
    user_id: UserId,
    currency: Annotated[
        ReportCurrency, Query(description="Every day is converted at its own NBU rate")
    ] = "UAH",
) -> Portfolio:
    result = investments.portfolio(session, user_id, currency)
    converter = Converter(session, currency)

    def show(amount: Decimal) -> Decimal:
        return converter.show(round(amount))

    positions = [
        Position(
            security_id=row.security.id,
            name=row.security.name,
            kind=row.security.kind,
            quantity=row.quantity,
            cost=show(row.cost),
            value=show(row.value),
            income=show(row.income),
            tax=show(row.tax),
            realized=show(row.realized),
            profit=show(row.profit),
            yearly_return=row.yearly_return,
            # A price worked out from a trade can have endless decimal places.
            price=row.price if row.is_quoted or row.price is None else round(row.price, 4),
            price_currency=row.security.currency,
            price_date=row.price_date,
            is_quoted=row.is_quoted,
        )
        for row in result.positions
    ]
    return Portfolio(
        cost=show(sum((row.cost for row in result.positions), Decimal())),
        value=show(sum((row.value for row in result.positions), Decimal())),
        profit=show(sum((row.profit for row in result.positions), Decimal())),
        yearly_return=result.yearly_return,
        positions=positions,
        months=[
            MonthEarnings(
                month=row.month,
                income=show(row.income),
                price_change=show(row.price_change),
                total=show(row.income + row.price_change),
            )
            for row in result.months
        ],
    )


@router.post("/{account_id}/statement")
def import_statement(
    request: Request,
    background: BackgroundTasks,
    session: SessionDep,
    user_id: UserId,
    account_id: int,
    content: Annotated[bytes, Body(media_type="application/octet-stream", max_length=5_000_000)],
) -> StatementImport:
    """Add an Inzhur account statement in XLSX. Known operations are skipped."""
    result = investments.import_statement(session, user_id, account_id, content)
    if sync := request.app.state.quote_sync:
        # New securities need their prices. It runs after the response.
        background.add_task(sync.run, today())
    return StatementImport(added=result.added, known=result.known)
