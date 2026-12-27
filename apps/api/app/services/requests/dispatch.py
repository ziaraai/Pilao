"""A request goes to the companies that fit (ADR-095): five at a time, three days to answer,
the next one when a place is free; the quote of each prepared from its own prices. In the
worker, on unscoped sessions: a request belongs to no company."""

import logging
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.prompts import load_prompt
from app.core.config import get_settings
from app.core.email import Email, Mailer, send_quietly
from app.core.tenancy import scope_session, unscope_session
from app.db.models import (
    ClientRequest,
    Organization,
    Quote,
    RequestOffer,
)
from app.domain import request_fit, towns
from app.domain.client_request import PLACE_LABELS, Need, RequestLine, lines_of
from app.domain.request_fit import (
    Catalogue,
    MatchLineIn,
    MatchOut,
    picks_of,
    propose,
)
from app.services.documents import PARIS
from app.services.requests import closing, companies, offers
from app.services.requests.intake import for_company, need_of
from app.storage.objects import ObjectStorage
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.requests")

TASK, PROMPT = "request_match", "rapprochement_demande"
MAX_OUTPUT_TOKENS = 1_500
ANSWER_WITHIN = timedelta(hours=72)
LIVE = ("invited", "sending", "sent", "chosen")  # what takes one of the client's places
MAKING = timedelta(hours=1)  # validated at the last minute, its files being made
TRY_AGAIN = timedelta(minutes=5)  # the worker had its turn


# ---------- who ------------------------------------------------------------------------------


def _invite(db: Session, request_id: uuid.UUID, now: datetime) -> list[uuid.UUID]:
    """The free places of a request given to the next companies: their invitations."""
    request = db.get(ClientRequest, request_id, with_for_update=True, populate_existing=True)
    need = need_of(request) if request is not None else None
    if request is None or need is None or need.trade is None or request.status != "open":
        db.rollback()
        return []
    town = towns.find(need.postal_code, need.city)
    invited = db.execute(
        select(RequestOffer.org_id, RequestOffer.status).where(
            RequestOffer.request_id == request.id
        )
    ).all()
    room = min(
        request_fit.MAX_OFFERS - sum(status in LIVE for _, status in invited),
        request_fit.MAX_INVITED - len(invited),
    )
    if town is None or room <= 0:
        db.rollback()
        return []
    place = companies.place_of(request.text, need)
    known = companies.candidates(db, need.trade, place, [org_id for org_id, _ in invited], now)
    made = [
        RequestOffer(
            id=uuid.uuid4(),
            org_id=fit.key,
            request_id=request.id,
            answer_by=now + ANSWER_WITHIN,
            facts={"km": fit.km, "place": place, "similar": fit.similar},
        )
        for fit in request_fit.choose(known, need.trade, town, room)
    ]
    db.add_all(made)
    db.commit()
    return [offer.id for offer in made]


def follow(db: Session, request_id: uuid.UUID, mailer: Mailer, queue: JobQueue) -> None:
    """After anything happened to a request: over, everyone is told; else its free places go
    to the next companies."""
    request = db.get(ClientRequest, request_id)
    if request is None:
        return
    if request.status in ("chosen", "closed"):
        closing.finish(db, request_id, mailer)
        return
    for offer_id in _invite(db, request_id, datetime.now(UTC)):
        try:
            queue.enqueue_prepare_offer(offer_id)
        except Exception:
            logger.exception("the offer %s waits for the next pass", offer_id)


# ---------- the quote prepared ---------------------------------------------------------------


def _match(
    db: Session,
    org_id: uuid.UUID,
    need: Need,
    place: str | None,
    lines: Sequence[RequestLine],
    known: Catalogue,
) -> dict[str, MatchLineIn]:
    """The AI says what speaks of the same work, never a price: it is given none."""

    def listed(rows: list[str]) -> str:
        return "\n".join(rows) or "(aucune)"

    prompt = load_prompt(PROMPT)
    system, asked = prompt.render(
        title=need.title,
        place=f" ({PLACE_LABELS[place]})" if place in PLACE_LABELS else "",
        lines=listed([f"{ln.id} · {ln.label} · {ln.unit}" for ln in lines]),
        cadences=listed([f"{ref} · {c.name}" for ref, c in known.cadences.items()]),
        services=listed([f"{ref} · {s.name} · {s.unit}" for ref, s in known.services.items()]),
        past=listed(
            [
                f"{ref} · {p.label} · {p.unit} · {'accepté' if p.accepted else 'envoyé'}"
                for ref, p in known.past.items()
            ]
        ),
    )
    result = llm.complete(
        db,
        org_id=org_id,
        task=TASK,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": asked}],
        response_model=MatchOut,
        prompt_version=prompt.version,
        max_tokens=MAX_OUTPUT_TOKENS,
    )
    return picks_of(result.data, lines, known)


def prepare(db: Session, offer_id: uuid.UUID, mailer: Mailer) -> None:
    """The quote of a company, line by line, then the e-mail that says it is there. Without the
    AI, or without any price of its own, the lines come without a price."""
    offer = db.get(RequestOffer, offer_id)
    if offer is None or offer.status != "invited":
        return
    org_id, request = offer.org_id, db.get_one(ClientRequest, offer.request_id)
    need = for_company(request)
    if need is None:
        return
    scope_session(db, org_id)
    if offer.prepared_at is None:
        lines, known = lines_of(need), companies.catalogue_of(db, org_id)
        place = offer.facts.get("place")
        db.commit()  # nothing held while the model answers
        picks: dict[str, MatchLineIn] = {}
        if not known.empty:
            try:
                picks = _match(db, org_id, need, place, lines, known)
            except Exception as exc:
                db.rollback()
                if not isinstance(exc, llm.LlmError):
                    logger.exception("the quote of offer %s could not be prepared", offer_id)
        proposals = [(line, propose(line, picks.get(line.id), known)) for line in lines]
        db.refresh(offer, with_for_update=True)
        if offer.prepared_at is None:
            offer.lines = [
                {
                    "label": line.label,
                    "unit": line.unit,
                    "quantity": format(line.quantity.normalize(), "f"),
                    "price_cents": price.price_cents,
                    "source": price.source,
                    "to_check": price.to_check,
                }
                for line, price in proposals
            ]
            offer.prepared_at = datetime.now(UTC)
        db.commit()
    _tell(db, offer, need, mailer)


def _tell(db: Session, offer: RequestOffer, need: Need, mailer: Mailer) -> None:
    db.refresh(offer, with_for_update=True)
    if offer.invited_told_at is not None or offer.status != "invited":
        db.rollback()
        return
    org = db.get_one(Organization, offer.org_id)
    to = companies.address_of(db, org)
    if to is not None:
        km, priced = offer.facts.get("km"), all(ln["price_cents"] for ln in offer.lines)
        where = f"{need.city}, à {round(km)} km de chez vous" if km and km >= 1 else need.city
        work = "Pilao a préparé le devis avec vos prix : relisez-le, changez ce que vous voulez"
        if not priced:
            work = "Pilao a commencé le devis : il vous reste des prix à donner. Relisez-le"
        until = offer.answer_by.astimezone(PARIS)
        url = f"{get_settings().app_base_url}/crm/demandes/{offer.id}"
        sent = send_quietly(
            mailer,
            Email(
                to=to,
                subject=f"Une demande pour vous : {need.title} à {need.city}",
                body=(
                    f"Bonjour,\n\nUn client cherche une entreprise : {need.title}, à {where}.\n\n"
                    f"{work}, puis envoyez-le. Rien ne part sans vous.\n\n"
                    f"Vous avez jusqu'au {until:%d/%m/%Y à %H h %M} pour répondre : {url}\n\n"
                    "Ce n'est pas pour vous ? Dites-le sur la même page, votre place ira à une"
                    " autre entreprise.\n\nL'équipe Pilao"
                ),
            ),
        )
        if not sent:  # tried again by the next pass
            db.rollback()
            return
    offer.invited_told_at = datetime.now(UTC)
    db.commit()


# ---------- every fifteen minutes ------------------------------------------------------------


def _each(db: Session, ids: Sequence[uuid.UUID], act: Callable[[uuid.UUID], object]) -> None:
    for record_id in ids:
        unscope_session(db)
        try:
            act(record_id)
        except Exception:  # one request's trouble never stops the others
            logger.exception("the request or offer %s could not go on", record_id)
            db.rollback()
    unscope_session(db)


def _expire(db: Session, now: datetime) -> None:
    """Three days without an answer, a quote that could not be made, or one the company gave
    up: the place is free."""
    late = db.scalars(
        select(RequestOffer)
        .where(
            or_(
                (RequestOffer.status == "invited") & (RequestOffer.answer_by < now),
                (RequestOffer.status == "sending") & (RequestOffer.answer_by < now - MAKING),
            )
        )
        .with_for_update(skip_locked=True)
    ).all()
    for offer in late:
        offer.status, offer.ended_at = "expired", now
    given_up = db.scalars(
        select(RequestOffer)
        .outerjoin(Quote, Quote.id == RequestOffer.quote_id)
        .where(
            RequestOffer.status.in_(("sending", "sent")),
            or_(Quote.id.is_(None), Quote.stage == "lost"),
        )
        .with_for_update(of=RequestOffer, skip_locked=True)
    ).all()
    for offer in given_up:
        offer.status, offer.ended_at = "declined", now
    over = db.scalars(
        select(ClientRequest)
        .where(
            ClientRequest.status == "open",
            ClientRequest.closes_on < now.astimezone(PARIS).date(),
        )
        .with_for_update(skip_locked=True)
    ).all()
    for request in over:
        request.status, request.end_reason, request.ended_at = "closed", "expired", now
    db.commit()


def sweep(
    db: Session,
    mailer: Mailer,
    queue: JobQueue,
    storage: ObjectStorage,
    now: datetime | None = None,
) -> None:
    """What time brings (nobody answered, a request too old), and what the queue missed."""
    now = now or datetime.now(UTC)
    _expire(db, now)
    going = select(ClientRequest.id).where(
        or_(
            ClientRequest.status == "open",
            ClientRequest.ended_at.is_not(None) & ClientRequest.ended_told_at.is_(None),
        )
    )
    _each(
        db,
        db.scalars(going.order_by(ClientRequest.opened_at)).all(),
        lambda i: follow(db, i, mailer, queue),
    )
    waiting = select(RequestOffer.id).where(
        RequestOffer.status == "invited",
        RequestOffer.invited_told_at.is_(None),
        RequestOffer.created_at < now - TRY_AGAIN,
    )
    _each(db, db.scalars(waiting).all(), lambda i: queue.enqueue_prepare_offer(i))
    untold = select(RequestOffer.id).where(
        RequestOffer.status == "sent",
        RequestOffer.client_told_at.is_(None),
        RequestOffer.sent_at < now - TRY_AGAIN,
    )
    _each(db, db.scalars(untold).all(), lambda i: offers.tell_client(db, i, mailer))
    closing.purge(db, storage, now)
