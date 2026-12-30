"""verify 2027 rates

Minimum wage: article 7 of the State Budget Act for 2027, No. 5119-IX of 10 December 2026.
Single tax and income limit: articles 291 and 293 of the Tax Code, which have no end date.
Military levy: paragraph 16-1 of subsection 10 of the transitional provisions of the Tax Code, in
force until the end of the year in which martial law ends.

Revision ID: 0016
Revises: 0015
"""

from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute("UPDATE tax_rules SET verified = 1 WHERE valid_from = '2027-01-01'")


def downgrade() -> None:
    op.execute("UPDATE tax_rules SET verified = 0 WHERE valid_from = '2027-01-01'")
