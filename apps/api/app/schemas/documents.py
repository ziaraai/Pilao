import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.missing import MissingKind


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


class DocumentKindOut(BaseModel):
    kind: str
    label: str
    description: str
    latest: GeneratedDocumentOut | None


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
