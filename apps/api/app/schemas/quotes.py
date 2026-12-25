"""The company's quote for a consultation (ADR-052)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator


class InclusionItem(BaseModel):
    """One bullet of « Prestations comprises »: its CCTP page, or none when the company wrote it."""

    text: str = Field(min_length=1, max_length=400)
    file: str | None = Field(default=None, max_length=300)
    page: int | None = Field(default=None, ge=1, le=10_000)

    @field_validator("text")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("texte vide")
        return value.strip()


QuoteNumber = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]
PRICE_UNITS = ("m²", "ml", "m³", "heure", "jour", "forfait", "u", "passage", "mois")


class AddedLineIn(BaseModel):
    """A line the company types in its quote (30/11): a forfait, a service not in the file."""

    label: str = Field(min_length=1, max_length=300)
    unit: str
    quantity: Decimal = Field(default=Decimal(1), gt=0, le=Decimal(10**9), decimal_places=3)
    price_cents: int = Field(ge=-(10**11), le=10**11)  # below zero: a discount (ADR-080)
    option: bool = False  # priced apart, out of the total
    keep: bool = False  # « Garder dans ma liste de prix »
    cost_cents: int | None = Field(default=None, ge=0, le=10**11)  # CRM: its unit cost

    @field_validator("label")
    @classmethod
    def _label(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("désignation vide")
        return " ".join(value.split())

    @field_validator("unit")
    @classmethod
    def _unit(cls, value: str) -> str:
        if value not in PRICE_UNITS:
            raise ValueError("unité inconnue")
        return value

    @field_validator("quantity", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return value.replace(",", ".").strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _discount(self) -> "AddedLineIn":
        if self.price_cents < 0:
            if self.keep:
                raise ValueError("une remise ne se garde pas dans la liste de prix")
            if self.option:
                raise ValueError("une remise ne se met pas en option")
            self.cost_cents = 0  # it costs nothing: the margin stays known
        return self

    def stored(self) -> dict[str, object]:
        line: dict[str, object] = {
            "label": self.label,
            "unit": self.unit,
            "quantity": format(self.quantity.normalize(), "f"),
            "price_cents": self.price_cents,
            "option": self.option,
        }
        if self.cost_cents is not None:  # hours take the labour cost when read, never here
            line["cost_cents"] = self.cost_cents
        return line


class AddedLineOut(BaseModel):
    label: str
    unit: str
    quantity: str
    price_cents: int
    option: bool = False
    cost_cents: int | None = None


class QuoteIn(BaseModel):
    summarize: bool = True  # read the CCTP again (paid) — else only rebuild the files (free)
    number: QuoteNumber | None = None  # the company's own number; empty: Pilao's (25/11)
    added_lines: list[AddedLineIn] | None = Field(default=None, max_length=50)
    global_price: bool | None = None


class QuoteSettingsIn(BaseModel):
    validity_days: int | None = Field(default=None, ge=1, le=365)
    vat_bp: int | None = Field(default=None, ge=0, le=10_000)  # 2000 = 20 %
    deposit_bp: int | None = Field(default=None, ge=0, le=10_000)  # 3000 = 30 %
    inclusions: list[InclusionItem] | None = Field(default=None, max_length=20)
    number: QuoteNumber | None = None  # "" goes back to Pilao's number
    added_lines: list[AddedLineIn] | None = Field(default=None, max_length=50)
    global_price: bool | None = None


class QuoteOut(BaseModel):
    id: uuid.UUID
    number: str
    # its number in the company's series, back when the field is emptied; none: it never took one
    proposed_number: str | None
    status: Literal["drafting", "ready", "error"]
    error: str | None
    inclusions: list[InclusionItem]
    validity_days: int
    vat_bp: int
    deposit_bp: int = 0  # asked with the order, a share of the total with VAT
    total_ht_cents: int | None  # None: unit prices only
    vat_cents: int | None
    total_ttc_cents: int | None
    options_total_cents: int
    has_pdf: bool
    has_docx: bool
    stale: bool  # the prices changed since the files were made
    added_lines: list[AddedLineOut] = []
    global_price: bool = False
    updated_at: datetime


class QuoteStateOut(BaseModel):
    quote: QuoteOut | None
    blocking: str | None  # why a quote cannot be prepared now
    blocking_code: str | None = None  # no_prices: a lump-sum quote of typed lines is possible
    cctp: bool  # a CCTP to read: « Prestations comprises » (paid)
    next_number: str | None = None  # before the first preparation: the number proposed
    price_file: bool = False  # a price file read: else the typed lines are the whole quote


class QuoteDownloadIn(BaseModel):
    format: Literal["pdf", "docx", "zip"]


class ConsultationPriceFileOut(BaseModel):
    dce_file_id: uuid.UUID
    path: str
    reason: str = ""


class ConsultationReadStateOut(BaseModel):
    """The reading of a consultation's documents (25/11): « none » before the first one."""

    status: Literal["none", "reading", "ready", "error", "waiting_credits"]
    error: str | None = None
    found: list[str] = []  # the facts read in the documents (their names)
    price_files: list[ConsultationPriceFileOut] = []  # the documents of quantities proposed
    updated_at: datetime | None = None
