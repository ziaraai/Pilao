"""The mailbox a company's own e-mails leave by (ADR-091): its quotes, invoices, reminders and
orders. One per company, kept once a real e-mail has left by it; its password encrypted."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin


class OrgMailbox(IdMixin, TimestampMixin, OrgScoped, Base):
    __tablename__ = "org_mailboxes"
    __table_args__ = (
        CheckConstraint("security in ('ssl','starttls')", name="security"),
        CheckConstraint("port between 1 and 65535", name="port"),
        Index("uq_org_mailboxes_org_id", "org_id", unique=True),
    )

    address: Mapped[str] = mapped_column(Text, nullable=False)
    sender_name: Mapped[str] = mapped_column(Text, nullable=False)
    host: Mapped[str] = mapped_column(Text, nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    security: Mapped[str] = mapped_column(Text, nullable=False)
    username: Mapped[str] = mapped_column(Text, nullable=False)
    secret: Mapped[str] = mapped_column(Text, nullable=False)  # app.core.crypto, never exported
    tried_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # the last sending refused, until one leaves again
    last_error: Mapped[str | None] = mapped_column(Text)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
