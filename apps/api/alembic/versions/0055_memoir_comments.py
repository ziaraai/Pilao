"""Comments on the memoir: a passage changed as the company says (ADR-078).

Revision ID: 0055
Revises: 0054
Create Date: 2026-12-24 06:49:42.007121

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0055"
down_revision: str | Sequence[str] | None = "0054"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "memoir_comments",
        sa.Column("bid_id", sa.UUID(), nullable=False),
        sa.Column("section_id", sa.UUID(), nullable=True),
        sa.Column("chapter", sa.Text(), nullable=False),
        sa.Column("passage", sa.Text(), nullable=True),
        sa.Column("place", sa.Integer(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column(
            "change", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True
        ),
        sa.Column("undone", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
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
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.CheckConstraint(
            "outcome is null or outcome in ('changed','unchanged')",
            name=op.f("ck_memoir_comments_outcome"),
        ),
        sa.CheckConstraint(
            "status in ('working','done','error')", name=op.f("ck_memoir_comments_status")
        ),
        sa.ForeignKeyConstraint(
            ["bid_id"], ["bids.id"], name=op.f("fk_memoir_comments_bid_id_bids"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_memoir_comments_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_memoir_comments_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["section_id"],
            ["memoir_sections.id"],
            name=op.f("fk_memoir_comments_section_id_memoir_sections"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_memoir_comments")),
    )
    op.create_index(
        "ix_memoir_comments_bid_id_created_at",
        "memoir_comments",
        ["bid_id", "created_at"],
        unique=False,
    )
    op.create_index(op.f("ix_memoir_comments_org_id"), "memoir_comments", ["org_id"], unique=False)
    op.create_index(
        op.f("ix_memoir_comments_section_id"), "memoir_comments", ["section_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_memoir_comments_section_id"), table_name="memoir_comments")
    op.drop_index(op.f("ix_memoir_comments_org_id"), table_name="memoir_comments")
    op.drop_index("ix_memoir_comments_bid_id_created_at", table_name="memoir_comments")
    op.drop_table("memoir_comments")
