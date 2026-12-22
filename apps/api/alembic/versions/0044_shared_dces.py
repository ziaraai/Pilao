"""The DCE of « Tous les DCE » given to the companies, and the notices they open (ADR-064)

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-22 11:05:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0044"
down_revision: str | Sequence[str] | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ORIGIN = op.f("ck_dce_versions_origin")


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "tender_matches", sa.Column("viewed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.drop_constraint(ORIGIN, "dce_versions", type_="check")
    op.create_check_constraint(
        ORIGIN, "dce_versions", "origin in ('deposit','retrieval','update','mail','library')"
    )


def downgrade() -> None:
    """Downgrade schema."""
    # the pieces stay in the dossiers: they become a deposit
    op.execute("update dce_versions set origin = 'deposit' where origin = 'library'")
    op.drop_constraint(ORIGIN, "dce_versions", type_="check")
    op.create_check_constraint(
        ORIGIN, "dce_versions", "origin in ('deposit','retrieval','update','mail')"
    )
    op.drop_column("tender_matches", "viewed_at")
