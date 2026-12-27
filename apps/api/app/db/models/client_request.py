"""The marketplace (ADR-095): what a client asks for, and what each company does with it."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin


class ClientRequest(IdMixin, TimestampMixin, Base):
    """A client's request, from the public page. No ``org_id``: it belongs to no company, which
    only sees what ``services.requests.offers`` shows of it (never the contacts before its quote
    is accepted). Erased 90 days after its end, or when the client says so."""

    __tablename__ = "client_requests"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_client_requests_token_hash"),
        CheckConstraint("status in ('reading','draft','open','chosen','closed')", name="status"),
        CheckConstraint("kind is null or kind in ('company','public','individual')", name="kind"),
        CheckConstraint(
            "end_reason is null or end_reason in ('client','expired','admin')", name="end_reason"
        ),
        Index("ix_client_requests_status", "status"),
        Index("ix_client_requests_created_at", "created_at"),
    )

    token_hash: Mapped[str] = mapped_column(Text, nullable=False)  # the key of the client's page
    secret: Mapped[str] = mapped_column(Text, nullable=False)  # the token, encrypted: e-mailed
    status: Mapped[str] = mapped_column(Text, nullable=False, default="reading")
    error: Mapped[str | None] = mapped_column(Text)  # the reading's: the client fills it in
    trial: Mapped[bool] = mapped_column(  # made from the administration's private address
        Boolean, nullable=False, default=False, server_default="false"
    )

    text: Mapped[str] = mapped_column(Text, nullable=False)  # as the client wrote it
    need: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))  # Need
    # what matters to the client, the most first (domain.request_ranking)
    priorities: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )

    kind: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    address_line: Mapped[str | None] = mapped_column(Text)

    # the six digits sent to that address
    code_hash: Mapped[str | None] = mapped_column(Text)
    code_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    codes_sent: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    code_tries: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closes_on: Mapped[date | None] = mapped_column(Date)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(Text)  # none when a quote was accepted
    ended_told_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ClientRequestFile(IdMixin, TimestampMixin, Base):
    """A photo or a document given with a request."""

    __tablename__ = "client_request_files"

    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("client_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    mime: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)


class RequestOffer(IdMixin, TimestampMixin, OrgScoped, Base):
    """One company invited to answer a request: its quote prepared, then sent or not."""

    __tablename__ = "request_offers"
    __table_args__ = (
        UniqueConstraint("request_id", "org_id", name="uq_request_offers_request_id_org_id"),
        UniqueConstraint("quote_id", name="uq_request_offers_quote_id"),
        CheckConstraint(
            "status in ('invited','sending','sent','declined','expired','refused','chosen',"
            "'not_chosen','ended')",
            name="status",
        ),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("client_requests.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="invited")
    answer_by: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # what makes it fit, and what the client's page ranks: {km, similar, place, papers, fresh}
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    # the lines proposed, each price with where it comes from (domain.request_fit)
    lines: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    prepared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invited_told_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    starts_on: Mapped[date | None] = mapped_column(Date)  # when the company can begin
    message: Mapped[str | None] = mapped_column(Text)  # its word to the client
    quote_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("quotes.id", ondelete="SET NULL")
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    client_told_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # its place among the quotes once the client chose: [{key, label, place, among}]
    places: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    end_told_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RequestSettings(IdMixin, TimestampMixin, OrgScoped, Base):
    """The requests a company wants: how far, or none for now."""

    __tablename__ = "request_settings"
    __table_args__ = (
        UniqueConstraint("org_id", name="uq_request_settings_org_id"),
        CheckConstraint("radius_km between 1 and 300", name="radius"),
    )

    radius_km: Mapped[int] = mapped_column(Integer, nullable=False, default=30, server_default="30")
    paused: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
