import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin


class TenderDce(IdMixin, TimestampMixin, Base):
    """« Tous les DCE » (administration, ADR-063): what was done for one notice's DCE.

    No ``org_id``, like ``tenders``: public documents, no company's. Only the administration's
    routes read this table. A notice nobody has touched yet has no line."""

    __tablename__ = "tender_dces"
    __table_args__ = (
        CheckConstraint("status in ('running','done','error','skipped')", name="status"),
        CheckConstraint("origin is null or origin in ('robot','manual')", name="origin"),
        CheckConstraint("status <> 'done' or storage_key is not null", name="done_has_file"),
    )

    tender_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenders.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    status: Mapped[str] = mapped_column(Text, nullable=False)
    origin: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(Text)  # the robot's last answer
    message: Mapped[str | None] = mapped_column(Text)  # shown as is
    site: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)  # the consultation the robot opened
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tried_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    storage_key: Mapped[str | None] = mapped_column(Text)
    filename: Mapped[str | None] = mapped_column(Text)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(Text)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # in a « Tout télécharger » that went to its end
    exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deposited_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("platform_admins.id", ondelete="SET NULL")
    )
