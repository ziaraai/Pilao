"""« Devis et factures » (ADR-090): how a company's documents look and are numbered, and what a
new quote starts with."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from app.domain.numbering import SERIES, NumberFormat, Series, YearStyle, prefix_problem
from app.exports.commercial_docx import Template

Prefix = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, max_length=20)]
Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
SERIES_FR: dict[Series, str] = {
    "quote": "devis",
    "invoice": "factures",
    "credit": "avoirs",
    "order": "bons de commande",
    "contract": "contrats",
}


class SeriesIn(BaseModel):
    prefix: Prefix
    next: int | None = Field(default=None, ge=1, le=9_999_999)  # none: it goes on by itself


class DocumentSettingsIn(BaseModel):
    template: Template = "classique"
    line_numbers: bool = True
    section_totals: bool = True
    number_year: YearStyle = "yyyy"
    number_digits: int = Field(default=4, ge=3, le=8)
    number_separator: Literal["-", ""] = "-"
    quote: SeriesIn
    invoice: SeriesIn
    credit: SeriesIn
    order: SeriesIn
    contract: SeriesIn
    quote_validity_days: int = Field(default=30, ge=1, le=365)
    quote_vat_bp: int = Field(default=2000, ge=0, le=10_000)
    quote_deposit_bp: int = Field(default=0, ge=0, le=10_000)
    quote_terms: Line | None = None
    payment_methods: Line | None = None

    @field_validator("quote_terms", "payment_methods", mode="before")
    @classmethod
    def _empty(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    def number_format(self) -> NumberFormat:
        return NumberFormat(self.number_year, self.number_digits, self.number_separator)

    def series(self, name: Series) -> SeriesIn:
        found: SeriesIn = getattr(self, name)
        return found

    @model_validator(mode="after")
    def _prefixes(self) -> "DocumentSettingsIn":
        for name in SERIES:
            problem = prefix_problem(self.series(name).prefix, self.number_format())
            if problem:
                raise ValueError(f"Numéros des {SERIES_FR[name]}. {problem}")
        if self.invoice.prefix == self.credit.prefix:
            raise ValueError("Les avoirs et les factures ont chacun leur préfixe.")
        return self


class DocumentPreviewIn(DocumentSettingsIn):
    kind: Literal["quote", "invoice"] = "quote"


class SeriesOut(BaseModel):
    prefix: str
    next: int  # the counter the series would give now
    next_number: str  # what the next document takes
    last_number: str | None  # the last one given by the series
    follows: str | None = None  # quotes: the number typed by the company that leads for now


class DocumentSettingsOut(BaseModel):
    template: Template
    line_numbers: bool
    section_totals: bool
    number_year: YearStyle
    number_digits: int
    number_separator: str
    quote: SeriesOut
    invoice: SeriesOut
    credit: SeriesOut
    order: SeriesOut
    contract: SeriesOut
    quote_validity_days: int
    quote_vat_bp: int
    quote_deposit_bp: int
    quote_terms: str | None
    payment_methods: str | None
    vat_regime: Literal["normal", "franchise"]  # a franchise makes its quotes without VAT
    has_logo: bool
    brand_color: str | None
