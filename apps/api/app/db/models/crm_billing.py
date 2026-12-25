"""The CRM module, lot 3 (ADR-060): the company's billing settings, its invoices and credit
notes (Factur-X), the payments received and the reminders sent. An issued invoice never
changes: it is cancelled by a credit note."""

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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin

INVOICE_KINDS = ("contract", "quote", "project", "free", "credit")
INVOICE_STATUSES = ("draft", "issued", "cancelled")
PAYMENT_METHODS = ("transfer", "cheque", "cash", "card", "direct_debit")
DEFAULT_PENALTY = "trois fois le taux d'intérêt légal"


class OrgBillingSettings(IdMixin, TimestampMixin, OrgScoped, Base):
    """What an invoice says about the company beyond its identity: VAT number, capital,
    registry, bank details, terms, numbering. One row per company, written on first save."""

    __tablename__ = "org_billing_settings"
    __table_args__ = (
        CheckConstraint("payment_days between 0 and 60", name="payment_days"),
        CheckConstraint("vat_regime in ('normal','franchise')", name="vat_regime"),
        CheckConstraint("products_markup_bp between 0 and 100000", name="markup"),
        CheckConstraint("start_seq is null or start_seq >= 1", name="start_seq"),
        CheckConstraint("doc_template in ('classique','moderne','epure')", name="doc_template"),
        CheckConstraint("number_year in ('yyyy','yy','none')", name="number_year"),
        CheckConstraint("number_digits between 3 and 8", name="number_digits"),
        CheckConstraint("number_separator in ('-','')", name="number_separator"),
        CheckConstraint("quote_validity_days between 1 and 365", name="quote_validity"),
        CheckConstraint("quote_vat_bp between 0 and 10000", name="quote_vat"),
        CheckConstraint("quote_deposit_bp between 0 and 10000", name="quote_deposit"),
        Index("uq_org_billing_settings_org_id", "org_id", unique=True),
    )

    vat_number: Mapped[str | None] = mapped_column(Text)
    capital: Mapped[str | None] = mapped_column(Text)
    # « registry » is reserved by the declarative base: the column keeps the name
    trade_registry: Mapped[str | None] = mapped_column("registry", Text)
    iban: Mapped[str | None] = mapped_column(Text)
    bic: Mapped[str | None] = mapped_column(Text)
    payment_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=30, server_default="30"
    )
    penalty_text: Mapped[str] = mapped_column(
        Text, nullable=False, default=DEFAULT_PENALTY, server_default=DEFAULT_PENALTY
    )
    vat_regime: Mapped[str] = mapped_column(
        Text, nullable=False, default="normal", server_default="normal"
    )
    vat_on_debits: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    products_markup_bp: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    mediator: Mapped[str | None] = mapped_column(Text)
    insurer: Mapped[str | None] = mapped_column(Text)
    invoice_prefix: Mapped[str] = mapped_column(
        Text, nullable=False, default="F", server_default="F"
    )
    start_year: Mapped[int | None] = mapped_column(Integer)
    start_seq: Mapped[int | None] = mapped_column(Integer)
    footer: Mapped[str | None] = mapped_column(Text)

    # how the documents look (ADR-090): quotes, invoices, credit notes, orders alike
    doc_template: Mapped[str] = mapped_column(
        Text, nullable=False, default="classique", server_default="classique"
    )
    doc_line_numbers: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    doc_section_totals: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    # how the numbers are written, for every series (domain/numbering.py)
    number_year: Mapped[str] = mapped_column(
        Text, nullable=False, default="yyyy", server_default="yyyy"
    )
    number_digits: Mapped[int] = mapped_column(
        Integer, nullable=False, default=4, server_default="4"
    )
    number_separator: Mapped[str] = mapped_column(
        Text, nullable=False, default="-", server_default="-"
    )
    # each series: its prefix, and the number asked for as the first one of a year (the
    # invoices' are ``invoice_prefix``, ``start_year`` and ``start_seq`` above)
    quote_prefix: Mapped[str] = mapped_column(Text, nullable=False, default="D", server_default="D")
    credit_prefix: Mapped[str] = mapped_column(
        Text, nullable=False, default="AV", server_default="AV"
    )
    order_prefix: Mapped[str] = mapped_column(
        Text, nullable=False, default="BC", server_default="BC"
    )
    contract_prefix: Mapped[str] = mapped_column(
        Text, nullable=False, default="C", server_default="C"
    )
    quote_start_year: Mapped[int | None] = mapped_column(Integer)
    quote_start_seq: Mapped[int | None] = mapped_column(Integer)
    credit_start_year: Mapped[int | None] = mapped_column(Integer)
    credit_start_seq: Mapped[int | None] = mapped_column(Integer)
    order_start_year: Mapped[int | None] = mapped_column(Integer)
    order_start_seq: Mapped[int | None] = mapped_column(Integer)
    contract_start_year: Mapped[int | None] = mapped_column(Integer)
    contract_start_seq: Mapped[int | None] = mapped_column(Integer)
    # the numbers typed on quotes before this moment no longer lead: the series does
    quotes_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # what a new quote starts with
    quote_validity_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=30, server_default="30"
    )
    quote_vat_bp: Mapped[int] = mapped_column(
        Integer, nullable=False, default=2000, server_default="2000"
    )
    quote_deposit_bp: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    quote_terms: Mapped[str | None] = mapped_column(Text)  # « Conditions de règlement »
    payment_methods: Mapped[str | None] = mapped_column(Text)  # on quotes and invoices


class CrmInvoice(IdMixin, TimestampMixin, OrgScoped, Base):
    """An invoice or a credit note (``kind = 'credit'``, series ``credit``). A draft changes
    and can be deleted; issued, it gets its number and its frozen mentions for good."""

    __tablename__ = "crm_invoices"
    __table_args__ = (
        CheckConstraint("kind in ('contract','quote','project','free','credit')", name="kind"),
        CheckConstraint("status in ('draft','issued','cancelled')", name="status"),
        CheckConstraint("series in ('invoice','credit')", name="series"),
        CheckConstraint(
            "quote_part is null or quote_part in ('advance','progress','balance')",
            name="quote_part",
        ),
        CheckConstraint("file_status in ('none','making','ready','error')", name="file_status"),
        CheckConstraint(
            "sent_how is null or sent_how in ('email','manual','chorus')", name="sent_how"
        ),
        Index(
            "uq_crm_invoices_org_id_series_year_seq",
            "org_id",
            "series",
            "year",
            "seq",
            unique=True,
            postgresql_where=text("seq is not null"),
        ),
        Index(
            "uq_crm_invoices_org_id_number",
            "org_id",
            "number",
            unique=True,
            postgresql_where=text("number is not null"),
        ),
        Index(
            "uq_crm_invoices_credited_invoice_id",
            "credited_invoice_id",
            unique=True,
            postgresql_where=text("credited_invoice_id is not null"),
        ),
        # one live invoice per contract period: a cancelled one frees the period
        Index(
            "uq_crm_invoices_contract_period",
            "contract_id",
            "period_start",
            unique=True,
            postgresql_where=text("kind = 'contract' and status <> 'cancelled'"),
        ),
    )

    kind: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="draft", server_default="draft"
    )
    series: Mapped[str] = mapped_column(
        Text, nullable=False, default="invoice", server_default="invoice"
    )
    year: Mapped[int | None] = mapped_column(Integer)
    seq: Mapped[int | None] = mapped_column(Integer)
    number: Mapped[str | None] = mapped_column(Text)
    client_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm_clients.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    site_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_sites.id", ondelete="SET NULL")
    )
    contract_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_contracts.id", ondelete="SET NULL"), index=True
    )
    quote_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("quotes.id", ondelete="SET NULL"), index=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_projects.id", ondelete="SET NULL"), index=True
    )
    credited_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_invoices.id", ondelete="RESTRICT")
    )
    quote_part: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    issued_on: Mapped[date | None] = mapped_column(Date)
    due_on: Mapped[date | None] = mapped_column(Date)
    lines: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    note: Mapped[str | None] = mapped_column(Text)
    total_ht_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    total_vat_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    total_ttc_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    # frozen at issue: {"seller": {...}, "buyer": {...}, "terms": {...}, "credited": ...}
    mentions: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    engagement_number: Mapped[str | None] = mapped_column(Text)
    service_code: Mapped[str | None] = mapped_column(Text)
    reverse_charge: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    file_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="none", server_default="none"
    )
    file_error: Mapped[str | None] = mapped_column(Text)
    pdf_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    docx_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_to: Mapped[str | None] = mapped_column(Text)
    # ADR-077: {to, subject, message, user_id}: leaves as soon as the PDF is ready
    mail_waiting: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    sent_how: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    issued_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    # drafted by the assistant at someone's request (ADR-069): said on its page while a draft
    by_assistant: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )


class CrmInvoicePayment(IdMixin, TimestampMixin, OrgScoped, Base):
    """A payment received for an issued invoice (in full or in part)."""

    __tablename__ = "crm_invoice_payments"
    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="amount"),
        CheckConstraint(
            "method in ('transfer','cheque','cash','card','direct_debit')", name="method"
        ),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm_invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    paid_on: Mapped[date] = mapped_column(Date, nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    method: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class CrmInvoiceReminder(IdMixin, TimestampMixin, OrgScoped, Base):
    """A reminder e-mail sent for a late invoice (level 1, then 2)."""

    __tablename__ = "crm_invoice_reminders"
    __table_args__ = (CheckConstraint("level >= 1", name="level"),)

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm_invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sent_to: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[int] = mapped_column(Integer, nullable=False)
