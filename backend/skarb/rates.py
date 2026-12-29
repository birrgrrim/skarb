"""Official exchange rates of the National Bank of Ukraine (NBU), in UAH per unit."""

import asyncio
import datetime as dt
import json
import logging
from collections.abc import Callable
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx2
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from skarb.errors import DomainError
from skarb.models import FxRate
from skarb.money import BASE_CURRENCY, CURRENCY_DECIMALS, Money

logger = logging.getLogger(__name__)

NBU_URL = "https://bank.gov.ua/NBU_Exchange/exchange_site"
KYIV = ZoneInfo("Europe/Kyiv")
SYNC_INTERVAL = dt.timedelta(hours=1)
# NBU publishes a rate for every calendar day. An older one is used only until sync catches up.
MAX_RATE_AGE = dt.timedelta(days=7)

type FetchRates = Callable[[str, dt.date, dt.date], dict[dt.date, Decimal]]


class RateNotFoundError(DomainError):
    pass


def fetch_nbu_rates(currency: str, start: dt.date, end: dt.date) -> dict[dt.date, Decimal]:
    response = httpx2.get(
        NBU_URL,
        params={
            "start": f"{start:%Y%m%d}",
            "end": f"{end:%Y%m%d}",
            "valcode": currency.lower(),
            "sort": "exchangedate",
            "order": "asc",
            "json": "",
        },
        timeout=30,
    )
    response.raise_for_status()
    return parse_nbu_rates(response.text, currency)


def parse_nbu_rates(body: str, currency: str) -> dict[dt.date, Decimal]:
    rates = {}
    for row in json.loads(body, parse_float=Decimal, parse_int=Decimal):
        if row["cc"] != currency:
            raise ValueError(f"Asked NBU for {currency}, got {row['cc']}")
        # Some currencies are quoted per 10 or 100 units, so "rate" alone is not enough.
        rate = row["rate_per_unit"]
        if not isinstance(rate, Decimal) or rate <= 0:
            raise ValueError(f"Invalid NBU rate: {row}")
        day, month, year = row["exchangedate"].split(".")
        rates[dt.date(int(year), int(month), int(day))] = rate
    return rates


def sync_rates(
    engine: Engine, start: dt.date, today: dt.date, fetch: FetchRates = fetch_nbu_rates
) -> None:
    """Store missing rates from `start` to `today`. A failing currency does not stop others."""
    for currency in CURRENCY_DECIMALS:
        if currency == BASE_CURRENCY:
            continue
        try:
            _sync_currency(engine, currency, start, today, fetch)
        except Exception:
            logger.exception("Could not update %s rates", currency)


def _sync_currency(
    engine: Engine, currency: str, start: dt.date, today: dt.date, fetch: FetchRates
) -> None:
    with Session(engine) as session:
        first, last = session.execute(
            select(func.min(FxRate.date), func.max(FxRate.date)).where(FxRate.currency == currency)
        ).one()

    missing = []
    if first is None:
        missing.append((start, today))
    else:
        if start < first:
            missing.append((start, first - dt.timedelta(days=1)))
        if last < today:
            missing.append((last + dt.timedelta(days=1), today))

    for range_start, range_end in missing:
        # No transaction is open during the request, so it cannot block other writers.
        rates = fetch(currency, range_start, range_end)
        with Session(engine) as session, session.begin():
            session.add_all(
                FxRate(currency=currency, date=date, rate=rate) for date, rate in rates.items()
            )
        logger.info("Stored %d %s rates up to %s", len(rates), currency, range_end)


async def keep_rates_updated(engine: Engine, start: dt.date) -> None:
    """Catch up at startup, then check every hour."""
    while True:
        today = dt.datetime.now(KYIV).date()
        await asyncio.to_thread(sync_rates, engine, start, today)
        await asyncio.sleep(SYNC_INTERVAL.total_seconds())


def today() -> dt.date:
    return dt.datetime.now(KYIV).date()


def rate_on(session: Session, currency: str, date: dt.date) -> Decimal:
    if currency == BASE_CURRENCY:
        return Decimal(1)
    rate = session.scalar(
        select(FxRate.rate)
        .where(FxRate.currency == currency, FxRate.date.between(date - MAX_RATE_AGE, date))
        .order_by(FxRate.date.desc())
        .limit(1)
    )
    if rate is None:
        raise RateNotFoundError(f"No {currency} rate for {date}")
    return rate


def to_base(session: Session, money: Money, date: dt.date, rate: Decimal | None = None) -> Money:
    """Convert to UAH at the NBU rate, or at `rate` when a bank used its own."""
    if money.currency == BASE_CURRENCY:
        return money
    if rate is None:
        rate = rate_on(session, money.currency, date)
    return money.convert(rate)
