"""Chiffrage (ADR-049): the company's rates and each price file of a dossier."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin


class PricingRates(IdMixin, TimestampMixin, OrgScoped, Base):
    """The company's hourly rate and surcharges (one row per company, Profil)."""

    __tablename__ = "pricing_rates"
    __table_args__ = (
        UniqueConstraint("org_id", name="uq_pricing_rates_org_id"),
        CheckConstraint("hourly_rate_cents is null or hourly_rate_cents > 0", name="rate"),
        CheckConstraint("labour_cost_cents is null or labour_cost_cents > 0", name="labour_cost"),
    )

    hourly_rate_cents: Mapped[int | None] = mapped_column(Integer)
    night_pct: Mapped[int | None] = mapped_column(Integer)
    sunday_pct: Mapped[int | None] = mapped_column(Integer)
    holiday_pct: Mapped[int | None] = mapped_column(Integer)
    labour_cost_cents: Mapped[int | None] = mapped_column(Integer)  # CRM: wages and charges


class PriceSheet(IdMixin, TimestampMixin, OrgScoped, Base):
    """One price file of a dossier (BPU, DPGF, DQE): its lines and what the company typed."""

    __tablename__ = "price_sheets"
    __table_args__ = (
        UniqueConstraint("dce_file_id", name="uq_price_sheets_dce_file_id"),
        CheckConstraint("status in ('reading','ready','error')", name="status"),
        CheckConstraint("mode in ('grid','document')", name="mode"),
    )

    bid_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bids.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dce_file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("dce_files.id", ondelete="CASCADE"), nullable=False
    )
    # the .xlsx filled: the buyer's file, or its conversion from .xls / .ods
    source_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    # the last filled copy handed out (replaced at each download)
    filled_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="reading")
    error: Mapped[str | None] = mapped_column(Text)
    # grid: an Excel file filled cell by cell; document: a PDF or Word file read page by page,
    # whose prices go to a DPGF Pilao writes (25/11)
    mode: Mapped[str] = mapped_column(Text, nullable=False, default="grid", server_default="grid")
    # read without its own credit: the consultation's reading paid for it (25/11)
    included: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    lines: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    mirrors: Mapped[dict[str, list[str]]] = mapped_column(JSONB, nullable=False, default=dict)
    warnings: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    notes: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    entries: Mapped[dict[str, dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=dict)
    # rubriques the company does not price (a consultation on a whole lot, ADR-052)
    excluded_sections: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    rate_cents: Mapped[int | None] = mapped_column(Integer)  # this dossier's hourly rate
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


PRICE_UNITS = ("m²", "ml", "m³", "heure", "jour", "forfait", "u", "passage", "mois")


class PriceService(IdMixin, TimestampMixin, OrgScoped, Base):
    """One service of « Ma liste de prix » (Profil): its unit and its price HT (ADR-052)."""

    __tablename__ = "price_services"
    __table_args__ = (
        CheckConstraint("price_cents >= 0", name="price"),
        CheckConstraint("cost_cents is null or cost_cents >= 0", name="cost"),
        CheckConstraint(
            "unit in ('m²','ml','m³','heure','jour','forfait','u','passage','mois')", name="unit"
        ),
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    cost_cents: Mapped[int | None] = mapped_column(Integer)  # CRM: its cost price, optional
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class ProductivityRate(IdMixin, TimestampMixin, OrgScoped, Base):
    """One of « Mes cadences » (ADR-062): the m² an hour the company does in a type of room.
    Always typed by the company, never suggested."""

    __tablename__ = "productivity_rates"
    __table_args__ = (CheckConstraint("m2_per_hour > 0", name="m2_per_hour"),)

    name: Mapped[str] = mapped_column(Text, nullable=False)
    m2_per_hour: Mapped[Decimal] = mapped_column(Numeric(9, 2), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class SurfaceRead(IdMixin, TimestampMixin, OrgScoped, Base):
    """The surfaces of a dossier (ADR-062): the zones read in its DCE, corrected or added by
    hand, each tied to its price line."""

    __tablename__ = "surface_reads"
    __table_args__ = (
        UniqueConstraint("bid_id", name="uq_surface_reads_bid_id"),
        CheckConstraint("status in ('reading','ready','error')", name="status"),
    )

    bid_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bids.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="ready")
    error: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    # the zones (``domain.surface_hours.Zone``); a zone added by hand has no file
    rows: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    # when the documents were last read (None: zones added by hand only)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
