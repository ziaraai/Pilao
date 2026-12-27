"""The quotes on the client's page (ADR-095): in the order of what matters to them, each with the
reason of its place. An unscoped session: the request is the only thing that joins them."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.tenancy import scope_session, unscope_session
from app.db.models import ClientRequest, RequestOffer
from app.domain import request_ranking
from app.domain.client_request import Need, recurring
from app.domain.quote import vat_of
from app.services import quote_links
from app.services.requests.received import Received, facts, received

ANSWERING = ("invited", "sending")


def _url(db: Session, r: Received) -> str | None:
    """The page where the client reads and accepts it; None while the company changes it."""
    if r.quote.stage != "sent" and r.offer.status != "chosen":
        return None
    scope_session(db, r.quote.org_id)
    try:
        url = quote_links.ensure(db, quote_links.locked(db, r.quote.id), r.quote.created_by)
        db.commit()
    except ApiError:
        db.rollback()
        url = None
    unscope_session(db)
    return url


def _state(request: ClientRequest, r: Received, url: str | None) -> str:
    if r.offer.status == "chosen":
        return "accepted"
    if r.offer.status == "refused":
        return "refused"
    if request.status != "open" or r.offer.status != "sent":
        return "over"
    return "open" if url else "updating"


def quotes_of(db: Session, request: ClientRequest) -> dict[str, Any]:
    """The fields of ``RequestOut`` that speak of the companies. Nothing of them before they
    answered, but how many were asked."""
    if request.opened_at is None:
        return {"offers": [], "asked": 0, "waiting": 0}
    statuses = db.scalars(
        select(RequestOffer.status).where(RequestOffer.request_id == request.id)
    ).all()
    need = Need.model_validate(request.need) if request.need else None
    rows = received(db, request)
    shown = [r for r in rows if r.offer.status != "refused"]
    ranks = request_ranking.rank(
        facts(request, shown), request.priorities, need.starts_on if need else None
    )
    by_key = {r.offer.id: r for r in rows}
    # what was accepted first, then the ranking, then what the client refused
    order = sorted(ranks, key=lambda rank: by_key[rank.key].offer.status != "chosen")
    regular = need is not None and recurring(need)
    out = [
        _offer(db, request, by_key[rank.key], regular)
        | {
            "reason": rank.reason,
            "scores": [
                {"key": key, "label": label, "score": rank.scores[key]}
                for key, label in request_ranking.CRITERIA.items()
            ],
        }
        for rank in order
    ]
    out += [_offer(db, request, r, regular) for r in rows if r.offer.status == "refused"]
    return {
        "offers": out,
        "asked": len(statuses),
        "waiting": sum(s in ANSWERING for s in statuses) if request.status == "open" else 0,
    }


def _offer(db: Session, request: ClientRequest, r: Received, regular: bool) -> dict[str, Any]:
    company, total, vat_bp = r.org.name, r.quote.total_ht_cents or 0, r.quote.vat_bp
    ended = request.status != "open" and r.offer.status != "chosen"
    values: dict[str, Any] = {
        "id": r.offer.id,
        "company": company,
        "total_ht_cents": total,
        "total_ttc_cents": total + vat_of(total, vat_bp),
        "monthly_ht_cents": None,
        "starts_on": r.offer.starts_on,
        "km": r.offer.facts.get("km"),
        "message": r.offer.message,
        "is_new": not r.offer.facts.get("works"),
        "sent_at": r.offer.sent_at or datetime.now(UTC),
        "reason": "",
        "scores": [],
    }
    if regular:
        year = request_ranking.over_a_year(r.quote.added_lines, total, True)
        values["monthly_ht_cents"] = round(year / 12)
    url = None if ended or r.offer.status == "refused" else _url(db, r)
    return values | {"url": url, "state": _state(request, r, url)}
