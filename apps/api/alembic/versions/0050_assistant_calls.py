"""The live conversations with the assistant: whose each one is (ADR-073)

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-23 09:04:46.378789

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0050"
down_revision: str | Sequence[str] | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "assistant_calls",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=True),
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column("number", sa.Text(), nullable=False),
        sa.Column("page", sa.Text(), nullable=True),
        sa.Column(
            "last_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("turn", sa.Integer(), server_default="0", nullable=False),
        sa.Column("heard", sa.Text(), nullable=True),
        sa.Column("replies", sa.Integer(), server_default="0", nullable=False),
        sa.Column("answer_id", sa.UUID(), nullable=True),
        sa.Column("problem", sa.Text(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["assistant_conversations.id"],
            name=op.f("fk_assistant_calls_conversation_id_assistant_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_assistant_calls_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["user_sessions.id"],
            name=op.f("fk_assistant_calls_session_id_user_sessions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_assistant_calls_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assistant_calls")),
        sa.UniqueConstraint("number", name=op.f("uq_assistant_calls_number")),
    )
    op.create_index(
        op.f("ix_assistant_calls_conversation_id"),
        "assistant_calls",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(op.f("ix_assistant_calls_org_id"), "assistant_calls", ["org_id"], unique=False)
    op.create_index(
        op.f("ix_assistant_calls_session_id"), "assistant_calls", ["session_id"], unique=False
    )
    op.create_index(
        op.f("ix_assistant_calls_user_id"), "assistant_calls", ["user_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_assistant_calls_user_id"), table_name="assistant_calls")
    op.drop_index(op.f("ix_assistant_calls_session_id"), table_name="assistant_calls")
    op.drop_index(op.f("ix_assistant_calls_org_id"), table_name="assistant_calls")
    op.drop_index(op.f("ix_assistant_calls_conversation_id"), table_name="assistant_calls")
    op.drop_table("assistant_calls")
