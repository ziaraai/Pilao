"""The requests a company receives (ADR-095): it reads one, validates the quote prepared or
leaves its place. The quote is an ordinary quote of its CRM; it reaches the client once its PDF
is made. Every function here works on the company's own session."""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.email import Email, Mailer, send_quietly
from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.lookup import by_id
from app.db.models import (
    AuditLog,
    ClientRequest,
    ClientRequestFile,
    CompanyProfile,
    CrmClient,
    Organization,
    Quote,
    RequestOffer,
    RequestSettings,
    User,
)
from app.domain.client_request import mask_contacts, works_done
from app.domain.trades import TRADES
from app.schemas.client_request import RequestFileOut
from app.schemas.crm import CrmQuoteIn
from app.schemas.request_offers import (
    CompanyRequestOut,
    ContactOut,
    OfferIn,
    RequestItemOut,
    RequestListOut,
    RequestSettingsIn,
    RequestSettingsOut,
)
from app.services import credits, crm_quotes, quote_links, quotes
from app.services.crm_billing_settings import settings_row
from app.services.documents import PARIS
from app.services.paper import IMAGES
from app.services.requests import access, companies
from app.services.requests.intake import files_of, need_of
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.requests")

NOT_FOUND = "Demande introuvable."
OVER = "Cette demande est terminée : le client a choisi, ou l'a arrêtée."
ANSWERED = "Vous avez déjà répondu à cette demande, ou le délai est passé."


def _find(db: Session, offer_id: uuid.UUID) -> RequestOffer:
    offer = db.get(RequestOffer, offer_id)  # the session is scoped: another company's is None
    if offer is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    return offer


def _held(db: Session, offer_id: uuid.UUID) -> tuple[RequestOffer, ClientRequest]:
    """The request then the invitation, read again and held: the client's choice, the time
    that runs out and the company's answer never cross."""
    offer = _find(db, offer_id)
    request = db.get(ClientRequest, offer.request_id, with_for_update=True, populate_existing=True)
    assert request is not None
    db.refresh(offer, with_for_update=True)
    return offer, request


def _follow(queue: JobQueue, request_id: uuid.UUID) -> None:
    try:
        queue.enqueue_follow_request(request_id)
    except Exception:
        logger.exception("the request %s waits for the next pass", request_id)


# ---------- reading ---------------------------------------------------------------------------


def _item(offer: RequestOffer, request: ClientRequest, quote: Quote | None) -> RequestItemOut:
    need = need_of(request)
    return RequestItemOut.model_validate(
        {
            "id": offer.id,
            "title": need.title if need else "Demande",
            "city": need.city if need else None,
            "km": offer.facts.get("km"),
            "status": offer.status,
            "received_at": offer.created_at,
            "answer_by": offer.answer_by,
            "total_ht_cents": quote.total_ht_cents if quote else None,
        }
    )


def all_of(db: Session) -> RequestListOut:
    """The ones to answer first, the most pressing at the top; then the others, newest first."""
    rows = list(db.scalars(select(RequestOffer).order_by(RequestOffer.created_at.desc())))
    requests = by_id(db, ClientRequest, [o.request_id for o in rows])
    made = by_id(db, Quote, [o.quote_id for o in rows])
    waiting = sorted((o for o in rows if o.status == "invited"), key=lambda o: o.answer_by)
    others = [o for o in rows if o.status != "invited"]
    return RequestListOut(
        items=[
            _item(o, requests[o.request_id], made.get(o.quote_id) if o.quote_id else None)
            for o in [*waiting, *others]
        ],
        waiting=len(waiting),
    )


def waiting(db: Session) -> list[RequestItemOut]:
    """« À traiter »: what waits for an answer."""
    return [item for item in all_of(db).items if item.status == "invited"]


def _reasons(offer: RequestOffer, trade: str | None) -> list[str]:
    km, similar = offer.facts.get("km"), int(offer.facts.get("similar") or 0)
    out = ["Votre métier"] if trade else []
    if km is None:
        out.append("Dans votre département")
    else:
        out.append("Dans votre ville" if km < 1 else f"À {round(km)} km de chez vous")
    if similar:
        out.append(works_done(similar, offer.facts.get("place")))
    return out


def shown(db: Session, offer: RequestOffer) -> CompanyRequestOut:
    request = db.get_one(ClientRequest, offer.request_id)
    quote = db.get(Quote, offer.quote_id) if offer.quote_id else None
    need = need_of(request)
    assert need is not None  # a request leaves only once it is filled in
    trade = TRADES.get(need.trade or "")
    hidden = need.model_copy(
        update={
            "details": [mask_contacts(d) for d in need.details],
            "schedule": mask_contacts(need.schedule) if need.schedule else None,
            "answer": mask_contacts(need.answer) if need.answer else None,
        }
    )
    chosen = offer.status == "chosen"
    terms = quotes.starting_terms(settings_row(db, offer.org_id))
    return CompanyRequestOut.model_validate(
        {
            **_item(offer, request, quote).model_dump(),
            "trade": trade.label if trade else None,
            "client_name": request.name,
            "kind": request.kind,
            "postal_code": need.postal_code,
            "text": mask_contacts(request.text),
            "need": hidden.model_dump(),
            "files": [
                RequestFileOut(id=f.id, name=mask_contacts(f.filename), image=f.mime in IMAGES)
                for f in files_of(db, request.id)
            ],
            "reasons": _reasons(offer, need.trade),
            "prepared": offer.prepared_at is not None,
            "lines": offer.lines,
            "starts_on": offer.starts_on,
            "message": offer.message,
            "vat_bp": quote.vat_bp if quote else terms["vat_bp"],
            "quote_id": offer.quote_id,
            "quote_number": quote.number if quote else None,
            "quote_error": quote.error if quote else None,
            "contact": (
                ContactOut(
                    name=request.name,
                    email=request.email,
                    phone=request.phone,
                    address=request.address_line,
                )
                if chosen
                else None
            ),
            "places": offer.places,
        }
    )


def one(db: Session, offer_id: uuid.UUID) -> CompanyRequestOut:
    offer = _find(db, offer_id)
    if offer.seen_at is None:
        offer.seen_at = datetime.now(UTC)
        db.commit()
    return shown(db, offer)


def file_of(db: Session, offer_id: uuid.UUID, file_id: uuid.UUID) -> ClientRequestFile:
    offer = _find(db, offer_id)
    record = db.get(ClientRequestFile, file_id)
    if record is None or record.request_id != offer.request_id:
        raise ApiError(404, "not_found", "Fichier introuvable.")
    return record


# ---------- answering --------------------------------------------------------------------------


def _client_for(
    db: Session, user: User, request: ClientRequest, code: str | None, city: str | None
) -> CrmClient:
    """The client in the company's CRM: the one it already has by this name in this town, else a
    new one, without what only an accepted quote gives."""
    known = db.scalars(
        select(CrmClient).where(
            func.lower(CrmClient.name) == (request.name or "").lower(),
            CrmClient.postal_code == code,
            CrmClient.archived_at.is_(None),
        )
    ).first()
    if known is not None:
        return known
    asked = (request.opened_at or request.created_at).astimezone(PARIS)
    client = CrmClient(
        org_id=user.org_id,
        kind=request.kind or "company",
        name=request.name or "Client",
        postal_code=code,
        city=city,
        notes=f"Demande reçue par Pilao le {asked:%d/%m/%Y}.",
        created_by=user.id,
    )
    db.add(client)
    db.flush()
    return client


def send(
    db: Session, user: User, offer_id: uuid.UUID, data: OfferIn, queue: JobQueue
) -> CompanyRequestOut:
    """« Valider et envoyer »: the quote is made; it leaves by itself once its PDF is there."""
    credits.lock_org(db, user.org_id)
    offer, request = _held(db, offer_id)
    if offer.status in ("sending", "sent"):  # pressed twice
        return shown(db, offer)
    if request.status != "open":
        raise ApiError(409, "request_over", OVER)
    if offer.status != "invited":
        raise ApiError(409, "request_answered", ANSWERED)
    need = need_of(request)
    assert need is not None
    client = _client_for(db, user, request, need.postal_code, need.city)
    org = db.get_one(Organization, user.org_id)
    facts = companies.facts_of(db, org, offer.facts.get("km"), offer.facts.get("place"))

    def joined(quote: Quote) -> None:
        offer.quote_id, offer.status = quote.id, "sending"
        offer.starts_on, offer.message = data.starts_on, data.message or None
        offer.facts = facts

    crm_quotes.create_quote(
        db,
        user,
        CrmQuoteIn(client_id=client.id, title=need.title, lines=data.lines),
        queue,
        then=joined,
    )
    return shown(db, _find(db, offer_id))


def decline(db: Session, user: User, offer_id: uuid.UUID, queue: JobQueue) -> CompanyRequestOut:
    """« Ne pas répondre »: the place goes to the next company at once."""
    offer, request = _held(db, offer_id)
    if offer.status == "invited":
        offer.status, offer.ended_at = "declined", datetime.now(UTC)
        db.add(
            AuditLog(
                org_id=offer.org_id,
                user_id=user.id,
                action="decline",
                entity="request_offer",
                entity_id=offer.id,
            )
        )
        db.commit()
        _follow(queue, request.id)
    elif offer.status != "declined":
        raise ApiError(409, "request_answered", ANSWERED)
    return shown(db, offer)


# ---------- the quote is ready ------------------------------------------------------------------


def quote_ready(db: Session, quote_id: uuid.UUID, mailer: Mailer) -> None:
    """In the worker, once the files of a quote are made: the one validated for a request goes to
    its client. A draft the company keeps for itself never leaves here."""
    offer_id = db.scalar(select(RequestOffer.id).where(RequestOffer.quote_id == quote_id))
    if offer_id is None:
        return
    quote = quote_links.locked(db, quote_id)
    scope_session(db, quote.org_id)
    offer, request = _held(db, offer_id)
    if (
        quote.status != "ready"
        or quote.file_id is None
        or offer.status != "sending"
        or request.status != "open"
    ):
        db.rollback()
        return
    now = datetime.now(UTC)
    quote_links.ensure(db, quote, quote.created_by)
    quote.stage, quote.sent_at = "sent", now
    offer.status, offer.sent_at = "sent", now
    db.add(
        AuditLog(
            org_id=quote.org_id,
            user_id=quote.created_by,
            action="send",
            entity="quote",
            entity_id=quote.id,
            meta={"number": quote.number, "request": str(request.id)},
        )
    )
    db.commit()
    tell_client(db, offer.id, mailer)


def tell_client(db: Session, offer_id: uuid.UUID, mailer: Mailer) -> None:
    offer = db.get(RequestOffer, offer_id, with_for_update=True, populate_existing=True)
    if offer is None or offer.client_told_at is not None or offer.status != "sent":
        db.rollback()
        return
    request = db.get_one(ClientRequest, offer.request_id)
    org = db.get_one(Organization, offer.org_id)
    need, url = need_of(request), access.page_url(request)
    if request.email is None or need is None or url is None:
        db.rollback()
        return
    sent = send_quietly(
        mailer,
        Email(
            to=request.email,
            subject=f"{org.name} répond à votre demande : {need.title}",
            body=(
                f"Bonjour,\n\n{org.name} vous a envoyé un devis pour « {need.title} » à"
                f" {need.city}.\n\nVos devis, classés selon ce qui compte pour vous : {url}\n\n"
                "Vous pouvez en accepter un, poser une question ou attendre les autres."
                "\n\nL'équipe Pilao"
            ),
        ),
    )
    if sent:
        offer.client_told_at = datetime.now(UTC)
    db.commit()


# ---------- how far, or not now -----------------------------------------------------------------


def _settings(db: Session, org_id: uuid.UUID) -> RequestSettings | None:
    return db.scalar(select(RequestSettings).where(RequestSettings.org_id == org_id))


def settings_out(db: Session, org: Organization) -> RequestSettingsOut:
    row, town = _settings(db, org.id), companies.town_of(org)
    trades = db.scalar(select(CompanyProfile.trades).where(CompanyProfile.org_id == org.id))
    return RequestSettingsOut(
        radius_km=row.radius_km if row else companies.RADIUS_KM,
        paused=row.paused if row else False,
        town=town.name if town else org.city,
        trades=[TRADES[t].label for t in trades or [] if t in TRADES],
        has_prices=not companies.catalogue_of(db, org.id).empty,
    )


def save_settings(db: Session, org: Organization, data: RequestSettingsIn) -> RequestSettingsOut:
    credits.lock_org(db, org.id)
    row = _settings(db, org.id)
    if row is None:
        row = RequestSettings(org_id=org.id)
        db.add(row)
    row.radius_km, row.paused = data.radius_km, data.paused
    db.commit()
    return settings_out(db, org)
