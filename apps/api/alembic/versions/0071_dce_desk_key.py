"""The key of the Windows program « Pilao DCE » (ADR-105).

Revision ID: 0071
Revises: 0070
Create Date: 2026-12-28 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0071"
down_revision: str | Sequence[str] | None = "0070"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("platform_admins", sa.Column("desk_key_hash", sa.CHAR(64), nullable=True))
    for name in ("desk_key_created_at", "desk_key_used_at"):
        op.add_column("platform_admins", sa.Column(name, sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint(
        op.f("uq_platform_admins_desk_key_hash"), "platform_admins", ["desk_key_hash"]
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("uq_platform_admins_desk_key_hash"), "platform_admins", type_="unique")
    for name in ("desk_key_used_at", "desk_key_created_at", "desk_key_hash"):
        op.drop_column("platform_admins", name)
