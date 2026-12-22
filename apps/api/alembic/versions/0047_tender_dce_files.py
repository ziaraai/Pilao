"""The files of a DCE of « Tous les DCE », one by one (ADR-067)

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-22 22:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0047"
down_revision: str | Sequence[str] | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUS = op.f("ck_tender_dces_status")
HAS_FILE = op.f("ck_tender_dces_done_has_file")


def upgrade() -> None:
    op.create_table(
        "tender_dce_files",
        sa.Column(
            "tender_dce_id",
            sa.UUID(),
            sa.ForeignKey(
                "tender_dces.id",
                ondelete="CASCADE",
                name=op.f("fk_tender_dce_files_tender_dce_id_tender_dces"),
            ),
            nullable=False,
        ),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=True),
        sa.Column("sha256", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("to_open", sa.Boolean(), server_default=sa.false(), nullable=False),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tender_dce_files")),
    )
    op.create_index(
        op.f("ix_tender_dce_files_tender_dce_id"), "tender_dce_files", ["tender_dce_id"]
    )
    op.drop_constraint(HAS_FILE, "tender_dces", type_="check")
    op.drop_constraint(STATUS, "tender_dces", type_="check")
    op.create_check_constraint(
        STATUS, "tender_dces", "status in ('running','draft','done','error','skipped')"
    )
    # The DCE already kept, each in one closed file: the worker opens them (dce_pieces.py). The
    # columns of the closed file stay, so that the version before this one still works.
    op.execute("""
        insert into tender_dce_files
            (tender_dce_id, path, size_bytes, sha256, kind, storage_key, to_open, created_at)
        select id, coalesce(filename, 'DCE.zip'), coalesce(size_bytes, 0), sha256, 'other',
               storage_key, true, coalesce(fetched_at, now())
        from tender_dces where status = 'done' and storage_key is not null
        """)
    op.drop_index("uq_dce_uploads_tender_id", table_name="dce_uploads")
    op.create_index("ix_dce_uploads_tender_id", "dce_uploads", ["tender_id"])


def downgrade() -> None:
    op.drop_index("ix_dce_uploads_tender_id", table_name="dce_uploads")
    op.execute("delete from dce_uploads where tender_id is not null")
    op.create_index(
        "uq_dce_uploads_tender_id",
        "dce_uploads",
        ["tender_id"],
        unique=True,
        postgresql_where=sa.text("tender_id is not null"),
    )
    op.execute(
        "delete from tender_dces where status = 'draft' or (status = 'done' and storage_key is null)"
    )
    op.drop_constraint(STATUS, "tender_dces", type_="check")
    op.create_check_constraint(
        STATUS, "tender_dces", "status in ('running','done','error','skipped')"
    )
    op.create_check_constraint(
        HAS_FILE, "tender_dces", "status <> 'done' or storage_key is not null"
    )
    op.drop_table("tender_dce_files")
