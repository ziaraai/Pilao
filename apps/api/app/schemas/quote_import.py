"""« Importer un devis » (ADR-080): what was read, and what the company saves of it."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.schemas.crm import ClientIn, LostReason, QuoteStage, no_total_below_zero
from app.schemas.quotes import AddedLineIn, QuoteNumber

ImportStatus = Literal["reading", "ready", "error", "saved"]


class FoundLineOut(BaseModel):
    label: str
    unit: str
    quantity: str
    price_cents: int
    option: bool = False


class NoteOut(BaseModel):
    on: str  # « number », « client.name », « lines.2 », « vat », « total », « file »
    text: str
    serious: bool = False  # an amount that does not hold: read on the screen, with the file


class FoundOut(BaseModel):
    client: dict[str, str]
    site_address: str | None
    title: str | None
    number: str | None
    issued_on: date | None
    validity_days: int
    lines: list[FoundLineOut]
    vat_bp: int
    total_ht_cents: int
    written_ht_cents: int | None
    written_ttc_cents: int | None
    notes: list[NoteOut]


class SameClientOut(BaseModel):
    id: uuid.UUID
    name: str


class QuoteImportOut(BaseModel):
    id: uuid.UUID
    status: ImportStatus
    error: str | None
    file_id: uuid.UUID
    filename: str
    mime: str
    photo: bool
    created_at: datetime
    found: FoundOut | None
    clients: list[SameClientOut]  # the clients of the CRM this one may be, the likeliest first
    number_taken: str | None  # the quote that already has this number
    quote_id: uuid.UUID | None


class QuoteImportSaveIn(BaseModel):
    """What the company checked. ``client_id``: a client it has (its empty fields are filled
    with ``client``); without it, ``client`` is created."""

    client_id: uuid.UUID | None = None
    client: ClientIn | None = None
    contact_name: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None
    ) = None
    site_address: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None
    ) = None
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    number: QuoteNumber | None = None  # empty: Pilao's own number
    issued_on: date
    validity_days: int = Field(default=30, ge=1, le=365)
    vat_bp: int = Field(default=2000, ge=0, le=10_000)
    lines: list[AddedLineIn] = Field(min_length=1, max_length=50)
    global_price: bool = False
    stage: QuoteStage = "draft"
    lost_reason: LostReason | None = None

    @model_validator(mode="after")
    def _whole(self) -> "QuoteImportSaveIn":
        if self.client_id is None and self.client is None:
            raise ValueError("Indiquez le client.")
        no_total_below_zero(self.lines)
        if self.stage == "lost" and self.lost_reason is None:
            raise ValueError("Indiquez pourquoi le devis est perdu.")
        if self.stage != "lost":
            self.lost_reason = None
        return self
