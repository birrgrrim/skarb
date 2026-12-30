import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from skarb import entries, investments, trades
from skarb.accounts import update_account
from skarb.errors import DomainError, NotFoundError
from skarb.models import Account, AccountType, FxRate, Security, SecurityPrice, User
from skarb.operations import Transfer
from skarb.quotes import QuoteSync, parse_inzhur, parse_nbu_bonds
from skarb.trades import Trade
from tests.test_api import Setup
from tests.test_api import setup as setup

REIT = "Inzhur REIT"
BOND = "ОВДП UA4000000001"
TODAY = dt.date(2026, 4, 10)

type Row = tuple[str, str, str, str, str]

ROWS: list[Row] = [
    ("2026-01-05", "deposit", "", "0", "3000"),
    ("2026-01-05", "buy", REIT, "1000", "1000"),
    ("2026-01-06", "buy", BOND, "2", "2000"),
    ("2026-02-10", "dividend", REIT, "0", "100"),
    ("2026-02-10", "tax", REIT, "0", "14"),
    ("2026-02-11", "buy", REIT, "43", "86"),
    ("2026-03-03", "gift", REIT, "7", "0"),
    ("2026-03-20", "sell", BOND, "1", "1100"),
    ("2026-03-21", "buy", "Unknown fund", "3", "1100"),
]


def whole(*amounts: Decimal) -> tuple[int, ...]:
    return tuple(int(amount) for amount in amounts)


def trade(account_id: int, row: Row) -> dict[str, Any]:
    date, kind, security, quantity, amount = row
    return {
        "kind": kind,
        "date": date,
        "account_id": account_id,
        "security": security,
        "quantity": quantity,
        "amount": amount,
    }


def load(session: Session, books: tuple[int, int], rows: list[Row]) -> None:
    user_id, account_id = books
    card = session.scalar(select(Account.id).where(Account.name == "Card"))
    assert card is not None
    for row in rows:
        if row[1] == "deposit":
            transfer = Transfer.model_validate(
                {
                    "kind": "transfer",
                    "date": row[0],
                    "from_account_id": card,
                    "to_account_id": account_id,
                    "amount": row[4],
                }
            )
            entries.record(session, user_id, transfer)
        else:
            trades.record(session, user_id, Trade.model_validate(trade(account_id, row)))


@pytest.fixture
def books(session: Session, monkeypatch: pytest.MonkeyPatch) -> tuple[int, int]:
    monkeypatch.setattr(investments, "today", lambda: TODAY)
    monkeypatch.setattr("skarb.valuation.today", lambda: TODAY)
    monkeypatch.setattr("skarb.trades.today", lambda: TODAY)
    user = User(name="owner")
    session.add(user)
    session.flush()
    account = Account(user_id=user.id, type=AccountType.ASSET, name="Broker", currency="UAH")
    account.holds_securities = True
    card = Account(user_id=user.id, type=AccountType.ASSET, name="Card", currency="UAH")
    session.add_all([account, card])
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
    user_id = books[0]

    load(session, books, ROWS)
    report = investments.portfolio(session, user_id)

    reit, bond, unknown = (
        next(p for p in report.positions if p.security.name == name)
        for name in (REIT, BOND, "Unknown fund")
    )
    assert whole(reit.quantity, reit.cost, reit.value) == (1050, 108600, 420000)
    assert whole(reit.income, reit.tax, reit.profit) == (10000, 1400, 320000)
    assert whole(bond.quantity, bond.cost, bond.realized) == (1, 100000, 10000)
    assert bond.profit == 30000
    # Without a published price the last trade counts.
    assert unknown.value == 110000
    assert (unknown.is_quoted, unknown.price_date) == (False, dt.date(2026, 3, 21))


def test_months_add_up_to_the_profit(session: Session, books: tuple[int, int]) -> None:
    user_id = books[0]
    load(session, books, ROWS)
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
    load(session, books, ROWS)

    # 4200 + 1200 + 1100 in securities, no cash left, 3000 put in.
    assert investments.account_gains(session, user_id) == {account_id: 350000}


def test_period(session: Session, books: tuple[int, int]) -> None:
    user_id = books[0]
    load(session, books, ROWS)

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
    user_id = books[0]
    load(session, books, ROWS)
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
    user_id = books[0]
    rows: list[Row] = [
        ("2026-01-05", "buy", REIT, "10", "10"),
        ("2026-01-06", "buy", REIT, "10", "20"),
        ("2026-01-07", "sell", REIT, "15", "45"),
    ]
    load(session, books, rows)

    position = investments.portfolio(session, user_id).positions[0]

    assert whole(position.realized, position.cost) == (2500, 1000)


def test_yearly_return(session: Session, books: tuple[int, int]) -> None:
    user_id = books[0]
    session.add(SecurityPrice(quote_code="inzhur:13", date=TODAY, price=Decimal(121)))
    rows: list[Row] = [("2024-04-10", "buy", "Inzhur Energy", "1", "100")]
    load(session, books, rows)

    assert investments.portfolio(session, user_id).yearly_return == pytest.approx(0.1, abs=0.0002)


def test_wrong_operations_are_refused(session: Session, books: tuple[int, int]) -> None:
    user_id, account_id = books
    load(session, books, [("2026-01-05", "buy", REIT, "5", "10")])
    for row, message in (
        (("2026-01-06", "sell", REIT, "6", "10"), "sold than bought"),
        (("2026-01-04", "sell", REIT, "1", "10"), "sold than bought"),
        (("2026-01-06", "buy", REIT, "0", "10"), "how many"),
        (("2026-01-06", "dividend", REIT, "1", "10"), "has a quantity"),
        (("2026-01-06", "tax", REIT, "0", "0"), "positive"),
        (("2026-01-06", "gift", REIT, "1", "1"), "costs nothing"),
        (("2026-01-06", "buy", REIT, "1", "1.001"), "decimal places"),
        (("2026-04-11", "buy", REIT, "1", "1"), "future"),
        (("2026-01-06", "buy", "  ", "1", "1"), "Name the security"),
    ):
        with pytest.raises(DomainError, match=message), session.begin_nested():
            load(session, books, [row])
    card = session.scalar(select(Account.id).where(Account.name == "Card"))
    assert card is not None
    with pytest.raises(DomainError, match="does not hold securities"):
        wrong = Trade.model_validate(trade(card, ("2026-01-06", "buy", REIT, "1", "1")))
        trades.record(session, user_id, wrong)
    with pytest.raises(DomainError, match="operations with securities"):
        update_account(session, user_id, account_id, {"holds_securities": False})


def test_a_day_can_start_with_a_sale(session: Session, books: tuple[int, int]) -> None:
    load(session, books, [("2026-01-05", "buy", REIT, "5", "10")])
    # The sale is entered first, but the total of the day is right.
    rows: list[Row] = [
        ("2026-01-06", "sell", REIT, "5", "11"),
        ("2026-01-06", "buy", REIT, "5", "10"),
    ]
    load(session, books, rows)

    assert investments.portfolio(session, books[0]).positions[0].quantity == 5


def test_changing_and_deleting(session: Session, books: tuple[int, int]) -> None:
    user_id, account_id = books
    row: Row = ("2026-01-05", "buy", "inzhur  REIT", "5", "10")
    event = trades.record(session, user_id, Trade.model_validate(trade(account_id, row)))
    assert (event.security.name, event.security.quote_code) == ("inzhur REIT", "inzhur:21")
    typo = event.security_id

    bond: Row = ("2026-01-06", "buy", "ua4000000001", "1", "1000")
    trades.change(session, user_id, event.id, Trade.model_validate(trade(account_id, bond)))

    assert (event.security.name, event.security.quote_code) == (BOND, "nbu:UA4000000001")
    assert (event.time.date(), event.amount) == (dt.date(2026, 1, 6), -100000)
    # A security without operations is forgotten.
    assert session.get(Security, typo) is None
    trades.remove(session, user_id, event.id)
    assert session.scalars(select(Security)).all() == []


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
        ("2026-04-01", "buy", REIT, "5", "5"),
        ("2026-04-01", "buy", BOND, "1", "1000"),
        ("2026-04-03", "sell", BOND, "1", "1000"),
    ]
    load(session, books, rows)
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
    url = "/api/investments/events"
    refused = client.post(url, json=trade(account_id, ROWS[1]))
    assert refused.status_code == 400
    client.patch(f"/api/accounts/{account_id}", json={"holds_securities": True})
    in_usd = {**body, "currency": "USD", "holds_securities": True}
    assert client.post("/api/accounts", json=in_usd).status_code == 400

    transfer = {
        "kind": "transfer",
        "date": "2026-01-05",
        "from_account_id": setup.uah,
        "to_account_id": account_id,
        "amount": "3000",
    }
    moved = setup.post(transfer)
    created = [client.post(url, json=trade(account_id, row)) for row in ROWS[1:]]
    assert {response.status_code for response in created} == {201}
    portfolio = client.get("/api/investments").json()
    accounts = {row["id"]: row for row in client.get("/api/accounts").json()}
    check = client.put(
        f"/api/accounts/{account_id}/balance-checks/2026-04-01", json={"balance": "1"}
    )

    dates = {"date_from": "2026-01-01", "date_to": "2026-12-31"}
    period = client.get("/api/investments/period", params=dates).json()
    assert period["put_in"] == "3000.00"
    asset_id = period["assets"][0]["security_id"]
    asset = client.get(f"/api/investments/assets/{asset_id}").json()
    assert asset["position"]["name"] == period["assets"][0]["name"]
    assert client.get("/api/investments/assets/999").status_code == 404
    events = client.get(url, params=dates).json()
    assert len(events) == 9
    # The same transfer is seen in both places.
    assert (events[-1]["kind"], events[-1]["transaction_id"]) == ("deposit", moved["id"])
    assert "deposit" not in [
        row["kind"] for row in client.get(url, params={"security_id": asset_id}).json()
    ]

    assert len(portfolio["positions"]) == 3
    # 1100 / 3 must not reach the browser with all its decimal places.
    assert "366.6667" in [row["price"] for row in portfolio["positions"]]
    assert accounts[account_id]["balance"] == "3000.00"
    assert Decimal(accounts[account_id]["value"]) == Decimal(period["closing"])
    assert check.status_code == 400
    assert client.delete(f"/api/accounts/{account_id}").status_code == 400

    last = created[-1].json()
    changed = client.put(f"{url}/{last['id']}", json=trade(account_id, (*ROWS[-1][:4], "900")))
    assert changed.json()["amount"] == "-900.00"
    assert client.delete(f"{url}/{last['id']}").status_code == 204
    assert client.delete(f"{url}/{last['id']}").status_code == 404
