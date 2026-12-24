"""What the assistant remembers for a person, and their reminders (ADR-087).

Revision ID: 0058
Revises: 0057
Create Date: 2026-12-24 21:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0058"
down_revision: str | Sequence[str] | None = "0057"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _own(table: str) -> list[sa.schema.SchemaItem]:
    """Whose it is, when it was written."""
    now = sa.text("now()")
    when = sa.DateTime(timezone=True)
    return [
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", when, server_default=now, nullable=False),
        sa.Column("updated_at", when, server_default=now, nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f(f"fk_{table}_user_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f(f"fk_{table}_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    ]


def upgrade() -> None:
    op.create_table("assistant_notes", *_own("assistant_notes"))
    op.create_table(
        "assistant_reminders",
        *_own("assistant_reminders"),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("href", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
    )
    for table in ("assistant_notes", "assistant_reminders"):
        for column in ("org_id", "user_id"):
            op.create_index(op.f(f"ix_{table}_{column}"), table, [column], unique=False)
    op.create_index(
        "ix_assistant_reminders_to_send",
        "assistant_reminders",
        ["due_at"],
        unique=False,
        postgresql_where=sa.text("sent_at is null and done_at is null"),
    )


def downgrade() -> None:
    op.drop_table("assistant_reminders")
    op.drop_table("assistant_notes")
