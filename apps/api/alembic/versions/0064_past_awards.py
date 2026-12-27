"""« Qui a gagné avant »: what the public lists said of a buyer's contracts (ADR-096).

Revision ID: 0064
Revises: 0063
Create Date: 2026-12-27 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0064"
down_revision: str | Sequence[str] | None = "0063"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
NOW = sa.text("now()")


def _create(table: str, owner: str, owners: str, *more: sa.schema.SchemaItem) -> None:
    op.create_table(
        table,
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column(owner, UUID, nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("asked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("question", postgresql.JSONB(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        *more,
        sa.CheckConstraint(
            "status in ('searching','ready','error')", name=op.f(f"ck_{table}_status")
        ),
        sa.ForeignKeyConstraint(
            [owner], [f"{owners}.id"], name=op.f(f"fk_{table}_{owner}_{owners}"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint(owner, name=f"uq_{table}_{owner}"),
    )


def upgrade() -> None:
    """Upgrade schema."""
    _create("tender_past_awards", "tender_id", "tenders")
    _create(
        "bid_past_awards",
        "bid_id",
        "bids",
        sa.Column("org_id", UUID, nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_bid_past_awards_org_id_organizations"),
            ondelete="CASCADE",
        ),
    )
    op.create_index(op.f("ix_bid_past_awards_org_id"), "bid_past_awards", ["org_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("bid_past_awards")
    op.drop_table("tender_past_awards")
