"""The marketplace, as the public page and the companies see it (ADR-095)."""

import re
import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, EmailStr, Field, StringConstraints, field_validator

from app.domain.client_request import Need
from app.schemas.quote_page import Person, _one_line

Priority = Literal["price", "experience", "date", "distance", "papers"]
Kind = Literal["company", "public", "individual"]
Status = Literal["reading", "draft", "open", "chosen", "closed"]
_PHONE = re.compile(r"\+?[\d ().-]{6,20}")

ShortLine = Annotated[str, StringConstraints(max_length=200), BeforeValidator(_one_line)]


class TradeOut(BaseModel):
    code: str
    label: str


class AccessOut(BaseModel):
    open: bool
    individuals: bool
    trades: list[TradeOut]


class TownOut(BaseModel):
    postal_code: str
    name: str


class RequestFileOut(BaseModel):
    id: uuid.UUID
    name: str
    image: bool


class RequestCreatedOut(BaseModel):
    token: str


class RequestOut(BaseModel):
    """The client's own page: everything they wrote, nothing of the companies."""

    status: Status
    error: str | None
    text: str
    need: Need | None
    files: list[RequestFileOut]
    priorities: list[Priority]
    kind: Kind | None
    name: str | None
    email: str | None
    phone: str | None
    address_line: str | None
    code_sent: bool
    individuals: bool  # whether a private person can ask
    closes_on: date | None
    end_reason: Literal["client", "expired", "admin"] | None


class DraftIn(BaseModel):
    """What the client corrected, and who they are."""

    need: Need
    priorities: list[Priority] = Field(max_length=3)
    kind: Kind
    name: Person
    email: EmailStr
    phone: ShortLine | None = None
    address_line: ShortLine | None = None

    @field_validator("priorities")
    @classmethod
    def _once(cls, value: list[Priority]) -> list[Priority]:
        return list(dict.fromkeys(value))

    @field_validator("phone")
    @classmethod
    def _dialled(cls, value: str | None) -> str | None:
        if value and not _PHONE.fullmatch(value):
            raise ValueError("numéro de téléphone invalide")
        return value or None


class CodeIn(BaseModel):
    code: str = Field(max_length=20)

    @field_validator("code")
    @classmethod
    def _digits(cls, value: str) -> str:
        return re.sub(r"\D", "", value)
