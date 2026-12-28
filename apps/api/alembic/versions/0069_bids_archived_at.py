"""A dossier put aside, and the state that follows the work (ADR-102).

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-28 07:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0069"
down_revision: str | Sequence[str] | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# what says that the company answers: its memoir, a document, its prices, its quote
WORK = (
    "memoirs m where m.bid_id = b.id",
    "generated_documents d where d.bid_id = b.id",
    "price_sheets p where p.bid_id = b.id and p.entries <> '{}'::jsonb",
    "quotes q where q.bid_id = b.id",
    "bid_answers a where a.bid_id = b.id",
)


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("bids", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    # the dossiers already worked on were still « À étudier »: nobody had ever moved them
    started = " or ".join(f"exists (select 1 from {row})" for row in WORK)
    op.execute(
        f"update bids b set status = 'in_progress' where b.status = 'to_review' and ({started})"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("bids", "archived_at")
