from typing import Any

import pytest

from tests.test_api import DAY, Setup, create
from tests.test_api import setup as setup
from tests.test_mcp import Assistant


@pytest.fixture
def assistant(setup: Setup) -> Assistant:
    body = {"name": "Laptop", "can_draft": True}
    return Assistant(setup.client, setup.client.post("/api/access-tokens", json=body).json()["key"])


def expense(setup: Setup, amount: str = "95", date: str = DAY, **extra: Any) -> dict[str, Any]:
    operation = {
        "kind": "expense",
        "date": date,
        "account_id": setup.uah,
        "lines": [{"category_id": setup.food, "amount": amount}],
    }
    return {"operation": operation, **extra}


def propose(assistant: Assistant, *items: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = assistant.call("propose_drafts", items=list(items))["result"]
    return result


def pending(setup: Setup) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = setup.client.get("/api/drafts").json()
    return result


def test_a_draft_counts_only_after_confirmation(setup: Setup, assistant: Assistant) -> None:
    [result] = propose(assistant, expense(setup, counterparty="  New   shop ", question="Food?"))
    assert result["status"] == "proposed"

    [draft] = pending(setup)
    assert (draft["author"], draft["counterparty"], draft["question"]) == (
        "Laptop",
        "New shop",
        "Food?",
    )
    assert [p["amount"] for p in draft["postings"]] == ["-95.00", "95.00"]
    assert setup.balances()[setup.uah] == "0.00"
    assert setup.client.get("/api/transactions").json()["total"] == 0
    assert setup.client.get("/api/counterparties").json() == []
    [seen] = assistant.call("list_drafts")["result"]
    assert (seen["counterparty"], seen["postings"][1]["account"]) == ("New shop", "Food")

    assert setup.client.post("/api/drafts/confirm", json={"ids": [draft["id"]]}).status_code == 204
    assert setup.balances()[setup.uah] == "-95.00"
    [shop] = setup.client.get("/api/counterparties").json()
    [recorded] = setup.client.get("/api/transactions").json()["items"]
    assert (recorded["source"], recorded["counterparty_id"]) == ("assistant", shop["id"])
    assert pending(setup) == []
    again = setup.client.post("/api/drafts/confirm", json={"ids": [draft["id"]]})
    assert again.status_code == 404


def test_the_owner_can_edit_or_delete(setup: Setup, assistant: Assistant) -> None:
    first, second = propose(assistant, expense(setup), expense(setup, "20"))
    body = {**expense(setup, "90")["operation"], "note": "edited"}
    edited = setup.client.post(f"/api/drafts/{first['draft_id']}/confirm", json=body)
    assert edited.json()["note"] == "edited"
    assert setup.client.delete(f"/api/drafts/{second['draft_id']}").status_code == 204
    assert setup.balances()[setup.uah] == "-90.00"
    assert pending(setup) == []


def test_a_correction_replaces_what_is_recorded(setup: Setup, assistant: Assistant) -> None:
    shop = create(setup.client, "counterparties", name="Shop")
    old = setup.post({**expense(setup, "100")["operation"], "counterparty_id": shop, "note": "n"})
    change = expense(setup, "120", transaction_id=old["id"])
    # The shop owed something and deducted it.
    change["operation"]["lines"].append({"category_id": setup.food, "amount": "-30"})
    [result] = propose(assistant, change)
    assert (result["status"], result["similar_transactions"]) == ("proposed", [])
    assert "already changes" in propose(assistant, change)[0]["error"]

    [draft] = pending(setup)
    assert draft["replaces"]["id"] == old["id"]
    assert (draft["counterparty_id"], draft["note"]) == (shop, "n")
    assert setup.balances()[setup.uah] == "-100.00"
    setup.client.post("/api/drafts/confirm", json={"ids": [draft["id"]]})
    [recorded] = setup.client.get("/api/transactions").json()["items"]
    assert (recorded["id"], recorded["source"], recorded["note"]) == (old["id"], "manual", "n")
    assert [p["amount"] for p in recorded["postings"]] == ["-90.00", "120.00", "-30.00"]
    assert setup.balances()[setup.uah] == "-90.00"


def test_what_cannot_be_corrected(setup: Setup, assistant: Assistant) -> None:
    check = {"balance": "50", "category_id": None}
    setup.client.put(f"/api/accounts/{setup.uah}/balance-checks/{DAY}", json=check)
    listed = setup.client.get("/api/transactions").json()["items"]
    correction = next(t for t in listed if t["source"] == "balance-check")
    old = setup.post(expense(setup)["operation"])
    refused = propose(
        assistant,
        expense(setup, transaction_id=correction["id"]),
        expense(setup, transaction_id=9999),
        expense(setup, "-5", transaction_id=old["id"]),
    )
    assert [r["status"] for r in refused] == ["refused"] * 3
    # A correction goes away together with its transaction.
    propose(assistant, expense(setup, "5", transaction_id=old["id"]))
    assert len(pending(setup)) == 1
    assert setup.client.delete(f"/api/transactions/{old['id']}").status_code == 204
    assert pending(setup) == []


def test_the_same_bank_record_is_not_added_twice(setup: Setup, assistant: Assistant) -> None:
    item = expense(setup, external_id="A1")
    assert [r["status"] for r in propose(assistant, item, item)] == ["proposed", "skipped"]
    [draft] = pending(setup)
    setup.client.post("/api/drafts/confirm", json={"ids": [draft["id"]]})
    assert propose(assistant, item)[0]["status"] == "skipped"
    # Another bank may use the same ID.
    other = expense(setup, external_id="A1")
    other["operation"]["account_id"] = setup.credit
    assert propose(assistant, other)[0]["status"] == "proposed"


def test_similar_records_are_pointed_out(setup: Setup, assistant: Assistant) -> None:
    transfer = {"kind": "transfer", "from_account_id": setup.uah, "to_account_id": setup.credit}
    recorded = setup.post({**transfer, "amount": "500"})
    # The other side of the transfer, as the second bank shows it.
    incoming = {
        "kind": "income",
        "date": "2026-01-17",
        "account_id": setup.credit,
        "lines": [{"category_id": setup.work, "amount": "500"}],
    }
    late = {**incoming, "date": "2026-01-25"}
    results = propose(assistant, {"operation": incoming}, {"operation": late})
    assert [r["similar_transactions"] for r in results] == [[recorded["id"]], []]
    similar = {d["date"]: [s["id"] for s in d["similar"]] for d in pending(setup)}
    assert similar == {"2026-01-17": [recorded["id"]], "2026-01-25": []}


def test_a_wrong_item_does_not_stop_the_others(setup: Setup, assistant: Assistant) -> None:
    wrong = expense(setup)
    wrong["operation"]["lines"][0]["category_id"] = setup.work
    refused, accepted = propose(assistant, wrong, expense(setup))
    assert (refused["status"], accepted["status"]) == ("refused", "proposed")
    assert "Work" in refused["error"]
    assert len(pending(setup)) == 1


def test_a_draft_that_no_longer_fits(setup: Setup, assistant: Assistant) -> None:
    guest = create(setup.client, "people", name="Guest")
    item = expense(setup)
    item["operation"]["lines"][0]["person_id"] = guest
    propose(assistant, expense(setup, "10"), item)
    assert setup.client.delete(f"/api/people/{guest}").status_code == 204
    drafts = pending(setup)
    assert sorted(bool(d["problem"]) for d in drafts) == [False, True]
    body = {"ids": [d["id"] for d in drafts]}
    refused = setup.client.post("/api/drafts/confirm", json=body)
    assert refused.status_code == 400
    assert "Nothing was recorded" in refused.json()["detail"]
    assert setup.balances()[setup.uah] == "0.00"
    assert len(pending(setup)) == 2


def test_the_assistant_can_withdraw_only_drafts(setup: Setup, assistant: Assistant) -> None:
    recorded = setup.post(expense(setup)["operation"])
    [draft] = propose(assistant, expense(setup, "20"))
    assistant.call("withdraw_drafts", draft_ids=[draft["draft_id"]])
    assert pending(setup) == []
    assert "does not exist" in assistant.error("withdraw_drafts", draft_ids=[recorded["id"]])
    assert setup.balances()[setup.uah] == "-95.00"


def test_a_key_needs_permission_for_drafts(setup: Setup) -> None:
    created = setup.client.post("/api/access-tokens", json={"name": "Reader"}).json()
    assert created["can_draft"] is False
    reader = Assistant(setup.client, created["key"])
    assert "only read" in reader.error("propose_drafts", items=[expense(setup)])
    assert "only read" in reader.error("withdraw_drafts", draft_ids=[1])

    rights = f"/api/access-tokens/{created['id']}/rights"
    assert setup.client.put(rights, json={"can_draft": True}).json()["can_draft"] is True
    assert propose(reader, expense(setup))[0]["status"] == "proposed"
    setup.client.put(rights, json={"can_draft": False})
    assert "only read" in reader.error("propose_drafts", items=[expense(setup)])


def test_trades_are_proposed_too(setup: Setup, assistant: Assistant) -> None:
    body = {"type": "asset", "currency": "UAH", "name": "Broker", "holds_securities": True}
    broker = create(setup.client, "accounts", **body)

    def trade(kind: str, date: str, quantity: str = "0", **extra: Any) -> dict[str, Any]:
        operation = {
            "kind": kind,
            "date": date,
            "account_id": broker,
            "security": "Some  fund",
            "quantity": quantity,
            "amount": "100",
        }
        return {"operation": operation, **extra}

    results = propose(
        assistant,
        trade("sell", "2026-02-02", "2"),
        trade("buy", "2026-02-01", "2", external_id="1"),
        trade("buy", "2026-02-01", "2", external_id="1"),
        trade("buy", "2026-02-01"),
        trade("dividend", "2026-02-01", counterparty="Shop"),
        trade("dividend", "2026-02-01", transaction_id=1),
    )
    statuses = [row["status"] for row in results]
    assert statuses == ["proposed", "proposed", "skipped", "refused", "refused", "refused"]
    drafts = pending(setup)
    assert [(d["trade"]["security"], d["postings"]) for d in drafts] == [("Some fund", [])] * 2
    assert setup.client.get("/api/investments").json()["positions"] == []

    # The purchase comes first, whatever the order they were proposed in.
    ids = [results[0]["draft_id"], results[1]["draft_id"]]
    assert setup.client.post("/api/drafts/confirm", json={"ids": ids}).status_code == 204
    events = setup.client.get("/api/investments/events").json()
    assert [(row["kind"], row["amount"]) for row in events] == [
        ("sell", "100.00"),
        ("buy", "-100.00"),
    ]
    again, similar = propose(
        assistant,
        trade("buy", "2026-02-01", "2", external_id="1"),
        trade("buy", "2026-02-03", "2"),
    )
    assert again["status"] == "skipped"
    assert similar["similar_security_events"] == [events[1]["id"]]
    [draft] = pending(setup)
    assert len(draft["similar_trades"]) == 1
    [seen] = assistant.call("list_drafts")["result"]
    assert seen["trade"]["kind"] == "buy"
    edited = {**trade("buy", "2026-02-04", "3")["operation"], "amount": "150"}
    confirmed = setup.client.post(f"/api/drafts/{draft['id']}/confirm", json=edited)
    assert confirmed.json()["amount"] == "-150.00"
