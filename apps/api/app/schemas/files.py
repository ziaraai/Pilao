import uuid
from datetime import datetime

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


class SharedDceOut(BaseModel):
    """A DCE Pilao has for a notice, available to every company (ADR-064)."""

    filename: str
    size_bytes: int
