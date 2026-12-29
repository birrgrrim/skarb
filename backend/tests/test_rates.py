import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from skarb.models import FxRate
from skarb.money import Money
from skarb.rates import RateNotFoundError, parse_nbu_rates, rate_on, sync_rates, to_base

START = dt.date(2026, 1, 1)
TODAY = dt.date(2026, 1, 10)
DAY = dt.timedelta(days=1)


class FakeNbu:
    def __init__(self, broken: str | None = None) -> None:
        self.broken = broken
        self.usd_requests: list[tuple[dt.date, dt.date]] = []

    def __call__(self, currency: str, start: dt.date, end: dt.date) -> dict[dt.date, Decimal]:
        if currency == self.broken:
            raise OSError("no network")
        if currency == "USD":
            self.usd_requests.append((start, end))
        days = (end - start).days + 1
        return {start + i * DAY: Decimal("41.2345") for i in range(days)}


@pytest.fixture
def engine(session: Session) -> Engine:
    engine = session.get_bind()
    assert isinstance(engine, Engine)
    return engine


def count(session: Session, currency: str) -> int:
    query = select(func.count()).select_from(FxRate).where(FxRate.currency == currency)
    return session.scalar(query) or 0


def test_parsing_uses_the_exact_rate_per_unit() -> None:
    body = """[{"exchangedate": "28.12.2026", "cc": "JPY", "rate": 2.7684,
                "units": 10, "rate_per_unit": 0.27684}]"""

    assert parse_nbu_rates(body, "JPY") == {dt.date(2026, 12, 28): Decimal("0.27684")}


@pytest.mark.parametrize(
    "row", ['"cc": "EUR", "rate_per_unit": 1.5', '"cc": "USD", "rate_per_unit": 0']
)
def test_unexpected_response_is_rejected(row: str) -> None:
    with pytest.raises(ValueError):
        parse_nbu_rates(f'[{{"exchangedate": "28.12.2026", {row}}}]', "USD")


def test_sync_requests_only_missing_days(session: Session, engine: Engine) -> None:
    nbu = FakeNbu()

    sync_rates(engine, START, TODAY, nbu)
    sync_rates(engine, START, TODAY, nbu)
    sync_rates(engine, START, TODAY + 3 * DAY, nbu)
    sync_rates(engine, START - 5 * DAY, TODAY + 3 * DAY, nbu)

    assert nbu.usd_requests == [
        (START, TODAY),
        (TODAY + DAY, TODAY + 3 * DAY),
        (START - 5 * DAY, START - DAY),
    ]
    assert count(session, "USD") == 18
    assert count(session, "UAH") == 0


def test_one_failing_currency_does_not_stop_the_rest(session: Session, engine: Engine) -> None:
    sync_rates(engine, START, TODAY, FakeNbu(broken="USD"))

    assert count(session, "USD") == 0
    assert count(session, "EUR") == 10


def test_rate_lookup(session: Session) -> None:
    session.add_all(
        FxRate(currency="USD", date=date, rate=Decimal(rate))
        for date, rate in ((START, "41.1000"), (START + DAY, "41.2000"))
    )
    session.flush()

    assert rate_on(session, "USD", START) == Decimal("41.1000")
    assert rate_on(session, "USD", START + 3 * DAY) == Decimal("41.2000")
    assert rate_on(session, "UAH", START) == 1
    for date in (START - DAY, START + 30 * DAY):
        with pytest.raises(RateNotFoundError):
            rate_on(session, "USD", date)


def test_conversion_to_base(session: Session) -> None:
    session.add(FxRate(currency="USD", date=START, rate=Decimal("41.2345")))
    session.flush()
    hundred = Money(10000, "USD")

    assert to_base(session, hundred, START) == Money(412345, "UAH")
    assert to_base(session, hundred, START, rate=Decimal("41.9")) == Money(419000, "UAH")
    assert to_base(session, Money(5, "UAH"), START) == Money(5, "UAH")
    with pytest.raises(ValueError):
        to_base(session, hundred, START, rate=Decimal(0))
