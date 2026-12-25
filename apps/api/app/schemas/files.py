import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    filename: str
    mime: str
    size_bytes: int
    sha256: str
    created_at: datetime


class DownloadUrlOut(BaseModel):
    url: str
    expires_in: int
    file_id: uuid.UUID | None = None  # a document of the company: the reader opens it too


class TextPageOut(BaseModel):
    page: int
    text: str


class FileRecordOut(BaseModel):
    """What the file is the document of, and its page: where it is changed."""

    kind: Literal["quote", "invoice", "order", "bid"]
    href: str


class FileViewOut(BaseModel):
    """How a file opens on the screen (ADR-082): ``pages`` (a PDF) and ``word`` by
    ``/files/{id}/content``, ``sheets`` by ``/files/{id}/workbook``, ``none``: only downloaded.
    ``texts``: what Pilao read in it, shown when it cannot be drawn. ``url``: the file itself in
    a browser tab, for a few minutes."""

    id: uuid.UUID
    filename: str
    shown: Literal["pages", "word", "sheets", "image", "text", "none"]
    pages: int | None = None
    texts: list[TextPageOut] = []
    url: str | None = None
    note: str | None = None
    record: FileRecordOut | None = None


class SharedDceOut(BaseModel):
    """A DCE Pilao has for a notice, available to every company (ADR-064)."""

    filename: str
    size_bytes: int
