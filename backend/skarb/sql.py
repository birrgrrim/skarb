"""Read-only SQL over the books, for questions the reports do not answer."""

import sqlite3
import time
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from skarb.database import casefold
from skarb.errors import DomainError

MAX_ROWS = 500
TIMEOUT = 5.0
# Longest text or blob a query may build, in bytes.
MAX_VALUE = 1_000_000
# Everything else, such as password hashes, is out of reach.
TABLES = frozenset(
    {
        "accounts",
        "balance_checks",
        "counterparties",
        "fx_rates",
        "loan_terms",
        "market_values",
        "people",
        "postings",
        "securities",
        "security_events",
        "security_prices",
        "tags",
        "tax_rules",
        "transaction_tags",
        "transactions",
    }
)
ALLOWED_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}

NOTES = """\
Double-entry books in SQLite.
- Each transaction has postings, and their base_amount sums to zero.
- postings.amount is an integer in minor units of postings.currency: divide by 100, except JPY.
  postings.base_amount is the value in UAH kopiykas on the transaction date.
- A positive posting is a debit. In 'expense' accounts spending is positive. In 'income' accounts
  earnings are negative. In 'asset' and 'liability' accounts money in is positive, a debt negative.
- accounts holds both money accounts (asset, liability) and categories (income, expense).
  Categories have two levels through parent_id. 'equity' accounts hold balance corrections.
- Transfers between own accounts have no expense or income posting, apart from a fee.
- postings.person_id is whom the spending was for. accounts.holder_id is who holds the account.
- Transactions with a tag that has is_reimbursed = 1 are paid back by someone else. The reports
  leave them out by default.
- security_events.amount is the change of cash at the broker in minor units: a purchase is negative.
  Purchases are not in postings: there, an account with holds_securities = 1 only shows the money
  put in and taken out.
- loan_terms has the monthly payment in minor units and rates in percent a year, for debt accounts.
- market_values: series inflation is the change over a month in percent, dated by its first day;
  key_rate has only the days of a change; deposit is percent a year; gold is UAH per troy ounce.
- market_values.value, fx_rates.rate, security_events.quantity, security_prices.price and the rates
  in tax_rules are decimals stored as text.
- Dates are text, YYYY-MM-DD. For case-insensitive search use casefold(), since lower() handles
  only ASCII.
"""


@dataclass(frozen=True)
class QueryResult:
    columns: list[str]
    rows: Sequence[Sequence[str | int | float | None]]
    truncated: bool


def describe_schema(database_path: Path) -> str:
    with closing(_connect(database_path)) as connection:
        tables = connection.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'table' ORDER BY name"
        ).fetchall()
    return NOTES + "\n" + "\n\n".join(sql for name, sql in tables if name in TABLES)


def run_query(database_path: Path, query: str, *, timeout: float = TIMEOUT) -> QueryResult:
    with closing(_connect(database_path)) as connection:
        # A query cannot be limited to the books of one user, so it must not see several.
        if connection.execute("SELECT count(*) FROM users").fetchone()[0] > 1:
            raise DomainError("SQL is not available when there are several users")
        connection.set_authorizer(_authorize)
        connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE)
        deadline = time.monotonic() + timeout
        connection.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
        try:
            cursor = connection.execute(query)
            rows = cursor.fetchmany(MAX_ROWS + 1)
        except (sqlite3.Error, sqlite3.Warning) as error:
            if time.monotonic() > deadline:
                raise DomainError(f"The query took longer than {timeout:g} s") from error
            raise DomainError(f"SQL error: {error}") from error
        if cursor.description is None:
            raise DomainError("Only SELECT is allowed")
        return QueryResult(
            columns=[column[0] for column in cursor.description],
            rows=[[_plain(value) for value in row] for row in rows[:MAX_ROWS]],
            truncated=len(rows) > MAX_ROWS,
        )


def _connect(database_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"{database_path.resolve().as_uri()}?mode=ro", uri=True)
    connection.create_function("casefold", 1, casefold, deterministic=True)
    return connection


def _authorize(
    action: int, name: str | None, _column: str | None, _database: str | None, _trigger: str | None
) -> int:
    if action in ALLOWED_ACTIONS or (action == sqlite3.SQLITE_READ and name in TABLES):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _plain(value: str | int | float | bytes | None) -> str | int | float | None:
    return value.hex() if isinstance(value, bytes) else value
