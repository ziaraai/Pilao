"""The profile completed and tied to the CRM: who leads the work, the products, the promises
and the rest a buyer asks, given once (ADR-099).

Revision ID: 0066
Revises: 0065
Create Date: 2026-12-27 16:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0066"
down_revision: str | Sequence[str] | None = "0065"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OWNERSHIP = "ownership is null or ownership in ('owned','rented')"
CHECKS = (
    ("equipment", "ownership", OWNERSHIP),
    ("crm_products", "ownership", OWNERSHIP),
    (
        "crm_agents",
        "contract_type",
        "contract_type is null or contract_type in ('cdi','cdd','temp','apprentice')",
    ),
    ("company_references", "citation", "citation is null or citation in ('yes','no')"),
    ("company_references", "surface", "surface_m2 is null or surface_m2 >= 0"),
)
PAPERS, PAPER_KIND = "compliance_documents", "ck_compliance_documents_kind"
PAPER_KINDS = (
    "kbis",
    "rne_certificate",
    "urssaf_vigilance",
    "tax_compliance",
    "cibtp_certificate",
    "insurance_rc_pro",
    "insurance_decennale",
    "qualification",
    "other",
)


def _papers(kinds: tuple[str, ...]) -> None:
    op.drop_constraint(op.f(PAPER_KIND), PAPERS, type_="check")
    op.create_check_constraint(
        op.f(PAPER_KIND), PAPERS, "kind in (" + ",".join(f"'{k}'" for k in kinds) + ")"
    )


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "company_facts",
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("key", sa.Text(), nullable=True),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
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
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.CheckConstraint("kind in ('commitment','other')", name=op.f("ck_company_facts_kind")),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_company_facts_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_company_facts")),
    )
    op.create_index(op.f("ix_company_facts_org_id"), "company_facts", ["org_id"], unique=False)
    op.create_index(
        "uq_company_facts_org_id_key",
        "company_facts",
        ["org_id", "key"],
        unique=True,
        postgresql_where=sa.text("key is not null"),
    )
    op.create_table(
        "profile_source_dismissals",
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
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
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_profile_source_dismissals_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_profile_source_dismissals")),
        sa.UniqueConstraint("org_id", "source", name="uq_profile_source_dismissals_org_id_source"),
    )
    op.create_index(
        op.f("ix_profile_source_dismissals_org_id"),
        "profile_source_dismissals",
        ["org_id"],
        unique=False,
    )
    op.create_table(
        "company_people",
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("job_title", sa.Text(), nullable=True),
        sa.Column("years_total", sa.SmallInteger(), nullable=True),
        sa.Column("years_company", sa.SmallInteger(), nullable=True),
        sa.Column("diplomas", sa.Text(), nullable=True),
        sa.Column("worksites", sa.Text(), nullable=True),
        sa.Column("cv_file_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("agreed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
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
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.CheckConstraint(
            "role in ('site_manager','deputy','team_leader','other')",
            name=op.f("ck_company_people_role"),
        ),
        sa.CheckConstraint(
            "years_company is null or years_company between 0 and 70",
            name=op.f("ck_company_people_years_company"),
        ),
        sa.CheckConstraint(
            "years_total is null or years_total between 0 and 70",
            name=op.f("ck_company_people_years_total"),
        ),
        sa.ForeignKeyConstraint(
            ["cv_file_id"],
            ["files.id"],
            name=op.f("fk_company_people_cv_file_id_files"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_company_people_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_company_people")),
    )
    op.create_index(op.f("ix_company_people_org_id"), "company_people", ["org_id"], unique=False)
    op.create_table(
        "company_products",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("brand", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("usage", sa.Text(), nullable=True),
        sa.Column("standard", sa.Text(), nullable=True),
        sa.Column("sheet_file_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("sheet_date", sa.Date(), nullable=True),
        sa.Column("crm_product_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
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
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["crm_product_id"],
            ["crm_products.id"],
            name=op.f("fk_company_products_crm_product_id_crm_products"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_company_products_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sheet_file_id"],
            ["files.id"],
            name=op.f("fk_company_products_sheet_file_id_files"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_company_products")),
    )
    op.create_index(
        op.f("ix_company_products_org_id"), "company_products", ["org_id"], unique=False
    )
    op.create_index(
        "uq_company_products_crm_product_id",
        "company_products",
        ["crm_product_id"],
        unique=True,
        postgresql_where=sa.text("crm_product_id is not null"),
    )
    op.add_column(
        "company_profiles", sa.Column("activity_y1_cents", sa.BigInteger(), nullable=True)
    )
    op.add_column(
        "company_profiles", sa.Column("activity_y2_cents", sa.BigInteger(), nullable=True)
    )
    op.add_column(
        "company_profiles", sa.Column("activity_y3_cents", sa.BigInteger(), nullable=True)
    )
    op.add_column(
        "company_profiles",
        sa.Column("essentials_hidden_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("company_references", sa.Column("surface_m2", sa.Integer(), nullable=True))
    op.add_column("company_references", sa.Column("sector", sa.Text(), nullable=True))
    op.add_column("company_references", sa.Column("contact", sa.Text(), nullable=True))
    op.add_column("company_references", sa.Column("citation", sa.Text(), nullable=True))
    op.add_column(
        "company_references",
        sa.Column("crm_contract_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "company_references",
        sa.Column("crm_project_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_company_references_crm_contract_id_crm_contracts"),
        "company_references",
        "crm_contracts",
        ["crm_contract_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_company_references_crm_project_id_crm_projects"),
        "company_references",
        "crm_projects",
        ["crm_project_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column("compliance_documents", sa.Column("person_name", sa.Text(), nullable=True))
    op.add_column("compliance_documents", sa.Column("training", sa.Text(), nullable=True))
    op.add_column("crm_agents", sa.Column("contract_type", sa.Text(), nullable=True))
    op.add_column("crm_products", sa.Column("brand", sa.Text(), nullable=True))
    op.add_column("crm_products", sa.Column("model", sa.Text(), nullable=True))
    op.add_column("crm_products", sa.Column("usage", sa.Text(), nullable=True))
    op.add_column("crm_products", sa.Column("standard", sa.Text(), nullable=True))
    op.add_column(
        "crm_products", sa.Column("sheet_file_id", postgresql.UUID(as_uuid=True), nullable=True)
    )
    op.add_column("crm_products", sa.Column("sheet_date", sa.Date(), nullable=True))
    op.add_column("crm_products", sa.Column("category", sa.Text(), nullable=True))
    op.add_column("crm_products", sa.Column("noise_db", sa.SmallInteger(), nullable=True))
    op.add_column("crm_products", sa.Column("last_check_on", sa.Date(), nullable=True))
    op.add_column("crm_products", sa.Column("ownership", sa.Text(), nullable=True))
    op.create_foreign_key(
        op.f("fk_crm_products_sheet_file_id_files"),
        "crm_products",
        "files",
        ["sheet_file_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column("equipment", sa.Column("brand", sa.Text(), nullable=True))
    op.add_column("equipment", sa.Column("model", sa.Text(), nullable=True))
    op.add_column("equipment", sa.Column("noise_db", sa.SmallInteger(), nullable=True))
    op.add_column("equipment", sa.Column("last_check_on", sa.Date(), nullable=True))
    op.add_column("equipment", sa.Column("ownership", sa.Text(), nullable=True))
    op.add_column(
        "equipment", sa.Column("crm_product_id", postgresql.UUID(as_uuid=True), nullable=True)
    )
    op.create_index(
        "uq_equipment_crm_product_id",
        "equipment",
        ["crm_product_id"],
        unique=True,
        postgresql_where=sa.text("crm_product_id is not null"),
    )
    op.create_foreign_key(
        op.f("fk_equipment_crm_product_id_crm_products"),
        "equipment",
        "crm_products",
        ["crm_product_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column("human_resources", sa.Column("status", sa.Text(), nullable=True))
    op.add_column("human_resources", sa.Column("crm_qualification", sa.Text(), nullable=True))
    for table, name, rule in CHECKS:
        op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)
    _papers((*PAPER_KINDS, "person_certificate"))


def downgrade() -> None:
    """Downgrade schema."""
    op.execute(f"UPDATE {PAPERS} SET kind = 'other' WHERE kind = 'person_certificate'")
    _papers(PAPER_KINDS)
    for table, name, _ in CHECKS:
        op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.drop_column("human_resources", "crm_qualification")
    op.drop_column("human_resources", "status")
    op.drop_constraint(
        op.f("fk_equipment_crm_product_id_crm_products"), "equipment", type_="foreignkey"
    )
    op.drop_index(
        "uq_equipment_crm_product_id",
        table_name="equipment",
        postgresql_where=sa.text("crm_product_id is not null"),
    )
    op.drop_column("equipment", "crm_product_id")
    op.drop_column("equipment", "ownership")
    op.drop_column("equipment", "last_check_on")
    op.drop_column("equipment", "noise_db")
    op.drop_column("equipment", "model")
    op.drop_column("equipment", "brand")
    op.drop_constraint(
        op.f("fk_crm_products_sheet_file_id_files"), "crm_products", type_="foreignkey"
    )
    op.drop_column("crm_products", "ownership")
    op.drop_column("crm_products", "last_check_on")
    op.drop_column("crm_products", "noise_db")
    op.drop_column("crm_products", "category")
    op.drop_column("crm_products", "sheet_date")
    op.drop_column("crm_products", "sheet_file_id")
    op.drop_column("crm_products", "standard")
    op.drop_column("crm_products", "usage")
    op.drop_column("crm_products", "model")
    op.drop_column("crm_products", "brand")
    op.drop_column("crm_agents", "contract_type")
    op.drop_column("compliance_documents", "training")
    op.drop_column("compliance_documents", "person_name")
    op.drop_constraint(
        op.f("fk_company_references_crm_project_id_crm_projects"),
        "company_references",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_company_references_crm_contract_id_crm_contracts"),
        "company_references",
        type_="foreignkey",
    )
    op.drop_column("company_references", "crm_project_id")
    op.drop_column("company_references", "crm_contract_id")
    op.drop_column("company_references", "citation")
    op.drop_column("company_references", "contact")
    op.drop_column("company_references", "sector")
    op.drop_column("company_references", "surface_m2")
    op.drop_column("company_profiles", "essentials_hidden_at")
    op.drop_column("company_profiles", "activity_y3_cents")
    op.drop_column("company_profiles", "activity_y2_cents")
    op.drop_column("company_profiles", "activity_y1_cents")
    op.drop_index(
        "uq_company_products_crm_product_id",
        table_name="company_products",
        postgresql_where=sa.text("crm_product_id is not null"),
    )
    op.drop_index(op.f("ix_company_products_org_id"), table_name="company_products")
    op.drop_table("company_products")
    op.drop_index(op.f("ix_company_people_org_id"), table_name="company_people")
    op.drop_table("company_people")
    op.drop_index(
        op.f("ix_profile_source_dismissals_org_id"), table_name="profile_source_dismissals"
    )
    op.drop_table("profile_source_dismissals")
    op.drop_index(
        "uq_company_facts_org_id_key",
        table_name="company_facts",
        postgresql_where=sa.text("key is not null"),
    )
    op.drop_index(op.f("ix_company_facts_org_id"), table_name="company_facts")
    op.drop_table("company_facts")
