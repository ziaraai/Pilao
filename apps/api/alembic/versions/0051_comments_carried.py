"""What each new analysis does of the company's comments (ADR-074)

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-23 11:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0051"
down_revision: str | Sequence[str] | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "analysis_comments",
        sa.Column("subject", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "analysis_comments",
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("analysis_comments", sa.Column("follow_up", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_analysis_comments_follow_up"),
        "analysis_comments",
        "follow_up in ('carried','conflict','newer','gone','applied','contradicted',"
        "'not_found','replaced','silent')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_analysis_comments_follow_up"), "analysis_comments", type_="check")
    op.drop_column("analysis_comments", "follow_up")
    op.drop_column("analysis_comments", "confirmed_at")
    op.drop_column("analysis_comments", "subject")
