"""record trades by hand

Money moved to a broker and back was kept twice: as a transfer and as a line of the statement.
Only the transfer stays.

Revision ID: 0013
Revises: 0012
"""

from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | None = None
depends_on: str | None = None

EQUITY_NAME = "Balance corrections"


def upgrade() -> None:
    with op.batch_alter_table("accounts", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("holds_securities", sa.Boolean(), server_default="0", nullable=False)
        )
    op.execute(
        "UPDATE accounts SET holds_securities = 1"
        " WHERE id IN (SELECT account_id FROM security_events)"
    )
    _keep_only_transfers(op.get_bind())
    with op.batch_alter_table("security_events", schema=None) as batch_op:
        batch_op.alter_column("security_id", existing_type=sa.INTEGER(), nullable=False)
        batch_op.alter_column("external_id", existing_type=sa.VARCHAR(), nullable=True)


def _keep_only_transfers(connection: sa.Connection) -> None:
    moves = connection.execute(
        sa.text(
            "SELECT id, user_id, account_id, date(time) AS day, amount FROM security_events"
            " WHERE kind IN ('deposit', 'payout') ORDER BY time, id"
        )
    ).all()
    matched: set[int] = set()
    for move in moves:
        known = connection.execute(
            sa.text(
                "SELECT p.id FROM postings p JOIN transactions t ON t.id = p.transaction_id"
                " WHERE p.account_id = :account AND p.amount = :amount AND t.date = :day"
            ),
            {"account": move.account_id, "amount": move.amount, "day": move.day},
        ).scalars()
        posting = next((row for row in known if row not in matched), None)
        if posting is not None:
            matched.add(posting)
        else:
            matched.add(_add_transfer(connection, move))
    op.execute("DELETE FROM security_events WHERE kind IN ('deposit', 'payout')")


def _add_transfer(connection: sa.Connection, move: sa.Row[Any]) -> int:
    """The other side is not known, so it is the same as for a balance correction."""
    find_equity = sa.text(
        "SELECT id FROM accounts WHERE user_id = :user AND type = 'equity' AND name = :name"
    )
    owner = {"user": move.user_id, "name": EQUITY_NAME}
    equity = connection.execute(find_equity, owner).scalar()
    if equity is None:
        connection.execute(
            sa.text(
                "INSERT INTO accounts (user_id, type, name, is_business)"
                " VALUES (:user, 'equity', :name, 0)"
            ),
            owner,
        )
        equity = connection.execute(find_equity, owner).scalar_one()
    transaction = connection.execute(
        sa.text(
            "INSERT INTO transactions (user_id, date, note, source)"
            " VALUES (:user, :day, '', 'import:broker') RETURNING id"
        ),
        {"user": move.user_id, "day": move.day},
    ).scalar_one()
    insert = sa.text(
        "INSERT INTO postings (transaction_id, account_id, amount, currency, base_amount)"
        " VALUES (:transaction, :account, :amount, 'UAH', :amount) RETURNING id"
    )
    connection.execute(
        insert, {"transaction": transaction, "account": equity, "amount": -move.amount}
    ).scalar_one()
    posting: int = connection.execute(
        insert, {"transaction": transaction, "account": move.account_id, "amount": move.amount}
    ).scalar_one()
    return posting


def downgrade() -> None:
    raise NotImplementedError("The lines of the statement are gone. Restore a backup instead")
