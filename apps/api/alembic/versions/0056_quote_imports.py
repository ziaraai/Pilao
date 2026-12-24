"""« Importer un devis »: the files read, the date and the original of a quote (ADR-080).

Revision ID: 0056
Revises: 0055
Create Date: 2026-12-24 07:41:53.375430

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0056"
down_revision: str | Sequence[str] | None = "0055"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "quote_imports",
        sa.Column("file_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("photo", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "found", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True
        ),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("quote_id", sa.UUID(), nullable=True),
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
            "status in ('reading','ready','error','saved')", name=op.f("ck_quote_imports_status")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_quote_imports_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["files.id"],
            name=op.f("fk_quote_imports_file_id_files"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_quote_imports_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["quote_id"],
            ["quotes.id"],
            name=op.f("fk_quote_imports_quote_id_quotes"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_imports")),
    )
    op.create_index(op.f("ix_quote_imports_org_id"), "quote_imports", ["org_id"], unique=False)
    op.create_index(op.f("ix_quote_imports_quote_id"), "quote_imports", ["quote_id"], unique=False)
    op.add_column("quotes", sa.Column("dated_on", sa.Date(), nullable=True))
    op.add_column("quotes", sa.Column("source_file_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_quotes_source_file_id_files"),
        "quotes",
        "files",
        ["source_file_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_quotes_source_file_id_files"), "quotes", type_="foreignkey")
    op.drop_column("quotes", "source_file_id")
    op.drop_column("quotes", "dated_on")
    op.drop_index(op.f("ix_quote_imports_quote_id"), table_name="quote_imports")
    op.drop_index(op.f("ix_quote_imports_org_id"), table_name="quote_imports")
    op.drop_table("quote_imports")
