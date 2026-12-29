"""The memoir read chapter by chapter, and the changes the company keeps (ADR-106).

Revision ID: 0072
Revises: 0071
Create Date: 2026-12-29 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0072"
down_revision: str | Sequence[str] | None = "0071"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("memoir_sections", sa.Column("read_revision", sa.Integer(), nullable=True))
    # the changes made before this version were seen under their passage: nothing to settle
    op.add_column(
        "memoir_comments",
        sa.Column("kept", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.alter_column("memoir_comments", "kept", server_default=sa.text("false"))
    # the file given with a change, and what is touched on the screen of a live conversation
    op.add_column("memoir_comments", sa.Column("document", postgresql.JSONB(), nullable=True))
    op.add_column("assistant_calls", sa.Column("about", sa.Text(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("assistant_calls", "about")
    op.drop_column("memoir_comments", "document")
    op.drop_column("memoir_comments", "kept")
    op.drop_column("memoir_sections", "read_revision")
