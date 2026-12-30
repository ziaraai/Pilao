"""Chiffrage (ADR-049): the company's rates and the price files of a dossier."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.surfaces import CadenceOut, EstimateOut, SurfacesOut


class RatesIn(BaseModel):
    """Empty fields are allowed: a missing rate leaves the prices that need it to fill."""

    hourly_rate_cents: int | None = Field(default=None, gt=0, le=100_000)
    night_pct: int | None = Field(default=None, ge=0, le=300)
    sunday_pct: int | None = Field(default=None, ge=0, le=300)
    holiday_pct: int | None = Field(default=None, ge=0, le=300)
    # the hourly cost of the staff, wages and charges (CRM): the margin of the quotes, never shown
    labour_cost_cents: int | None = Field(default=None, gt=0, le=100_000)


class RatesOut(RatesIn):
    pass


class PriceLineOut(BaseModel):
    id: str
    section: str
    label: str
    unit: str
    quantity: str | None  # the one the total is made with
    # lump_sum: the buyer left it empty and a lump sum counts for 1 (ADR-107); missing: to type
    quantity_from: Literal["file", "lump_sum", "typed", "missing", "none"] = "file"
    hourly: bool
    surcharge: Literal["none", "night", "sunday", "holiday"]
    option: bool  # an option or PSE: priced, out of the total
    hours: str | None
    price_cents: int | None
    total_cents: int | None
    source: Literal["hours", "price", "hourly", "none", "excluded"]
    excluded: bool = False  # its rubrique is set aside (ADR-052)
    service_name: str | None = None  # the price came from « Ma liste de prix »
    estimate: EstimateOut | None = None  # surfaces ÷ cadences (ADR-062)


class PriceSheetOut(BaseModel):
    id: uuid.UUID
    status: Literal["reading", "ready", "error"]
    mode: Literal["grid", "document"] = "grid"  # document: a PDF read, a DPGF to download
    error: str | None
    warnings: list[str]
    notes: list[str]
    rate_cents: int | None  # this dossier's rate (None: the company's)
    lines: list[PriceLineOut]
    total_cents: int  # the offer, options left out
    excluded_sections: list[str] = Field(default_factory=list)
    options_total_cents: int
    missing_count: int  # the lines to complete
    missing_prices: int = 0
    missing_quantities: int = 0


class PriceFileOut(BaseModel):
    dce_file_id: uuid.UUID
    path: str
    kind: str
    fillable: bool  # an Excel (or .xls / .ods) file; a PDF cannot be filled
    readable: bool = False  # its lines can be read: an Excel file, or a document with text
    sheet: PriceSheetOut | None


class PricesOut(BaseModel):
    rates: RatesOut
    files: list[PriceFileOut]
    cadences: list[CadenceOut]  # « Mes cadences » (ADR-062)
    surfaces: SurfacesOut


class EntryIn(BaseModel):
    """One line: hours (price = hours × rate) or a price typed directly; both null clears.
    ``quantity``: only where the buyer left it empty; not sent, the one typed stays."""

    hours: str | None = Field(default=None, max_length=20)
    price_cents: int | None = Field(default=None, ge=0, le=10_000_000_000)
    quantity: str | None = Field(default=None, max_length=20)


class SheetUpdateIn(BaseModel):
    entries: dict[str, EntryIn] = Field(default_factory=dict, max_length=500)
    rate_cents: int | None = Field(default=None, gt=0, le=100_000)
    set_rate: bool = False  # true: ``rate_cents`` replaces this dossier's rate (null: company's)
    excluded_sections: list[str] | None = Field(default=None, max_length=200)  # ADR-052


PriceUnit = Literal["m²", "ml", "m³", "heure", "jour", "forfait", "u", "passage", "mois"]


class ServiceIn(BaseModel):
    """One service of « Ma liste de prix » (ADR-052)."""

    name: str = Field(min_length=1, max_length=120)
    unit: PriceUnit
    price_cents: int = Field(ge=0, le=100_000_000)
    description: str | None = Field(default=None, max_length=500)
    cost_cents: int | None = Field(default=None, ge=0, le=100_000_000)  # CRM: its cost price


class ServicesIn(BaseModel):
    services: list[ServiceIn] = Field(max_length=100)


class ServiceOut(ServiceIn):
    id: uuid.UUID
