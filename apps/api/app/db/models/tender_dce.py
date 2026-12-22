import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Text
from sqlalchemy import false as sql_false
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin


class TenderDce(IdMixin, TimestampMixin, Base):
    """« Tous les DCE » (administration, ADR-063): what was done for one notice's DCE.

    No ``org_id``, like ``tenders``: public documents, no company's. Only the administration's
    routes write this table. A notice nobody has touched yet has no line. ``draft``: files are
    being gathered by hand, no company sees them until « DCE complet » (ADR-067)."""

    __tablename__ = "tender_dces"
    __table_args__ = (
        CheckConstraint("status in ('running','draft','done','error','skipped')", name="status"),
        CheckConstraint("origin is null or origin in ('robot','manual')", name="origin"),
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
    # What its files make together: the name offered (« DCE.zip », or the only file's), the size
    filename: Mapped[str | None] = mapped_column(Text)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    # Its latest file came at; in a « Tout télécharger » that went to its end at
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deposited_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("platform_admins.id", ondelete="SET NULL")
    )
    # Before ADR-067 a DCE was one closed file. Only read to take over what the previous version
    # still kept while this one was being installed; a later migration removes them.
    storage_key: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(Text)


class TenderDceFile(IdMixin, TimestampMixin, Base):
    """One file of a DCE of « Tous les DCE » (ADR-067): the ZIPs are unpacked, each piece has its
    place, its type and its own object in the storage."""

    __tablename__ = "tender_dce_files"

    tender_dce_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tender_dces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    path: Mapped[str] = mapped_column(Text, nullable=False)  # its folders, as the buyer has them
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)  # domain/dce_library.PIECE_KINDS
    # None: named in a ZIP but not received (a password, a damaged entry); ``note`` says why
    storage_key: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)  # shown as is
    # A DCE kept in one closed file before ADR-067, not opened yet
    to_open: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sql_false()
    )
