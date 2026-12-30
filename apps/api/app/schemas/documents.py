import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.missing import MissingKind
from app.domain.required_pieces import Part, State


class DocumentLineOut(BaseModel):
    """A line of a pre-filled document: missing, or filled and possible to correct (ADR-078)."""

    key: str
    label: str
    value: str | None  # None: still missing
    source: str | None
    answered: bool  # said by the company for this dossier
    options: list[str]  # boxes to tick
    several: bool
    drawer: MissingKind  # the part of the profile that would fill it; « tender »: none
    help: str | None
    example: str | None
    profile: bool  # an answer can be kept in the profile, for every dossier


class DocumentAnswerIn(BaseModel):
    key: str = Field(min_length=1, max_length=300)
    answer: str | None = Field(max_length=2000)  # None: take the answer back
    keep: bool = False


class DocumentAnswersIn(BaseModel):
    answers: list[DocumentAnswerIn] = Field(min_length=1, max_length=60)


class GeneratedDocumentOut(BaseModel):
    id: uuid.UUID
    kind: str
    status: Literal["pending", "ready", "error"]
    error: str | None
    file_id: uuid.UUID | None
    filename: str | None
    size_bytes: int | None
    to_complete: list[str]
    warnings: list[str]
    memoir_id: uuid.UUID | None
    created_at: datetime
    lines: list[DocumentLineOut] = []  # the pre-filled documents only
    pages: int | None = None  # of the memoir as laid out, when it was counted
    prices_hidden: bool = False  # it holds the prices, that this account does not see: no file


class DocumentKindOut(BaseModel):
    kind: str
    label: str
    description: str
    latest: GeneratedDocumentOut | None


class CommitmentAmountOut(BaseModel):
    """The amount written in the act against the one of the price file (ADR-098)."""

    state: Literal["same", "gap", "no_file", "to_price", "no_total", "several"]
    act_ht_cents: int | None
    price_ht_cents: int | None
    price_file: str | None
    note: str | None  # what to do, in words
    typed_key: str | None = None  # the company typed the amount: the answer to take back


class CommitmentOut(BaseModel):
    """An « acte d'engagement » of the DCE, and the one Pilao filled."""

    dce_file_id: uuid.UUID
    file_id: uuid.UUID  # the buyer's own file
    name: str
    lot: str | None
    other_lot: bool  # of a lot the company does not answer
    latest: GeneratedDocumentOut | None
    amount: CommitmentAmountOut | None  # none: not filled, no amount asked, or prices not seen
    notes: list[str]  # what the company does itself in it


class PiecePartOut(BaseModel):
    """What Pilao knows of a piece, or of one of the papers it is made of (ADR-098)."""

    part: Part
    label: str
    state: State
    count: int | None = None  # the answers still missing
    detail: str | None = None
    kind: str | None = None  # the document Pilao fills, to go to it
    dce_file_id: uuid.UUID | None = None  # the act of the DCE
    file_id: uuid.UUID | None = None  # the file to open: filled, or the buyer's own


class RequiredPieceOut(BaseModel):
    """A piece the RC asks for, and where it stands."""

    name: str
    phase: str
    state: State  # the first thing to do among its parts
    parts: list[PiecePartOut]


class ExportIn(BaseModel):
    format: Literal["docx", "pdf", "zip", "frame"]
    acknowledge_warnings: bool = False  # US-4.6 CA4: the user has read the warnings


class ChapterToComplete(BaseModel):
    section_id: uuid.UUID
    title: str
    items: list[str]


class MissingRequirement(BaseModel):
    ref: str
    text: str


class ExportCheckOut(BaseModel):
    warnings: list[str]
    to_complete: list[ChapterToComplete]
    missing_requirements: list[MissingRequirement]
    not_drafted: list[str]
    conformity_status: str
    estimated_pages: int | None
    max_pages: int | None
    frame_file: str | None = None  # the buyer's frame to complete, when the DCE holds one
