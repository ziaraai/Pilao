"""What is settled before a memoir is written, who reads it after, and its look (ADR-108).

Revision ID: 0074
Revises: 0073
Create Date: 2026-12-30 14:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0074"
down_revision: str | Sequence[str] | None = "0073"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    json_type = postgresql.JSONB(astext_type=sa.Text())
    op.add_column("memoirs", sa.Column("preparation", json_type, nullable=True))
    op.add_column(
        "memoirs", sa.Column("review_status", sa.Text(), nullable=False, server_default="none")
    )
    op.add_column("memoirs", sa.Column("review_error", sa.Text(), nullable=True))
    op.add_column("memoirs", sa.Column("review", json_type, nullable=True))
    op.add_column("memoirs", sa.Column("layout", json_type, nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("memoirs", "layout")
    op.drop_column("memoirs", "review")
    op.drop_column("memoirs", "review_error")
    op.drop_column("memoirs", "review_status")
    op.drop_column("memoirs", "preparation")
