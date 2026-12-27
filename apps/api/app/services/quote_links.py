"""The link a client opens a quote with, seen from the company (ADR-093): made when the quote
leaves, one for each version; closed by itself when the quote changes, since it shows the very
PDF it was made for."""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import DecryptError, decrypt, encrypt
from app.core.errors import ApiError
from app.core.security import hash_token, new_token
from app.db.models import (
    AuditLog,
    Bid,
    CrmClient,
    Organization,
    Quote,
    QuoteLink,
    QuoteQuestion,
    User,
)
from app.domain.crm import valid_until
from app.domain.quote_acceptance import LinkState, link_state
from app.schemas.crm import CrmQuoteOut
from app.schemas.quote_page import ClientAnswerOut, QuestionOut, QuoteLinkOut
from app.services import quotes
from app.services.documents import today_paris

PURPOSE = "quote-link"
NOT_READY = "Le PDF du devis n'est pas prêt : attendez-le ou refaites-le."
STALE = "Les prix ont changé depuis : refaites d'abord le devis."
LOST = "Ce devis est perdu : remettez-le d'abord en brouillon."


def locked(db: Session, quote_id: uuid.UUID) -> Quote:
    """The quote read again and held until the end: an answer of the client and a change of the
    company never cross."""
    quote = db.get(Quote, quote_id, with_for_update=True, populate_existing=True)
    if quote is None:
        raise ApiError(404, "not_found", "Devis introuvable.")
    return quote


# ---------- making it ----------------------------------------------------------------------


def _shown(db: Session, quote: Quote, bid: Bid | None) -> dict[str, Any]:
    """The figures of this version, kept with the link: what the client agrees to."""
    out = quotes.quote_out(db, bid, quote)
    client = db.get(CrmClient, quote.client_id) if quote.client_id else None
    until = valid_until(quote.issued_on, quote.validity_days)
    return {
        "number": quote.number,
        "title": quote.title or (bid.title if bid else None),
        "client_name": client.name if client else (bid.buyer_name if bid else None),
        "individual": client is not None and client.kind == "individual",
        "total_ht_cents": out.total_ht_cents,
        "vat_bp": out.vat_bp,
        "vat_cents": out.vat_cents,
        "total_ttc_cents": out.total_ttc_cents,
        "deposit_bp": out.deposit_bp,
        "options_total_cents": out.options_total_cents,
        "issued_on": quote.issued_on.isoformat() if quote.issued_on else None,
        "valid_until": until.isoformat() if until else None,
    }


def page_url(token: str) -> str:
    return f"{get_settings().app_base_url}/d/{token}"


def can_leave(db: Session, quote: Quote) -> None:
    """The client may read the quote as it is now; else the reason."""
    if quote.status != "ready" or quote.file_id is None:
        raise ApiError(409, "not_ready", NOT_READY)
    if quotes.quote_out(db, db.get(Bid, quote.bid_id) if quote.bid_id else None, quote).stale:
        raise ApiError(409, "stale", STALE)


def ensure(db: Session, quote: Quote, user_id: uuid.UUID | None) -> str:
    """The address of the client's page for the quote as it is now (held by the caller, who
    commits): the same one while the quote does not change, so that every e-mail of it works."""
    can_leave(db, quote)
    bid = db.get(Bid, quote.bid_id) if quote.bid_id else None
    link = db.scalars(
        select(QuoteLink)
        .where(
            QuoteLink.quote_id == quote.id,
            QuoteLink.file_id == quote.file_id,
            QuoteLink.answer.is_distinct_from("refused"),
        )
        .order_by(QuoteLink.created_at.desc())
    ).first()
    token = None
    if link is not None:
        try:
            token = decrypt(link.secret, PURPOSE)
        except DecryptError:  # the server's key changed: another address for the same page
            token = new_token()
            link.token_hash, link.secret = hash_token(token), encrypt(token, PURPOSE)
    if token is None:
        token = new_token()
        link = QuoteLink(
            org_id=quote.org_id,
            quote_id=quote.id,
            file_id=quote.file_id,
            token_hash=hash_token(token),
            secret=encrypt(token, PURPOSE),
            shown=_shown(db, quote, bid),
            created_by=user_id,
        )
        db.add(link)
    db.flush()
    return page_url(token)


def can_share(db: Session, quote: Quote) -> None:
    """The same, for a link the company gives by itself."""
    if quote.stage == "lost":
        raise ApiError(409, "lost", LOST)
    can_leave(db, quote)


def share(db: Session, user: User, quote_id: uuid.UUID) -> QuoteLinkOut:
    """« Lien pour le client »: given by SMS or WhatsApp. A draft is sent by that."""
    quote = locked(db, quote_id)
    can_share(db, quote)
    url = ensure(db, quote, user.id)
    if quote.stage == "draft":
        quote.stage, quote.sent_at = "sent", datetime.now(UTC)
        quote.sent_to = quote.decided_at = quote.lost_reason = None
    db.add(
        AuditLog(
            org_id=quote.org_id,
            user_id=user.id,
            action="link",
            entity="quote",
            entity_id=quote.id,
            meta={"number": quote.number},
        )
    )
    db.commit()
    return QuoteLinkOut(url=url)


def company_address(db: Session, org: Organization, link: QuoteLink) -> str | None:
    """Where the client's answers go: the company's address, else who sent the quote."""
    if org.contact_email:
        return org.contact_email
    sender = db.get(User, link.created_by) if link.created_by else None
    if sender is not None:
        return sender.email
    admins = select(User.email).where(User.org_id == org.id, User.role == "org_admin")
    return db.scalars(admins.order_by(User.created_at)).first()


# ---------- its state ----------------------------------------------------------------------


def state_of(db: Session, link: QuoteLink, quote: Quote, today: date | None = None) -> LinkState:
    same = link.file_id is not None and link.file_id == quote.file_id and quote.status == "ready"
    if same and link.answer is None and quote.bid_id is not None:  # the prices of a dossier
        same = not quotes.quote_out(db, db.get(Bid, quote.bid_id), quote).stale
    until = link.shown.get("valid_until")
    return link_state(
        answer=link.answer,
        same_version=same,
        stage=quote.stage,
        until=date.fromisoformat(until) if until else None,
        today=today or today_paris(),
    )


# ---------- what the company reads ---------------------------------------------------------


def about(db: Session, quote: Quote) -> ClientAnswerOut | None:
    """Where the client stands, for the page of the quote; None without any link."""
    links = db.scalars(
        select(QuoteLink)
        .where(QuoteLink.quote_id == quote.id)
        .order_by(QuoteLink.created_at.desc())
    ).all()
    if not links:
        return None
    asked = db.scalars(
        select(QuoteQuestion)
        .where(QuoteQuestion.quote_id == quote.id)
        .order_by(QuoteQuestion.created_at.desc())
    )
    out = ClientAnswerOut(
        link=state_of(db, links[0], quote),
        questions=[
            QuestionOut(
                id=q.id,
                text=q.text,
                reply_to=q.reply_to,
                asked_at=q.created_at,
                answered_at=q.answered_at,
            )
            for q in asked
        ],
    )
    answered = max(
        (k for k in links if k.answered_at is not None),
        key=lambda k: k.answered_at or k.created_at,
        default=None,
    )
    if answered is None:
        return out
    return out.model_copy(
        update={
            "answer": answered.answer,
            "answered_at": answered.answered_at,
            "signer_name": answered.signer_name,
            "signer_role": answered.signer_role,
            "comment": answered.comment,
            "signed_file_id": answered.signed_file_id,
            "copy_sent_to": answered.copy_sent_to,
            "this_version": answered.file_id is not None and answered.file_id == quote.file_id,
        }
    )


def with_answer(db: Session, quote: Quote, out: CrmQuoteOut) -> CrmQuoteOut:
    return out.model_copy(update={"client": about(db, quote)})


def seen(db: Session, quote_id: uuid.UUID) -> None:
    """The page of the quote was opened: its answer leaves « À traiter »."""
    db.execute(
        update(QuoteLink)
        .where(
            QuoteLink.quote_id == quote_id,
            QuoteLink.answered_at.is_not(None),
            QuoteLink.seen_at.is_(None),
        )
        .values(seen_at=datetime.now(UTC))
    )
    db.commit()


def question_answered(db: Session, user: User, quote_id: uuid.UUID, question_id: uuid.UUID) -> None:
    """« J'ai répondu »: by phone or by e-mail, outside Pilao."""
    question = db.get(QuoteQuestion, question_id)
    if question is None or question.quote_id != quote_id:
        raise ApiError(404, "not_found", "Question introuvable.")
    if question.answered_at is None:
        question.answered_at = datetime.now(UTC)
        db.add(
            AuditLog(
                org_id=question.org_id,
                user_id=user.id,
                action="answer",
                entity="quote_question",
                entity_id=question.id,
            )
        )
    db.commit()
