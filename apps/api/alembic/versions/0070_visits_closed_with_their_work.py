"""The dates a closed work cancelled, so that « Rouvrir » takes them back (ADR-103).

Revision ID: 0070
Revises: 0069
Create Date: 2026-12-28 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0070"
down_revision: str | Sequence[str] | None = "0069"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "crm_visits",
        sa.Column("closed_by_work", sa.Boolean(), server_default="false", nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("crm_visits", "closed_by_work")
