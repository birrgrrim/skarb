"""Daily prices of securities, stored so that past days can be valued at any time.

- Funds of Inzhur: net asset value per certificate, from the chart of its app. This is not a
  documented API, so it is read once a day, and a failure only leaves the last known price.
- Ukrainian government bonds: the fair value published by the NBU every working day.
"""

import asyncio
import datetime as dt
import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from decimal import Decimal
from itertools import groupby

import httpx2
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from skarb.models import Security, SecurityEvent, SecurityPrice
from skarb.money import BASE_CURRENCY
from skarb.rates import today as kyiv_today

logger = logging.getLogger(__name__)

INZHUR_URL = "https://api.inzhur.reit/core/api/v1/assets/{id}/graph"
NBU_URL = "https://bank.gov.ua/files/Fair_value/{day:%Y%m}/{day:%Y%m%d}_fv.txt"
SYNC_INTERVAL = dt.timedelta(hours=1)
DAY = dt.timedelta(days=1)

type Prices = dict[dt.date, Decimal]
type FetchFund = Callable[[str, bool], Prices]
# All bonds of one day by ISIN, or None when nothing was published.
type FetchBonds = Callable[[dt.date], dict[str, Decimal] | None]


def fetch_inzhur(fund: str, everything: bool) -> Prices:
    response = httpx2.get(
        INZHUR_URL.format(id=fund),
        params={"period": "all" if everything else "1month"},
        timeout=30,
    )
    response.raise_for_status()
    return parse_inzhur(response.text)


def parse_inzhur(body: str) -> Prices:
    points = json.loads(body, parse_float=Decimal, parse_int=Decimal)["dataPoints"]
    # Days without a price are null or zero.
    return {dt.date.fromisoformat(p["date"]): p["nav"] for p in points if p["nav"]}


def fetch_nbu_bonds(day: dt.date) -> dict[str, Decimal] | None:
    response = httpx2.get(NBU_URL.format(day=day), timeout=30)
    if response.status_code == 404:
        return None
    response.raise_for_status()
    return parse_nbu_bonds(response.content.decode("cp1251"), day)


def parse_nbu_bonds(body: str, day: dt.date) -> dict[str, Decimal]:
    prices = {}
    for line in body.splitlines()[1:]:
        date, isin, currency, price = line.split(";")[:4]
        if date != f"{day:%d.%m.%Y}":
            raise ValueError(f"Asked NBU for {day}, got {date}")
        if currency == BASE_CURRENCY:
            prices[isin] = Decimal(price)
    return prices


@dataclass(frozen=True)
class _Need:
    """Days on which somebody held a security."""

    code: str
    start: dt.date
    end: dt.date


class QuoteSync:
    def __init__(
        self,
        engine: Engine,
        fetch_fund: FetchFund = fetch_inzhur,
        fetch_bonds: FetchBonds = fetch_nbu_bonds,
    ) -> None:
        self._engine = engine
        self._fetch_fund = fetch_fund
        self._fetch_bonds = fetch_bonds
        # What was already asked for. Without it, a missing price would be requested every hour.
        self._asked: set[tuple[str, dt.date]] = set()

    def run(self, today: dt.date) -> None:
        """Store missing prices. The price of today can still change, so it waits for tomorrow."""
        with Session(self._engine) as session:
            needs = _needs(session, today - DAY)
        bonds = []
        for need in needs:
            provider, _, code = need.code.partition(":")
            if provider == "nbu":
                bonds.append(need)
                continue
            try:
                self._sync_fund(need, code, today)
            except Exception:
                logger.exception("Could not update prices of %s", need.code)
        try:
            self._sync_bonds(bonds, today)
        except Exception:
            logger.exception("Could not update bond prices")

    def _sync_fund(self, need: _Need, fund: str, today: dt.date) -> None:
        if (need.code, today) in self._asked:
            return
        stored = self._stored(need.code)
        # A fund has a price for every calendar day.
        if stored and min(stored) <= need.start and max(stored) >= need.end:
            return
        recent = bool(stored) and min(stored) <= need.start and today - max(stored) < 25 * DAY
        prices = self._fetch_fund(fund, not recent)
        self._asked.add((need.code, today))
        new = {d: price for d, price in prices.items() if d < today and d not in stored}
        self._store((need.code, day, price) for day, price in new.items())

    def _sync_bonds(self, needs: list[_Need], today: dt.date) -> None:
        missing: dict[dt.date, set[str]] = {}
        for need in needs:
            stored = self._stored(need.code)
            for offset in range((need.end - need.start).days + 1):
                day = need.start + offset * DAY
                if day.weekday() < 5 and day not in stored and (need.code, day) not in self._asked:
                    missing.setdefault(day, set()).add(need.code)
        # The latest prices first, so that the current value is right soon after an import.
        for day in sorted(missing, reverse=True):
            prices = self._fetch_bonds(day) or {}
            codes = missing[day]
            self._store(
                (code, day, prices[isin])
                for code in codes
                if (isin := code.removeprefix("nbu:")) in prices
            )
            # The file of a recent day can still appear.
            if prices or today - day > 5 * DAY:
                self._asked.update((code, day) for code in codes)

    def _stored(self, code: str) -> set[dt.date]:
        with Session(self._engine) as session:
            return set(
                session.scalars(select(SecurityPrice.date).where(SecurityPrice.quote_code == code))
            )

    def _store(self, rows: Iterable[tuple[str, dt.date, Decimal]]) -> None:
        with Session(self._engine) as session, session.begin():
            for code, day, price in rows:
                # Two syncs can overlap right after an import.
                session.merge(SecurityPrice(quote_code=code, date=day, price=price))


def _needs(session: Session, last_day: dt.date) -> list[_Need]:
    rows = session.execute(
        select(Security.quote_code, SecurityEvent.time, SecurityEvent.quantity)
        .join(Security, SecurityEvent.security_id == Security.id)
        .where(Security.quote_code.is_not(None))
        .order_by(Security.quote_code, SecurityEvent.time)
    ).all()
    needs = []
    for code, group in groupby(rows, key=lambda row: row[0]):
        events = list(group)
        held = sum((quantity for _, _, quantity in events), Decimal())
        end = last_day if held else min(events[-1][1].date(), last_day)
        assert code is not None  # noqa: S101
        needs.append(_Need(code, events[0][1].date(), end))
    return needs


async def keep_quotes_updated(sync: QuoteSync) -> None:
    """Catch up at startup, then check every hour."""
    while True:
        await asyncio.to_thread(sync.run, kyiv_today())
        await asyncio.sleep(SYNC_INTERVAL.total_seconds())
