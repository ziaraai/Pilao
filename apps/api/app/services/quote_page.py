"""The quote as its client opens it (ADR-093): a public page, without account, reached by its
link only. The token is looked up by its hash, then the session is scoped to the company. The
client reads, agrees and signs, refuses, or asks a question; nothing else can be done here."""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.security import hash_token
from app.core.tenancy import scope_session
from app.db.models import AuditLog, File, Organization, Quote, QuoteLink, QuoteQuestion
from app.documents import render
from app.domain.quote_acceptance import LinkState
from app.modules import has_module
from app.schemas.quote_page import (
    AcceptIn,
    AskIn,
    PageCompanyOut,
    PageQuestionOut,
    QuotePageOut,
    RefuseIn,
)
from app.services import file_view, quote_links
from app.services.documents import load_logo
from app.services.requests import closing
from app.storage.objects import ObjectStorage
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.quote_page")

CLOSED = "Ce lien ne fonctionne pas. Demandez un nouveau lien à l'entreprise qui vous l'a envoyé."
NO_FILE = "Ce document n'est plus disponible."
MAX_QUESTIONS = 20
TOO_MANY = "Vous avez déjà posé beaucoup de questions : appelez l'entreprise."
_ENDED: dict[LinkState, str] = {
    "changed": "Ce devis a changé ou n'est plus proposé : demandez le nouveau à l'entreprise.",
    "expired": "Ce devis n'est plus valable : demandez-en un nouveau à l'entreprise.",
    "accepted": "Ce devis est déjà accepté.",
    "refused": "Vous avez déjà refusé ce devis : appelez l'entreprise si vous changez d'avis.",
}


def link_by_token(db: Session, token: str) -> QuoteLink:
    """The link (an unscoped session), then the session scoped to its company. The same answer
    for an unknown token, a suspended company or one without the CRM."""
    link = db.scalar(select(QuoteLink).where(QuoteLink.token_hash == hash_token(token)))
    org = db.get(Organization, link.org_id) if link is not None else None
    if link is None or org is None or org.suspended_at is not None or not has_module(org, "crm"):
        raise ApiError(404, "link_closed", CLOSED)
    scope_session(db, org.id)
    return link


def _file_of(db: Session, link: QuoteLink) -> File | None:
    """What this link shows: the signed copy once made, else the PDF of its version."""
    file_id = link.signed_file_id or link.file_id
    return db.get(File, file_id) if file_id else None


def page(db: Session, link: QuoteLink, storage: ObjectStorage) -> QuotePageOut:
    quote = db.get_one(Quote, link.quote_id)
    org = db.get_one(Organization, link.org_id)
    state = quote_links.state_of(db, link, quote)
    asked = db.scalars(
        select(QuoteQuestion)
        .where(QuoteQuestion.link_id == link.id)
        .order_by(QuoteQuestion.created_at)
    ).all()
    out = QuotePageOut(
        state=state,
        company=PageCompanyOut(
            name=org.name,
            phone=org.phone,
            email=quote_links.company_address(db, org, link),
            has_logo=org.logo_file_id is not None,
        ),
        **link.shown,
        pages=0,
        answered_at=link.answered_at,
        signer_name=link.signer_name,
        signed_copy=link.signed_file_id is not None,
        questions=[PageQuestionOut(text=q.text, asked_at=q.created_at) for q in asked],
    )
    record = _file_of(db, link) if state != "changed" else None
    if record is not None:
        key = record.storage_key
        db.commit()  # no transaction held while the PDF is read
        out.pages = _pages(key, storage)
    return out


def _pages(key: str, storage: ObjectStorage) -> int:
    try:
        with storage.get(key) as fileobj:
            return render.page_count(fileobj)
    except Exception:  # its download is still offered
        logger.exception("the pages of a quote could not be counted")
        return 0


def _readable(db: Session, link: QuoteLink) -> File:
    quote = db.get_one(Quote, link.quote_id)
    record = _file_of(db, link)
    if record is None or quote_links.state_of(db, link, quote) == "changed":
        raise ApiError(404, "not_found", NO_FILE)
    db.expunge(record)
    db.commit()  # no transaction held while the file is read
    return record


def picture(db: Session, link: QuoteLink, number: int, storage: ObjectStorage) -> bytes:
    return file_view.page(_readable(db, link), number, storage)


def document(db: Session, link: QuoteLink, storage: ObjectStorage) -> tuple[str, bytes]:
    """The PDF to download: its name, its bytes."""
    record = _readable(db, link)
    with storage.get(record.storage_key) as fileobj:
        return record.filename, fileobj.read()


def logo(db: Session, link: QuoteLink, storage: ObjectStorage) -> bytes:
    data = load_logo(db, db.get_one(Organization, link.org_id), storage)
    if data is None:
        raise ApiError(404, "not_found", NO_FILE)
    return data


# ---------- the answer ---------------------------------------------------------------------


def _held(db: Session, link: QuoteLink) -> tuple[QuoteLink, Quote, LinkState]:
    """The quote then its link, read again and held: one answer, whatever is pressed twice."""
    quote = quote_links.locked(db, link.quote_id)
    db.refresh(link, with_for_update=True)
    return link, quote, quote_links.state_of(db, link, quote)


def _record(db: Session, quote: Quote, link: QuoteLink, action: str) -> None:
    db.add(
        AuditLog(
            org_id=quote.org_id,
            user_id=None,  # the client: no account
            action=action,
            entity="quote",
            entity_id=quote.id,
            meta={"number": quote.number, "link": str(link.id), "by": link.signer_name},
        )
    )


def _tell(queue: JobQueue, kind: str, record_id: uuid.UUID) -> None:
    """The worker makes the signed copy and writes to both; when the queue is down, the next
    pass finds it (``quote_answers.sweep``): what the client did is already saved."""
    try:
        if kind == "answer":
            queue.enqueue_quote_answer(record_id)
        else:
            queue.enqueue_quote_question(record_id)
    except Exception:
        logger.exception("the %s %s waits for the next pass", kind, record_id)


def _follow(queue: JobQueue, request_id: uuid.UUID | None) -> None:
    """The request this quote answered goes on, or ends (ADR-095)."""
    if request_id is None:
        return
    try:
        queue.enqueue_follow_request(request_id)
    except Exception:
        logger.exception("the request %s waits for the next pass", request_id)


def accept(
    db: Session,
    link: QuoteLink,
    data: AcceptIn,
    ip: str | None,
    browser: str | None,
    storage: ObjectStorage,
    queue: JobQueue,
) -> QuotePageOut:
    link, quote, state = _held(db, link)
    if state == "accepted":  # pressed twice, or the answer was lost on the way
        return page(db, link, storage)
    if state != "open":
        raise ApiError(409, f"quote_{state}", _ENDED[state])
    now = datetime.now(UTC)
    shown = db.get(File, link.file_id) if link.file_id else None
    link.answer, link.answered_at = "accepted", now
    link.signer_name, link.signer_role = data.name, data.role or None
    link.signature = [[list(point) for point in stroke] for stroke in data.signature]
    link.ip, link.browser = ip, (browser or "")[:300] or None
    link.pdf_sha256 = shown.sha256 if shown else None
    quote.stage, quote.decided_at, quote.lost_reason = "accepted", now, None
    request_id = closing.accepted(db, quote)  # of the marketplace: one accepted, never two
    _record(db, quote, link, "accept")
    db.commit()
    _tell(queue, "answer", link.id)
    _follow(queue, request_id)
    return page(db, link, storage)


def refuse(
    db: Session, link: QuoteLink, data: RefuseIn, storage: ObjectStorage, queue: JobQueue
) -> QuotePageOut:
    link, quote, state = _held(db, link)
    if state == "refused":
        return page(db, link, storage)
    if state == "open" and quote.stage == "accepted":  # said by phone: works may be planned
        state = "accepted"
    if state != "open":
        raise ApiError(409, f"quote_{state}", _ENDED[state])
    now = datetime.now(UTC)
    link.answer, link.answered_at, link.comment = "refused", now, data.comment or None
    quote.stage, quote.decided_at, quote.lost_reason = "lost", now, data.reason
    request_id = closing.refused(db, quote)
    _record(db, quote, link, "refuse")
    db.commit()
    _tell(queue, "answer", link.id)
    _follow(queue, request_id)
    return page(db, link, storage)


def ask(
    db: Session, link: QuoteLink, data: AskIn, storage: ObjectStorage, queue: JobQueue
) -> QuotePageOut:
    """A question, whatever the state of the quote: even too old, it may be asked again."""
    count = select(func.count(QuoteQuestion.id)).where(QuoteQuestion.quote_id == link.quote_id)
    if (db.scalar(count) or 0) >= MAX_QUESTIONS:
        raise ApiError(409, "too_many_questions", TOO_MANY)
    question = QuoteQuestion(
        org_id=link.org_id,
        link_id=link.id,
        quote_id=link.quote_id,
        text=data.text,
        reply_to=data.reply_to or None,
    )
    db.add(question)
    db.commit()
    _tell(queue, "question", question.id)
    return page(db, link, storage)
