import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.orm import Session

from skarb import net_worth
from skarb.models import Account, AccountPurpose, AccountType, FxRate
from tests.test_api import Setup, create
from tests.test_api import setup as setup
from tests.test_investments import ROWS, load
from tests.test_investments import books as books

TODAY = dt.date(2026, 3, 10)


@pytest.fixture
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    for module in ("net_worth", "investments", "valuation"):
        monkeypatch.setattr(f"skarb.{module}.today", lambda: TODAY)


def report(setup: Setup, date_from: str, date_to: str) -> Any:
    params = {"date_from": date_from, "date_to": date_to}
    response = setup.client.get("/api/reports/net-worth", params=params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.usefixtures("fixed_today")
def test_net_worth(setup: Setup) -> None:
    client = setup.client
    loan, friend, savings = (
        create(client, "accounts", type=kind, currency="UAH", name=name, purpose=purpose)
        for kind, name, purpose in (
            ("liability", "Loan", "debt"),
            ("asset", "Friend", "debt"),
            ("asset", "Deposit", "investment"),
        )
    )
    expense = {"kind": "expense", "account_id": setup.uah}
    lines = [{"category_id": setup.fees, "amount": "40"}]
    # Before the first check, so it is not a part of the picture by itself.
    setup.post({**expense, "date": "2026-01-10", "lines": lines})
    assert report(setup, "2026-01-01", "2026-01-31") is None
    for account, balance in ((setup.uah, 1000), (loan, -500), (friend, 200), (savings, 300)):
        check = f"/api/accounts/{account}/balance-checks/2026-01-20"
        assert client.put(check, json={"balance": str(balance)}).status_code == 200
    # Moving money changes nothing, spending it does.
    move = {"kind": "transfer", "from_account_id": setup.uah, "date": "2026-02-05"}
    setup.post({**move, "to_account_id": loan, "amount": "100"})
    setup.post({**move, "to_account_id": savings, "amount": "50"})
    setup.post({**expense, "date": "2026-02-06", "lines": lines})

    february = report(setup, "2026-02-01", "2026-02-28")
    names = ("opening", "earned", "spent", "gained", "other", "closing")
    assert [february[name] for name in names] == [
        "1000.00",
        "0.00",
        "40.00",
        "0.00",
        "0.00",
        "960.00",
    ]
    assert february["parts"] == {
        "money": "810.00",
        "investments": "350.00",
        "owed_to_me": "200.00",
        "owed": "-400.00",
    }
    assert february["months"] == [
        {"month": "2026-01-01", "amount": "1000.00"},
        {"month": "2026-02-01", "amount": "960.00"},
    ]
    # A year starts where the books do, and ends today.
    year = report(setup, "2026-01-01", "2026-12-31")
    assert (year["date_from"], year["date_to"]) == ("2026-02-01", "2026-03-10")
    assert (year["opening"], year["closing"]) == ("1000.00", "960.00")
    assert report(setup, "2025-01-01", "2025-12-31") is None


def test_gains_of_investments_count(
    session: Session, books: tuple[int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, broker = books
    now = dt.date(2026, 4, 10)
    monkeypatch.setattr("skarb.net_worth.today", lambda: now)
    monkeypatch.setattr("skarb.net_worth.known_from", lambda *_: dt.date(2026, 1, 31))
    account = session.get_one(Account, broker)
    account.purpose = AccountPurpose.INVESTMENT
    session.add(Account(user_id=user_id, type=AccountType.ASSET, name="Cash", currency="USD"))
    for i in range(100):
        day = dt.date(2026, 1, 1) + dt.timedelta(days=i)
        session.add(FxRate(currency="USD", date=day, rate=Decimal(40)))
    load(session, books, ROWS)

    result = net_worth.report(session, user_id, dt.date(2026, 2, 1), now)
    assert result is not None
    total = result.opening + result.earned - result.spent + result.gained + result.other
    assert total == result.closing
    # Nothing else happened, so only the investments explain the change.
    assert result.other == 0
    assert result.gained > 0
    assert result.months[-1] == (dt.date(2026, 4, 1), result.closing)

    in_usd = net_worth.report(session, user_id, dt.date(2026, 2, 1), now, "USD")
    assert in_usd is not None
    assert in_usd.closing == round(Decimal(result.closing) / 40)
