"""add balance checks

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "balance_checks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=True),
        sa.Column("last_transaction_id", sa.Integer(), nullable=False),
        sa.Column("correction_id", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "typeof(amount) = 'integer'", name=op.f("ck_balance_checks_amount_is_integer")
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_balance_checks_account_id_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["category_id"], ["accounts.id"], name=op.f("fk_balance_checks_category_id_accounts")
        ),
        sa.ForeignKeyConstraint(
            ["correction_id"],
            ["transactions.id"],
            name=op.f("fk_balance_checks_correction_id_transactions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_balance_checks")),
        sa.UniqueConstraint("account_id", "date", name=op.f("uq_balance_checks_account_id_date")),
        sa.UniqueConstraint("correction_id", name=op.f("uq_balance_checks_correction_id")),
    )


def downgrade() -> None:
    op.drop_table("balance_checks")
