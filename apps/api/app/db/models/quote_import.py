"""A quote made before Pilao, read to enter the register (ADR-080)."""

import uuid
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin


class QuoteImport(IdMixin, TimestampMixin, OrgScoped, Base):
    """One file deposited (« Importer un devis »): read by the AI, then checked and saved by the
    company. Never saved, it goes with its file after ``IMPORT_KEPT`` days."""

    __tablename__ = "quote_imports"
    __table_args__ = (
        CheckConstraint("status in ('reading','ready','error','saved')", name="status"),
    )

    file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="reading")
    error: Mapped[str | None] = mapped_column(Text)
    # read on an image: no text to compare with, more to check
    photo: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # domain.quote_import.Found: the client, the quote, its lines and what to check
    found: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # what a Word or an Excel says, to be read beside the form (a PDF shows its own pages)
    text: Mapped[str | None] = mapped_column(Text)
    quote_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("quotes.id", ondelete="SET NULL"), index=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
