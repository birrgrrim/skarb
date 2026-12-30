import datetime as dt
import json
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from skarb import market
from skarb.market import Alternative, Indicator
from skarb.market_sources import (
    MarketSync,
    Series,
    Values,
    parse_deposit,
    parse_fred,
    parse_inflation,
    parse_key_rate,
)
from skarb.models import FxRate, MarketValue
from tests.test_api import Setup
from tests.test_api import setup as setup
from tests.test_investments import TODAY, load
from tests.test_investments import books as books


def day(text: str) -> dt.date:
    return dt.date.fromisoformat(text)


def store(session: Session, series: Series, **values: str) -> None:
    """Dates are written as d2026_01_31."""
    for name, value in values.items():
        date = day(name[1:].replace("_", "-"))
        session.add(MarketValue(series=series, date=date, value=Decimal(value)))
    session.flush()


def test_reading_inflation() -> None:
    row = {
        "dt": "20250101",
        "id_api": "prices_price_cpi_",
        "mcrd081": "Total",
        "ku": None,
        "tzep": "PCPM_",
        "value": 1.4,
    }
    others = [
        {**row, "ku": "4", "value": 5},
        {**row, "tzep": "DTPY_", "value": 12},
        {**row, "id_api": "prices_price_ppi_", "value": 7},
        {**row, "mcrd081": "07", "value": 8},
    ]
    # The NBU dates December by the first of January.
    assert parse_inflation(json.dumps([*others, row])) == {day("2024-12-01"): Decimal("1.4")}


def test_reading_the_key_rate_keeps_only_changes() -> None:
    rows: list[dict[str, Any]] = [
        {"dt": f"202601{number:02}", "id_api": "KEY_PolicyRate", "value": value}
        for number, value in ((3, 15), (1, 15.5), (2, 15.5), (4, 15))
    ]
    rows.append({"dt": "20260104", "id_api": "KEY_RateOvernightCD", "value": 9})
    assert parse_key_rate(json.dumps(rows)) == {
        day("2026-01-01"): Decimal("15.5"),
        day("2026-01-03"): Decimal(15),
    }


def test_reading_deposits_and_the_index() -> None:
    row = {
        "dt": "20261101",
        "id_api": "New_Deposits_Households",
        "odkodter": "total",
        "odk111": "total",
        "odr030": "01",
        "ods180": "20",
        "tzep": "f_m_ir",
        "value": 12.338,
    }
    rows = [{**row, "ods180": "total", "value": 10}, row]
    assert parse_deposit(json.dumps(rows)) == {day("2026-10-01"): Decimal("12.338")}
    csv = "observation_date,SP500\n2026-12-24,7430.93\n2026-12-25,\n"
    assert parse_fred(csv, "SP500") == {day("2026-12-24"): Decimal("7430.93")}


def test_sync_goes_on_from_the_last_value(session: Session) -> None:
    asked: list[tuple[str, str]] = []
    failing = True

    def fetch(start: dt.date, end: dt.date) -> Values:
        asked.append((start.isoformat(), end.isoformat()))
        return {end - dt.timedelta(days=1): Decimal(len(asked))}

    def broken(start: dt.date, end: dt.date) -> Values:
        if failing:
            raise OSError("no network")
        return fetch(start, end)

    engine = session.get_bind()
    assert isinstance(engine, Engine)
    sync = MarketSync(engine, day("2026-01-01"), {Series.GOLD: broken, Series.SP500: fetch})
    sync.run(day("2026-02-10"))
    sync.run(day("2026-02-10"))
    assert asked == [("2026-01-01", "2026-02-10")]
    failing = False
    sync.run(day("2026-02-11"))
    assert asked[1:] == [("2026-01-01", "2026-02-11"), ("2026-02-09", "2026-02-11")]
    assert len(session.scalars(select(MarketValue)).all()) == 3


def test_indicators(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("skarb.market.today", lambda: TODAY)
    months = {f"d{2025 + i // 12}_{i % 12 + 1:02}_01": "1" for i in range(13)}
    store(session, Series.INFLATION, **months)
    store(session, Series.KEY_RATE, d2025_01_24="14.5", d2026_01_30="15")
    store(session, Series.GOLD, d2026_04_08="126000", d2026_04_09="130000")
    session.add(FxRate(currency="USD", date=day("2026-04-08"), rate=Decimal(42)))
    session.flush()

    rows = {row.indicator: row for row in market.readings(session)}
    assert set(rows) == {Indicator.USD, Indicator.KEY_RATE, Indicator.INFLATION, Indicator.GOLD}
    # 1.01 to the power of 12.
    assert market.history(session, Indicator.INFLATION) == [
        (day("2025-12-31"), Decimal("12.7")),
        (day("2026-01-31"), Decimal("12.7")),
    ]
    assert rows[Indicator.GOLD].value == 3000
    key_rate = rows[Indicator.KEY_RATE]
    assert (key_rate.date, key_rate.value, key_rate.year_ago) == (
        day("2026-01-30"),
        Decimal(15),
        Decimal("14.5"),
    )
    assert market.history(session, Indicator.KEY_RATE) == [
        (day("2025-01-24"), Decimal("14.5")),
        (day("2026-01-29"), Decimal("14.5")),
        (day("2026-01-30"), 15),
        (TODAY, 15),
    ]


def test_the_same_money_elsewhere(
    session: Session, books: tuple[int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("skarb.market.today", lambda: TODAY)
    assert market.compare(session, books[0]) is None
    # 1000 in January and 1000 in March. Half of the first is a fund that doubled.
    load(
        session,
        books,
        [
            ("2026-01-10", "deposit", "", "0", "1000"),
            ("2026-01-10", "buy", "Inzhur REIT", "250", "500"),
            ("2026-03-01", "deposit", "", "0", "1000"),
        ],
    )
    for date, rate in (("2026-01-10", 40), ("2026-03-01", 50), ("2026-04-10", 60)):
        session.add(FxRate(currency="USD", date=day(date), rate=Decimal(rate)))
    store(session, Series.SP500, d2026_01_09="100", d2026_02_27="100", d2026_04_09="200")
    store(session, Series.INFLATION, d2026_01_01="0", d2026_02_01="10", d2026_03_01="10")
    store(session, Series.DEPOSIT, d2026_01_01="12")

    result = market.compare(session, books[0])
    assert result is not None
    assert (result.since, result.put_in) == (day("2026-01-10"), 200000)
    assert result.inflation_until == day("2026-03-31")
    values = {row.alternative: row.value for row in result.outcomes}
    # There is no price of gold, so it is left out.
    assert set(values) == set(Alternative) - {Alternative.GOLD}
    assert values[Alternative.OWN] == 250000
    # 1000 * 60 / 40 + 1000 * 60 / 50
    assert values[Alternative.USD] == 270000
    assert values[Alternative.SP500] == 540000
    # 1000 * 1.1 * 1.1 + 1000 * 1.1
    assert values[Alternative.INFLATION] == 231000
    # 12% a year less 23% of tax is 0.77% a month, for 81 and 31 days.
    assert values[Alternative.DEPOSIT] == 203338
    assert [row.value for row in result.outcomes] == sorted(values.values(), reverse=True)

    in_usd = market.compare(session, books[0], "USD")
    assert in_usd is not None
    dollars = next(row for row in in_usd.outcomes if row.alternative is Alternative.USD)
    assert (in_usd.put_in, dollars.value, dollars.profit) == (4500, 4500, 0)


def test_over_the_api(setup: Setup) -> None:
    body = setup.client.get("/api/market").json()
    assert body["comparison"] is None
    assert [row["indicator"] for row in body["readings"]] == ["usd", "eur"]
    points = setup.client.get("/api/market/usd").json()
    assert points[0] == {"date": "2026-01-15", "value": "42.5"}
    assert setup.client.get("/api/market/tulips").status_code == 422
