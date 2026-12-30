import datetime as dt
from typing import Any

import pytest

from tests.test_api import Setup, create
from tests.test_api import setup as setup

TODAY = dt.date(2026, 3, 10)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("skarb.debts.today", lambda: TODAY)


@pytest.fixture
def loan(setup: Setup) -> int:
    """1000 owed since 15 January, and 100 of it paid off in February with 5 of interest."""
    loan = create(
        setup.client, "accounts", type="liability", currency="UAH", name="Loan", purpose="debt"
    )
    check = f"/api/accounts/{loan}/balance-checks/2026-01-15"
    assert setup.client.put(check, json={"balance": "-1000"}).status_code == 200
    pay(setup, loan, "2026-02-20", "100")
    return loan


def pay(setup: Setup, loan: int, date: str, amount: str) -> None:
    fee = {"category_id": setup.fees, "amount": "5"}
    transfer = {"kind": "transfer", "from_account_id": setup.uah, "to_account_id": loan}
    setup.post({**transfer, "date": date, "amount": amount, "fee": fee})


def report(setup: Setup, date_from: str, date_to: str, **params: str) -> Any:
    params = {"date_from": date_from, "date_to": date_to, "last": date_to, **params}
    response = setup.client.get("/api/debts", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def set_terms(setup: Setup, loan: int, expected: int = 200, **changes: Any) -> Any:
    terms = {"payment": "310", "payment_day": 1, "rate": "12", **changes}
    response = setup.client.put(f"/api/debts/{loan}/loan", json=terms)
    assert response.status_code == expected, response.text
    return response.json()


def test_changes_add_up(setup: Setup, loan: int) -> None:
    names = ("opening", "paid", "borrowed", "other", "closing", "interest", "held", "left", "peak")

    def row(*period: str) -> list[str]:
        [debt] = report(setup, *period)["debts"]
        assert debt["account_id"] == loan
        assert not debt["owed_to_me"]
        return [debt[name].removesuffix(".00") for name in names]

    assert row("2026-01-01", "2026-01-31") == [
        "0",
        "0",
        "0",
        "1000",
        "1000",
        "0",
        "1000",
        "900",
        "1000",
    ]
    assert row("2026-02-01", "2026-02-28") == [
        "1000",
        "100",
        "0",
        "0",
        "900",
        "5",
        "900",
        "900",
        "1000",
    ]
    months = report(setup, "2026-02-01", "2026-02-28")["months"]
    assert [m["owed"] for m in months[-3:]] == ["0.00", "1000.00", "900.00"]


def test_money_lent_is_a_debt_to_me(setup: Setup) -> None:
    friend = create(
        setup.client, "accounts", type="asset", currency="USD", name="Friend", purpose="debt"
    )
    setup.post(
        {
            "kind": "transfer",
            "date": "2026-01-15",
            "from_account_id": setup.usd,
            "to_account_id": friend,
            "amount": "200",
        }
    )
    [debt] = report(setup, "2026-01-01", "2026-01-15")["debts"]
    assert debt["owed_to_me"]
    assert (debt["borrowed"], debt["closing"]) == ("8500.00", "8500.00")
    assert (debt["left"], debt["currency"]) == ("200.00", "USD")
    [debt] = report(setup, "2026-01-01", "2026-01-15", currency="USD")["debts"]
    assert debt["borrowed"] == "200.00"
    # Nobody else is owed anything.
    assert report(setup, "2026-01-01", "2026-01-15")["months"][-1]["owed"] == "0.00"


def test_calendar_starts_from_what_is_owed(setup: Setup, loan: int) -> None:
    payments = set_terms(setup, loan)["payments"]
    columns = ("date", "principal", "interest", "extra", "left")
    # March has 31 days: 900 * 12% * 31 / 360 = 9.30.
    assert [[p[c] for c in columns] for p in payments] == [
        ["2026-04-01", "300.70", "9.30", "0.00", "599.30"],
        ["2026-05-01", "304.01", "5.99", "0.00", "295.29"],
        ["2026-06-01", "295.29", "3.05", "0.00", "0.00"],
    ]
    [debt] = report(setup, "2026-02-01", "2026-02-28")["debts"]
    assert debt["next_payment"]["date"] == "2026-04-01"
    assert (debt["last_payment"], debt["interest_left"]) == ("2026-06-01", "18.34")


def test_an_early_payment_is_not_asked_for_again(
    setup: Setup, loan: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("skarb.debts.today", lambda: dt.date(2026, 3, 28))
    assert set_terms(setup, loan)["payments"][0]["date"] == "2026-04-01"
    pay(setup, loan, "2026-03-27", "300")
    payments = setup.client.get(f"/api/debts/{loan}/loan").json()["payments"]
    assert [p["date"] for p in payments] == ["2026-05-01", "2026-06-01"]


def test_a_later_rate_and_a_yearly_cost(setup: Setup, loan: int) -> None:
    payments = set_terms(
        setup,
        loan,
        rate="0",
        later_rate="12",
        later_rate_from="2026-04-01",
        yearly_cost="50",
        yearly_cost_from="2025-04-20",
    )["payments"]
    assert [p["interest"] for p in payments] == ["0.00", "5.90", "2.95"]
    assert [p["extra"] for p in payments] == ["0.00", "50.00", "0.00"]


def test_terms_that_make_no_sense(setup: Setup, loan: int) -> None:
    set_terms(setup, loan, 400, payment="5")
    set_terms(setup, loan, 400, later_rate="12")
    set_terms(setup, loan, 400, yearly_cost="12")
    set_terms(setup, loan, 400, payment="1.001")
    set_terms(setup, loan, 422, payment_day=31)
    set_terms(setup, setup.uah, 400)
    set_terms(setup, 999, 404)
    # A refused change leaves nothing behind.
    assert setup.client.get(f"/api/debts/{loan}/loan").json() == {"terms": None, "payments": []}


def test_terms_can_be_removed(setup: Setup, loan: int) -> None:
    set_terms(setup, loan)
    assert setup.client.delete(f"/api/debts/{loan}/loan").status_code == 204
    assert setup.client.get(f"/api/debts/{loan}/loan").json()["terms"] is None
