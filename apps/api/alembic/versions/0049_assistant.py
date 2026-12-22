"""The assistant: its journal, the drafts it makes (ADR-069)

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-22 23:10:32.401321

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0049"
down_revision: str | Sequence[str] | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "assistant_conversations",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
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
            "channel in ('text','voice')", name=op.f("ck_assistant_conversations_channel")
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_assistant_conversations_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_assistant_conversations_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assistant_conversations")),
    )
    op.create_index(
        op.f("ix_assistant_conversations_org_id"),
        "assistant_conversations",
        ["org_id"],
        unique=False,
    )
    op.create_index(
        "ix_assistant_conversations_updated_at",
        "assistant_conversations",
        ["updated_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assistant_conversations_user_id"),
        "assistant_conversations",
        ["user_id"],
        unique=False,
    )
    op.create_table(
        "assistant_entries",
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("tool", sa.Text(), nullable=True),
        sa.Column("args", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("ok", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("facts", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "cards", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column("open", sa.Text(), nullable=True),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.CheckConstraint(
            "(kind = 'tool') = (tool is not null)", name=op.f("ck_assistant_entries_tool")
        ),
        sa.CheckConstraint(
            "kind in ('user','assistant','tool')", name=op.f("ck_assistant_entries_kind")
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["assistant_conversations.id"],
            name=op.f("fk_assistant_entries_conversation_id_assistant_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_assistant_entries_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assistant_entries")),
    )
    op.create_index(
        "ix_assistant_entries_conversation_id_seq",
        "assistant_entries",
        ["conversation_id", "seq"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assistant_entries_org_id"), "assistant_entries", ["org_id"], unique=False
    )
    op.add_column(
        "crm_invoices",
        sa.Column("by_assistant", sa.Boolean(), server_default="false", nullable=False),
    )
    op.add_column(
        "quotes", sa.Column("by_assistant", sa.Boolean(), server_default="false", nullable=False)
    )


def downgrade() -> None:
    op.drop_column("quotes", "by_assistant")
    op.drop_column("crm_invoices", "by_assistant")
    op.drop_index(op.f("ix_assistant_entries_org_id"), table_name="assistant_entries")
    op.drop_index("ix_assistant_entries_conversation_id_seq", table_name="assistant_entries")
    op.drop_table("assistant_entries")
    op.drop_index(op.f("ix_assistant_conversations_user_id"), table_name="assistant_conversations")
    op.drop_index("ix_assistant_conversations_updated_at", table_name="assistant_conversations")
    op.drop_index(op.f("ix_assistant_conversations_org_id"), table_name="assistant_conversations")
    op.drop_table("assistant_conversations")
