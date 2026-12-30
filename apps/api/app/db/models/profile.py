import uuid
from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import get_settings
from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin


class CompanyProfile(IdMixin, TimestampMixin, OrgScoped, Base):
    """One row per organization: watch settings + financials."""

    __tablename__ = "company_profiles"
    __table_args__ = (
        UniqueConstraint("org_id", name="uq_company_profiles_org_id"),
        CheckConstraint("min_score_alert between 0 and 100", name="min_score_alert"),
        CheckConstraint(
            "min_amount_cents is null or max_amount_cents is null "
            "or min_amount_cents <= max_amount_cents",
            name="amount_range",
        ),
    )

    trades: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    cpv_codes: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    keywords_include: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    keywords_exclude: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    departments: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    max_distance_km: Mapped[int | None] = mapped_column(Integer)
    min_amount_cents: Mapped[int | None] = mapped_column(BigInteger)
    max_amount_cents: Mapped[int | None] = mapped_column(BigInteger)
    revenue_y1_cents: Mapped[int | None] = mapped_column(BigInteger)
    revenue_y2_cents: Mapped[int | None] = mapped_column(BigInteger)
    revenue_y3_cents: Mapped[int | None] = mapped_column(BigInteger)
    # the part of the turnover made with the company's trade, asked by the DC2 (ADR-099)
    activity_y1_cents: Mapped[int | None] = mapped_column(BigInteger)
    activity_y2_cents: Mapped[int | None] = mapped_column(BigInteger)
    activity_y3_cents: Mapped[int | None] = mapped_column(BigInteger)
    min_score_alert: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=60)
    completeness_pct: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    # « Plus tard » on the card of the 8 pieces of information (ADR-099)
    essentials_hidden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CompanyPerson(IdMixin, TimestampMixin, OrgScoped, Base):
    """Someone who leads the work (« Encadrement »). Named to a buyer only when ``agreed``:
    neither address nor birth date is ever asked."""

    __tablename__ = "company_people"
    __table_args__ = (
        CheckConstraint("role in ('site_manager','deputy','team_leader','other')", name="role"),
        CheckConstraint("years_total is null or years_total between 0 and 70", name="years_total"),
        CheckConstraint(
            "years_company is null or years_company between 0 and 70", name="years_company"
        ),
    )

    role: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    job_title: Mapped[str | None] = mapped_column(Text)
    years_total: Mapped[int | None] = mapped_column(SmallInteger)
    years_company: Mapped[int | None] = mapped_column(SmallInteger)
    diplomas: Mapped[str | None] = mapped_column(Text)
    worksites: Mapped[str | None] = mapped_column(Text)
    cv_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    agreed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )


class HumanResource(IdMixin, TimestampMixin, OrgScoped, Base):
    __tablename__ = "human_resources"

    qualification: Mapped[str] = mapped_column(Text, nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str | None] = mapped_column(Text)  # « 8 CDI, 2 CDD »
    description: Mapped[str | None] = mapped_column(Text)
    # counted in the CRM's team: the agents of this qualification (ADR-099)
    crm_qualification: Mapped[str | None] = mapped_column(Text)
    # « ce sont d'autres personnes »: no longer asked beside a line that looks alike (ADR-107)
    counted_apart: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    @property
    def origin(self) -> str | None:
        return "team" if self.crm_qualification else None


class Equipment(IdMixin, TimestampMixin, OrgScoped, Base):
    __tablename__ = "equipment"
    __table_args__ = (
        CheckConstraint("ownership is null or ownership in ('owned','rented')", name="ownership"),
        Index(
            "uq_equipment_crm_product_id",
            "crm_product_id",
            unique=True,
            postgresql_where=text("crm_product_id is not null"),
        ),
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[int | None] = mapped_column(Integer)
    spec_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    brand: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    noise_db: Mapped[int | None] = mapped_column(SmallInteger)
    last_check_on: Mapped[date | None] = mapped_column(Date)
    ownership: Mapped[str | None] = mapped_column(Text)
    # taken from the CRM's stock: it is changed there (ADR-099)
    crm_product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_products.id", ondelete="SET NULL")
    )

    @property
    def origin(self) -> str | None:
        return "stock" if self.crm_product_id else None


class CompanyProduct(IdMixin, TimestampMixin, OrgScoped, Base):
    """A product the company cleans with, and its safety data sheet (ADR-099)."""

    __tablename__ = "company_products"
    __table_args__ = (
        Index(
            "uq_company_products_crm_product_id",
            "crm_product_id",
            unique=True,
            postgresql_where=text("crm_product_id is not null"),
        ),
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)
    brand: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)  # its reference at the maker
    usage: Mapped[str | None] = mapped_column(Text)
    standard: Mapped[str | None] = mapped_column(Text)  # « EN 14476 », « Ecolabel européen »
    sheet_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    sheet_date: Mapped[date | None] = mapped_column(Date)
    crm_product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_products.id", ondelete="SET NULL")
    )

    @property
    def origin(self) -> str | None:
        return "stock" if self.crm_product_id else None


class CompanyFact(IdMixin, TimestampMixin, OrgScoped, Base):
    """What the company says of itself: a promise it keeps on every market (« commitment »)
    or anything else a buyer asks (« other »). ``key``: one of the usual promises."""

    __tablename__ = "company_facts"
    __table_args__ = (
        CheckConstraint("kind in ('commitment','other')", name="kind"),
        Index(
            "uq_company_facts_org_id_key",
            "org_id",
            "key",
            unique=True,
            postgresql_where=text("key is not null"),
        ),
    )

    kind: Mapped[str] = mapped_column(Text, nullable=False)
    key: Mapped[str | None] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)


class ProfileSourceDismissal(IdMixin, TimestampMixin, OrgScoped, Base):
    """« Ne pas reprendre »: something of the CRM the profile no longer proposes."""

    __tablename__ = "profile_source_dismissals"
    __table_args__ = (
        UniqueConstraint("org_id", "source", name="uq_profile_source_dismissals_org_id_source"),
    )

    source: Mapped[str] = mapped_column(Text, nullable=False)  # « product:<id> », « team:agent »


class Certification(IdMixin, TimestampMixin, OrgScoped, Base):
    __tablename__ = "certifications"

    name: Mapped[str] = mapped_column(Text, nullable=False)
    number: Mapped[str | None] = mapped_column(Text)
    valid_until: Mapped[date | None] = mapped_column(Date)
    file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )


class CompanyReference(IdMixin, TimestampMixin, OrgScoped, Base):
    """A past job ("référence"). The embedding column is added with the RAG migration (P1-07)."""

    __tablename__ = "company_references"
    __table_args__ = (
        CheckConstraint("client_type in ('public','private')", name="client_type"),
        CheckConstraint("year is null or year between 1950 and 2100", name="year"),
        CheckConstraint("citation is null or citation in ('yes','no')", name="citation"),
        CheckConstraint("surface_m2 is null or surface_m2 >= 0", name="surface"),
    )

    client_name: Mapped[str] = mapped_column(Text, nullable=False)
    client_type: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    location: Mapped[str | None] = mapped_column(Text)
    department: Mapped[str | None] = mapped_column(Text)
    amount_cents: Mapped[int | None] = mapped_column(BigInteger)
    year: Mapped[int | None] = mapped_column(SmallInteger)
    duration_months: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    cpv_codes: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    photo_file_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, default=list
    )
    # Filled by the reference-selection step (P2-02); same dimension as document chunks.
    embedding: Mapped[Any] = mapped_column(Vector(get_settings().embedding_dim), nullable=True)
    # Hash of the text the embedding was computed from: a changed reference is re-embedded.
    embedding_text_hash: Mapped[str | None] = mapped_column(Text)
    surface_m2: Mapped[int | None] = mapped_column(Integer)
    sector: Mapped[str | None] = mapped_column(Text)  # « écoles », « bureaux »
    contact: Mapped[str | None] = mapped_column(Text)  # written only when citation is « yes »
    # the client agrees to be cited; null: not asked yet, « no »: never proposed (ADR-099)
    citation: Mapped[str | None] = mapped_column(Text)
    crm_contract_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_contracts.id", ondelete="SET NULL")
    )
    crm_project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_projects.id", ondelete="SET NULL")
    )

    @property
    def origin(self) -> str | None:
        if self.crm_contract_id:
            return "contract"
        return "project" if self.crm_project_id else None
