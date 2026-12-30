"""add loan terms

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "loan_terms",
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("payment", sa.Integer(), nullable=False),
        sa.Column("payment_day", sa.Integer(), nullable=False),
        sa.Column("rate", sa.String(), nullable=False),
        sa.Column("later_rate", sa.String(), nullable=True),
        sa.Column("later_rate_from", sa.Date(), nullable=True),
        sa.Column("yearly_cost", sa.Integer(), nullable=True),
        sa.Column("yearly_cost_from", sa.Date(), nullable=True),
        sa.CheckConstraint(
            "typeof(payment) = 'integer'", name=op.f("ck_loan_terms_payment_is_integer")
        ),
        sa.CheckConstraint(
            "payment_day BETWEEN 1 AND 28", name=op.f("ck_loan_terms_payment_day_exists")
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_loan_terms_account_id_accounts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("account_id", name=op.f("pk_loan_terms")),
    )


def downgrade() -> None:
    op.drop_table("loan_terms")
