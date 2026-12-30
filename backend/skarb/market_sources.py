"""Public figures to compare investments with, from official sources. Read at most once a day.

- Consumer prices, the key rate and rates on new deposits: open data of the NBU.
- Gold: the official NBU rate of a troy ounce.
- S&P 500: FRED, the database of the Federal Reserve Bank of St. Louis. Without dividends.
"""

import asyncio
import csv
import datetime as dt
import json
import logging
from collections.abc import Callable, Mapping
from decimal import Decimal
from enum import StrEnum
from typing import Any

import httpx2
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from skarb.models import MarketValue
from skarb.periods import shift_month
from skarb.rates import fetch_nbu_rates
from skarb.rates import today as kyiv_today

logger = logging.getLogger(__name__)

NBU_URL = "https://bank.gov.ua/NBUStatService/v1/statdirectory/{table}"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
SYNC_INTERVAL = dt.timedelta(hours=1)
CONSUMER_PRICES = "prices_price_cpi_"
KEY_RATE = "KEY_PolicyRate"
HOUSEHOLD_DEPOSITS = "New_Deposits_Households"


class Series(StrEnum):
    # Change in prices over a month, in percent. Dated by the first day of that month.
    INFLATION = "inflation"
    # Percent a year. Only the days on which it changed.
    KEY_RATE = "key_rate"
    # Average on new hryvnia deposits of households for up to a year, percent a year, by month.
    DEPOSIT = "deposit"
    SP500 = "sp500"
    # UAH per troy ounce.
    GOLD = "gold"


type Values = dict[dt.date, Decimal]
type Fetch = Callable[[dt.date, dt.date], Values]


def fetch_inflation(start: dt.date, end: dt.date) -> Values:
    values: Values = {}
    # In parts, because the answer also has every region.
    for year in range(start.year, end.year + 1):
        first = max(start, dt.date(year, 1, 1))
        last = min(end, dt.date(year, 12, 31))
        body = _ask_nbu(
            "inflation",
            start=f"{shift_month(first.replace(day=1), 1):%Y%m%d}",
            end=f"{shift_month(last.replace(day=1), 1):%Y%m%d}",
            id_api=CONSUMER_PRICES,
            mcrd081="Total",
            tzep="PCPM_",
        )
        values |= parse_inflation(body)
    return values


def parse_inflation(body: str) -> Values:
    return {
        _month_before(row["dt"]): row["value"]
        for row in _rows(body)
        if (row["id_api"], row["mcrd081"], row["tzep"]) == (CONSUMER_PRICES, "Total", "PCPM_")
        # The whole country, not a region.
        and row["ku"] is None
    }


def fetch_key_rate(start: dt.date, end: dt.date) -> Values:
    return parse_key_rate(
        _ask_nbu("key", start=f"{start:%Y%m%d}", end=f"{end:%Y%m%d}", id_api=KEY_RATE)
    )


def parse_key_rate(body: str) -> Values:
    days = {_day(row["dt"]): row["value"] for row in _rows(body) if row["id_api"] == KEY_RATE}
    changes: Values = {}
    current = None
    for day in sorted(days):
        if days[day] != current:
            current = changes[day] = days[day]
    return changes


def fetch_deposit(start: dt.date, end: dt.date) -> Values:
    values: Values = {}
    month = start.replace(day=1)
    # One by one: a range takes the server far longer.
    while month <= end:
        body = _ask_nbu(
            "mir",
            date=f"{shift_month(month, 1):%Y%m%d}",
            id_api=HOUSEHOLD_DEPOSITS,
            odkodter="total",
            odk111="total",
            odr030="01",
            tzep="f_m_ir",
        )
        values |= parse_deposit(body)
        month = shift_month(month, 1)
    return values


def parse_deposit(body: str) -> Values:
    # All regions and industries, hryvnia, interest rate, up to a year.
    wanted = {
        "id_api": HOUSEHOLD_DEPOSITS,
        "odkodter": "total",
        "odk111": "total",
        "odr030": "01",
        "tzep": "f_m_ir",
        "ods180": "20",
    }
    return {
        _month_before(row["dt"]): row["value"]
        for row in _rows(body)
        if all(row[name] == value for name, value in wanted.items())
    }


def fetch_sp500(start: dt.date, end: dt.date) -> Values:
    response = httpx2.get(
        FRED_URL,
        params={"id": "SP500", "cosd": start.isoformat(), "coed": end.isoformat()},
        timeout=60,
    )
    response.raise_for_status()
    return parse_fred(response.text, "SP500")


def parse_fred(body: str, code: str) -> Values:
    # Holidays are empty.
    return {
        dt.date.fromisoformat(row["observation_date"]): Decimal(row[code])
        for row in csv.DictReader(body.splitlines())
        if row[code]
    }


def fetch_gold(start: dt.date, end: dt.date) -> Values:
    return fetch_nbu_rates("XAU", start, end)


SOURCES: Mapping[Series, Fetch] = {
    Series.INFLATION: fetch_inflation,
    Series.KEY_RATE: fetch_key_rate,
    Series.DEPOSIT: fetch_deposit,
    Series.SP500: fetch_sp500,
    Series.GOLD: fetch_gold,
}


class MarketSync:
    def __init__(
        self, engine: Engine, start: dt.date, sources: Mapping[Series, Fetch] = SOURCES
    ) -> None:
        self._engine = engine
        self._start = start
        self._sources = sources
        self._asked: dict[Series, dt.date] = {}

    def run(self, today: dt.date) -> None:
        """Store what is new. A failing source does not stop the others and is tried again."""
        for series, fetch in self._sources.items():
            if self._asked.get(series) == today:
                continue
            try:
                with Session(self._engine) as session:
                    last = session.scalar(
                        select(func.max(MarketValue.date)).where(MarketValue.series == series)
                    )
                # No transaction is open during the request. The last value may be corrected.
                values = fetch(last or self._start, today)
                with Session(self._engine) as session, session.begin():
                    for day, value in values.items():
                        session.merge(MarketValue(series=series, date=day, value=value))
                self._asked[series] = today
            except Exception:
                logger.exception("Could not update %s", series)


async def keep_market_updated(sync: MarketSync) -> None:
    """Catch up at startup, then check every hour."""
    while True:
        await asyncio.to_thread(sync.run, kyiv_today())
        await asyncio.sleep(SYNC_INTERVAL.total_seconds())


def _ask_nbu(table: str, **params: str) -> str:
    response = httpx2.get(NBU_URL.format(table=table), params={**params, "json": ""}, timeout=60)
    response.raise_for_status()
    return response.text


def _rows(body: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = json.loads(body, parse_float=Decimal, parse_int=Decimal)
    return rows


def _day(text: str) -> dt.date:
    return dt.datetime.strptime(text, "%Y%m%d").date()  # noqa: DTZ007


def _month_before(text: str) -> dt.date:
    """The NBU dates a month by the day after it: 20250101 is December 2024."""
    return shift_month(_day(text), -1)
