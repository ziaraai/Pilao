"""A colleague may work without seeing the company's prices (ADR-066)

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-22 19:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0046"
down_revision: str | Sequence[str] | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Every account, existing or new, sees the prices until an administrator says otherwise.
    op.add_column(
        "users",
        sa.Column("sees_prices", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    op.drop_column("users", "sees_prices")
