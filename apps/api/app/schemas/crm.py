"""The CRM module, lot 1 (ADR-058): clients, quotes, contracts, dashboard."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.schemas.auth import siret_ok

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
