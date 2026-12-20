"""The CRM module, lot 3 (ADR-060): billing settings, invoices, payments, statistics."""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator
from stdnum import iban as std_iban
from stdnum.eu import vat as eu_vat
from stdnum.exceptions import ValidationError

from app.db.models.crm_billing import DEFAULT_PENALTY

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
