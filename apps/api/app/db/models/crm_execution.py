"""The CRM module, lot 2 (ADR-059): the team and its link, the products, the rhythm of the
contracts, the one-off works (« chantiers ») and their visits, clocked from the agents' phones.

A visit's ``day`` and ``start_time`` are Paris time; the clocks (arrival, departure) are UTC."""

import uuid
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin

PROJECT_STATUSES = ("planned", "in_progress", "done", "cancelled")
VISIT_STATUSES = ("planned", "done", "cancelled")
HOLIDAY_MODES = ("skip", "keep")


class CrmAgent(IdMixin, TimestampMixin, OrgScoped, Base):
    """A person of the team; its personal link opens its visits on a phone, without account."""

    __tablename__ = "crm_agents"
    __table_args__ = (
        CheckConstraint("hourly_cost_cents > 0", name="hourly_cost"),
        CheckConstraint(
            "contract_type is null or contract_type in ('cdi','cdd','temp','apprentice')",
            name="contract_type",
        ),
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)
    phone: Mapped[str | None] = mapped_column(Text)
    qualification: Mapped[str | None] = mapped_column(Text)
    contract_type: Mapped[str | None] = mapped_column(Text)  # counted in the profile (ADR-099)
    hourly_cost_cents: Mapped[int | None] = mapped_column(Integer)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # only the hash of the link's token is kept (like the password links)
    link_token_hash: Mapped[str | None] = mapped_column(Text, unique=True)
    link_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CrmProduct(IdMixin, TimestampMixin, OrgScoped, Base):
    """A product the agents use (detergent, rolls…), with its unit cost."""

    __tablename__ = "crm_products"
    __table_args__ = (
        CheckConstraint("cost_cents >= 0", name="cost"),
        CheckConstraint("price_cents is null or price_cents >= 0", name="price"),
        CheckConstraint("kind in ('product','equipment')", name="kind"),
        CheckConstraint("alert_qty is null or alert_qty >= 0", name="alert_qty"),
        CheckConstraint("reorder_qty is null or reorder_qty > 0", name="reorder_qty"),
        CheckConstraint("ownership is null or ownership in ('owned','rented')", name="ownership"),
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    cost_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    price_cents: Mapped[int | None] = mapped_column(Integer)  # lot 3: its sale price, when set
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # lot 4 (ADR-061): a product is used up, equipment comes back (never counted out)
    kind: Mapped[str] = mapped_column(
        Text, nullable=False, default="product", server_default="product"
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_suppliers.id", ondelete="SET NULL"), index=True
    )
    supplier_ref: Mapped[str | None] = mapped_column(Text)
    storage: Mapped[str | None] = mapped_column(Text)  # « A2 », « Camionnette 1 »
    stock_qty: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal(0), server_default="0"
    )
    alert_qty: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    reorder_qty: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    # what a buyer asks about it (ADR-099): the profile takes it from here
    brand: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    usage: Mapped[str | None] = mapped_column(Text)
    standard: Mapped[str | None] = mapped_column(Text)
    sheet_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    sheet_date: Mapped[date | None] = mapped_column(Date)
    category: Mapped[str | None] = mapped_column(Text)  # « autolaveuse »
    noise_db: Mapped[int | None] = mapped_column(SmallInteger)
    last_check_on: Mapped[date | None] = mapped_column(Date)
    ownership: Mapped[str | None] = mapped_column(Text)


class CrmSlot(IdMixin, TimestampMixin, OrgScoped, Base):
    """One line of a contract's rhythm: a weekday, a start, a duration, the usual agents."""

    __tablename__ = "crm_slots"
    __table_args__ = (
        CheckConstraint("weekday between 0 and 6", name="weekday"),
        CheckConstraint("duration_minutes between 15 and 1440", name="duration"),
    )

    contract_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm_contracts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)  # 0 = Monday
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    agent_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, default=list, server_default="{}"
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class CrmProject(IdMixin, TimestampMixin, OrgScoped, Base):
    """A one-off work (« chantier »): its dates are visits."""

    __tablename__ = "crm_projects"
    __table_args__ = (
        CheckConstraint("status in ('planned','in_progress','done','cancelled')", name="status"),
        Index(
            "uq_crm_projects_quote_id",
            "quote_id",
            unique=True,
            postgresql_where=text("quote_id is not null"),
        ),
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
    title: Mapped[str] = mapped_column(Text, nullable=False)
    quote_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("quotes.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="planned", server_default="planned"
    )
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class CrmVisit(IdMixin, TimestampMixin, OrgScoped, Base):
    """A visit of a contract or a date of a project (exactly one of the two)."""

    __tablename__ = "crm_visits"
    __table_args__ = (
        CheckConstraint(
            "(contract_id is null) <> (project_id is null)", name="contract_or_project"
        ),
        CheckConstraint("duration_minutes between 15 and 1440", name="duration"),
        CheckConstraint("status in ('planned','done','cancelled')", name="status"),
        Index("ix_crm_visits_org_id_day", "org_id", "day"),
        Index(
            "uq_crm_visits_slot_id_slot_date",
            "slot_id",
            "slot_date",
            unique=True,
            postgresql_where=text("slot_id is not null"),
        ),
    )

    contract_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_contracts.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_projects.id", ondelete="CASCADE"), index=True
    )
    day: Mapped[date] = mapped_column(Date, nullable=False)  # Paris
    start_time: Mapped[time] = mapped_column(Time, nullable=False)  # Paris
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="planned", server_default="planned"
    )
    # the slot and the date it gave: a visit of the rhythm is never made twice
    slot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_slots.id", ondelete="SET NULL")
    )
    slot_date: Mapped[date | None] = mapped_column(Date)
    edited: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # cancelled because its work was finished or cancelled: « Rouvrir » takes it back
    closed_by_work: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    office_note: Mapped[str | None] = mapped_column(Text)
    agent_note: Mapped[str | None] = mapped_column(Text)


class CrmVisitAgent(IdMixin, TimestampMixin, OrgScoped, Base):
    """An agent on a visit, and its clock (arrival, departure)."""

    __tablename__ = "crm_visit_agents"
    __table_args__ = (
        UniqueConstraint("visit_id", "agent_id", name="uq_crm_visit_agents_visit_id_agent_id"),
    )

    visit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm_visits.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm_agents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    corrected: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )


class CrmUsage(IdMixin, TimestampMixin, OrgScoped, Base):
    """A product used on a visit."""

    __tablename__ = "crm_usages"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity"),)

    visit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm_visits.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_agents.id", ondelete="SET NULL")
    )
