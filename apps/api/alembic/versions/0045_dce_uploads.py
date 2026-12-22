"""A DCE sent in small parts, checked by the worker (ADR-065)

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-22 18:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0045"
down_revision: str | Sequence[str] | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ref(name: str, target: str, ondelete: str) -> sa.Column:  # type: ignore[type-arg]
    table = target.split(".")[0]
    return sa.Column(
        name,
        sa.UUID(),
        sa.ForeignKey(target, ondelete=ondelete, name=op.f(f"fk_dce_uploads_{name}_{table}")),
        nullable=True,
    )


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "dce_uploads",
        _ref("tender_id", "tenders.id", "SET NULL"),
        _ref("bid_id", "bids.id", "CASCADE"),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("auto_analysis", sa.Boolean(), nullable=False),
        sa.Column("files", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("part_bytes", sa.Integer(), nullable=False),
        sa.Column("received", postgresql.ARRAY(sa.Integer()), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        _ref("user_id", "users.id", "SET NULL"),
        _ref("admin_id", "platform_admins.id", "SET NULL"),
        sa.Column("ip", sa.Text(), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        _ref("org_id", "organizations.id", "CASCADE"),
        sa.CheckConstraint(
            "status in ('receiving','checking','error')", name=op.f("ck_dce_uploads_status")
        ),
        sa.CheckConstraint("mode in ('library','new','add')", name=op.f("ck_dce_uploads_mode")),
        sa.CheckConstraint(
            "(mode = 'library') = (org_id is null) and (mode = 'library' or bid_id is not null)",
            name=op.f("ck_dce_uploads_place"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dce_uploads")),
    )
    op.create_index(op.f("ix_dce_uploads_org_id"), "dce_uploads", ["org_id"])
    for column in ("tender_id", "bid_id"):
        op.create_index(
            f"uq_dce_uploads_{column}",
            "dce_uploads",
            [column],
            unique=True,
            postgresql_where=sa.text(f"{column} is not null"),
        )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("dce_uploads")
