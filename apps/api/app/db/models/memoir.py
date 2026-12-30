import uuid
from typing import Any

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin


class Memoir(IdMixin, TimestampMixin, OrgScoped, Base):
    """One version of the technical memoir of a bid. Its chapters are ``memoir_sections``
    (they are the outline: there is no separate outline column)."""

    __tablename__ = "memoirs"
    __table_args__ = (
        UniqueConstraint("bid_id", "version", name="uq_memoirs_bid_id_version"),
        CheckConstraint("status in ('draft','generating','ready','exported')", name="status"),
        CheckConstraint(
            "outline_source in ('rc_imposed','org_template','sector_default')",
            name="outline_source",
        ),
    )

    bid_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bids.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dce_analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("dce_analyses.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="draft")
    outline_source: Mapped[str] = mapped_column(Text, nullable=False)
    max_pages: Mapped[int | None] = mapped_column(Integer)
    word_budget: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reference_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, default=list
    )
    # Why each reference was proposed: [{id, score, reasons}]
    reference_scores: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    # What was settled before writing (``domain.memoir_preparation``, ADR-108); None: nothing
    preparation: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # none | pending | ready | error | stale (text edited since) — runs once all are drafted
    conformity_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="none", server_default="none"
    )
    conformity_error: Mapped[str | None] = mapped_column(Text)
    # The reader who did not write it (``domain.memoir_review``, ADR-108), same states
    review_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="none", server_default="none"
    )
    review_error: Mapped[str | None] = mapped_column(Text)
    review: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # The look the company chose (``domain.memoir_layout``, ADR-108); null: the proposed one
    layout: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class MemoirSection(IdMixin, TimestampMixin, OrgScoped, Base):
    __tablename__ = "memoir_sections"
    __table_args__ = (
        CheckConstraint("status in ('pending','generating','ready','error')", name="status"),
    )

    memoir_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("memoirs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    criterion_ref: Mapped[str | None] = mapped_column(Text)  # sub-criterion it answers
    criterion_weight: Mapped[float | None] = mapped_column(Float)
    requirement_refs: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    word_budget: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    content_md: Mapped[str | None] = mapped_column(Text)
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    flags: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    covered_refs: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    instruction: Mapped[str | None] = mapped_column(Text)  # free instruction for a regeneration
    generated_by_model: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    edited_by_user: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Number of the current revision (0 = never drafted); an edit must start from it
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # the text the company said it has read (ADR-106): another text is to be read again
    read_revision: Mapped[int | None] = mapped_column(Integer)

    @property
    def read(self) -> bool:
        return self.revision > 0 and self.read_revision == self.revision


class MarkerFill(IdMixin, TimestampMixin, OrgScoped, Base):
    """« Ce qu'il manque » (ADR-048): one request to complete a missing item with the AI,
    run in the background over every chapter holding it."""

    __tablename__ = "marker_fills"
    __table_args__ = (
        CheckConstraint("status in ('pending','running','done','error')", name="status"),
        CheckConstraint("outcome is null or outcome in ('filled','not_enough')", name="outcome"),
        Index("ix_marker_fills_memoir_key", "memoir_id", "key"),
    )

    memoir_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("memoirs.id", ondelete="CASCADE"), nullable=False
    )
    key: Mapped[str] = mapped_column(Text, nullable=False)
    marker_text: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    outcome: Mapped[str | None] = mapped_column(Text)
    sections_filled: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class MemoirComment(IdMixin, TimestampMixin, OrgScoped, Base):
    """What the company says about a passage of the memoir, or about a chapter (ADR-078): the AI
    changes what it says there and nothing else. Given again when the chapter is redrafted."""

    __tablename__ = "memoir_comments"
    __table_args__ = (
        CheckConstraint("status in ('working','done','error')", name="status"),
        CheckConstraint("outcome is null or outcome in ('changed','unchanged')", name="outcome"),
        Index("ix_memoir_comments_bid_id_created_at", "bid_id", "created_at"),
    )

    bid_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bids.id", ondelete="CASCADE"), nullable=False
    )
    # the chapter it was made on; the words of its title find it again in a later memoir
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("memoir_sections.id", ondelete="SET NULL"), index=True
    )
    chapter: Mapped[str] = mapped_column(Text, nullable=False)
    passage: Mapped[str | None] = mapped_column(Text)  # null: about the whole chapter
    place: Mapped[int | None] = mapped_column(Integer)  # of the passage, when two say the same
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # {name, text}: the file given with it (ADR-106), as it was read
    document: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True))
    status: Mapped[str] = mapped_column(Text, nullable=False, default="working")
    error: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    # {revision, pieces: [{before, after}]}: what « Annuler » puts back
    change: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    undone: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # « Garder » (ADR-106): the change is no longer shown in the text, word for word
    kept: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class MemoirSectionRevision(IdMixin, TimestampMixin, OrgScoped, Base):
    """US-4.4 CA4: every text a chapter has had (drafted, edited, restored) is kept."""

    __tablename__ = "memoir_section_revisions"
    __table_args__ = (
        CheckConstraint("origin in ('generated','edited','restored')", name="origin"),
        UniqueConstraint(
            "section_id", "revision", name="uq_memoir_section_revisions_section_id_revision"
        ),
    )

    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("memoir_sections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    origin: Mapped[str] = mapped_column(Text, nullable=False)
    content_md: Mapped[str] = mapped_column(Text, nullable=False)
    flags: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    covered_refs: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    instruction: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class ConformityItem(IdMixin, TimestampMixin, OrgScoped, Base):
    """US-4.3: one row per CCTP requirement and memoir version."""

    __tablename__ = "conformity_items"
    __table_args__ = (
        CheckConstraint("status in ('covered','partial','missing')", name="status"),
        UniqueConstraint(
            "memoir_id", "requirement_id", name="uq_conformity_items_memoir_id_requirement_id"
        ),
    )

    memoir_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("memoirs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False
    )
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("memoir_sections.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(Text, nullable=False)
    excerpt: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    method: Mapped[str] = mapped_column(Text, nullable=False, default="ai")  # ai | declared
