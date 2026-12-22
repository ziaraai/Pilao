"""The comments of a company on its analysis (ADR-068)

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-22 23:20:06.268162

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0048"
down_revision: str | Sequence[str] | None = "0047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "analysis_comments",
        sa.Column("bid_id", sa.UUID(), nullable=False),
        sa.Column("dce_analysis_id", sa.UUID(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("point", sa.Text(), nullable=False),
        sa.Column("item", sa.Text(), nullable=True),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("verdict", sa.Text(), nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column(
            "source", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True
        ),
        sa.Column("set_aside", sa.Boolean(), nullable=False),
        sa.Column("wider", sa.Boolean(), nullable=False),
        sa.Column(
            "proposed", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "change", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True
        ),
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
            "status in ('reading','done','error')", name=op.f("ck_analysis_comments_status")
        ),
        sa.CheckConstraint(
            "verdict in ('fixed','company','kept','answered','noted')",
            name=op.f("ck_analysis_comments_verdict"),
        ),
        sa.ForeignKeyConstraint(
            ["bid_id"],
            ["bids.id"],
            name=op.f("fk_analysis_comments_bid_id_bids"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_analysis_comments_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["dce_analysis_id"],
            ["dce_analyses.id"],
            name=op.f("fk_analysis_comments_dce_analysis_id_dce_analyses"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_analysis_comments_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analysis_comments")),
    )
    op.create_index(
        "ix_analysis_comments_bid_id_created_at",
        "analysis_comments",
        ["bid_id", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_analysis_comments_org_id"), "analysis_comments", ["org_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_analysis_comments_org_id"), table_name="analysis_comments")
    op.drop_index("ix_analysis_comments_bid_id_created_at", table_name="analysis_comments")
    op.drop_table("analysis_comments")
