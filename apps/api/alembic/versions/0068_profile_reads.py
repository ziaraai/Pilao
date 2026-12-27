"""The plates, sheets and CVs read to fill the profile (ADR-101).

Revision ID: 0068
Revises: 0067
Create Date: 2026-12-27 21:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0068"
down_revision: str | Sequence[str] | None = "0067"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_PLACES = "went_to in ('quote','vault','tender','library'{})"


def _places(more: str) -> None:
    """Where a file given to the assistant may go."""
    name = op.f("ck_assistant_files_went_to")
    op.drop_constraint(name, "assistant_files", type_="check")
    op.create_check_constraint(name, "assistant_files", _PLACES.format(more))


def upgrade() -> None:
    """Upgrade schema."""
    _places(",'profile','form'")
    op.create_table(
        "profile_reads",
        sa.Column("file_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("photo", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("found", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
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
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.CheckConstraint(
            "kind in ('equipment','product','person')", name=op.f("ck_profile_reads_kind")
        ),
        sa.CheckConstraint(
            "status in ('reading','ready','error')", name=op.f("ck_profile_reads_status")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_profile_reads_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["files.id"],
            name=op.f("fk_profile_reads_file_id_files"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_profile_reads_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_profile_reads")),
    )
    op.create_index(op.f("ix_profile_reads_file_id"), "profile_reads", ["file_id"], unique=False)
    op.create_index(op.f("ix_profile_reads_org_id"), "profile_reads", ["org_id"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("UPDATE assistant_files SET went_to = 'library' WHERE went_to in ('profile','form')")
    _places("")
    op.drop_index(op.f("ix_profile_reads_org_id"), table_name="profile_reads")
    op.drop_index(op.f("ix_profile_reads_file_id"), table_name="profile_reads")
    op.drop_table("profile_reads")
