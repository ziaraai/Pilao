"""The step « À remplir » (ADR-100): one table of what Pilao has, what is missing, what is to
confirm."""

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.domain.missing import MissingKind
from app.domain.to_fill import Form, Theme
from app.schemas.bids import SourceOut
from app.schemas.missing import MissingFillOut, MissingSectionOut
from app.schemas.profile import PersonIn

State = Literal["ok", "todo", "ask"]
# where the value comes from; « memoir »: a promise it makes, to accept
Origin = Literal["profile", "stock", "team", "vault", "dossier", "memoir"]


class AskedOut(BaseModel):
    """The sentence of the DCE that asks it, with its page."""

    text: str
    source: SourceOut | None


class ToFillRowOut(BaseModel):
    key: str
    theme: Theme
    label: str
    state: State
    value: str | None = None  # « ask »: what to accept
    origin: Origin | None = None
    help: str | None = None
    example: str | None = None
    form: Form = "words"
    change: str | None = None  # the page where the line of the profile or the CRM is changed
    keep_in: str | None = None  # where the answer would serve the next tenders
    kept: bool | None = None  # of an answer given here; None: not asked yet
    warning: str | None = None
    asked: AskedOut | None = None
    sections: list[MissingSectionOut] = []  # the chapters that ask it, or promise it
    markers: list[str] = []  # what the memoir asks there (« Retirer cette phrase »)
    documents: list[str] = []  # the DC1/DC2… kinds that ask it too
    kind: MissingKind | None = None  # of a question the memoir asks by itself
    fill: MissingFillOut | None = None  # its completion by the AI, from the profile


class ToFillOut(BaseModel):
    memoir_id: uuid.UUID | None
    memoir_busy: bool  # a chapter is being drafted: the memoir is not changed meanwhile
    drafted: bool
    rows: list[ToFillRowOut]


Key = Annotated[str, StringConstraints(min_length=1, max_length=600)]
Answer = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class ToFillAnswerIn(BaseModel):
    key: Key
    answer: Answer


class ToFillKeepIn(BaseModel):
    key: Key
    keep: bool
    person: PersonIn | None = None  # a site manager or a deputy, checked by the person


class ToFillAcceptIn(BaseModel):
    keys: list[Key] = Field(min_length=1, max_length=200)


class ToFillChangeOut(BaseModel):
    """What an answer changed; ``left``: the chapters where the former answer was edited by hand,
    so it is still there."""

    table: ToFillOut
    left: list[str] = []
