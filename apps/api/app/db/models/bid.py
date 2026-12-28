import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Text,
    UniqueConstraint,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin


class Bid(IdMixin, TimestampMixin, OrgScoped, Base):
    """A response file ("dossier") for one tender, from review to result."""

    __tablename__ = "bids"
    __table_args__ = (
        CheckConstraint(
            "status in ('to_review','in_progress','submitted','won','lost','dropped')",
            name="status",
        ),
        CheckConstraint("kind in ('tender','consultation')", name="kind"),
    )

    # a public tender, or a consultation: a company asking for a quote (ADR-052)
    kind: Mapped[str] = mapped_column(
        Text, nullable=False, default="tender", server_default="tender"
    )
    contact_name: Mapped[str | None] = mapped_column(Text)
    contact_email: Mapped[str | None] = mapped_column(Text)
    # a consultation read from its documents (25/11): the client's facts, and where each one
    # was read ({field: {"file": path, "page": n}}); a field the user typed has no source
    contact_phone: Mapped[str | None] = mapped_column(Text)
    client_address: Mapped[str | None] = mapped_column(Text)
    site_address: Mapped[str | None] = mapped_column(Text)
    # the buyer as a client of the CRM (ADR-058), set when the company has the CRM
    client_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_clients.id", ondelete="SET NULL")
    )
    facts_sources: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )

    tender_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenders.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    buyer_name: Mapped[str | None] = mapped_column(Text)
    reference: Mapped[str | None] = mapped_column(Text)  # the buyer's consultation reference
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False, default="to_review")
    # put aside (ADR-102): out of the work of the day, its files kept, back in one click
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lot_label: Mapped[str | None] = mapped_column(Text)
    submitted_amount_cents: Mapped[int | None] = mapped_column(BigInteger)
    result_rank: Mapped[int | None] = mapped_column(Integer)
    result_notes: Mapped[str | None] = mapped_column(Text)
    # Time spent on this bid with Pilao, and what it usually takes without (P4-02)
    minutes_with_pilao: Mapped[int | None] = mapped_column(Integer)
    minutes_usual: Mapped[int | None] = mapped_column(Integer)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    # DCE retrieval: a link pasted in the dossier, and the daily watch's last reading
    dce_url: Mapped[str | None] = mapped_column(Text)
    dce_watch: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # what the company said for the pre-filled documents, by marker_key (ADR-078)
    document_answers: Mapped[dict[str, str]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )


class DceVersion(IdMixin, TimestampMixin, OrgScoped, Base):
    """One deposit of the DCE. A new deposit (modified DCE) is a new version (CA4)."""

    __tablename__ = "dce_versions"
    __table_args__ = (
        UniqueConstraint("bid_id", "version", name="uq_dce_versions_bid_id_version"),
        CheckConstraint("status in ('pending','processing','ready','error')", name="status"),
        CheckConstraint(
            "origin in ('deposit','retrieval','update','mail','library')", name="origin"
        ),
    )

    bid_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bids.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    # Files exactly as deposited (ZIP or documents); members are in dce_files.
    source_file_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, default=list
    )
    skipped: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    diff: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    diff_summary: Mapped[str | None] = mapped_column(Text)
    # deposited by a user, retrieved by the robot on request, an update found by the watch,
    # received by e-mail, or given by Pilao from « Tous les DCE » (ADR-064)
    origin: Mapped[str] = mapped_column(
        Text, nullable=False, default="deposit", server_default="deposit"
    )
    source_url: Mapped[str | None] = mapped_column(Text)
    # A deposit by hand waits for « Lancer l'analyse »; the robot's DCE is analysed by itself.
    auto_analysis: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    # Pieces added to this version afterwards (« pièce oubliée »): the last time, and the
    # deposited files already read (an addition reads only the new ones).
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_file_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, default=list, server_default="{}"
    )


class DceFile(IdMixin, TimestampMixin, OrgScoped, Base):
    __tablename__ = "dce_files"
    __table_args__ = (
        CheckConstraint(
            "detected_kind in ('rc','ccap','cctp','ae','bpu','dpgf','dqe','annex','other')",
            name="detected_kind",
        ),
        CheckConstraint(
            "text_status in ('pending','ready','error','unsupported','ocr_unavailable')",
            name="text_status",
        ),
    )

    dce_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("dce_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="CASCADE"), nullable=False
    )
    # the deposited file (ZIP or document) it comes from: an interrupted addition starts again
    source_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    path: Mapped[str] = mapped_column(Text, nullable=False)  # path inside the deposit
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    detected_kind: Mapped[str] = mapped_column(Text, nullable=False, default="other")
    kind_source: Mapped[str] = mapped_column(Text, nullable=False, default="none")
    kind_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    page_count: Mapped[int | None] = mapped_column(Integer)
    ocr_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    text_status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    text_error: Mapped[str | None] = mapped_column(Text)
    paginated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )


class BidAnswer(IdMixin, TimestampMixin, OrgScoped, Base):
    """What the company answered once for a dossier, in the step « À remplir » (ADR-100): given to
    the drafting, and written where the memoir asked it."""

    __tablename__ = "bid_answers"
    __table_args__ = (UniqueConstraint("bid_id", "key", name="uq_bid_answers_bid_id_key"),)

    bid_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bids.id", ondelete="CASCADE"), nullable=False
    )
    # « deputy », « commitment:rework », « marker:… », « line:… », « promise:… »
    key: Mapped[str] = mapped_column(Text, nullable=False)
    theme: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    # « Garder pour les prochains dossiers ? »: null while it is not answered
    kept: Mapped[bool | None] = mapped_column(Boolean)
    # {chapter: how many times it was written there}: what « Changer » replaces
    written: Mapped[dict[str, int]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )


class DcePage(IdMixin, OrgScoped, Base):
    """Text of one page of a DCE piece: the unit every extracted fact cites (file + page)."""

    __tablename__ = "dce_pages"
    __table_args__ = (
        UniqueConstraint("dce_file_id", "page", name="uq_dce_pages_dce_file_id_page"),
    )

    dce_file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("dce_files.id", ondelete="CASCADE"), nullable=False
    )
    page: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    ocr_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
