"""« Envoi des e-mails » of a company (ADR-091)."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, StringConstraints

from app.schemas.admin import MailHost

Security = Literal["ssl", "starttls"]
SenderName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f<>\"]+$"
    ),
]


class MailboxIn(BaseModel):
    address: EmailStr
    sender_name: SenderName
    host: MailHost
    port: int = Field(ge=1, le=65_535)
    security: Security
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=320)]
    password: str = Field(default="", max_length=500)  # empty: the one kept, for the same account


class MailboxOut(BaseModel):
    """The password is never given back. The server is shown to who may change it only."""

    active: bool
    can_edit: bool
    sender: str  # what a client reads: « Net Pro <contact@netpro.fr> »
    address: str = ""
    sender_name: str = ""
    host: str = ""
    port: int = 465
    security: Security = "ssl"
    username: str = ""
    tried_at: datetime | None = None
    last_error: str | None = None
    last_error_at: datetime | None = None
    tried_to: str | None = None  # where the trial e-mail just went


class MailboxGuessIn(BaseModel):
    address: EmailStr


class MailboxGuessOut(BaseModel):
    provider: str | None
    host: str
    port: int
    security: Security
    username: str
    help: str


class MailboxTestOut(BaseModel):
    ok: bool
    to: str
    error: str | None
