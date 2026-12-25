"""How a company's quotes, invoices and orders look and are numbered (ADR-090).

Revision ID: 0059
Revises: 0058
Create Date: 2026-12-25 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0059"
down_revision: str | Sequence[str] | None = "0058"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "org_billing_settings"
CHECKS = {
    "doc_template": "doc_template in ('classique','moderne','epure')",
    "number_year": "number_year in ('yyyy','yy','none')",
    "number_digits": "number_digits between 3 and 8",
    "number_separator": "number_separator in ('-','')",
    "quote_validity": "quote_validity_days between 1 and 365",
    "quote_vat": "quote_vat_bp between 0 and 10000",
    "quote_deposit": "quote_deposit_bp between 0 and 10000",
}


def _added() -> list[sa.Column[object]]:
    def text(name: str, default: str) -> sa.Column[object]:
        return sa.Column(name, sa.Text(), server_default=default, nullable=False)

    def number(name: str, default: int) -> sa.Column[object]:
        return sa.Column(name, sa.Integer(), server_default=str(default), nullable=False)

    def yes(name: str) -> sa.Column[object]:
        return sa.Column(name, sa.Boolean(), server_default=sa.text("true"), nullable=False)

    starts = [
        sa.Column(f"{series}_start_{part}", sa.Integer(), nullable=True)
        for series in ("quote", "credit", "order")
        for part in ("year", "seq")
    ]
    return [
        text("doc_template", "classique"),
        yes("doc_line_numbers"),
        yes("doc_section_totals"),
        text("number_year", "yyyy"),
        number("number_digits", 4),
        text("number_separator", "-"),
        text("quote_prefix", "D"),
        text("credit_prefix", "AV"),
        text("order_prefix", "BC"),
        *starts,
        sa.Column("quotes_from", sa.DateTime(timezone=True), nullable=True),
        number("quote_validity_days", 30),
        number("quote_vat_bp", 2000),
        number("quote_deposit_bp", 0),
        sa.Column("quote_terms", sa.Text(), nullable=True),
        sa.Column("payment_methods", sa.Text(), nullable=True),
    ]


def upgrade() -> None:
    """Upgrade schema."""
    for column in _added():
        op.add_column(TABLE, column)
    for name, rule in CHECKS.items():
        op.create_check_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, rule)

    op.add_column("quotes", sa.Column("base_number", sa.Text(), nullable=True))
    op.add_column(
        "quotes", sa.Column("deposit_bp", sa.Integer(), server_default="0", nullable=False)
    )
    op.create_check_constraint(
        op.f("ck_quotes_deposit"), "quotes", "deposit_bp between 0 and 10000"
    )
    # the number each quote has today, whatever the settings become (never cut)
    op.execute(
        "update quotes set base_number = 'D-' || year || '-' || "
        "lpad(seq::text, greatest(4, length(seq::text)), '0')"
    )
    op.create_index(
        "uq_quotes_org_id_base_number", "quotes", ["org_id", "base_number"], unique=True
    )
    # a quote under the company's own number takes none of the series
    op.alter_column("quotes", "seq", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute(
        "update quotes q set seq = n.seq from (select id, "
        "(select coalesce(max(m.seq), 0) from quotes m where m.org_id = quotes.org_id "
        "and m.year = quotes.year) + row_number() over "
        "(partition by org_id, year order by created_at) as seq "
        "from quotes where seq is null) n where n.id = q.id"
    )
    op.alter_column("quotes", "seq", existing_type=sa.Integer(), nullable=False)
    op.drop_index("uq_quotes_org_id_base_number", table_name="quotes")
    op.drop_constraint(op.f("ck_quotes_deposit"), "quotes", type_="check")
    op.drop_column("quotes", "deposit_bp")
    op.drop_column("quotes", "base_number")
    for name in CHECKS:
        op.drop_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, type_="check")
    for column in _added():
        op.drop_column(TABLE, column.name)
