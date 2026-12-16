"""The CRM module, lot 1 (ADR-058): clients, quotes, contracts, dashboard."""

import re
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.schemas.auth import siret_ok
from app.schemas.quotes import AddedLineIn, QuoteNumber, QuoteOut

ClientKind = Literal["company", "public", "individual"]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]


def _blank_to_none(value: object) -> object:
    """A field emptied on the screen comes as "": it means « nothing »."""
    if isinstance(value, str) and not value.strip():
        return None
    return value


class ClientIn(BaseModel):
    kind: ClientKind = "company"
    name: Name
    siret: str | None = None
    address_line: Short | None = None
    postal_code: Annotated[str, StringConstraints(strip_whitespace=True, max_length=10)] | None = (
        None
    )
    city: Short | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None
    email: EmailStr | None = None
    notes: Long | None = None

    @field_validator(
        "siret", "address_line", "postal_code", "city", "phone", "email", "notes", mode="before"
    )
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator("siret")
    @classmethod
    def _siret(cls, value: str | None) -> str | None:
        if value is None:
            return None
        digits = re.sub(r"\s+", "", value)
        if not siret_ok(digits):
            raise ValueError("SIRET invalide : 14 chiffres attendus.")
        return digits


class ContactIn(BaseModel):
    name: Name
    role: Short | None = None
    email: EmailStr | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None

    @field_validator("role", "email", "phone", mode="before")
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    role: str | None
    email: str | None
    phone: str | None


class SiteIn(BaseModel):
    name: Name
    address_line: Short | None = None
    postal_code: Annotated[str, StringConstraints(strip_whitespace=True, max_length=10)] | None = (
        None
    )
    city: Short | None = None

    @field_validator("address_line", "postal_code", "city", mode="before")
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)


class SiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    address_line: str | None
    postal_code: str | None
    city: str | None


class NoteIn(BaseModel):
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    body: str
    created_at: datetime


class HistoryItemOut(BaseModel):
    """One line of a client's history: a quote, a contract, a dossier or a note."""

    kind: Literal["quote", "contract", "bid", "note"]
    id: uuid.UUID
    at: datetime
    title: str
    detail: str | None = None


class ClientItemOut(BaseModel):
    id: uuid.UUID
    kind: ClientKind
    name: str
    city: str | None
    phone: str | None
    open_quotes: int  # draft or sent
    active_contracts: int
    signed_ht_cents: int  # accepted quotes + active contracts over a year


class ClientOut(BaseModel):
    id: uuid.UUID
    kind: ClientKind
    name: str
    siret: str | None
    address_line: str | None
    postal_code: str | None
    city: str | None
    phone: str | None
    email: str | None
    notes: str | None
    archived_at: datetime | None
    contacts: list[ContactOut]
    sites: list[SiteOut]
    history: list[HistoryItemOut]


class CompanyFoundOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    siret: str
    name: str
    address_line: str | None
    postal_code: str | None
    city: str | None


class CompanySearchOut(BaseModel):
    """``available=False``: the registry could not be asked; the user types the client in."""

    available: bool
    results: list[CompanyFoundOut] = Field(default_factory=list)


# ---------- quotes (one register with the consultations' quotes) ----------------------------

QuoteStage = Literal["draft", "sent", "accepted", "lost"]
LostReason = Literal["price", "delay", "competitor", "no_follow_up", "other"]


class CrmQuoteIn(BaseModel):
    """A quote made in the CRM: a client, an object and its lines (a lump-sum quote)."""

    client_id: uuid.UUID
    site_id: uuid.UUID | None = None
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    lines: list[AddedLineIn] = Field(min_length=1, max_length=50)
    validity_days: int = Field(default=30, ge=1, le=365)
    vat_bp: int = Field(default=2000, ge=0, le=10_000)  # 2000 = 20 %
    number: QuoteNumber | None = None  # the company's own number; "" goes back to Pilao's
    global_price: bool = False


class StageIn(BaseModel):
    stage: QuoteStage
    lost_reason: LostReason | None = None

    @model_validator(mode="after")
    def _reason(self) -> "StageIn":
        if self.stage == "lost" and self.lost_reason is None:
            raise ValueError("Indiquez pourquoi le devis est perdu.")
        if self.stage != "lost":
            self.lost_reason = None
        return self


class CrmQuoteOut(QuoteOut):
    client_id: uuid.UUID | None
    client_name: str | None
    site_id: uuid.UUID | None
    title: str | None
    stage: QuoteStage
    sent_at: datetime | None
    decided_at: datetime | None
    lost_reason: LostReason | None
    issued_on: date | None
    valid_until: date | None
    flags: list[Literal["follow_up", "expiring", "expired"]]
    margin_bp: int | None  # None: a cost is missing, or the quote has a price file
    costs_missing: bool  # a line without cost price: the margin waits for it
    bid_id: uuid.UUID | None  # a consultation's quote: changed in its dossier
    contract_id: uuid.UUID | None


class CrmQuoteStatsOut(BaseModel):
    pending_count: int  # sent, waiting for an answer
    pending_ht_cents: int
    accepted_year_ht_cents: int  # accepted this calendar year (Paris)
    success_rate_bp: int | None  # accepted ÷ (accepted + lost), last 12 months
    average_margin_bp: int | None  # accepted with their costs, last 12 months


class CrmQuotesOut(BaseModel):
    stats: CrmQuoteStatsOut
    items: list[CrmQuoteOut]
