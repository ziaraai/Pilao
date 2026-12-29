import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin


class AssistantConversation(IdMixin, TimestampMixin, OrgScoped, Base):
    """What one person asked the assistant in one go, in writing or aloud (ADR-069). Read only
    by that person; removed after ``assistant_retention_days``."""

    __tablename__ = "assistant_conversations"
    __table_args__ = (
        CheckConstraint("channel in ('text','voice')", name="channel"),
        Index("ix_assistant_conversations_updated_at", "updated_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[str] = mapped_column(Text, nullable=False)


class AssistantEntry(IdMixin, OrgScoped, Base):
    """The journal of the assistant: a question, a tool with what it gave, an answer."""

    __tablename__ = "assistant_entries"
    __table_args__ = (
        CheckConstraint("kind in ('user','assistant','tool')", name="kind"),
        CheckConstraint("(kind = 'tool') = (tool is not null)", name="tool"),
        Index("ix_assistant_entries_conversation_id_seq", "conversation_id", "seq"),
        Index("ix_assistant_entries_follows", "follows", postgresql_using="gin"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assistant_conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), nullable=False)  # the order
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str | None] = mapped_column(Text)
    tool: Mapped[str | None] = mapped_column(Text)
    args: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    facts: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # what the model was given
    cards: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    open: Mapped[str | None] = mapped_column(Text)  # the screen it opened
    # ADR-077: of a tool, the works it started (an analysis, a comment read, an e-mail to send);
    # of an answer, the work whose end it tells: nobody asked for that one
    follows: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, default=list, server_default="{}"
    )
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AssistantFile(IdMixin, TimestampMixin, OrgScoped, Base):
    """A file given to the assistant (ADR-085), and where it went: nowhere yet, a quote (which
    keeps this number: ``quote_imports.id``), a paper of the coffre-fort, a version of a DCE, a
    document of the library, a line of the profile (its reading keeps this number too), the
    answers of a Word. Left without a place, it goes with its file after a month."""

    __tablename__ = "assistant_files"
    __table_args__ = (
        CheckConstraint(
            "went_to in ('quote','vault','tender','library','profile','form')", name="went_to"
        ),
    )

    file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    head: Mapped[str | None] = mapped_column(Text)  # how it begins: enough to know what it is
    went_to: Mapped[str | None] = mapped_column(Text)
    went_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)


class AssistantNote(IdMixin, TimestampMixin, OrgScoped, Base):
    """« Retiens que… » (ADR-087): what one person wants the assistant to know at each question.
    Theirs alone, like their conversations; kept until they remove it."""

    __tablename__ = "assistant_notes"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)


class AssistantReminder(IdMixin, TimestampMixin, OrgScoped, Base):
    """« Rappelle-moi… » (ADR-087): said to that person alone, in Pilao and by e-mail."""

    __tablename__ = "assistant_reminders"
    __table_args__ = (
        Index(
            "ix_assistant_reminders_to_send",
            "due_at",
            postgresql_where="sent_at is null and done_at is null",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    href: Mapped[str | None] = mapped_column(Text)  # the record it is about
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # the e-mail
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AssistantCall(IdMixin, TimestampMixin, OrgScoped, Base):
    """A live conversation (ADR-073): whose it is. ElevenLabs only gives its number when it asks
    a question; everything else is read again here, at each question. Goes with its
    ``AssistantConversation``."""

    __tablename__ = "assistant_calls"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # signed out, or closed by a suspension: nothing is answered any more
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_sessions.id", ondelete="SET NULL"), index=True
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assistant_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    number: Mapped[str] = mapped_column(Text, nullable=False, unique=True)  # at ElevenLabs
    page: Mapped[str | None] = mapped_column(Text)  # the open screen: « ce chantier »
    about: Mapped[str | None] = mapped_column(Text)  # what is touched on it (ADR-106)
    last_at: Mapped[datetime] = mapped_column(  # the last sign of life
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    turn: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # The last question: its words (erased at the end), how often Pilao had spoken before it,
    # its answer; or why there is none
    heard: Mapped[str | None] = mapped_column(Text)
    replies: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    answer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    problem: Mapped[str | None] = mapped_column(Text)
