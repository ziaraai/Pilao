"""The contracts are numbered as the company says, like its quotes and invoices (ADR-090).

Revision ID: 0061
Revises: 0060
Create Date: 2026-12-25 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0061"
down_revision: str | Sequence[str] | None = "0060"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "org_billing_settings"


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        TABLE, sa.Column("contract_prefix", sa.Text(), server_default="C", nullable=False)
    )
    op.add_column(TABLE, sa.Column("contract_start_year", sa.Integer(), nullable=True))
    op.add_column(TABLE, sa.Column("contract_start_seq", sa.Integer(), nullable=True))

    op.add_column("crm_contracts", sa.Column("base_number", sa.Text(), nullable=True))
    # the number each contract has today, whatever the settings become (never cut)
    op.execute(
        "update crm_contracts set base_number = 'C-' || year || '-' || "
        "lpad(seq::text, greatest(4, length(seq::text)), '0')"
    )
    op.alter_column("crm_contracts", "base_number", existing_type=sa.Text(), nullable=False)
    op.create_index(
        "uq_crm_contracts_org_id_base_number",
        "crm_contracts",
        ["org_id", "base_number"],
        unique=True,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("uq_crm_contracts_org_id_base_number", table_name="crm_contracts")
    op.drop_column("crm_contracts", "base_number")
    for name in ("contract_start_seq", "contract_start_year", "contract_prefix"):
        op.drop_column(TABLE, name)
