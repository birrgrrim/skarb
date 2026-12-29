import time
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from skarb.config import Settings
from skarb.errors import DomainError
from skarb.mcp_server import DRAFT_TOOLS, TOOLS
from skarb.models import User
from skarb.sql import MAX_ROWS, TABLES, run_query
from tests.test_api import Setup, create
from tests.test_api import setup as setup

HEADERS = {"Accept": "application/json, text/event-stream"}


class Assistant:
    """Speaks MCP over plain HTTP, so that the endpoint is tested as it is served."""

    def __init__(self, client: TestClient, key: str) -> None:
        self.client = client
        self.key = key

    def request(self, method: str, params: dict[str, Any]) -> Any:
        response = self.client.post(
            "/mcp",
            headers={**HEADERS, "Authorization": f"Bearer {self.key}"},
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        )
        assert response.status_code == 200, response.text
        return response.json()["result"]

    def call(self, tool: str, **arguments: Any) -> Any:
        result = self.request("tools/call", {"name": tool, "arguments": arguments})
        assert not result.get("isError"), result
        return result["structuredContent"]

    def error(self, tool: str, **arguments: Any) -> str:
        result = self.request("tools/call", {"name": tool, "arguments": arguments})
        assert result["isError"], result
        text: str = result["content"][0]["text"]
        return text


@pytest.fixture
def assistant(setup: Setup) -> Iterator[Assistant]:
    key = setup.client.post("/api/access-tokens", json={"name": "Laptop"}).json()["key"]
    coffee = create(setup.client, "counterparties", name="Кав'ярня")
    work = create(setup.client, "tags", name="Work pays")
    setup.client.put(f"/api/tags/{work}/reimbursed", json={"is_reimbursed": True})
    for date, category, amount, extra in (
        ("2026-01-10", setup.food, "100", {"counterparty_id": coffee}),
        ("2026-01-15", setup.fruit, "50.25", {}),
        ("2026-02-10", setup.food, "300", {}),
        ("2026-02-11", setup.food, "1000", {"tag_ids": [work]}),
    ):
        line = {"category_id": category, "amount": amount, "person_id": setup.child}
        body = {"kind": "expense", "account_id": setup.uah, "date": date, "lines": [line]}
        setup.post({**body, **extra})
    cookies = setup.client.cookies
    setup.client.cookies = type(cookies)()
    yield Assistant(setup.client, key)
    setup.client.cookies = cookies


def test_only_a_valid_key_opens_it(assistant: Assistant) -> None:
    ping = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": assistant.key}):
        assert assistant.client.post("/mcp", headers=headers, json=ping).status_code == 401
    # The key is for MCP only.
    bearer = {"Authorization": f"Bearer {assistant.key}"}
    assert assistant.client.get("/api/accounts", headers=bearer).status_code == 401


def test_a_revoked_key_stops_working(client: TestClient) -> None:
    created = client.post("/api/access-tokens", json={"name": " My  laptop "}).json()
    assert created["name"] == "My laptop"
    listed = client.get("/api/access-tokens").json()
    assert [row["name"] for row in listed] == ["My laptop"]
    assert "key" not in listed[0]
    Assistant(client, created["key"]).request("tools/list", {})
    assert client.delete(f"/api/access-tokens/{created['id']}").status_code == 204
    headers = {**HEADERS, "Authorization": f"Bearer {created['key']}"}
    assert client.post("/mcp", headers=headers, json={}).status_code == 401
    assert client.delete(f"/api/access-tokens/{created['id']}").status_code == 404


def test_only_draft_tools_write(assistant: Assistant) -> None:
    tools = assistant.request("tools/list", {})["tools"]
    writing = {tool["name"] for tool in tools if not tool["annotations"]["readOnlyHint"]}
    assert writing == {tool.__name__ for tool in DRAFT_TOOLS}
    assert {tool["name"] for tool in tools} - writing == {tool.__name__ for tool in TOOLS}


def test_reports_match_the_api(assistant: Assistant) -> None:
    summary = assistant.call("summarize_period", date_from="2026-01-01", date_to="2026-01-31")
    assert summary["spent_uah"] == "150.25"
    rows = [(row["category"], row["amount_uah"]) for row in summary["categories"]]
    assert rows == [("Food", "100.00"), ("Food / Fruit", "50.25")]
    assert summary["people"] == [{"person": "Child", "spent_uah": "150.25"}]

    change = assistant.call(
        "compare_periods",
        first_from="2026-01-01",
        first_to="2026-01-31",
        second_from="2026-02-01",
        second_to="2026-02-28",
    )
    assert (change["spent_first_uah"], change["spent_second_uah"]) == ("150.25", "300.00")
    rows = [(row["category"], row["change_uah"]) for row in change["changes"]]
    assert rows == [("Food", "200.00"), ("Food / Fruit", "-50.25")]

    months = assistant.call("monthly_totals", last="2026-02-01", months=2, include_reimbursed=True)
    assert [row["spent_uah"] for row in months["result"]] == ["150.25", "1300.00"]


def test_other_tools(assistant: Assistant) -> None:
    accounts = assistant.call("list_accounts")
    assert accounts["net_worth_uah"] == "-1450.25"
    assert len(accounts["accounts"]) == 4

    found = assistant.call("find_transactions", text="КАВ'ЯРНЯ")  # noqa: RUF001
    assert (found["total"], found["spent_uah"]) == (1, "100.00")
    assert found["transactions"][0]["counterparty"] == "Кав'ярня"
    assert {p["account"] for p in found["transactions"][0]["postings"]} == {"Food", "Card"}

    assert [p["name"] for p in assistant.call("list_directory")["people"]] == ["Child"]
    assert assistant.call("tax_report", year=2026)["year"] == 2026
    assert "transactions" in assistant.call("describe_schema")["result"]


def test_sql(assistant: Assistant) -> None:
    query = "SELECT sum(base_amount) FROM postings p JOIN accounts a ON a.id = p.account_id "
    result = assistant.call("run_sql", query=query + "WHERE a.type = 'expense'")
    assert result == {"columns": ["sum(base_amount)"], "rows": [[145025]], "truncated": False}
    assert "no such column" in assistant.error("run_sql", query="SELECT missing")


NUMBERS = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT i FROM n"


@pytest.mark.parametrize(
    "query",
    [
        "SELECT password_hash FROM users",
        "SELECT * FROM login_sessions",
        "SELECT token_hash FROM access_tokens",
        "SELECT (SELECT count(*) FROM users)",
        "SELECT sql FROM sqlite_master",
        "DELETE FROM postings",
        "UPDATE accounts SET name = 'x'",
        "CREATE TEMP TABLE x (i)",
        "ATTACH ':memory:' AS other",
        "PRAGMA journal_mode = DELETE",
        "SELECT 1; SELECT 2",
        "SELECT randomblob(10000000)",
        "",
    ],
)
def test_sql_that_is_refused(session: Session, settings: Settings, query: str) -> None:
    with pytest.raises(DomainError):
        run_query(settings.database_path, query)


def test_sql_limits(session: Session, settings: Settings) -> None:
    result = run_query(settings.database_path, NUMBERS)
    assert (len(result.rows), result.truncated) == (MAX_ROWS, True)
    started = time.monotonic()
    with pytest.raises(DomainError, match="longer than"):
        run_query(settings.database_path, NUMBERS + " WHERE i < 0", timeout=0.1)
    assert time.monotonic() - started < 2


def test_sql_needs_a_single_user(session: Session, settings: Settings) -> None:
    session.add_all([User(name="one"), User(name="two")])
    session.commit()
    with pytest.raises(DomainError, match="several users"):
        run_query(settings.database_path, "SELECT 1")


def test_new_tables_are_not_forgotten() -> None:
    """A new table has to be either opened to SQL or listed here as private."""
    from skarb.database import Base

    assert set(Base.metadata.tables) - TABLES == {
        "users",
        "login_sessions",
        "access_tokens",
        "drafts",
    }
