"""The CRM module, lot 1 (ADR-058): the company's clients, their contacts, their sites and
notes, and its maintenance contracts. The quotes are the ``quotes`` of the consultations."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import CHAR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin

CLIENT_KINDS = ("company", "public", "individual")
CONTRACT_STATUSES = ("active", "paused", "stopped")
BILLINGS = ("monthly", "quarterly", "yearly")
PERIODS = ("week", "month", "year")


class CrmClient(IdMixin, TimestampMixin, OrgScoped, Base):
    """A client of the company: a firm, a public buyer or a private person."""

    __tablename__ = "crm_clients"
    __table_args__ = (
        CheckConstraint("kind in ('company','public','individual')", name="kind"),
        # one client per SIRET in a company; a client without SIRET is never refused here
        Index(
            "uq_crm_clients_org_id_siret",
            "org_id",
            "siret",
            unique=True,
            postgresql_where=text("siret is not null"),
        ),
    )

    kind: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    siret: Mapped[str | None] = mapped_column(CHAR(14))
    address_line: Mapped[str | None] = mapped_column(Text)
    postal_code: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    vat_number: Mapped[str | None] = mapped_column(Text)  # lot 3: shown on its invoices
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class CrmContact(IdMixin, TimestampMixin, OrgScoped, Base):
    """A person at a client: the manager, the accountant…"""

    __tablename__ = "crm_contacts"

    client_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_clients.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)


class CrmSite(IdMixin, TimestampMixin, OrgScoped, Base):
    """An address where the company works for a client: a building, a shop, a site."""

    __tablename__ = "crm_sites"

    client_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_clients.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    address_line: Mapped[str | None] = mapped_column(Text)
    postal_code: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)


class CrmNote(IdMixin, TimestampMixin, OrgScoped, Base):
    """A dated note in the history of a client."""

    __tablename__ = "crm_notes"

    client_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_clients.id", ondelete="CASCADE"), index=True
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class CrmContract(IdMixin, TimestampMixin, OrgScoped, Base):
    """A maintenance contract: a recurring service sold for a time (« C-2026-0001 »)."""

    __tablename__ = "crm_contracts"
    __table_args__ = (
        UniqueConstraint("org_id", "year", "seq", name="uq_crm_contracts_org_id_year_seq"),
        Index("uq_crm_contracts_org_id_base_number", "org_id", "base_number", unique=True),
        CheckConstraint("status in ('active','paused','stopped')", name="status"),
        CheckConstraint("billing in ('monthly','quarterly','yearly')", name="billing"),
        CheckConstraint(
            "frequency_period is null or frequency_period in ('week','month','year')",
            name="period",
        ),
        CheckConstraint("annual_price_cents >= 0", name="price"),
        CheckConstraint("notice_days between 0 and 365", name="notice"),
        CheckConstraint("ends_on is null or ends_on >= starts_on", name="dates"),
        CheckConstraint("every_weeks between 1 and 52", name="every_weeks"),
        CheckConstraint("holidays in ('skip','keep')", name="holidays"),
        CheckConstraint("billing_timing in ('end','start')", name="billing_timing"),
        CheckConstraint("vat_bp between 0 and 10000", name="vat_bp"),
    )

    client_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm_clients.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    site_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_sites.id", ondelete="SET NULL")
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    # as the series wrote it the day it was made (ADR-090), and the company's own over it
    base_number: Mapped[str] = mapped_column(Text, nullable=False)
    custom_number: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    frequency_count: Mapped[int | None] = mapped_column(Integer)
    frequency_period: Mapped[str | None] = mapped_column(Text)
    frequency_note: Mapped[str | None] = mapped_column(Text)
    annual_price_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    billing: Mapped[str] = mapped_column(
        Text, nullable=False, default="monthly", server_default="monthly"
    )
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date | None] = mapped_column(Date)
    tacit_renewal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    notice_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=90, server_default="90"
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="active", server_default="active"
    )
    quote_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("quotes.id", ondelete="SET NULL")
    )
    bid_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bids.id", ondelete="SET NULL")
    )
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    # the rhythm of the visits (lot 2): every N weeks from the start week; holidays skipped or kept
    every_weeks: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    holidays: Mapped[str] = mapped_column(
        Text, nullable=False, default="skip", server_default="skip"
    )
    # the invoices (lot 3): billed at the end or the start of each period, public references
    billing_timing: Mapped[str] = mapped_column(
        Text, nullable=False, default="end", server_default="end"
    )
    engagement_number: Mapped[str | None] = mapped_column(Text)
    service_code: Mapped[str | None] = mapped_column(Text)
    vat_bp: Mapped[int] = mapped_column(
        Integer, nullable=False, default=2000, server_default="2000"
    )
    # the last day already prepared for: the night never goes back over it (a deleted draft stays deleted)
    invoiced_through: Mapped[date | None] = mapped_column(Date)

    @property
    def number(self) -> str:
        return self.custom_number or self.base_number
