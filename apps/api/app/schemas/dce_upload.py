"""A DCE sent in small parts (ADR-065)."""

import uuid
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field


class SentFileIn(BaseModel):
    name: Annotated[str, Field(max_length=1000)]
    size: Annotated[int, Field(ge=0)]
    # when it was last changed (ms): the same file chosen again goes on where it stopped
    modified: int | None = None

    def announced(self) -> dict[str, Any]:
        return self.model_dump(exclude_none=True)


class DceUploadIn(BaseModel):
    files: list[SentFileIn]
    mode: Literal["new", "add"] = "new"
    analyse: bool = True


class LibraryUploadIn(BaseModel):
    files: list[SentFileIn]


class DceUploadStartOut(BaseModel):
    id: uuid.UUID
    part_bytes: int  # every part has this size, but the last one of each file
    received: list[int]  # the parts already there: only the others are sent


class DceUploadOut(BaseModel):
    """The dossier's deposit after its last part: being checked, or refused."""

    id: uuid.UUID
    status: Literal["checking", "error"]
    error: str | None
