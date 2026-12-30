"""add market values

Revision ID: 0015
Revises: 0014
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "market_values",
        sa.Column("series", sa.String(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("value", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("series", "date", name=op.f("pk_market_values")),
    )
    with op.batch_alter_table("tax_rules", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("interest_tax_rate", sa.String(), server_default="0.23", nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table("tax_rules", schema=None) as batch_op:
        batch_op.drop_column("interest_tax_rate")

    op.drop_table("market_values")
