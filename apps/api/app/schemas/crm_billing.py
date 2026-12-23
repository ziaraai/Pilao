"""The CRM module, lot 3 (ADR-060): billing settings, invoices, payments, statistics."""

import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from stdnum import iban as std_iban
from stdnum.eu import vat as eu_vat
from stdnum.exceptions import ValidationError

from app.db.models.crm_billing import DEFAULT_PENALTY
from app.domain.crm_billing import VAT_RATES, InvoiceState

Text200 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Text1000 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
VatRegime = Literal["normal", "franchise"]
_BIC = re.compile(r"^[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?$")
_PREFIX = re.compile(r"^[A-Z0-9]{1,10}$")


def _blank_to_none(value: object) -> object:
    if isinstance(value, str) and not value.strip():
        return None
    return value


def clean_vat_number(value: str | None) -> str | None:
    """An EU VAT number, compact and upper-case, or a refusal."""
    if value is None:
        return None
    try:
        return str(eu_vat.validate(value.upper()))
    except ValidationError as exc:
        raise ValueError("Numéro de TVA intracommunautaire invalide.") from exc


class BillingSettingsIn(BaseModel):
    """What an invoice says beyond the company's identity (Profil → Identité)."""

    vat_number: str | None = None
    capital: Text200 | None = None
    registry: Text200 | None = None  # « RCS Lyon 732 829 320 » or « RM 69 »
    iban: str | None = None
    bic: str | None = None
    payment_days: int = Field(default=30, ge=0, le=60)
    penalty_text: Text200 = DEFAULT_PENALTY
    vat_regime: VatRegime = "normal"
    vat_on_debits: bool = False
    products_markup_bp: int = Field(default=0, ge=0, le=100_000)
    mediator: Text1000 | None = None
    insurer: Text200 | None = None
    invoice_prefix: str = "F"
    start_seq: int | None = Field(default=None, ge=1, le=999_999)
    footer: Text1000 | None = None

    @field_validator(
        "vat_number",
        "capital",
        "registry",
        "iban",
        "bic",
        "mediator",
        "insurer",
        "footer",
        mode="before",
    )
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator("penalty_text", mode="before")
    @classmethod
    def _penalty(cls, value: object) -> object:
        return _blank_to_none(value) or DEFAULT_PENALTY

    @field_validator("vat_number")
    @classmethod
    def _vat(cls, value: str | None) -> str | None:
        return clean_vat_number(value)

    @field_validator("iban")
    @classmethod
    def _iban(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return str(std_iban.format(std_iban.validate(value.upper())))
        except ValidationError as exc:
            raise ValueError("IBAN invalide.") from exc

    @field_validator("bic")
    @classmethod
    def _bic(cls, value: str | None) -> str | None:
        if value is None:
            return None
        bic = re.sub(r"\s+", "", value).upper()
        if not _BIC.match(bic):
            raise ValueError("BIC invalide : 8 ou 11 lettres et chiffres.")
        return bic

    @field_validator("invoice_prefix", mode="before")
    @classmethod
    def _prefix(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        prefix = value.strip().upper()
        if not _PREFIX.match(prefix):
            raise ValueError("Préfixe : 1 à 10 lettres ou chiffres.")
        if prefix == "AV":
            raise ValueError("« AV » est réservé aux avoirs.")
        return prefix


class BillingSettingsOut(BaseModel):
    vat_number: str | None
    capital: str | None
    registry: str | None
    iban: str | None
    bic: str | None
    payment_days: int
    penalty_text: str
    vat_regime: VatRegime
    vat_on_debits: bool
    products_markup_bp: int
    mediator: str | None
    insurer: str | None
    invoice_prefix: str
    start_seq: int | None
    footer: str | None
    last_number: str | None  # the last invoice issued this year
    next_number: str  # the number the next invoice will take


# ---------- invoices -----------------------------------------------------------------------

InvoiceKind = Literal["contract", "quote", "project", "free", "credit"]
InvoiceStatus = Literal["draft", "issued", "cancelled"]
InvoiceFilter = Literal["draft", "to_collect", "late", "paid", "all"]
LineOrigin = Literal["free", "contract", "quote", "deduction", "hours", "product", "credit"]
PaymentMethod = Literal["transfer", "cheque", "cash", "card", "direct_debit"]
QuotePart = Literal["advance", "progress", "balance"]
FileStatus = Literal["none", "making", "ready", "error"]
SentHow = Literal["email", "manual", "chorus"]
MAX_LINES = 100


class InvoiceLineIn(BaseModel):
    """A line of an invoice. A negative price is a deduction (an advance already billed, a
    discount); the unit is free (« litre » for a product), the screen offers the usual ones."""

    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    unit: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    quantity: Decimal = Field(gt=0, le=Decimal(10**9), decimal_places=3)
    price_cents: int = Field(ge=-(10**11), le=10**11)
    vat_bp: int = 2000
    origin: Literal["free", "contract", "quote", "deduction", "hours", "product"] = "free"
    flag: Literal["no_price"] | None = None

    @field_validator("quantity", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return value.replace(",", ".").strip() if isinstance(value, str) else value

    @field_validator("vat_bp")
    @classmethod
    def _vat_rate(cls, value: int) -> int:
        if value not in VAT_RATES:
            raise ValueError("Taux de TVA : 20, 10, 5,5, 2,1 ou 0 %.")
        return value

    def stored(self) -> dict[str, object]:
        return {
            "label": " ".join(self.label.split()),
            "unit": self.unit,
            "quantity": format(self.quantity.normalize(), "f"),
            "price_cents": self.price_cents,
            "vat_bp": self.vat_bp,
            "origin": self.origin,
            # « sans prix » stays only while nobody typed a price
            "flag": "no_price" if self.flag == "no_price" and self.price_cents == 0 else None,
        }


class InvoiceIn(BaseModel):
    client_id: uuid.UUID
    site_id: uuid.UUID | None = None
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    period_start: date | None = None
    period_end: date | None = None
    lines: list[InvoiceLineIn] = Field(min_length=1, max_length=MAX_LINES)
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    engagement_number: Text200 | None = None
    service_code: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None
    ) = None
    reverse_charge: bool = False  # « Autoliquidation » (sous-traitance du BTP)

    @field_validator("note", "engagement_number", "service_code", mode="before")
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)

    @model_validator(mode="after")
    def _period(self) -> "InvoiceIn":
        if (self.period_start is None) != (self.period_end is None):
            raise ValueError("La période a un début et une fin.")
        if self.period_start and self.period_end and self.period_end < self.period_start:
            raise ValueError("La fin de la période est avant son début.")
        return self


class InvoiceLineOut(BaseModel):
    label: str
    unit: str
    quantity: str
    price_cents: int
    vat_bp: int
    origin: LineOrigin
    flag: Literal["no_price"] | None
    total_cents: int


class VatRowOut(BaseModel):
    vat_bp: int
    base_cents: int
    vat_cents: int


class MissingOut(BaseModel):
    key: str
    label: str
    href: str  # where it is typed: the Profil or the client's page


class PaymentOut(BaseModel):
    id: uuid.UUID
    paid_on: date
    amount_cents: int
    method: PaymentMethod
    note: str | None
    created_at: datetime


class ReminderOut(BaseModel):
    id: uuid.UUID
    sent_at: datetime
    sent_to: str
    level: int


class InvoiceOut(BaseModel):
    id: uuid.UUID
    kind: InvoiceKind
    status: InvoiceStatus
    state: InvoiceState
    late: bool
    number: str | None
    title: str
    client_id: uuid.UUID
    client_name: str
    client_kind: str
    site_id: uuid.UUID | None
    contract_id: uuid.UUID | None
    quote_id: uuid.UUID | None
    project_id: uuid.UUID | None
    credited_invoice_id: uuid.UUID | None  # an avoir: the invoice it cancels
    credit_note_id: uuid.UUID | None  # a cancelled invoice: its avoir
    credited_number: str | None
    quote_part: QuotePart | None
    period_start: date | None
    period_end: date | None
    issued_on: date | None
    due_on: date | None
    lines: list[InvoiceLineOut]
    vat: list[VatRowOut]
    total_ht_cents: int
    total_vat_cents: int
    total_ttc_cents: int
    paid_cents: int
    remaining_cents: int
    note: str | None
    engagement_number: str | None
    service_code: str | None
    reverse_charge: bool
    file_status: FileStatus
    file_error: str | None
    sent_at: datetime | None
    sent_to: str | None
    sent_how: SentHow | None
    missing: list[MissingOut]
    payments: list[PaymentOut]
    reminders: list[ReminderOut]
    reminder_due: int | None  # the reminder to propose (1 or 2)
    by_assistant: bool = False  # drafted by the assistant: said while it is a draft (ADR-069)
    created_at: datetime


class InvoiceItemOut(BaseModel):
    id: uuid.UUID
    kind: InvoiceKind
    state: InvoiceState
    late: bool
    number: str | None
    title: str
    client_id: uuid.UUID
    client_name: str
    issued_on: date | None
    due_on: date | None
    total_ht_cents: int
    total_ttc_cents: int
    remaining_cents: int
    created_at: datetime


class InvoiceStatsOut(BaseModel):
    draft_count: int
    draft_ht_cents: int
    to_collect_ttc_cents: int
    late_count: int
    late_ttc_cents: int
    collected_month_cents: int


class InvoicesOut(BaseModel):
    stats: InvoiceStatsOut
    items: list[InvoiceItemOut]


class InvoiceDownloadIn(BaseModel):
    format: Literal["pdf", "docx"]


class ContractInvoiceIn(BaseModel):
    """The day whose period (month, quarter, year) of the contract is billed."""

    day: date


class QuotePartIn(BaseModel):
    """An advance (a share or an amount), a progress invoice (the share done) or the balance."""

    part: QuotePart
    percent_bp: Annotated[int, Field(ge=1, le=10_000)] | None = None
    amount_cents: Annotated[int, Field(gt=0, le=10**11)] | None = None

    @model_validator(mode="after")
    def _one_way(self) -> "QuotePartIn":
        if self.part == "advance" and (self.percent_bp is None) == (self.amount_cents is None):
            raise ValueError("Un acompte se donne en pourcentage ou en montant, pas les deux.")
        if self.part == "progress" and (self.percent_bp is None or self.amount_cents is not None):
            raise ValueError("Une situation se donne en pourcentage.")
        if self.part == "balance" and (
            self.percent_bp is not None or self.amount_cents is not None
        ):
            raise ValueError("Le solde se calcule seul.")
        return self


class QuoteBillingOut(BaseModel):
    """What an accepted quote has been invoiced so far."""

    agreed_cents: int | None  # HT, options left out; None: the quote has no total
    invoiced_cents: int  # issued invoices, cancelled ones and credit notes left out
    drafts_cents: int
    remaining_cents: int | None  # what can still be invoiced (drafts counted)
    invoices: list[InvoiceItemOut]


class ProjectTimeIn(BaseModel):
    start: date
    end: date

    @model_validator(mode="after")
    def _order(self) -> "ProjectTimeIn":
        if self.end < self.start:
            raise ValueError("La fin est avant le début.")
        return self


class ProjectProductOut(BaseModel):
    name: str
    unit: str
    quantity: str
    price_cents: int | None  # its sale price; None: no price nor cost


class ProjectTimeOut(BaseModel):
    """The preview of « Facturer le temps passé »."""

    start: date
    end: date
    minutes: int
    rate_cents: int | None  # the quote's hour price, else the Profile's rate
    products: list[ProjectProductOut]


class PaymentIn(BaseModel):
    """A payment received (the date is checked against today in Paris by the service)."""

    paid_on: date
    amount_cents: Annotated[int, Field(ge=1, le=10**13)]
    method: PaymentMethod
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None

    @field_validator("note", mode="after")
    @classmethod
    def _blank(cls, value: str | None) -> str | None:
        return value or None


MailPurpose = Literal["send", "reminder"]


class RecipientOut(BaseModel):
    name: str
    email: str


class EmailDraftOut(BaseModel):
    """The e-mail proposed: the user reads it, changes it, then sends it."""

    to: str | None
    recipients: list[RecipientOut]
    subject: str
    message: str
    level: int | None  # the reminder's level (1: « Rappel », 2 and more: « Deuxième relance »)


class InvoiceMailIn(BaseModel):
    to: EmailStr
    subject: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class MarkSentIn(BaseModel):
    """Sent another way: by post or by hand (« manual »), or put on Chorus Pro."""

    how: Literal["manual", "chorus"]
