import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin

_STATUS = "status in ('searching','ready','error')"


class PastAwardSearch:
    """What the public lists said of the contracts of a buyer (ADR-096): kept some days."""

    status: Mapped[str] = mapped_column(Text, nullable=False, default="searching")
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # what was searched (title, buyer): a dossier whose buyer is corrected is searched again
    question: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    # {buyer_name, buyer_siren, before, others, missing}, as the API gives them
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)


class TenderPastAwards(PastAwardSearch, IdMixin, TimestampMixin, Base):
    """For a notice: public data about a public notice, global like ``tenders``."""

    __tablename__ = "tender_past_awards"
    __table_args__ = (
        UniqueConstraint("tender_id", name="uq_tender_past_awards_tender_id"),
        CheckConstraint(_STATUS, name="status"),
    )

    tender_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenders.id", ondelete="CASCADE"), nullable=False
    )


class BidPastAwards(PastAwardSearch, IdMixin, TimestampMixin, OrgScoped, Base):
    """For a dossier opened by hand, without a notice: its title and its buyer are the
    company's own words."""

    __tablename__ = "bid_past_awards"
    __table_args__ = (
        UniqueConstraint("bid_id", name="uq_bid_past_awards_bid_id"),
        CheckConstraint(_STATUS, name="status"),
    )

    bid_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bids.id", ondelete="CASCADE"), nullable=False
    )
