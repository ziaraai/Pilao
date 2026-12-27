"""The end of a request (ADR-095): the client accepts one quote, stops, or thirty days pass. One
quote only is accepted; the other companies are told, with their place on each criterion, never
who was chosen nor any price. Then everything about the client is erased."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.email import Email, Mailer, send_quietly
from app.core.errors import ApiError
from app.core.tenancy import scope_session, unscope_session
from app.db.models import (
    ClientRequest,
    ClientRequestFile,
    CrmClient,
    Organization,
    Quote,
    RequestOffer,
)
from app.domain.request_ranking import places_of
from app.services import quote_links
from app.services.files import discard_object
from app.services.requests import access, companies
from app.services.requests.intake import for_company, need_of
from app.services.requests.received import facts, received
from app.storage.objects import ObjectStorage

logger = logging.getLogger("pilao.requests")

ALREADY = "Vous avez déjà accepté un autre devis pour cette demande."
STOPPED = "Votre demande est terminée : écrivez-en une nouvelle."
UNCONFIRMED = timedelta(days=1)
KEPT = timedelta(days=90)


# ---------- the client answers a quote -----------------------------------------------------------


def _offer_of(db: Session, quote: Quote) -> tuple[RequestOffer, ClientRequest] | None:
    """The request a quote answers, held; None for any other quote. The quote is held by the
    caller, on its company's session."""
    offer = db.scalar(select(RequestOffer).where(RequestOffer.quote_id == quote.id))
    if offer is None:
        return None
    request = db.get(ClientRequest, offer.request_id, with_for_update=True, populate_existing=True)
    assert request is not None
    db.refresh(offer, with_for_update=True)
    return offer, request


def accepted(db: Session, quote: Quote) -> uuid.UUID | None:
    """In the very transaction of the agreement: one accepted quote for a request, and its
    company gets the client's contacts. The request to follow, if any."""
    found = _offer_of(db, quote)
    if found is None:
        return None
    offer, request = found
    if request.status == "chosen" and offer.status != "chosen":
        raise ApiError(409, "request_over", ALREADY)
    if request.status not in ("open", "chosen"):
        raise ApiError(409, "request_over", STOPPED)
    now = datetime.now(UTC)
    offer.status, offer.ended_at = "chosen", now
    request.status, request.ended_at = "chosen", now
    quote.sent_to = request.email
    client = db.get(CrmClient, quote.client_id) if quote.client_id else None
    if client is not None:
        client.email = client.email or request.email
        client.phone = client.phone or request.phone
        client.address_line = client.address_line or request.address_line
    return request.id


def refused(db: Session, quote: Quote) -> uuid.UUID | None:
    """The client does not want this one: its place goes to the next company."""
    found = _offer_of(db, quote)
    if found is None:
        return None
    offer, request = found
    offer.status, offer.ended_at = "refused", datetime.now(UTC)
    return request.id


def client_email(db: Session, quote: Quote) -> str | None:
    """Where to answer a question asked on a quote of a request: asking gives the address."""
    return db.scalar(
        select(ClientRequest.email)
        .join(RequestOffer, RequestOffer.request_id == ClientRequest.id)
        .where(RequestOffer.quote_id == quote.id)
    )


def chosen_contact(db: Session, quote: Quote) -> str | None:
    """« 04 77 00 00 00, direction@ecole.fr, 4 rue… »: for the company whose quote is accepted."""
    request = db.scalar(
        select(ClientRequest)
        .join(RequestOffer, RequestOffer.request_id == ClientRequest.id)
        .where(RequestOffer.quote_id == quote.id, RequestOffer.status == "chosen")
    )
    if request is None:
        return None
    said = [x for x in (request.phone, request.email, request.address_line) if x]
    return ", ".join(said) or None


# ---------- stopped, or erased --------------------------------------------------------------------


def stop(request: ClientRequest, reason: str) -> None:
    """The request, held by the caller, takes no more quotes."""
    if request.status in ("reading", "draft", "open"):
        request.status, request.end_reason = "closed", reason
        request.ended_at = datetime.now(UTC)


def erase(db: Session, request: ClientRequest, storage: ObjectStorage) -> None:
    """« Effacer ma demande »: at once, everything the client gave; its page is gone. What is
    left says only that a request took place, for the companies that answered it. The request is
    held by the caller."""
    files = db.scalars(
        select(ClientRequestFile).where(ClientRequestFile.request_id == request.id)
    ).all()
    keys = [f.storage_key for f in files]
    if request.opened_at is None:  # no company ever knew of it
        db.delete(request)
    else:
        for record in files:
            db.delete(record)
        _empty(request)
    db.commit()
    for key in keys:
        discard_object(storage, key)


def _empty(request: ClientRequest) -> None:
    stop(request, "client")
    need = need_of(request)
    request.text, request.error = "", None
    request.need = (
        need.model_copy(
            update={"details": [], "schedule": None, "answer": None, "question": None}
        ).model_dump(mode="json")
        if need
        else None
    )
    request.name = request.email = request.phone = request.address_line = None
    request.token_hash, request.secret = f"erased:{request.id}", ""
    request.code_hash = None


def purge(db: Session, storage: ObjectStorage, now: datetime) -> int:
    """A request never confirmed is kept one day; the others ninety days after their end."""
    old = db.scalars(
        select(ClientRequest)
        .where(
            or_(
                ClientRequest.status.in_(("reading", "draft"))
                & (ClientRequest.updated_at < now - UNCONFIRMED),
                ClientRequest.ended_at < now - KEPT,
            )
        )
        .with_for_update(skip_locked=True)
    ).all()
    ids = [r.id for r in old]
    keys = db.scalars(
        select(ClientRequestFile.storage_key).where(ClientRequestFile.request_id.in_(ids))
    ).all()
    for request in old:
        db.delete(request)
    db.commit()
    for key in keys:
        discard_object(storage, key)
    return len(ids)


# ---------- everyone is told -----------------------------------------------------------------------


def _settle(db: Session, request: ClientRequest) -> None:
    """Where each invitation ends, in one go; the request is held by the caller."""
    got = received(db, request)
    compared = [r for r in got if r.offer.status in ("sent", "chosen")]
    need = need_of(request)
    wanted = need.starts_on if need else None
    numbers = facts(request, compared)
    chosen = request.status == "chosen"
    now = datetime.now(UTC)
    for r in compared:
        if r.offer.status == "sent":
            if chosen:
                r.offer.places = places_of(numbers, r.offer.id, wanted)
            r.offer.status, r.offer.ended_at = ("not_chosen" if chosen else "ended"), now
    for offer in db.scalars(
        select(RequestOffer).where(
            RequestOffer.request_id == request.id,
            RequestOffer.status.in_(("invited", "sending")),
        )
    ):
        offer.status, offer.ended_at = "ended", now


def _company_text(offer: RequestOffer, request: ClientRequest, number: str) -> tuple[str, str]:
    need = for_company(request)
    title = f"{need.title} à {need.city}" if need else "la demande"
    if offer.status == "not_chosen":
        lines = "\n".join(
            f"- {p['label']} : {p['place']}{'er' if p['place'] == 1 else 'e'} sur {p['among']}"
            for p in offer.places or []
        )
        return (
            f"Le client a choisi une autre entreprise : {title}",
            (
                f"Le client a accepté un autre devis pour « {title} ». Votre devis {number} est"
                f" marqué « Perdu ».\n\nLa place de votre devis parmi ceux qu'il a reçus :\n{lines}"
            ),
        )
    why = (
        "Le client a arrêté sa demande"
        if request.end_reason == "client"
        else "La demande est terminée sans choix du client"
    )
    return (
        f"Demande terminée : {title}",
        f"{why} : « {title} ». Votre devis {number} est marqué « Perdu ».",
    )


def _tell_company(db: Session, offer_id: uuid.UUID, mailer: Mailer) -> bool:
    """One company whose quote was not chosen: its quote is lost, and it is told why."""
    offer = db.get_one(RequestOffer, offer_id)
    scope_session(db, offer.org_id)
    quote = quote_links.locked(db, offer.quote_id) if offer.quote_id else None
    request = db.get_one(ClientRequest, offer.request_id)
    if quote is None:
        offer.end_told_at = datetime.now(UTC)
        db.commit()
        return True
    if quote.stage in ("draft", "sent"):
        quote.stage, quote.decided_at = "lost", offer.ended_at
        quote.lost_reason = "competitor" if offer.status == "not_chosen" else "no_follow_up"
    db.commit()  # said to the CRM whatever becomes of the e-mail
    org = db.get_one(Organization, offer.org_id)
    to = companies.address_of(db, org)
    subject, body = _company_text(offer, request, quote.number)
    page = f"{get_settings().app_base_url}/crm/demandes/{offer.id}"
    text = f"Bonjour,\n\n{body}\n\nLa demande dans Pilao : {page}\n\nL'équipe Pilao"
    if to is not None and not send_quietly(mailer, Email(to=to, subject=subject, body=text)):
        return False
    offer.end_told_at = datetime.now(UTC)
    db.commit()
    return True


def _tell_client(request: ClientRequest, mailer: Mailer) -> bool:
    """Only when the end does not come from them."""
    need, url = need_of(request), access.page_url(request)
    if request.end_reason not in ("expired", "admin") or not request.email or not need or not url:
        return True
    why = (
        "Trente jours ont passé : votre demande ne reçoit plus de devis."
        if request.end_reason == "expired"
        else "Votre demande a été arrêtée par Pilao et ne reçoit plus de devis."
    )
    return send_quietly(
        mailer,
        Email(
            to=request.email,
            subject=f"Votre demande est terminée : {need.title}",
            body=(
                f"Bonjour,\n\n{why}\n\nVotre page reste ouverte 90 jours : {url}\n\n"
                "Vous cherchez toujours ? Écrivez une nouvelle demande :"
                f" {get_settings().app_base_url}/demande\n\nL'équipe Pilao"
            ),
        ),
    )


def finish(db: Session, request_id: uuid.UUID, mailer: Mailer) -> None:
    """In the worker, on an unscoped session: every company, then the client, told once. What an
    e-mail server refuses is tried again by the next pass."""
    request = db.get(ClientRequest, request_id, with_for_update=True, populate_existing=True)
    if (
        request is None
        or request.status not in ("chosen", "closed")
        or request.ended_told_at is not None
    ):
        db.rollback()
        return
    _settle(db, request)
    db.commit()
    waiting = db.scalars(
        select(RequestOffer.id).where(
            RequestOffer.request_id == request_id,
            RequestOffer.status.in_(("not_chosen", "ended")),
            RequestOffer.sent_at.is_not(None),
            RequestOffer.end_told_at.is_(None),
        )
    ).all()
    told = True
    for offer_id in waiting:
        unscope_session(db)
        told = _tell_company(db, offer_id, mailer) and told
    unscope_session(db)
    request = db.get_one(ClientRequest, request_id)
    if told and _tell_client(request, mailer):
        request.ended_told_at = datetime.now(UTC)
    db.commit()
