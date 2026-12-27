"""A plate, a label, a sheet or a CV read to fill a line of the profile (ADR-101)."""

import uuid
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin


class ProfileRead(IdMixin, TimestampMixin, OrgScoped, Base):
    """One file, one line: read by the AI, checked and saved by the company. Saved or left, the
    row goes; its file stays only when the line holds it (a sheet, a CV)."""

    __tablename__ = "profile_reads"
    __table_args__ = (
        CheckConstraint("kind in ('equipment','product','person')", name="kind"),
        CheckConstraint("status in ('reading','ready','error')", name="status"),
    )

    file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="reading")
    error: Mapped[str | None] = mapped_column(Text)
    # read on an image: no text to compare with, everything to check
    photo: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # domain.quick_read.Found: the values of the form, and what to check
    found: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
