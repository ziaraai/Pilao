import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin


class DceAnalysis(IdMixin, TimestampMixin, OrgScoped, Base):
    """AI analysis sheet of one DCE version (US-3.2). ``data`` follows dce_analysis.schema."""

    __tablename__ = "dce_analyses"
    __table_args__ = (
        CheckConstraint(
            "status in ('pending','processing','ready','error','waiting_credits')", name="status"
        ),
        Index("ix_dce_analyses_bid_id_created_at", "bid_id", "created_at"),
    )

    bid_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bids.id", ondelete="CASCADE"), nullable=False
    )
    dce_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("dce_versions.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Items dropped or fields cleared because their source could not be verified, etc.
    warnings: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    go_no_go_score: Mapped[int | None] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Requirement(IdMixin, TimestampMixin, OrgScoped, Base):
    """One numbered CCTP requirement, with its source (file + page)."""

    __tablename__ = "requirements"
    __table_args__ = (
        CheckConstraint(
            "category in ('frequency','surface','product','schedule','staff','equipment',"
            "'quality','safety','environment','reporting','other')",
            name="category",
        ),
        CheckConstraint("importance in ('mandatory','expected','nice_to_have')", name="importance"),
        Index("ix_requirements_dce_analysis_id_position", "dce_analysis_id", "position"),
    )

    bid_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bids.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dce_analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("dce_analyses.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    ref: Mapped[str] = mapped_column(Text, nullable=False)  # CCTP-1, CCTP-2...
    text: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    importance: Mapped[str] = mapped_column(Text, nullable=False)
    source_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("dce_files.id", ondelete="SET NULL")
    )
    page: Mapped[int | None] = mapped_column(Integer)


class AnalysisComment(IdMixin, TimestampMixin, OrgScoped, Base):
    """What the company says about one point of an analysis (ADR-068): the AI reads the DCE again
    for it and the point is corrected. Given to every later analysis of the dossier."""

    __tablename__ = "analysis_comments"
    __table_args__ = (
        CheckConstraint("status in ('reading','done','error')", name="status"),
        CheckConstraint(
            "verdict in ('fixed','company','kept','answered','noted')",
            name="verdict",
        ),
        CheckConstraint(
            "follow_up in ('carried','conflict','newer','gone','applied','contradicted',"
            "'not_found','replaced','silent')",
            name="follow_up",
        ),
        Index("ix_analysis_comments_bid_id_created_at", "bid_id", "created_at"),
    )

    bid_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bids.id", ondelete="CASCADE"), nullable=False
    )
    # the analysis it was made on, then the one that holds its correction
    dce_analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("dce_analyses.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    point: Mapped[str] = mapped_column(Text, nullable=False)  # domain.analysis_points, or « all »
    item: Mapped[str | None] = mapped_column(Text)  # one requirement, document, watch point
    label: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="reading")
    error: Mapped[str | None] = mapped_column(Text)
    # fixed: the DCE says so; company: kept on the company's word; kept: the DCE says otherwise,
    # nothing changed; answered: nothing to change; noted: about the whole analysis
    verdict: Mapped[str | None] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    source: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    set_aside: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    wider: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # the point as the company wants it, for « Garder ma version »
    proposed: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    # {before, after, place}: in the analysis now; what « Annuler » puts back
    change: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # ADR-074: the line of a list as it was when commented (found again by its text in the next
    # analysis), when the company last stood by its version, and what the latest whole analysis
    # did of the comment. Null: no whole analysis since.
    #   carried: its correction is in the new analysis; conflict: too, but a page of the DCE
    #   that came since says otherwise; newer: that page won over a correction read in the old
    #   DCE; gone: the point left the DCE; applied, contradicted, not_found: the answer of the
    #   analysis to a comment without a correction; replaced: a later comment of the company
    #   says otherwise; silent: it did not answer
    subject: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    follow_up: Mapped[str | None] = mapped_column(Text)
