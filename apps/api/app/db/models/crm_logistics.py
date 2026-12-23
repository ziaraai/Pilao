"""The CRM module, lot 4 (ADR-061): the depot's stock and its moves, the suppliers and the
orders sent to them, the lists of what to take on each visit (« à emporter »).

The stock follows what leaves the depot (loaded) and comes in (received, returned, counted);
the margin keeps following what the agents note as used (lot 2): the two never add up."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin

PRODUCT_KINDS = ("product", "equipment")
MOVE_KINDS = ("received", "loaded", "returned", "count", "adjust")
ORDER_STATUSES = ("draft", "ordered", "partial", "received", "cancelled")
PICK_RHYTHMS = ("each", "week", "month")
EXTRA_KINDS = ("added", "missing")


class CrmSupplier(IdMixin, TimestampMixin, OrgScoped, Base):
    """A supplier the company orders from."""

    __tablename__ = "crm_suppliers"
    __table_args__ = (
        CheckConstraint("delay_days is null or delay_days between 0 and 365", name="delay"),
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)
    contact_name: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    delay_days: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CrmOrder(IdMixin, TimestampMixin, OrgScoped, Base):
    """An order to a supplier (« BC-2026-0001 »), delivered to the depot or to a work."""

    __tablename__ = "crm_orders"
    __table_args__ = (
        CheckConstraint(
            "status in ('draft','ordered','partial','received','cancelled')", name="status"
        ),
        CheckConstraint("destination in ('depot','project')", name="destination"),
        CheckConstraint("sent_how is null or sent_how in ('email','other')", name="sent_how"),
        CheckConstraint("file_status in ('none','making','ready','error')", name="file_status"),
        Index(
            "uq_crm_orders_org_id_year_seq",
            "org_id",
            "year",
            "seq",
            unique=True,
            postgresql_where=text("seq is not null"),
        ),
    )

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm_suppliers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    destination: Mapped[str] = mapped_column(
        Text, nullable=False, default="depot", server_default="depot"
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_projects.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="draft", server_default="draft"
    )
    year: Mapped[int | None] = mapped_column(Integer)
    seq: Mapped[int | None] = mapped_column(Integer)
    number: Mapped[str | None] = mapped_column(Text)
    ordered_on: Mapped[date | None] = mapped_column(Date)
    expected_on: Mapped[date | None] = mapped_column(Date)
    delivery_address: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    closed_short: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_to: Mapped[str | None] = mapped_column(Text)
    # ADR-077: {to, subject, message, user_id}: leaves as soon as the PDF is ready
    mail_waiting: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    sent_how: Mapped[str | None] = mapped_column(Text)
    docx_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    pdf_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    file_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="none", server_default="none"
    )
    file_error: Mapped[str | None] = mapped_column(Text)
    total_ht_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class CrmOrderLine(IdMixin, TimestampMixin, OrgScoped, Base):
    """A line of an order: a product of the stock, or a free line (« Gants nitrile »)."""

    __tablename__ = "crm_order_lines"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("unit_cost_cents >= 0", name="unit_cost"),
        CheckConstraint("received_qty >= 0 and received_qty <= quantity", name="received"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_products.id", ondelete="RESTRICT")
    )
    label: Mapped[str] = mapped_column(Text, nullable=False)
    supplier_ref: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    unit_cost_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    received_qty: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal(0), server_default="0"
    )


class CrmStockMove(IdMixin, TimestampMixin, OrgScoped, Base):
    """A change of a product's quantity at the depot (signed)."""

    __tablename__ = "crm_stock_moves"
    __table_args__ = (
        CheckConstraint("kind in ('received','loaded','returned','count','adjust')", name="kind"),
        CheckConstraint("quantity <> 0", name="quantity"),
        Index(
            "ix_crm_stock_moves_org_id_product_id_created_at", "org_id", "product_id", "created_at"
        ),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_products.id", ondelete="RESTRICT"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    order_line_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_order_lines.id", ondelete="SET NULL")
    )
    visit_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_visits.id", ondelete="SET NULL")
    )
    note: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_agents.id", ondelete="SET NULL")
    )


class CrmPickItem(IdMixin, TimestampMixin, OrgScoped, Base):
    """A line of a contract's or a work's list « à emporter » (its rhythm says which visits)."""

    __tablename__ = "crm_pick_items"
    __table_args__ = (
        CheckConstraint(
            "(contract_id is null) <> (project_id is null)", name="contract_or_project"
        ),
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("rhythm in ('each','week','month')", name="rhythm"),
    )

    contract_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_contracts.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_projects.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    rhythm: Mapped[str] = mapped_column(Text, nullable=False, default="each", server_default="each")
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class CrmPickExtra(IdMixin, TimestampMixin, OrgScoped, Base):
    """A line added to one visit by the office, or a « missing » reported by an agent for a
    contract or a work (it goes to its next planned visit until it is loaded)."""

    __tablename__ = "crm_pick_extras"
    __table_args__ = (
        CheckConstraint(
            "(kind = 'added' and visit_id is not null and contract_id is null"
            " and project_id is null)"
            " or (kind = 'missing' and visit_id is null"
            " and (contract_id is null) <> (project_id is null))",
            name="target",
        ),
        CheckConstraint("quantity > 0", name="quantity"),
    )

    visit_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_visits.id", ondelete="CASCADE"), index=True
    )
    contract_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_contracts.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_projects.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    reported_visit_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_visits.id", ondelete="SET NULL")
    )
    loaded_visit_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_visits.id", ondelete="SET NULL")
    )
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_agents.id", ondelete="SET NULL")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class CrmPickLoad(IdMixin, TimestampMixin, OrgScoped, Base):
    """A product loaded for a visit (one per product and visit)."""

    __tablename__ = "crm_pick_loads"
    __table_args__ = (
        UniqueConstraint("visit_id", "product_id", name="uq_crm_pick_loads_visit_id_product_id"),
        CheckConstraint("quantity > 0", name="quantity"),
    )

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
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
