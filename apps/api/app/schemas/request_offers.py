"""The requests as a company sees them (ADR-095): never the client's address, phone or e-mail
before its quote is accepted, never another company."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.domain.client_request import Need
from app.schemas.client_request import Kind, RequestFileOut
from app.schemas.crm import no_total_below_zero
from app.schemas.quote_page import Words
from app.schemas.quotes import AddedLineIn
from app.services.documents import today_paris

OfferStatus = Literal[
    "invited",
    "sending",
    "sent",
    "declined",
    "expired",
    "refused",
    "chosen",
    "not_chosen",
    "ended",
]


class RequestItemOut(BaseModel):
    id: uuid.UUID
    title: str
    city: str | None
    km: float | None
    status: OfferStatus
    received_at: datetime
    answer_by: datetime
    total_ht_cents: int | None  # of the quote sent


class RequestListOut(BaseModel):
    items: list[RequestItemOut]
    waiting: int  # to answer


class PreparedLineOut(BaseModel):
    label: str
    unit: str
    quantity: str
    price_cents: int | None  # None: for the company to give
    source: str | None
    to_check: bool = False


class ContactOut(BaseModel):
    name: str | None
    email: str | None
    phone: str | None
    address: str | None


class PlaceOut(BaseModel):
    key: str
    label: str
    place: int
    among: int


class CompanyRequestOut(RequestItemOut):
    trade: str | None
    client_name: str | None
    kind: Kind | None
    postal_code: str | None
    text: str  # the client's words, a phone or an e-mail hidden
    need: Need
    files: list[RequestFileOut]
    reasons: list[str]  # why it came to this company
    prepared: bool
    lines: list[PreparedLineOut]
    starts_on: date | None
    message: str | None
    vat_bp: int  # what the quote will be made with
    quote_id: uuid.UUID | None
    quote_number: str | None
    quote_error: str | None
    contact: ContactOut | None  # once the client accepted
    places: list[PlaceOut] | None  # once the client chose another one


class OfferIn(BaseModel):
    """« Valider et envoyer »: the lines as the company wants them."""

    lines: list[AddedLineIn] = Field(min_length=1, max_length=50)
    starts_on: date
    message: Words = Field(default="", max_length=1000)

    @field_validator("starts_on")
    @classmethod
    def _to_come(cls, value: date) -> date:
        if value < today_paris():
            raise ValueError("Donnez une date de début à venir.")
        return value

    @field_validator("lines")
    @classmethod
    def _total(cls, value: list[AddedLineIn]) -> list[AddedLineIn]:
        no_total_below_zero(value)
        return value


class RequestSettingsIn(BaseModel):
    radius_km: int = Field(ge=1, le=300)
    paused: bool


class RequestSettingsOut(RequestSettingsIn):
    town: str | None  # where the distance is counted from
    trades: list[str]  # the ones of its profile
    has_prices: bool  # a rate and a cadence, or a price list: else nothing can be prepared
