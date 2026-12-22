import uuid
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OptionalOrgScoped, TimestampMixin


class DceUpload(IdMixin, TimestampMixin, OptionalOrgScoped, Base):
    """A DCE sent in small parts (ADR-065), until it is kept or refused: the line goes with its
    parts once the DCE is in its place. ``org_id`` NULL: a deposit of the administration, for the
    notice ``tender_id`` (« Tous les DCE »)."""

    __tablename__ = "dce_uploads"
    __table_args__ = (
        CheckConstraint("status in ('receiving','checking','error')", name="status"),
        CheckConstraint("mode in ('library','new','add')", name="mode"),
        CheckConstraint(
            "(mode = 'library') = (org_id is null) and (mode = 'library' or bid_id is not null)",
            name="place",
        ),
        # one deposit at a time for a notice, and for a dossier
        Index(
            "uq_dce_uploads_tender_id",
            "tender_id",
            unique=True,
            postgresql_where=text("tender_id is not null"),
        ),
        Index(
            "uq_dce_uploads_bid_id",
            "bid_id",
            unique=True,
            postgresql_where=text("bid_id is not null"),
        ),
    )

    tender_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenders.id", ondelete="SET NULL")
    )
    bid_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bids.id", ondelete="CASCADE")
    )
    mode: Mapped[str] = mapped_column(Text, nullable=False)
    auto_analysis: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    files: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)  # name, size
    part_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    received: Mapped[list[int]] = mapped_column(ARRAY(Integer), nullable=False, default=list)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="receiving")
    error: Mapped[str | None] = mapped_column(Text)  # shown as is
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    admin_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("platform_admins.id", ondelete="SET NULL")
    )
    ip: Mapped[str | None] = mapped_column(Text)  # for the administration's journal
