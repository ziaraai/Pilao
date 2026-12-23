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


class TextPageOut(BaseModel):
    page: int
    text: str


class FileViewOut(BaseModel):
    """How a file opens on the screen (ADR-077): ``pages``, one picture each; ``none``: only
    downloaded. ``url``: the file itself in a browser tab, for a few minutes."""

    id: uuid.UUID
    filename: str
    shown: Literal["pages", "image", "text", "none"]
    pages: int | None = None
    texts: list[TextPageOut] = []
    url: str | None = None
    note: str | None = None


class SharedDceOut(BaseModel):
    """A DCE Pilao has for a notice, available to every company (ADR-064)."""

    filename: str
    size_bytes: int
