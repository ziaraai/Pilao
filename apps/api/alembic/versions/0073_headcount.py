"""The total headcount, given once, and the lines that are other people (ADR-107).

Revision ID: 0073
Revises: 0072
Create Date: 2026-12-30 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0073"
down_revision: str | Sequence[str] | None = "0072"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("organizations", sa.Column("headcount", sa.Integer(), nullable=True))
    op.add_column(
        "human_resources",
        sa.Column("counted_apart", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("human_resources", "counted_apart")
    op.drop_column("organizations", "headcount")
