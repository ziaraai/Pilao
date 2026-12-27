"""« Faire remplir par quelqu'un » (ADR-101): the Word read back, then saved."""

import uuid
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.to_fill import Answer, Key
from app.services.profile_lines import LineKind


class WordAnswerOut(BaseModel):
    key: str
    label: str
    answer: str
    current: str | None  # what is already said, when it differs
    keep_in: str | None  # where it would serve the next tenders


class WordChangeOut(BaseModel):
    label: str
    before: str | None
    after: str


class WordLineOut(BaseModel):
    kind: LineKind
    name: str
    into: uuid.UUID | None  # the line of the profile it completes
    in_stock: bool
    line: dict[str, Any]
    changes: list[WordChangeOut]


class WordErrorOut(BaseModel):
    where: str
    error: str


class WordUnknownOut(BaseModel):
    label: str
    answer: str


class WordReadOut(BaseModel):
    """What the Word says; nothing is saved yet."""

    other: bool  # made for another dossier
    answers: list[WordAnswerOut]
    lines: list[WordLineOut]
    errors: list[WordErrorOut]
    unknown: list[WordUnknownOut]


class WordAnswerIn(BaseModel):
    key: Key
    answer: Answer


class WordLineIn(BaseModel):
    kind: LineKind
    into: uuid.UUID | None = None
    line: dict[str, Any]


class WordSaveIn(BaseModel):
    answers: list[WordAnswerIn] = Field(default=[], max_length=300)
    lines: list[WordLineIn] = Field(default=[], max_length=500)
    keep: bool = False  # the answers of a dossier serve the next ones too


class WordFailedOut(BaseModel):
    label: str
    error: str


class WordSavedOut(BaseModel):
    answers: int
    lines: int
    failed: list[WordFailedOut]
    left: list[str] = []  # chapters where the former answer was edited by hand
