"""add taxes

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "tax_rules",
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("minimum_wage", sa.String(), nullable=False),
        sa.Column("single_rate", sa.String(), nullable=False),
        sa.Column("levy_rate", sa.String(), nullable=False),
        sa.Column("social_rate", sa.String(), nullable=False),
        sa.Column("income_limit_wages", sa.Integer(), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("valid_from", name=op.f("pk_tax_rules")),
    )
    with op.batch_alter_table("accounts", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "tax_kind",
                sa.Enum("single", "levy", "social", name="taxkind", native_enum=False),
                nullable=True,
            )
        )

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(sa.Column("taxes_settled_until", sa.Date(), nullable=True))
    # Sources: tax.gov.ua for 2026. The 2027 wage comes from the press, so it is not verified.
    op.execute(
        """INSERT INTO tax_rules (valid_from, minimum_wage, single_rate, levy_rate,
        social_rate, income_limit_wages, verified) VALUES
        ('2026-01-01', '8647', '0.05', '0.01', '0.22', 1167, 1),
        ('2027-01-01', '9546', '0.05', '0.01', '0.22', 1167, 0)"""
    )
    for kind, names in (
        ("single", "'Single tax', 'Єдиний податок'"),
        ("levy", "'Military levy', 'Військовий збір'"),
        ("social", "'Social contribution', 'ЄСВ'"),
    ):
        op.execute(
            f"UPDATE accounts SET tax_kind = '{kind}' "  # noqa: S608
            f"WHERE type = 'expense' AND name IN ({names})"
        )


def downgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_column("taxes_settled_until")

    with op.batch_alter_table("accounts", schema=None) as batch_op:
        batch_op.drop_column("tax_kind")

    op.drop_table("tax_rules")
