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
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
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
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
