"""A photo or a file read to fill a line of the profile (ADR-101)."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

ReadKind = Literal["equipment", "product", "person"]


class ReadNoteOut(BaseModel):
    on: str  # a field of the form, or « file »
    text: str


class SameLineOut(BaseModel):
    """The line of the profile about the same thing, completed with what was read."""

    id: uuid.UUID
    name: str
    in_stock: bool  # it comes from the CRM: completed there
    values: dict[str, Any]
    notes: list[ReadNoteOut]


class ProfileReadOut(BaseModel):
    id: uuid.UUID
    kind: ReadKind
    status: Literal["reading", "ready", "error"]
    error: str | None
    file_id: uuid.UUID
    filename: str
    mime: str
    photo: bool
    kept: bool  # the file goes with the line (a sheet, a CV); a photo of a plate does not
    created_at: datetime
    values: dict[str, Any]
    notes: list[ReadNoteOut]
    same: SameLineOut | None


class ProfileReadSaveIn(BaseModel):
    """The form as the company leaves it: a new line, or the one it completes."""

    line: dict[str, Any]
    into: uuid.UUID | None = None


class ProfileReadSavedOut(BaseModel):
    kind: ReadKind
    id: uuid.UUID
    name: str
