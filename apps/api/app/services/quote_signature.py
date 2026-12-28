"""A quote signed by its client from a link (ADR-093) is not changed any more: it is taken back
first, and its old links are closed."""

import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import CrmContract, CrmInvoice, CrmProject, Quote, QuoteLink

SIGNED = (
    "Le client a signé ce devis : il ne se modifie plus. Remettez-le en brouillon, ou copiez-le "
    "pour en faire un autre."
)


def signed(db: Session, quote: Quote) -> QuoteLink | None:
    """The client's signature on the quote as it is now."""
    if quote.stage != "accepted" or quote.file_id is None:
        return None
    return db.scalars(
        select(QuoteLink).where(
            QuoteLink.quote_id == quote.id,
            QuoteLink.answer == "accepted",
            QuoteLink.file_id == quote.file_id,
        )
    ).first()


def refuse_if_signed(db: Session, quote: Quote) -> None:
    if signed(db, quote) is not None:
        raise ApiError(409, "signed", SIGNED)


def take_back(db: Session, quote: Quote) -> None:
    """A quote put back in draft: its links are closed; what was answered stays."""
    db.execute(update(QuoteLink).where(QuoteLink.quote_id == quote.id).values(file_id=None))


def made_from(db: Session, quote: Quote) -> bool:
    """A contract, a work or an invoice came out of this quote."""
    made = (CrmContract, CrmProject, CrmInvoice)
    return any(db.scalar(select(m.id).where(m.quote_id == quote.id).limit(1)) for m in made)


def signed_files(db: Session, quote_id: uuid.UUID) -> list[uuid.UUID]:
    """The signed copies: they go only with the quote itself."""
    return [
        f
        for f in db.scalars(select(QuoteLink.signed_file_id).where(QuoteLink.quote_id == quote_id))
        if f is not None
    ]
