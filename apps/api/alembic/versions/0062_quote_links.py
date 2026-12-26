"""A quote accepted by the client from their phone (ADR-093).

Revision ID: 0062
Revises: 0061
Create Date: 2026-12-26 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0062"
down_revision: str | Sequence[str] | None = "0061"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
NOW = sa.text("now()")


def _common() -> list[sa.Column[object]]:
    return [
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column("org_id", UUID, nullable=False),
    ]


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "quote_links",
        *_common(),
        sa.Column("quote_id", UUID, nullable=False),
        sa.Column("file_id", UUID, nullable=True),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("secret", sa.Text(), nullable=False),
        sa.Column("shown", postgresql.JSONB(), nullable=False),
        sa.Column("created_by", UUID, nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("signer_name", sa.Text(), nullable=True),
        sa.Column("signer_role", sa.Text(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("signature", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("ip", sa.Text(), nullable=True),
        sa.Column("browser", sa.Text(), nullable=True),
        sa.Column("pdf_sha256", sa.Text(), nullable=True),
        sa.Column("signed_file_id", UUID, nullable=True),
        sa.Column("told_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("copy_sent_to", sa.Text(), nullable=True),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("answer in ('accepted','refused')", name=op.f("ck_quote_links_answer")),
        sa.CheckConstraint(
            "(answer is null) = (answered_at is null)", name=op.f("ck_quote_links_answered")
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_quote_links_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["quote_id"],
            ["quotes.id"],
            name=op.f("fk_quote_links_quote_id_quotes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["files.id"],
            name=op.f("fk_quote_links_file_id_files"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["signed_file_id"],
            ["files.id"],
            name=op.f("fk_quote_links_signed_file_id_files"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_quote_links_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_links")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_quote_links_token_hash")),
    )
    op.create_index(op.f("ix_quote_links_org_id"), "quote_links", ["org_id"])
    op.create_index(op.f("ix_quote_links_quote_id"), "quote_links", ["quote_id"])
    op.create_table(
        "quote_questions",
        *_common(),
        sa.Column("link_id", UUID, nullable=False),
        sa.Column("quote_id", UUID, nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("reply_to", sa.Text(), nullable=True),
        sa.Column("told_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_quote_questions_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["link_id"],
            ["quote_links.id"],
            name=op.f("fk_quote_questions_link_id_quote_links"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["quote_id"],
            ["quotes.id"],
            name=op.f("fk_quote_questions_quote_id_quotes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_questions")),
    )
    op.create_index(op.f("ix_quote_questions_org_id"), "quote_questions", ["org_id"])
    op.create_index(op.f("ix_quote_questions_quote_id"), "quote_questions", ["quote_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("quote_questions")
    op.drop_table("quote_links")
