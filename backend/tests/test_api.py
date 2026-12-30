import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from skarb.api.deps import SESSION_COOKIE
from skarb.auth import start_session
from skarb.models import Account, FxRate, TaxKind, User
from skarb.rates import KYIV

DAY = "2026-01-15"
BEFORE = "2026-01-10"
AFTER = "2026-01-20"


@dataclass
class Setup:
    client: TestClient
    uah: int
    usd: int
    eur: int
    credit: int
    food: int
    fruit: int
    fees: int
    work: int
    child: int

    def post(self, body: dict[str, Any], expected: int = 201) -> dict[str, Any]:
        response = self.client.post("/api/transactions", json={"date": DAY, **body})
        assert response.status_code == expected, response.text
        result: dict[str, Any] = response.json()
        return result

    def balances(self) -> dict[int, str]:
        return {a["id"]: a["balance"] for a in self.client.get("/api/accounts").json()}


def create(client: TestClient, path: str, **body: Any) -> int:
    response = client.post(f"/api/{path}", json=body)
    assert response.status_code == 201, response.text
    entry_id: int = response.json()["id"]
    return entry_id


@pytest.fixture
def setup(client: TestClient) -> Setup:

    today = dt.datetime.now(KYIV).date()
    with Session(client.app.state.engine) as session, session.begin():  # type: ignore[attr-defined]
        for date in (dt.date(2026, 1, 15), today):
            session.add(FxRate(currency="USD", date=date, rate=Decimal("42.5")))
            session.add(FxRate(currency="EUR", date=date, rate=Decimal("50")))
    food = create(client, "categories", type="expense", name="Food")
    return Setup(
        client=client,
        uah=create(client, "accounts", type="asset", currency="UAH", name="Card"),
        usd=create(client, "accounts", type="asset", currency="USD", name="Business"),
        eur=create(client, "accounts", type="asset", currency="EUR", name="Cash"),
        credit=create(client, "accounts", type="liability", currency="UAH", name="Credit"),
        food=food,
        fruit=create(client, "categories", type="expense", name="Fruit", parent_id=food),
        fees=create(client, "categories", type="expense", name="Fees"),
        work=create(client, "categories", type="income", name="Work"),
        child=create(client, "people", name="Child"),
    )


def postings(transaction: dict[str, Any]) -> list[tuple[int, str, str, str]]:
    return [
        (p["account_id"], p["amount"], p["currency"], p["amount_uah"])
        for p in transaction["postings"]
    ]


def test_split_expense_on_a_credit_card(setup: Setup) -> None:
    created = setup.post(
        {
            "kind": "expense",
            "account_id": setup.credit,
            "lines": [
                {"category_id": setup.food, "amount": "100.10"},
                {"category_id": setup.fruit, "amount": "50", "person_id": setup.child},
            ],
        }
    )

    assert postings(created) == [
        (setup.credit, "-150.10", "UAH", "-150.10"),
        (setup.food, "100.10", "UAH", "100.10"),
        (setup.fruit, "50.00", "UAH", "50.00"),
    ]
    assert created["postings"][2]["person_id"] == setup.child
    assert setup.balances()[setup.credit] == "-150.10"


@pytest.mark.parametrize(("rate", "value"), [(None, "42500.00"), ("43", "43000.00")])
def test_foreign_income_uses_nbu_rate_unless_given(
    setup: Setup, rate: str | None, value: str
) -> None:
    created = setup.post(
        {
            "kind": "income",
            "account_id": setup.usd,
            "rate": rate,
            "lines": [{"category_id": setup.work, "amount": "1000"}],
        }
    )

    assert postings(created) == [
        (setup.usd, "1000.00", "USD", value),
        (setup.work, "-1000.00", "USD", f"-{value}"),
    ]


@pytest.mark.parametrize("how", [{"account_amount": "910.00"}, {"rate": "45.5"}])
def test_foreign_purchase_from_uah_card(setup: Setup, how: dict[str, str]) -> None:
    created = setup.post(
        {
            "kind": "expense",
            "account_id": setup.uah,
            "currency": "USD",
            "lines": [{"category_id": setup.food, "amount": "20.00"}],
            **how,
        }
    )

    assert postings(created) == [
        (setup.uah, "-910.00", "UAH", "-910.00"),
        (setup.food, "20.00", "USD", "910.00"),
    ]


@pytest.mark.parametrize("how", [{"received_amount": "44500"}, {"rate": "44.5"}])
def test_selling_currency_at_the_bank_rate(setup: Setup, how: dict[str, str]) -> None:
    created = setup.post(
        {
            "kind": "transfer",
            "from_account_id": setup.usd,
            "to_account_id": setup.uah,
            "amount": "1000",
            "fee": {"category_id": setup.fees, "amount": "2"},
            **how,
        }
    )

    fee = "89.00" if "rate" in how else "85.00"
    assert postings(created) == [
        (setup.usd, "-1002.00", "USD", f"-{Decimal('44500') + Decimal(fee)}"),
        (setup.uah, "44500.00", "UAH", "44500.00"),
        (setup.fees, "2.00", "USD", fee),
    ]


def test_buying_currency_at_a_rate(setup: Setup) -> None:
    created = setup.post(
        {
            "kind": "transfer",
            "from_account_id": setup.uah,
            "to_account_id": setup.usd,
            "amount": "1000",
            "rate": "45",
        }
    )

    assert postings(created) == [
        (setup.uah, "-1000.00", "UAH", "-1000.00"),
        (setup.usd, "22.22", "USD", "1000.00"),
    ]


def test_exchange_between_foreign_currencies(setup: Setup) -> None:
    transfer = {
        "kind": "transfer",
        "from_account_id": setup.usd,
        "to_account_id": setup.eur,
        "amount": "100",
    }

    assert "Enter both amounts" in setup.post({**transfer, "rate": "45"}, 400)["detail"]
    created = setup.post({**transfer, "received_amount": "84"})
    assert postings(created) == [
        (setup.usd, "-100.00", "USD", "-4250.00"),
        (setup.eur, "84.00", "EUR", "4250.00"),
    ]


def test_paying_off_a_credit_card_is_a_transfer(setup: Setup) -> None:
    setup.post(
        {
            "kind": "transfer",
            "from_account_id": setup.uah,
            "to_account_id": setup.credit,
            "amount": "500",
        }
    )

    assert setup.balances() == {
        setup.uah: "-500.00",
        setup.usd: "0.00",
        setup.eur: "0.00",
        setup.credit: "500.00",
    }


@pytest.mark.parametrize(
    ("make_body", "message"),
    [
        (
            lambda s: {"kind": "expense", "account_id": s.uah, "currency": "USD"},
            "either the amount in the other currency or a rate",
        ),
        (lambda s: {"kind": "expense", "account_id": s.uah, "rate": "40"}, "makes no sense"),
        (lambda s: {"kind": "expense", "account_id": s.uah, "account_amount": "1"}, "only for"),
        (lambda s: {"kind": "expense", "account_id": s.food}, "not an account that holds money"),
        (lambda s: {"kind": "expense", "account_id": 9999}, "does not exist"),
        (lambda s: {"kind": "income", "account_id": s.uah}, "not an income category"),
        (
            lambda s: {"kind": "expense", "account_id": s.uah, "currency": "XXX", "rate": "1"},
            "Unsupported currency",
        ),
    ],
)
def test_invalid_operations_explain_the_problem(
    setup: Setup, make_body: Callable[[Setup], dict[str, Any]], message: str
) -> None:
    lines = [{"category_id": setup.food, "amount": "10"}]

    assert message in setup.post({"lines": lines, **make_body(setup)}, 400)["detail"]


@pytest.mark.parametrize(
    ("amounts", "status"), [(["abc"], 422), (["0"], 400), (["-5"], 400), (["5", "-5"], 400)]
)
def test_wrong_amounts_are_rejected(setup: Setup, amounts: list[str], status: int) -> None:
    lines = [{"category_id": setup.food, "amount": amount} for amount in amounts]
    setup.post({"kind": "expense", "account_id": setup.uah, "lines": lines}, status)


def test_missing_rate_is_explained(setup: Setup) -> None:
    lines = [{"category_id": setup.work, "amount": "10"}]
    body = {"kind": "income", "account_id": setup.usd, "lines": lines, "date": "2019-01-01"}

    assert "No USD rate" in setup.post(body, 400)["detail"]


def test_edit_and_delete(setup: Setup) -> None:
    body = {
        "kind": "expense",
        "date": DAY,
        "account_id": setup.uah,
        "lines": [{"category_id": setup.food, "amount": "10"}],
    }
    url = f"/api/transactions/{setup.post(body)['id']}"

    body["lines"] = [{"category_id": setup.fruit, "amount": "12"}]
    assert setup.client.put(url, json=body).status_code == 200
    assert setup.balances()[setup.uah] == "-12.00"
    assert setup.client.get(url).json()["postings"][1]["account_id"] == setup.fruit

    assert setup.client.delete(url).status_code == 204
    assert setup.client.get(url).status_code == 404
    assert setup.balances()[setup.uah] == "0.00"


def test_search(setup: Setup) -> None:
    shop = create(setup.client, "counterparties", name="Сільпо")
    tag = create(setup.client, "tags", name="holiday")

    def spend(category: int, date: str, **extra: Any) -> int:
        lines = [{"category_id": category, "amount": "10", "person_id": extra.pop("person", None)}]
        body = {"kind": "expense", "account_id": setup.uah, "date": date, "lines": lines, **extra}
        transaction_id: int = setup.post(body)["id"]
        return transaction_id

    first = spend(setup.fruit, "2026-01-01", counterparty_id=shop, note="100% Яблука")
    second = spend(setup.food, "2026-01-02", person=setup.child, tag_ids=[tag])
    third = spend(setup.fees, "2026-01-02")

    def find(**params: Any) -> tuple[list[int], int]:
        page = setup.client.get("/api/transactions", params=params).json()
        return [item["id"] for item in page["items"]], page["total"]

    assert find() == ([third, second, first], 3)
    assert find(limit=1, offset=1) == ([second], 3)
    assert find(date_from="2026-01-02") == ([third, second], 2)
    assert find(date_to="2026-01-01") == ([first], 1)
    assert find(category_id=setup.food) == ([second, first], 2)
    assert find(account_id=[setup.uah, setup.usd]) == ([third, second, first], 3)
    assert find(account_id=setup.usd, category_id=setup.food) == ([], 0)
    assert find(person_id=setup.child) == ([second], 1)
    assert find(tag_id=tag) == ([second], 1)
    assert find(counterparty_id=shop) == ([first], 1)
    assert find(text="ЯБЛУКА сільпо") == ([first], 1)
    assert find(text="100%") == ([first], 1)
    assert find(text="1%0") == ([], 0)


def test_account_lifecycle(setup: Setup) -> None:
    client, url = setup.client, f"/api/accounts/{setup.usd}"

    changed = client.patch(url, json={"holder_id": setup.child, "is_business": True}).json()
    assert (changed["name"], changed["holder_id"], changed["is_business"]) == (
        "Business",
        setup.child,
        True,
    )
    assert client.patch(url, json={"currency": "UAH"}).status_code == 422
    assert client.patch(url, json={"name": " "}).status_code == 422
    assert client.patch(url, json={"holder_id": 9999}).status_code == 400

    assert client.post(f"{url}/archive").json()["archived"] is True
    assert setup.usd not in setup.balances()
    assert client.post(f"{url}/restore").json()["archived"] is False

    lines = [{"category_id": setup.work, "amount": "10"}]
    setup.post({"kind": "income", "account_id": setup.usd, "lines": lines})
    assert client.get("/api/accounts").json()[1]["balance_uah"] == "425.00"
    assert "Archive it instead" in client.delete(url).json()["detail"]
    assert client.delete(f"/api/accounts/{setup.eur}").status_code == 204
    assert client.delete(f"/api/accounts/{setup.food}").status_code == 404


def test_directory(setup: Setup) -> None:
    client = setup.client
    assert client.post("/api/people", json={"name": "child"}).status_code == 400
    renamed = client.put(f"/api/people/{setup.child}", json={"name": " Kid "})
    assert renamed.json() == {"id": setup.child, "name": "Kid", "is_reimbursed": False}

    client.patch(f"/api/accounts/{setup.uah}", json={"holder_id": setup.child})
    assert "in use" in client.delete(f"/api/people/{setup.child}").json()["detail"]
    client.patch(f"/api/accounts/{setup.uah}", json={"holder_id": None})
    assert client.delete(f"/api/people/{setup.child}").status_code == 204
    assert client.get("/api/people").json() == []


def test_categories(client: TestClient) -> None:
    created = client.post("/api/categories/defaults", json={"language": "uk"}).json()
    by_name = {c["name"]: c for c in created}
    coffee, shops = by_name["Кавʼярні"], by_name["Продукти"]
    url = f"/api/categories/{coffee['id']}"

    moved = client.patch(url, json={"parent_id": None, "name": "Кава"}).json()
    assert (moved["name"], moved["parent_id"]) == ("Кава", None)
    assert client.post(f"{url}/archive").json()["archived"] is True
    assert client.post(f"{url}/restore").json()["archived"] is False
    assert client.post(f"{url}/merge", json={"target_id": shops["id"]}).json() == shops
    assert client.patch(url, json={"name": "x"}).status_code == 404


def test_failed_request_changes_nothing(setup: Setup) -> None:
    url = f"/api/categories/{setup.fruit}"
    response = setup.client.patch(url, json={"parent_id": None, "name": "food"})

    assert response.status_code == 400
    categories = {c["id"]: c for c in setup.client.get("/api/categories").json()}
    assert categories[setup.fruit]["parent_id"] == setup.food


def test_other_users_data_is_not_used(setup: Setup) -> None:
    with Session(setup.client.app.state.engine) as session, session.begin():  # type: ignore[attr-defined]
        other = User(name="other")
        session.add(other)
        session.flush()
        setup.client.cookies.set(SESSION_COOKIE, start_session(session, other.id))

    for path in ("accounts", "categories", "people"):
        assert setup.client.get(f"/api/{path}").json() == []
    assert setup.client.get("/api/transactions").json()["total"] == 0
    lines = [{"category_id": setup.food, "amount": "10"}]
    setup.post({"kind": "expense", "account_id": setup.uah, "lines": lines}, 400)


def test_totals_cover_all_matches(setup: Setup) -> None:
    client = setup.client
    setup.post(
        {
            "kind": "expense",
            "account_id": setup.uah,
            "lines": [
                {"category_id": setup.fruit, "amount": "30", "person_id": setup.child},
                {"category_id": setup.fees, "amount": "5"},
            ],
        }
    )
    lines = [{"category_id": setup.work, "amount": "2"}]
    setup.post({"kind": "income", "account_id": setup.usd, "lines": lines})
    setup.post(
        {
            "kind": "transfer",
            "from_account_id": setup.uah,
            "to_account_id": setup.credit,
            "amount": "500",
        }
    )

    def totals(**params: Any) -> tuple[str, str]:
        page = client.get("/api/transactions", params={"limit": 1, **params}).json()
        return page["spent"], page["earned"]

    assert totals() == ("35.00", "85.00")
    assert totals(category_id=setup.food) == ("30.00", "0.00")
    assert totals(account_id=setup.uah) == ("35.00", "0.00")
    assert totals(person_id=setup.child) == ("30.00", "0.00")
    assert totals(text="nothing") == ("0.00", "0.00")


def spend(setup: Setup, amount: str, date: str = DAY) -> int:
    lines = [{"category_id": setup.fruit, "amount": amount}]
    body = {"kind": "expense", "account_id": setup.uah, "lines": lines, "date": date}
    entry_id: int = setup.post(body)["id"]
    return entry_id


def check(
    setup: Setup,
    balance: str,
    date: str = DAY,
    account: int | None = None,
    expected: int = 200,
    **body: Any,
) -> dict[str, Any]:
    url = f"/api/accounts/{account or setup.uah}/balance-checks/{date}"
    response = setup.client.put(url, json={"balance": balance, **body})
    assert response.status_code == expected, response.text
    result: dict[str, Any] = response.json()
    return result


def differences(setup: Setup, account: int | None = None) -> dict[str, str]:
    rows = setup.client.get(f"/api/accounts/{account or setup.uah}/balance-checks").json()
    return {row["date"]: row["difference"] for row in rows}


def totals(setup: Setup) -> tuple[str, str, int]:
    page = setup.client.get("/api/transactions").json()
    return page["spent"], page["earned"], page["total"]


def test_check_corrects_the_balance_without_counting_as_spending(setup: Setup) -> None:
    spend(setup, "30")
    assert check(setup, "100")["difference"] == "130.00"
    assert setup.balances()[setup.uah] == "100.00"
    assert totals(setup) == ("30.00", "0.00", 2)
    account = setup.client.get("/api/accounts").json()[0]
    assert account["last_checked"] == DAY


def test_difference_can_count_as_spending(setup: Setup) -> None:
    check(setup, "100", BEFORE)
    check(setup, "88", category_id=setup.fees)
    assert setup.balances()[setup.uah] == "88.00"
    assert totals(setup)[:2] == ("12.00", "0.00")


def test_correct_balance_needs_no_correction(setup: Setup) -> None:
    spend(setup, "30")
    assert check(setup, "-30")["difference"] == "0.00"
    assert totals(setup)[2] == 1


def test_check_again_on_the_same_day_replaces_the_first(setup: Setup) -> None:
    check(setup, "100")
    check(setup, "70")
    assert differences(setup) == {DAY: "70.00"}
    assert check(setup, "0")["difference"] == "0.00"
    assert totals(setup)[2] == 0


def test_forgotten_transactions_shrink_the_correction(setup: Setup) -> None:
    check(setup, "100", BEFORE)
    check(setup, "60", AFTER)
    forgotten = spend(setup, "25")
    assert differences(setup) == {AFTER: "-15.00", BEFORE: "100.00"}
    assert setup.balances()[setup.uah] == "60.00"

    lines = [{"category_id": setup.fruit, "amount": "40"}]
    body = {"kind": "expense", "account_id": setup.uah, "lines": lines, "date": DAY}
    assert setup.client.put(f"/api/transactions/{forgotten}", json=body).status_code == 200
    assert differences(setup)[AFTER] == "0.00"

    # Moving it to another account affects both.
    body["account_id"] = setup.credit
    assert setup.client.put(f"/api/transactions/{forgotten}", json=body).status_code == 200
    assert differences(setup)[AFTER] == "-40.00"

    setup.client.delete(f"/api/transactions/{forgotten}")
    assert differences(setup) == {AFTER: "-40.00", BEFORE: "100.00"}
    assert setup.balances()[setup.uah] == "60.00"


def test_opening_balance_entered_later_keeps_newer_checks_true(setup: Setup) -> None:
    spend(setup, "30")
    check(setup, "100", AFTER)
    check(setup, "125", BEFORE)
    assert differences(setup) == {AFTER: "5.00", BEFORE: "125.00"}
    assert setup.balances()[setup.uah] == "100.00"


def test_spending_after_a_check_changes_the_balance(setup: Setup) -> None:
    today = dt.datetime.now(KYIV).date().isoformat()
    spend(setup, "30", today)
    check(setup, "100", today)
    spend(setup, "10", today)
    assert setup.balances()[setup.uah] == "90.00"
    assert differences(setup) == {today: "130.00"}
    check(setup, "90", today)
    assert differences(setup) == {today: "130.00"}


def test_foreign_and_credit_accounts(setup: Setup) -> None:
    check(setup, "10", account=setup.usd)
    check(setup, "-500", account=setup.credit)
    assert setup.balances()[setup.usd] == "10.00"
    assert setup.balances()[setup.credit] == "-500.00"
    rows = setup.client.get("/api/transactions", params={"account_id": setup.usd}).json()["items"]
    assert {p["amount_uah"] for p in rows[0]["postings"]} == {"425.00", "-425.00"}


def test_correction_is_deleted_with_its_check(setup: Setup) -> None:
    check(setup, "100", BEFORE)
    check(setup, "60")
    corrections = setup.client.get("/api/transactions").json()["items"]
    body = {
        "kind": "expense",
        "date": DAY,
        "account_id": setup.uah,
        "lines": [{"category_id": setup.fees, "amount": "1"}],
    }
    url = f"/api/transactions/{corrections[0]['id']}"
    assert setup.client.put(url, json=body).status_code == 400
    assert setup.client.delete(url).status_code == 204
    assert differences(setup) == {BEFORE: "100.00"}

    url = f"/api/accounts/{setup.uah}/balance-checks/{BEFORE}"
    assert setup.client.delete(url).status_code == 204
    assert setup.client.delete(url).status_code == 404
    assert totals(setup)[2] == 0


def test_merging_a_category_keeps_the_check(setup: Setup) -> None:
    check(setup, "-5", category_id=setup.fees)
    url = f"/api/categories/{setup.fees}/merge"
    response = setup.client.post(url, json={"target_id": setup.fruit})
    assert response.status_code == 200, response.text
    spend(setup, "2", BEFORE)
    assert differences(setup) == {DAY: "-3.00"}
    assert totals(setup)[:2] == ("5.00", "0.00")


def test_account_with_only_a_zero_check_can_be_deleted(setup: Setup) -> None:
    check(setup, "0")
    assert setup.client.delete(f"/api/accounts/{setup.uah}").status_code == 204


@pytest.mark.parametrize(
    ("balance", "date", "category", "status"),
    [
        ("1.234", DAY, None, 400),
        ("1", "2999-01-01", None, 400),
        ("1", DAY, 9999, 404),
        ("NaN", DAY, None, 422),
    ],
)
def test_invalid_checks(
    setup: Setup,
    balance: str,
    date: str,
    category: int | None,
    status: int,
) -> None:
    check(setup, balance, date, expected=status, category_id=category)
    assert differences(setup) == {}


def test_report_summary(setup: Setup) -> None:
    for amount, date in (("10", BEFORE), ("20", DAY), ("99", AFTER)):
        spend(setup, amount, date)
    lines = [
        {"category_id": setup.food, "amount": "5", "person_id": setup.child},
        {"category_id": setup.fees, "amount": "50"},
    ]
    setup.post({"kind": "expense", "account_id": setup.uah, "lines": lines})
    lines = [{"category_id": setup.work, "amount": "2"}]
    setup.post({"kind": "income", "account_id": setup.usd, "lines": lines})
    transfer = {"from_account_id": setup.uah, "to_account_id": setup.credit, "amount": "500"}
    setup.post({"kind": "transfer", **transfer})
    check(setup, "1000")

    params = {"date_from": BEFORE, "date_to": DAY}
    report = setup.client.get("/api/reports/summary", params=params).json()
    assert (report["spent"], report["earned"]) == ("85.00", "85.00")
    rows = {(r["category_id"], r["amount"], r["transactions"]) for r in report["categories"]}
    assert rows == {
        (setup.work, "85.00", 1),
        (setup.fees, "50.00", 1),
        (setup.fruit, "30.00", 2),
        (setup.food, "5.00", 1),
    }
    assert report["people"] == [
        {"person_id": None, "spent": "80.00"},
        {"person_id": setup.child, "spent": "5.00"},
    ]


def test_largest_expenses(setup: Setup) -> None:
    client = setup.client
    tag = create(client, "tags", name="Employer")
    client.put(f"/api/tags/{tag}/reimbursed", json={"is_reimbursed": True})
    spend(setup, "10", BEFORE)
    spend(setup, "999", AFTER)
    lines = [
        {"category_id": setup.food, "amount": "20"},
        {"category_id": setup.fees, "amount": "65"},
    ]
    split = {"kind": "expense", "account_id": setup.uah, "lines": lines}
    largest = setup.post(split)["id"]
    setup.post({**split, "tag_ids": [tag]})
    with Session(client.app.state.engine) as session, session.begin():  # type: ignore[attr-defined]
        session.get_one(Account, setup.fruit).tax_kind = TaxKind.SINGLE
    setup.post({**split, "lines": [{"category_id": setup.fruit, "amount": "500"}]})

    check(setup, "-900", DAY, category_id=setup.food)

    params = {"date_from": BEFORE, "date_to": DAY, "limit": "1", "currency": "USD"}
    rows = client.get("/api/reports/largest-expenses", params=params).json()
    assert [(r["transaction_id"], r["amount"], r["category_id"]) for r in rows] == [
        (largest, "2.00", setup.fees)
    ]


def test_report_months(setup: Setup) -> None:
    spend(setup, "10", "2025-11-30")
    spend(setup, "20", "2025-12-01")
    spend(setup, "30", "2026-01-31")
    lines = [{"category_id": setup.fees, "amount": "7"}]
    body = {"kind": "expense", "account_id": setup.uah, "lines": lines, "date": "2026-01-01"}
    setup.post(body)

    def months(**params: Any) -> list[tuple[str, str]]:
        params = {"last": DAY, **params}
        rows = setup.client.get("/api/reports/months", params=params).json()
        return [(row["month"], row["spent"]) for row in rows]

    assert months(months=2) == [("2025-12-01", "20.00"), ("2026-01-01", "37.00")]
    assert months(months=1, category_id=setup.food) == [("2026-01-01", "30.00")]
    assert len(months()) == 12
    assert months(last="2026-03-05", months=2) == [("2026-02-01", "0.00"), ("2026-03-01", "0.00")]


def test_account_months(setup: Setup) -> None:
    spend(setup, "10", "2025-11-30")
    spend(setup, "20", "2026-01-31")
    lines = [{"category_id": setup.work, "amount": "50"}]
    setup.post({"kind": "income", "account_id": setup.uah, "lines": lines, "date": "2026-01-01"})
    check = {"balance": "15"}
    checked = setup.client.put(f"/api/accounts/{setup.uah}/balance-checks/2026-02-10", json=check)
    assert checked.is_success, checked.text

    path = f"/api/reports/accounts/{setup.uah}/months"
    rows = setup.client.get(path, params={"last": "2026-02-01", "months": 3}).json()

    names = ("opening", "received", "sent", "corrections", "closing")
    assert [(row["month"], *(row[name] for name in names)) for row in rows] == [
        ("2025-12-01", "-10.00", "0.00", "0.00", "0.00", "-10.00"),
        ("2026-01-01", "-10.00", "50.00", "-20.00", "0.00", "20.00"),
        ("2026-02-01", "20.00", "0.00", "0.00", "-5.00", "15.00"),
    ]
    assert len(setup.client.get(path, params={"last": DAY}).json()) == 12
    category = f"/api/reports/accounts/{setup.food}/months"
    assert setup.client.get(category, params={"last": DAY}).status_code == 404


def test_reimbursed_expenses(setup: Setup) -> None:
    client = setup.client
    tag = create(client, "tags", name="Employer")
    lines = [{"category_id": setup.fees, "amount": "7"}]
    body = {"kind": "expense", "account_id": setup.uah, "lines": lines, "tag_ids": [tag]}
    setup.post(body)
    spend(setup, "10", DAY)

    def spent(**params: Any) -> list[str]:
        period = {"date_from": DAY, "date_to": DAY, **params}
        summary = client.get("/api/reports/summary", params=period).json()
        listed = client.get("/api/transactions", params=period).json()
        months = client.get("/api/reports/months", params={"last": DAY, **params}).json()
        return [summary["spent"], listed["spent"], months[-1]["spent"]]

    # An ordinary tag changes nothing.
    assert spent(reimbursed=False) == ["17.00"] * 3
    response = client.put(f"/api/tags/{tag}/reimbursed", json={"is_reimbursed": True})
    assert response.json() == {"id": tag, "name": "Employer", "is_reimbursed": True}
    assert spent(reimbursed=False) == ["10.00"] * 3
    assert spent() == ["17.00"] * 3
    assert client.put("/api/tags/99/reimbursed", json={"is_reimbursed": True}).status_code == 404


def test_taxes(setup: Setup) -> None:
    client = setup.client
    assert client.get("/api/taxes/2026").json()["quarters"] == []
    client.patch(f"/api/accounts/{setup.usd}", json={"is_business": True})
    lines = [{"category_id": setup.work, "amount": "1000"}]
    setup.post({"kind": "income", "account_id": setup.usd, "lines": lines})
    first = client.get("/api/taxes/2026").json()["quarters"][0]
    assert first["income_uah"] == "42500.00"
    assert first["incomes"][0]["amount"] == "1000.00"
    assert [d["accrued_uah"] for d in first["dues"]] == ["2125.00", "425.00", "5707.02"]

    assert client.put("/api/taxes/settled", json={"until": "2026-03-31"}).status_code == 204
    year = client.get("/api/taxes/2026").json()
    assert year["settled_until"] == "2026-03-31"
    assert {d["remaining_uah"] for d in year["quarters"][0]["dues"]} == {"0.00"}
    assert client.put("/api/taxes/settled", json={"until": "2026-03-30"}).status_code == 400
    assert client.get("/api/taxes/2020").status_code == 400


def test_cash_flow(setup: Setup) -> None:
    client = setup.client
    broker = create(
        client, "accounts", type="asset", currency="UAH", name="Broker", purpose="investment"
    )
    loan = create(client, "accounts", type="liability", currency="UAH", name="Loan")
    client.patch(f"/api/accounts/{loan}", json={"purpose": "debt"})
    tag = create(client, "tags", name="Employer")
    client.put(f"/api/tags/{tag}/reimbursed", json={"is_reimbursed": True})
    check(setup, "1000", BEFORE)

    def expense(amount: str, **extra: Any) -> None:
        lines = [{"category_id": setup.food, "amount": amount}]
        setup.post({"kind": "expense", "account_id": setup.uah, "lines": lines, **extra})

    def transfer(target: int, amount: str) -> None:
        accounts = {"from_account_id": setup.uah, "to_account_id": target}
        setup.post({"kind": "transfer", **accounts, "amount": amount})

    lines = [{"category_id": setup.work, "amount": "10"}]
    setup.post({"kind": "income", "account_id": setup.usd, "lines": lines})
    expense("85")
    expense("42.50", tag_ids=[tag])
    transfer(broker, "200")
    transfer(loan, "100")
    transfer(setup.credit, "50")

    params = {"date_from": DAY, "date_to": DAY}
    assert client.get("/api/reports/cash-flow", params=params).json() == {
        "opening": "1000.00",
        "earned": "425.00",
        "spent": "85.00",
        "reimbursed": "42.50",
        "invested": "200.00",
        "debts": "100.00",
        "other": "0.00",
        "closing": "997.50",
    }
    # A correction is neither spending nor income.
    check(setup, "600", DAY)
    flow = client.get("/api/reports/cash-flow", params=params).json()
    assert (flow["spent"], flow["other"], flow["closing"]) == ("85.00", "77.50", "1075.00")


def test_reports_in_dollars(setup: Setup) -> None:
    client = setup.client
    with Session(client.app.state.engine) as session, session.begin():  # type: ignore[attr-defined]
        session.add(FxRate(currency="USD", date=dt.date(2026, 1, 10), rate=Decimal("40")))
    # The same day costs are converted at the rate of that day.
    spend(setup, "400", BEFORE)
    spend(setup, "425", DAY)
    period = {"date_from": BEFORE, "date_to": DAY, "currency": "USD"}
    summary = client.get("/api/reports/summary", params=period).json()
    assert (summary["spent"], summary["categories"][0]["amount"]) == ("20.00", "20.00")
    listed = client.get("/api/transactions", params=period).json()
    assert (listed["currency"], listed["spent"]) == ("USD", "20.00")
    months = client.get("/api/reports/months", params={"last": DAY, "currency": "USD"}).json()
    assert months[-1]["spent"] == "20.00"
    card = next(a for a in client.get("/api/accounts").json() if a["id"] == setup.uah)
    assert (card["balance_uah"], card["balance_usd"]) == ("-825.00", "-19.41")
