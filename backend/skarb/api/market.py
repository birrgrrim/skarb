import datetime as dt
from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from skarb import market
from skarb.api.deps import ERROR_RESPONSES, SessionDep, UserId
from skarb.api.investments import YEARLY, Currency
from skarb.market import Alternative, Indicator
from skarb.valuation import Converter, ReportCurrency

router = APIRouter(prefix="/market", tags=["market"], responses=ERROR_RESPONSES)


class Reading(BaseModel):
    """usd, eur: UAH. gold: USD per troy ounce. sp500: points. The rest: percent a year."""

    indicator: Indicator
    date: dt.date
    value: Decimal
    year_ago: Decimal | None


class Outcome(BaseModel):
    alternative: Alternative
    value: Decimal
    profit: Decimal
    yearly_return: float | None = Field(description=YEARLY)


class Comparison(BaseModel):
    since: dt.date
    put_in: Decimal = Field(description="Less what was taken out")
    outcomes: list[Outcome] = Field(
        description="What the same money, put in on the same days, would be worth now, best first."
        " own is what was really done. inflation is what is needed to buy as much as before."
        " deposit is after tax, sp500 is without dividends"
    )
    inflation_until: dt.date | None = Field(description="Later prices are not published yet")


class Market(BaseModel):
    readings: list[Reading]
    comparison: Comparison | None


class IndicatorPoint(BaseModel):
    date: dt.date
    value: Decimal


@router.get("")
def get_market(session: SessionDep, user_id: UserId, currency: Currency = "UAH") -> Market:
    return Market(
        readings=[
            Reading(indicator=row.indicator, date=row.date, value=row.value, year_ago=row.year_ago)
            for row in market.readings(session)
        ],
        comparison=_compare(session, user_id, currency),
    )


def _compare(session: Session, user_id: int, currency: ReportCurrency) -> Comparison | None:
    result = market.compare(session, user_id, currency)
    if result is None:
        return None
    show = Converter(session, currency).show
    return Comparison(
        since=result.since,
        put_in=show(result.put_in),
        outcomes=[
            Outcome(
                alternative=row.alternative,
                value=show(row.value),
                profit=show(row.profit),
                yearly_return=row.yearly_return,
            )
            for row in result.outcomes
        ],
        inflation_until=result.inflation_until,
    )


@router.get("/{indicator}")
def get_indicator(
    session: SessionDep, user_id: UserId, indicator: Indicator
) -> list[IndicatorPoint]:
    return [
        IndicatorPoint(date=day, value=value) for day, value in market.history(session, indicator)
    ]
