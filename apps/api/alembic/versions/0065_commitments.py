"""The buyer's « acte d'engagement » filled, and the price files named as its annexes (ADR-098).

Revision ID: 0065
Revises: 0064
Create Date: 2026-12-27 17:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0065"
down_revision: str | Sequence[str] | None = "0064"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE, KIND = "generated_documents", "ck_generated_documents_kind"
KINDS = (
    "dc1",
    "dc2",
    "staff_list",
    "equipment_list",
    "references_list",
    "planning",
    "memoir_docx",
    "memoir_pdf",
    "bundle_zip",
    "memoir_frame_docx",
)


def _kinds(kinds: tuple[str, ...]) -> None:
    op.drop_constraint(op.f(KIND), TABLE, type_="check")
    op.create_check_constraint(
        op.f(KIND), TABLE, "kind in (" + ",".join(f"'{k}'" for k in kinds) + ")"
    )


def upgrade() -> None:
    """Upgrade schema."""
    _kinds((*KINDS, "commitment"))
    op.add_column(TABLE, sa.Column("dce_file_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        op.f("fk_generated_documents_dce_file_id_dce_files"),
        TABLE,
        "dce_files",
        ["dce_file_id"],
        ["id"],
        ondelete="SET NULL",
    )
    # « AE_Anx1_DPGF.xlsx » was taken for the act: a workbook that says it holds the prices is
    # a price file (app/domain/dce.py), unless a person chose its type
    for kind, word in (("bpu", "(bpu|bpm)"), ("dpgf", "dpgf"), ("dqe", "dqe")):
        op.execute(
            sa.text(
                "UPDATE dce_files SET detected_kind = :kind "
                "WHERE detected_kind IN ('ae','annex') AND kind_source = 'filename' "
                "AND NOT kind_confirmed AND path ~* '\\.(xlsx|xlsm|xls|ods)$' "
                "AND regexp_replace(lower(regexp_replace(path, '^.*/', '')), "
                "'[^a-z0-9]+', ' ', 'g') ~ :word"
            ).bindparams(kind=kind, word=rf"\m{word}\M")
        )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM generated_documents WHERE kind = 'commitment'")
    op.drop_constraint(
        op.f("fk_generated_documents_dce_file_id_dce_files"), TABLE, type_="foreignkey"
    )
    op.drop_column(TABLE, "dce_file_id")
    _kinds(KINDS)
