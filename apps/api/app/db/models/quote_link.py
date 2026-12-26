"""The quote as its client opens it, without account, and what the client answers (ADR-093)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin

ANSWERS = ("accepted", "refused")


class QuoteLink(IdMixin, TimestampMixin, OrgScoped, Base):
    """One version of a quote given to its client: the link shows the exact PDF it was made
    for (``file_id``). The files made again leave it without its PDF: it is closed."""

    __tablename__ = "quote_links"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_quote_links_token_hash"),
        CheckConstraint("answer in ('accepted','refused')", name="answer"),
        CheckConstraint("(answer is null) = (answered_at is null)", name="answered"),
    )

    quote_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("quotes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)  # what finds it
    secret: Mapped[str] = mapped_column(Text, nullable=False)  # the token, encrypted: copied again
    # the figures of that version (number, object, amounts, validity): what is agreed to
    shown: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    # who sent it: told of the answer when the company has no address of its own
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    answer: Mapped[str | None] = mapped_column(Text)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signer_name: Mapped[str | None] = mapped_column(Text)
    signer_role: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)  # with a refusal
    # the strokes of the finger, points from 0 to 1 in a frame twice as wide as high
    signature: Mapped[list[list[list[float]]] | None] = mapped_column(JSONB(none_as_null=True))
    # the proof kept with the agreement
    ip: Mapped[str | None] = mapped_column(Text)
    browser: Mapped[str | None] = mapped_column(Text)
    pdf_sha256: Mapped[str | None] = mapped_column(Text)
    # its own file, never made again: the quote's files change without it
    signed_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL")
    )
    told_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # the company
    copy_sent_to: Mapped[str | None] = mapped_column(Text)  # the client's copy left
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # by the company


class QuoteQuestion(IdMixin, TimestampMixin, OrgScoped, Base):
    """What the client asks from the quote's page: sent to the company, answered outside Pilao."""

    __tablename__ = "quote_questions"

    link_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("quote_links.id", ondelete="CASCADE"), nullable=False
    )
    quote_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("quotes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    reply_to: Mapped[str | None] = mapped_column(Text)  # an e-mail or a phone, as typed
    told_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
