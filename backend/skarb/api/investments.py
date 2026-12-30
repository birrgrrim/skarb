import datetime as dt
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, Field

from skarb import investments, trades
from skarb.api.deps import ERROR_RESPONSES, REFRESH_QUOTES, SessionDep, UserId
from skarb.models import SecurityEvent, SecurityKind
from skarb.money import BASE_CURRENCY, Money
from skarb.trades import Trade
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
    value: Decimal = Field(description="Of the securities at the end of the month")


class Portfolio(BaseModel):
    cost: Decimal
    value: Decimal = Field(description="Securities only, without cash at the broker")
    profit: Decimal = Field(description="Since the first purchase")
    yearly_return: float | None = Field(description=YEARLY)
    positions: list[Position]
    months: list[MonthEarnings]


class AssetPeriod(BaseModel):
    """opening + bought - sold + price_change = closing"""

    security_id: int
    name: str
    kind: SecurityKind
    opening: Decimal
    bought: Decimal
    sold: Decimal
    price_change: Decimal
    closing: Decimal
    income: Decimal = Field(description="Dividends and coupons after withheld tax")
    earned: Decimal = Field(description="price_change + income")


class InvestmentPeriod(BaseModel):
    """opening + put_in - taken_out + earned = closing"""

    opening: Decimal
    put_in: Decimal
    taken_out: Decimal
    earned: Decimal
    closing: Decimal
    cash: Decimal = Field(description="Part of closing that is not invested")
    assets: list[AssetPeriod] = Field(description="Largest first")


class PricePoint(BaseModel):
    date: dt.date
    price: Decimal


class Asset(BaseModel):
    position: Position
    months: list[MonthEarnings]
    prices: list[PricePoint] = Field(description="Published ones, in the asked currency")
    first_bought: dt.date
    last_30_days: float | None = Field(description="Return, not yearly. None if held for less")
    last_365_days: float | None


class InvestmentEvent(BaseModel):
    """An operation with a security, or money moved to a broker and back"""

    id: int | None = Field(description="None for moved money: that is a transaction")
    transaction_id: int | None
    date: dt.date
    kind: Literal["buy", "sell", "gift", "dividend", "coupon", "tax", "deposit", "payout"]
    account_id: int
    security_id: int | None
    quantity: Decimal = Field(description="Negative for a sale, zero if no securities moved")
    amount: Decimal = Field(description="Change of the cash at the broker")
    currency: str


type Currency = Annotated[
    ReportCurrency, Query(description="Every day is converted at its own NBU rate")
]


def read_event(row: SecurityEvent) -> InvestmentEvent:
    return InvestmentEvent(
        id=row.id,
        transaction_id=None,
        date=row.time.date(),
        kind=row.kind.value,
        account_id=row.account_id,
        security_id=row.security_id,
        quantity=row.quantity,
        amount=Money(row.amount, BASE_CURRENCY).to_decimal(),
        currency=BASE_CURRENCY,
    )


def _position(row: investments.Position, converter: Converter) -> Position:
    def show(amount: Decimal) -> Decimal:
        return converter.show(round(amount))

    return Position(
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


def _month(row: investments.MonthEarnings, converter: Converter) -> MonthEarnings:
    return MonthEarnings(
        month=row.month,
        income=converter.show(round(row.income)),
        price_change=converter.show(round(row.price_change)),
        total=converter.show(round(row.income + row.price_change)),
        value=converter.show(round(row.value)),
    )


@router.get("")
def get_portfolio(session: SessionDep, user_id: UserId, currency: Currency = "UAH") -> Portfolio:
    result = investments.portfolio(session, user_id, currency)
    converter = Converter(session, currency)

    def show(amount: Decimal) -> Decimal:
        return converter.show(round(amount))

    return Portfolio(
        cost=show(sum((row.cost for row in result.positions), Decimal())),
        value=show(sum((row.value for row in result.positions), Decimal())),
        profit=show(sum((row.profit for row in result.positions), Decimal())),
        yearly_return=result.yearly_return,
        positions=[_position(row, converter) for row in result.positions],
        months=[_month(row, converter) for row in result.months],
    )


@router.get("/period")
def get_investment_period(
    session: SessionDep,
    user_id: UserId,
    date_from: dt.date,
    date_to: dt.date,
    currency: Currency = "UAH",
) -> InvestmentPeriod:
    report = investments.period(session, user_id, date_from, date_to, currency)
    converter = Converter(session, currency)

    def show(row: object, *names: str) -> dict[str, Decimal]:
        return {name: converter.show(round(getattr(row, name))) for name in names}

    return InvestmentPeriod(
        **show(report, "opening", "put_in", "taken_out", "earned", "closing", "cash"),
        assets=[
            AssetPeriod(
                security_id=row.security.id,
                name=row.security.name,
                kind=row.security.kind,
                **show(
                    row, "opening", "bought", "sold", "price_change", "closing", "income", "earned"
                ),
            )
            for row in report.assets
        ],
    )


@router.get("/assets/{security_id}")
def get_asset(
    session: SessionDep, user_id: UserId, security_id: int, currency: Currency = "UAH"
) -> Asset:
    result = investments.asset(session, user_id, security_id, currency)
    converter = Converter(session, currency)
    return Asset(
        position=_position(result.position, converter),
        months=[_month(row, converter) for row in result.months],
        prices=[PricePoint(date=day, price=round(price, 4)) for day, price in result.prices],
        first_bought=result.first_bought,
        last_30_days=result.last_30_days,
        last_365_days=result.last_365_days,
    )


@router.get("/events")
def list_investment_events(
    session: SessionDep,
    user_id: UserId,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
    security_id: int | None = None,
) -> list[InvestmentEvent]:
    """Newest first. Without a security, also the money moved to brokers and back."""
    events = investments.list_events(session, user_id, date_from, date_to, security_id)
    moves = [] if security_id is not None else reversed(investments.list_moves(session, user_id))
    rows = [read_event(row) for row in events] + [
        InvestmentEvent(
            id=None,
            transaction_id=move.transaction_id,
            date=move.date,
            kind="deposit" if move.amount > 0 else "payout",
            account_id=move.account_id,
            security_id=None,
            quantity=Decimal(),
            amount=Money(move.amount, BASE_CURRENCY).to_decimal(),
            currency=BASE_CURRENCY,
        )
        for move in moves
        if (date_from is None or move.date >= date_from)
        and (date_to is None or move.date <= date_to)
    ]
    # Keeps the order within a day.
    return sorted(rows, key=lambda row: row.date, reverse=True)


@router.post("/events", status_code=status.HTTP_201_CREATED, dependencies=REFRESH_QUOTES)
def create_investment_event(session: SessionDep, user_id: UserId, body: Trade) -> InvestmentEvent:
    return read_event(trades.record(session, user_id, body))


@router.put("/events/{event_id}", dependencies=REFRESH_QUOTES)
def update_investment_event(
    session: SessionDep, user_id: UserId, event_id: int, body: Trade
) -> InvestmentEvent:
    return read_event(trades.change(session, user_id, event_id, body))


@router.delete("/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_investment_event(session: SessionDep, user_id: UserId, event_id: int) -> None:
    trades.remove(session, user_id, event_id)
