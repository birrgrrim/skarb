import datetime as dt
from decimal import Decimal
from io import BytesIO
from typing import Any

import pytest
from openpyxl import Workbook
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from skarb import investments
from skarb.errors import DomainError, NotFoundError
from skarb.models import Account, AccountType, FxRate, SecurityPrice, User
from skarb.quotes import QuoteSync, parse_inzhur, parse_nbu_bonds
from skarb.statements import INZHUR_HEADER
from tests.test_api import Setup
from tests.test_api import setup as setup

REIT = "Inzhur REIT"
BOND = "ОВДП UA4000000001"
TODAY = dt.date(2026, 4, 10)

type Row = tuple[str, str, str, float | None, float | None]

ROWS: list[Row] = [
    ("2026-01-05", "Поповнення брокерського рахунку", "-", 3000, None),
    ("2026-01-05", "Купівля 1\xa0000 сертифікатів", REIT, None, 1000),
    ("2026-01-06", "Купівля 2 облігацій", BOND, None, 2000),
    ("2026-02-10", "Нарахування дивідендів", REIT, 100, None),
    ("2026-02-10", "Сплата податку", REIT, None, 14),
    ("2026-02-11", "Купівля 43 сертифікатів", REIT, None, 86),
    ("2026-03-03", "Подарунок 7 сертифікатів", REIT, None, 0),
    ("2026-03-20", "Продаж 1 облігацій", BOND, 1100, None),
    ("2026-03-21", "Купівля 3 сертифікатів", "Inzhur Unknown", None, 1100),
]


def whole(*amounts: Decimal) -> tuple[int, ...]:
    return tuple(int(amount) for amount in amounts)


def statement(rows: list[Row], header: tuple[str, ...] = INZHUR_HEADER) -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(header)
    for date, *rest in rows:
        sheet.append([dt.datetime.fromisoformat(date), *rest])
    file = BytesIO()
    book.save(file)
    return file.getvalue()


@pytest.fixture
def books(session: Session, monkeypatch: pytest.MonkeyPatch) -> tuple[int, int]:
    monkeypatch.setattr(investments, "today", lambda: TODAY)
    monkeypatch.setattr("skarb.valuation.today", lambda: TODAY)
    user = User(name="owner")
    session.add(user)
    session.flush()
    account = Account(user_id=user.id, type=AccountType.ASSET, name="Broker", currency="UAH")
    session.add(account)
    for month, reit, bond in (
        (1, "1.5", "1010"),
        (2, "2", "1050"),
        (3, "3", "1100"),
        (4, "4", "1200"),
    ):
        day = dt.date(2026, month, 9 if month == 4 else 28)
        session.add(SecurityPrice(quote_code="inzhur:21", date=day, price=Decimal(reit)))
        session.add(SecurityPrice(quote_code="nbu:UA4000000001", date=day, price=Decimal(bond)))
    session.flush()
    return user.id, account.id


def test_profit_of_every_position(session: Session, books: tuple[int, int]) -> None:
    user_id, account_id = books

    result = investments.import_statement(session, user_id, account_id, statement(ROWS))
    report = investments.portfolio(session, user_id)

    assert result == investments.ImportResult(added=9, known=0)
    reit, bond, unknown = (
        next(p for p in report.positions if p.security.name == name)
        for name in (REIT, BOND, "Inzhur Unknown")
    )
    assert whole(reit.quantity, reit.cost, reit.value) == (1050, 108600, 420000)
    assert whole(reit.income, reit.tax, reit.profit) == (10000, 1400, 320000)
    assert whole(bond.quantity, bond.cost, bond.realized) == (1, 100000, 10000)
    assert bond.profit == 30000
    # Without a published price the last trade counts.
    assert unknown.value == 110000
    assert (unknown.is_quoted, unknown.price_date) == (False, dt.date(2026, 3, 21))


def test_months_add_up_to_the_profit(session: Session, books: tuple[int, int]) -> None:
    user_id, account_id = books
    investments.import_statement(session, user_id, account_id, statement(ROWS))
    session.add_all(
        FxRate(
            currency="USD", date=dt.date(2026, 1, 1) + dt.timedelta(days=i), rate=Decimal(40 + i)
        )
        for i in range(100)
    )

    in_uah = investments.portfolio(session, user_id)
    in_usd = investments.portfolio(session, user_id, "USD")

    assert [(m.month.month, *whole(m.income, m.price_change)) for m in in_uah.months] == [
        (1, 0, 52000),
        (2, 8600, 50000 + 8000),
        (3, 0, 106400 + 10000),
        (4, 0, 105000 + 10000),
    ]
    for report in (in_uah, in_usd):
        months = sum((m.income + m.price_change for m in report.months), Decimal())
        assert abs(months - sum((p.profit for p in report.positions), Decimal())) < Decimal(
            "0.0001"
        )


def test_gain_of_the_account_adds_to_the_money_moved(
    session: Session, books: tuple[int, int]
) -> None:
    user_id, account_id = books
    investments.import_statement(session, user_id, account_id, statement(ROWS))

    # 4200 + 1200 + 1100 in securities, no cash left, 3000 put in.
    assert investments.account_gains(session, user_id) == {account_id: 350000}


def test_period(session: Session, books: tuple[int, int]) -> None:
    user_id, account_id = books
    investments.import_statement(session, user_id, account_id, statement(ROWS))

    march = investments.period(session, user_id, dt.date(2026, 3, 1), dt.date(2026, 3, 31))
    everything = investments.period(session, user_id, dt.date(2026, 1, 1), dt.date(2026, 12, 31))

    reit = next(row for row in march.assets if row.security.name == REIT)
    bond = next(row for row in march.assets if row.security.name == BOND)
    # 1043 at 2.00, then 1050 at 3.00: the gift counts as earned.
    assert whole(reit.opening, reit.bought, reit.closing) == (208600, 0, 315000)
    assert reit.earned == 106400
    assert whole(bond.opening, bond.sold, bond.closing, bond.earned) == (
        210000,
        110000,
        110000,
        10000,
    )
    assert march.earned == sum(row.earned for row in march.assets) == 116400
    assert whole(march.put_in, march.taken_out, march.cash) == (0, 0, 0)
    # Up to now, not to the end of the year.
    assert whole(everything.opening, everything.put_in, everything.closing) == (0, 300000, 650000)
    profit = sum(p.profit for p in investments.portfolio(session, user_id).positions)
    assert everything.earned == profit


def test_asset(session: Session, books: tuple[int, int]) -> None:
    user_id, account_id = books
    investments.import_statement(session, user_id, account_id, statement(ROWS))
    ids = {
        p.security.name: p.security.id for p in investments.portfolio(session, user_id).positions
    }

    reit = investments.asset(session, user_id, ids[REIT])

    assert reit.position.value == 420000
    assert [int(month.value) for month in reit.months] == [150000, 208600, 315000, 420000]
    assert [price for _, price in reit.prices] == [Decimal(p) for p in ("1.5", "2", "3", "4")]
    # From 2.00 on 11 March to 4.00 now.
    assert reit.last_30_days == 1
    assert reit.last_365_days is None
    events = investments.list_events(session, user_id, dt.date(2026, 2, 1), None, ids[REIT])
    assert [event.kind for event in events] == ["gift", "buy", "tax", "dividend"]
    with pytest.raises(NotFoundError):
        investments.asset(session, user_id, 999)


def test_sales_use_the_oldest_lots(session: Session, books: tuple[int, int]) -> None:
    user_id, account_id = books
    rows: list[Row] = [
        ("2026-01-05", "Купівля 10 сертифікатів", REIT, None, 10),
        ("2026-01-06", "Купівля 10 сертифікатів", REIT, None, 20),
        ("2026-01-07", "Продаж 15 сертифікатів", REIT, 45, None),
    ]
    investments.import_statement(session, user_id, account_id, statement(rows))

    position = investments.portfolio(session, user_id).positions[0]

    assert whole(position.realized, position.cost) == (2500, 1000)


def test_yearly_return(session: Session, books: tuple[int, int]) -> None:
    user_id, account_id = books
    session.add(SecurityPrice(quote_code="inzhur:13", date=TODAY, price=Decimal(121)))
    rows: list[Row] = [("2024-04-10", "Купівля 1 сертифікату", "Inzhur Energy", None, 100)]
    investments.import_statement(session, user_id, account_id, statement(rows))

    assert investments.portfolio(session, user_id).yearly_return == pytest.approx(0.1, abs=0.0002)


def test_overlapping_statements_add_nothing_twice(session: Session, books: tuple[int, int]) -> None:
    user_id, account_id = books
    twice = [ROWS[0], ROWS[0]]
    investments.import_statement(session, user_id, account_id, statement(twice))

    result = investments.import_statement(session, user_id, account_id, statement(twice + ROWS[1:]))

    assert result == investments.ImportResult(added=8, known=2)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"not a file", "not an XLSX"),
        (statement(ROWS, ("a", "b", "c", "d", "e")), "not an Inzhur"),
        (statement([("2026-01-05", "Конвертація", REIT, None, 5)]), "unknown operation"),
        (statement([("2026-01-05", "Продаж 5 сертифікатів", REIT, 5, None)]), "sold than bought"),
    ],
)
def test_wrong_statements_are_refused(
    session: Session, books: tuple[int, int], content: bytes, message: str
) -> None:
    with pytest.raises(DomainError, match=message):
        investments.import_statement(session, *books, content)


def test_reading_prices() -> None:
    chart = """{"dataPoints": [
        {"date": "2026-01-01", "marketPrice": 11.01, "nav": 10.9001},
        {"date": "2026-01-02", "marketPrice": null, "nav": null},
        {"date": "2026-01-03", "marketPrice": 0, "nav": 0}]}"""
    bonds = "calc_date;cpcode;ccy;fair_value\n05.01.2026;UA1;UAH;1066.78\n05.01.2026;UA2;USD;1001"

    assert parse_inzhur(chart) == {dt.date(2026, 1, 1): Decimal("10.9001")}
    assert parse_nbu_bonds(bonds, dt.date(2026, 1, 5)) == {"UA1": Decimal("1066.78")}
    with pytest.raises(ValueError, match="Asked NBU"):
        parse_nbu_bonds(bonds, dt.date(2026, 1, 6))


def test_price_sync_asks_only_for_what_is_missing(session: Session, books: tuple[int, int]) -> None:
    rows: list[Row] = [
        ("2026-04-01", "Купівля 5 сертифікатів", REIT, None, 5),
        ("2026-04-01", "Купівля 1 облігацій", BOND, None, 1000),
        ("2026-04-03", "Продаж 1 облігацій", BOND, 1000, None),
    ]
    investments.import_statement(session, *books, statement(rows))
    session.commit()
    engine = session.get_bind()
    assert isinstance(engine, Engine)
    asked: list[Any] = []

    def fetch_fund(fund: str, everything: bool) -> dict[dt.date, Decimal]:
        asked.append((fund, everything))
        return {dt.date(2026, 4, day): Decimal(day) for day in range(1, 12)}

    def fetch_bonds(day: dt.date) -> dict[str, Decimal] | None:
        asked.append(day.day)
        return None if day.day == 2 else {"UA4000000001": Decimal(1001)}

    sync = QuoteSync(engine, fetch_fund, fetch_bonds)
    tomorrow = TODAY + dt.timedelta(days=1)
    sync.run(tomorrow)
    sync.run(tomorrow)

    # Only the days on which the bond was held. The price of the last day can still change.
    assert asked == [("21", False), 3, 2, 1]
    prices = select(SecurityPrice.date).where(SecurityPrice.quote_code == "inzhur:21")
    assert max(session.scalars(prices)) == TODAY


def test_over_the_api(setup: Setup) -> None:
    client = setup.client
    body = {"type": "asset", "currency": "UAH", "name": "Broker", "purpose": "investment"}
    account_id = client.post("/api/accounts", json=body).json()["id"]
    url = f"/api/investments/{account_id}/statement"
    headers = {"Content-Type": "application/octet-stream"}

    first = client.post(url, content=statement(ROWS), headers=headers)
    again = client.post(url, content=statement(ROWS), headers=headers)
    portfolio = client.get("/api/investments").json()
    accounts = {row["id"]: row for row in client.get("/api/accounts").json()}
    check = client.put(
        f"/api/accounts/{account_id}/balance-checks/2026-04-01", json={"balance": "1"}
    )

    dates = {"date_from": "2026-01-01", "date_to": "2026-12-31"}
    period = client.get("/api/investments/period", params=dates).json()
    assert period["put_in"] == "3000.00"
    asset = client.get(f"/api/investments/assets/{period['assets'][0]['security_id']}").json()
    assert asset["position"]["name"] == period["assets"][0]["name"]
    assert len(client.get("/api/investments/events", params=dates).json()) == 9
    assert client.get("/api/investments/assets/999").status_code == 404

    assert first.json() == {"added": 9, "known": 0}
    assert again.json() == {"added": 0, "known": 9}
    assert len(portfolio["positions"]) == 3
    # 1100 / 3 must not reach the browser with all its decimal places.
    assert "366.6667" in [row["price"] for row in portfolio["positions"]]
    # Nothing was moved to the account in the ledger, so only the gain counts.
    assert accounts[account_id]["value"] == accounts[account_id]["balance_uah"]
    assert accounts[account_id]["balance"] == "0.00"
    assert check.status_code == 400
    assert client.delete(f"/api/accounts/{account_id}").status_code == 400
