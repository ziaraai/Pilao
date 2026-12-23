"""The assistant acts (ADR-077): what it started is told in the conversation when it is over; a
quote leaves by e-mail, and a document asked before its file is ready leaves with it.

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-23 21:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0053"
down_revision: str | Sequence[str] | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MAILED = ("quotes", "crm_invoices", "crm_orders")


def upgrade() -> None:
    op.add_column(
        "assistant_entries",
        sa.Column("follows", postgresql.ARRAY(sa.UUID()), server_default="{}", nullable=False),
    )
    op.create_index(
        "ix_assistant_entries_follows", "assistant_entries", ["follows"], postgresql_using="gin"
    )
    op.add_column("quotes", sa.Column("sent_to", sa.Text(), nullable=True))
    for table in MAILED:
        op.add_column(
            table,
            sa.Column("mail_waiting", postgresql.JSONB(none_as_null=True), nullable=True),
        )


def downgrade() -> None:
    for table in MAILED:
        op.drop_column(table, "mail_waiting")
    op.drop_column("quotes", "sent_to")
    op.drop_index("ix_assistant_entries_follows", table_name="assistant_entries")
    op.drop_column("assistant_entries", "follows")
