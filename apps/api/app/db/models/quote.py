"""The company's own quote for a consultation (ADR-052)."""

import uuid
from datetime import date, datetime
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
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin


class Quote(IdMixin, TimestampMixin, OrgScoped, Base):
    """A quote, numbered in the company's own way (« D-2026-0001 », ADR-090): one per
    consultation, or made in the CRM for a client without any dossier (ADR-058)."""

    __tablename__ = "quotes"
    __table_args__ = (
        UniqueConstraint("bid_id", name="uq_quotes_bid_id"),
        UniqueConstraint("org_id", "year", "seq", name="uq_quotes_org_id_year_seq"),
        Index("uq_quotes_org_id_base_number", "org_id", "base_number", unique=True),
        CheckConstraint("deposit_bp between 0 and 10000", name="deposit"),
        CheckConstraint("status in ('drafting','ready','error')", name="status"),
        CheckConstraint("validity_days between 1 and 365", name="validity"),
        CheckConstraint("vat_bp between 0 and 10000", name="vat"),
        CheckConstraint("stage in ('draft','sent','accepted','lost')", name="stage"),
        CheckConstraint(
            "lost_reason is null or lost_reason in "
            "('price','delay','competitor','no_follow_up','other')",
            name="lost_reason",
        ),
    )

    # None: a quote of the CRM, made for a client without any dossier (ADR-058)
    bid_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bids.id", ondelete="CASCADE")
    )
    client_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_clients.id", ondelete="SET NULL"), index=True
    )
    site_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_sites.id", ondelete="SET NULL")
    )
    title: Mapped[str | None] = mapped_column(Text)  # the object of a quote without dossier
    # where the sale stands (CRM), apart from ``status``, the making of its files
    stage: Mapped[str] = mapped_column(
        Text, nullable=False, default="draft", server_default="draft"
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_to: Mapped[str | None] = mapped_column(Text)  # by e-mail from Pilao; null: otherwise
    # ADR-077: {to, subject, message, user_id}: leaves as soon as the PDF is ready
    mail_waiting: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lost_reason: Mapped[str | None] = mapped_column(Text)
    issued_on: Mapped[date | None] = mapped_column(Date)  # the date of its document (Paris)
    # a quote made before Pilao (ADR-080): its own date, kept, and the file it came from
    dated_on: Mapped[date | None] = mapped_column(Date)
    source_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    total_ht_cents: Mapped[int | None] = mapped_column(BigInteger)  # set with its files
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    # its place in the series and its number there, written once for good (ADR-090); none while
    # the quote has the company's own number and never took one of the series
    seq: Mapped[int | None] = mapped_column(Integer)
    base_number: Mapped[str | None] = mapped_column(Text)
    # the number typed by the company (its office software, 25/11): shown instead
    custom_number: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="drafting")
    error: Mapped[str | None] = mapped_column(Text)
    # what the CCTP asks for the rubriques priced, each with its source (file, page)
    inclusions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    validity_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    vat_bp: Mapped[int] = mapped_column(Integer, nullable=False, default=2000)  # 20,00 %
    # asked with the order, a share of the total with VAT (3000 = 30 %)
    deposit_bp: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    docx_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    # the quote and the client's price file filled, together (made with the quote)
    zip_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    # lines the company typed (30/11): [{label, unit, quantity, price_cents, option}], after
    # the price file's under « Prestations complémentaires », or the whole lump-sum quote
    added_lines: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    # the PDF shows the services without unit prices and one « Prix global et forfaitaire »
    global_price: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # the fingerprint of the priced table the files were made from (domain/quote.fingerprint)
    priced_hash: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    # drafted by the assistant at someone's request (ADR-069): said on its page while a draft
    by_assistant: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    @property
    def number(self) -> str:
        return self.custom_number or self.base_number or ""
