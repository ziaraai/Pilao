"""The quotes received for a request, with what they are compared on (ADR-095). Read across the
companies, on an unscoped session: only the client's page and the end of a request use it."""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ClientRequest, Organization, Quote, RequestOffer
from app.domain.client_request import Need, recurring
from app.domain.quote import vat_of
from app.domain.request_ranking import Facts, over_a_year


@dataclass(frozen=True)
class Received:
    offer: RequestOffer
    quote: Quote
    org: Organization


def received(db: Session, request: ClientRequest) -> list[Received]:
    """The quotes the client got, whatever became of them, the first one sent first."""
    rows = db.execute(
        select(RequestOffer, Quote, Organization)
        .join(Quote, Quote.id == RequestOffer.quote_id)
        .join(Organization, Organization.id == RequestOffer.org_id)
        .where(RequestOffer.request_id == request.id, RequestOffer.sent_at.is_not(None))
        .order_by(RequestOffer.sent_at)
    )
    return [Received(offer, quote, org) for offer, quote, org in rows]


def compared_cents(request: ClientRequest, quote: Quote) -> int:
    """HT, over the same period for every company; with VAT for a private person, who pays it."""
    need = Need.model_validate(request.need) if request.need else None
    total = over_a_year(
        quote.added_lines, quote.total_ht_cents or 0, need is not None and recurring(need)
    )
    return total + vat_of(total, quote.vat_bp) if request.kind == "individual" else total


def facts(request: ClientRequest, quotes: list[Received]) -> list[Facts]:
    return [
        Facts(
            key=r.offer.id,
            price_cents=compared_cents(request, r.quote),
            similar=int(r.offer.facts.get("similar") or 0),
            works=int(r.offer.facts.get("works") or 0),
            place=r.offer.facts.get("place"),
            starts_on=r.offer.starts_on,
            km=r.offer.facts.get("km"),
            papers=int(r.offer.facts.get("papers") or 0),
            order=int((r.offer.sent_at or datetime.now(UTC)).timestamp()),
        )
        for r in quotes
    ]
