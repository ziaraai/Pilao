"""After a client answered a quote from its link (ADR-093), in the worker: the signed copy is
made, sent to the client from the company, then the company is told, with the copy. What the
client did is saved before: a mail server that fails changes nothing of it. A notice that did not
leave is tried again every ten minutes, for a few hours."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.email import Attachment, Email, Mailer, send_quietly
from app.core.errors import ApiError
from app.core.tenancy import scope_session, unscope_session
from app.db.models import File, Organization, Quote, QuoteLink, QuoteQuestion
from app.domain.quote_acceptance import device_of
from app.exports.quote_docx import money
from app.exports.signed_quote import Agreement, signed_copy, when
from app.services import mailbox, quote_links
from app.services.crm_invoice_mail import PDF_MIME, signature
from app.services.files import discard_object, store_generated
from app.services.requests import closing
from app.storage.objects import ObjectStorage

logger = logging.getLogger("pilao.quote_answers")
TRY_AGAIN = timedelta(minutes=5)  # the worker had its turn
GIVE_UP = timedelta(hours=6)
REASONS = {
    "price": "le prix",
    "delay": "le délai",
    "competitor": "une autre entreprise a été choisie",
    "other": "une autre raison",
}


def _amount(link: QuoteLink) -> str | None:
    ttc, ht = link.shown.get("total_ttc_cents"), link.shown.get("total_ht_cents")
    if ttc is None or ht is None:
        return None
    return f"{money(ttc)} TTC ({money(ht)} HT)"


def _read(db: Session, file_id: uuid.UUID | None, storage: ObjectStorage) -> bytes | None:
    record = db.get(File, file_id) if file_id else None
    if record is None:
        return None
    with storage.get(record.storage_key) as fileobj:
        return fileobj.read()


def _make_copy(db: Session, link: QuoteLink, org: Organization, storage: ObjectStorage) -> None:
    """The signed PDF, in its own file: the quote's may be made again, this one stays."""
    data = signed_copy(
        _read(db, link.file_id, storage),
        Agreement(
            number=link.shown["number"],
            title=link.shown.get("title"),
            company=org.name,
            amount=_amount(link),
            signer=link.signer_name or "",
            role=link.signer_role,
            at=link.answered_at or datetime.now(UTC),
            ip=link.ip,
            browser=device_of(link.browser),
            sha256=link.pdf_sha256,
            strokes=[[(x, y) for x, y in stroke] for stroke in link.signature or []],
        ),
    )
    name = f"Devis {link.shown['number']} signé"
    record = store_generated(db, org, link.created_by, data, name, PDF_MIME, "pdf", storage)
    link.signed_file_id = record.id
    try:
        db.commit()
    except Exception:
        discard_object(storage, record.storage_key)
        raise


def _held(db: Session, link_id: uuid.UUID) -> QuoteLink | None:
    """The answer to tell, unless another worker is on it or has done it."""
    return db.scalars(
        select(QuoteLink)
        .where(QuoteLink.id == link_id, QuoteLink.told_at.is_(None))
        .where(QuoteLink.answered_at.is_not(None))
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    ).first()


def _joined(db: Session, link: QuoteLink, storage: ObjectStorage) -> tuple[Attachment, ...]:
    data = _read(db, link.signed_file_id, storage)
    name = f"Devis {link.shown['number']} signé.pdf"
    return (Attachment(name, data, PDF_MIME),) if data is not None else ()


def _to_client(
    db: Session,
    link: QuoteLink,
    quote: Quote,
    org: Organization,
    mailer: Mailer,
    storage: ObjectStorage,
) -> str | None:
    """The client's own copy, where the quote was sent; why it did not leave otherwise."""
    if quote.sent_to is None or link.copy_sent_to is not None or link.signed_file_id is None:
        return None
    company = quote_links.company_address(db, org, link) or ""
    number, at = link.shown["number"], when(link.answered_at or datetime.now(UTC))
    try:
        mailbox.post(
            db,
            org,
            mailer,
            company,
            to=quote.sent_to,
            subject=f"Votre accord sur le devis {number} — {org.name}",
            body=(
                f"Bonjour,\n\n{link.signer_name} a accepté et signé notre devis {number} le {at}. "
                "Vous trouverez ci-joint votre copie signée.\n\n"
                "Si cet accord ne vient pas de vous, répondez à cet e-mail.\n\n"
                f"Merci de votre confiance.\n\nCordialement,\n{signature(org)}"
            ),
            attachments=_joined(db, link, storage),
        )
    except ApiError as exc:
        return exc.message
    except Exception:
        logger.exception("the client's copy of %s did not leave", link.id)
        return "L'e-mail n'a pas pu être envoyé."
    link.copy_sent_to = quote.sent_to
    return None


def _accepted(
    link: QuoteLink, quote: Quote, problem: str | None, contact: str | None = None
) -> tuple[str, str]:
    """``contact``: given with the agreement, when the client came by a request (ADR-095)."""
    number, client = link.shown["number"], link.shown.get("client_name")
    who = f"{link.signer_name}{f' ({link.signer_role})' if link.signer_role else ''}"
    amount = _amount(link)
    body = f"{who} a accepté et signé en ligne le devis {number}"
    body += f" de {client}" if client else ""
    body += f", d'un montant de {amount}." if amount else "."
    body += " La copie signée est jointe."
    if contact:
        body += f"\n\nPour joindre le client : {contact}.\n\n"
    if link.copy_sent_to:
        body += f" Le client a reçu la sienne à {link.copy_sent_to}."
    elif problem:
        body += f"\n\nLa copie du client n'est pas partie : envoyez-lui celle-ci. ({problem})"
    else:
        body += " Le client peut télécharger la sienne depuis son lien."
    return f"Devis {number} accepté par {client or link.signer_name}", body


def _refused(link: QuoteLink, quote: Quote) -> tuple[str, str]:
    number, client = link.shown["number"], link.shown.get("client_name")
    body = f"{client or 'Le client'} a refusé le devis {number}."
    if quote.lost_reason in REASONS:
        body += f" Raison donnée : {REASONS[quote.lost_reason]}."
    body += f"\n\n« {link.comment} »" if link.comment else ""
    return f"Devis {number} refusé par {client or 'le client'}", body


def _to_company(
    db: Session,
    link: QuoteLink,
    quote: Quote,
    org: Organization,
    mailer: Mailer,
    subject: str,
    body: str,
    files: tuple[Attachment, ...] = (),
    reply_to: str | None = None,
) -> bool:
    to = quote_links.company_address(db, org, link)
    if to is None:
        return True  # nobody to write to: « À traiter » still says it
    page = f"{get_settings().app_base_url}/crm/devis/{quote.id}"
    return send_quietly(
        mailer,
        Email(
            to=to,
            subject=subject,
            body=f"Bonjour,\n\n{body}\n\nLe devis dans Pilao : {page}\n\nL'équipe Pilao",
            attachments=files,
            reply_to=reply_to or quote.sent_to,
        ),
    )


def tell_answer(db: Session, link_id: uuid.UUID, mailer: Mailer, storage: ObjectStorage) -> None:
    link = _held(db, link_id)
    if link is None:
        db.rollback()
        return
    scope_session(db, link.org_id)
    org = db.get_one(Organization, link.org_id)
    if link.answer == "accepted" and link.signed_file_id is None:
        _make_copy(db, link, org, storage)  # saved: a mail server that fails keeps it
        again = _held(db, link_id)
        if again is None:
            db.rollback()
            return
        link = again
    quote = db.get_one(Quote, link.quote_id)
    if link.answer == "accepted":
        problem = _to_client(db, link, quote, org, mailer, storage)
        subject, body = _accepted(link, quote, problem, closing.chosen_contact(db, quote))
        files = _joined(db, link, storage)
    else:
        subject, body = _refused(link, quote)
        files = ()
    if _to_company(db, link, quote, org, mailer, subject, body, files):
        link.told_at = datetime.now(UTC)
    db.commit()


def tell_question(db: Session, question_id: uuid.UUID, mailer: Mailer) -> None:
    question = db.scalars(
        select(QuoteQuestion)
        .where(QuoteQuestion.id == question_id, QuoteQuestion.told_at.is_(None))
        .with_for_update(skip_locked=True)
    ).first()
    if question is None:
        db.rollback()
        return
    scope_session(db, question.org_id)
    link, quote = db.get_one(QuoteLink, question.link_id), db.get_one(Quote, question.quote_id)
    org = db.get_one(Organization, question.org_id)
    number, client = link.shown["number"], link.shown.get("client_name") or "Le client"
    body = f"{client} pose une question sur le devis {number} :\n\n« {question.text} »\n\n"
    typed = question.reply_to or closing.client_email(db, quote)
    if typed:
        body += f"Pour lui répondre : {typed}"
    elif quote.sent_to:
        body += f"Répondez à cet e-mail : votre réponse part à {quote.sent_to}."
    else:
        body += "Le client n'a laissé ni téléphone ni e-mail : voyez sa fiche."
    told = _to_company(
        db,
        link,
        quote,
        org,
        mailer,
        f"Une question sur le devis {number} ({client})",
        body,
        reply_to=typed if typed and "@" in typed and " " not in typed else None,
    )
    if told:
        question.told_at = datetime.now(UTC)
    db.commit()


def sweep(db: Session, mailer: Mailer, storage: ObjectStorage, now: datetime | None = None) -> int:
    """Every ten minutes, over every company (unscoped session): the answers and questions whose
    notice did not leave."""
    now = now or datetime.now(UTC)
    links = db.scalars(
        select(QuoteLink.id).where(
            QuoteLink.told_at.is_(None),
            QuoteLink.answered_at.between(now - GIVE_UP, now - TRY_AGAIN),
        )
    ).all()
    questions = db.scalars(
        select(QuoteQuestion.id).where(
            QuoteQuestion.told_at.is_(None),
            QuoteQuestion.created_at.between(now - GIVE_UP, now - TRY_AGAIN),
        )
    ).all()
    waiting = [(True, i) for i in links] + [(False, i) for i in questions]
    for is_answer, record_id in waiting:
        unscope_session(db)
        try:
            if is_answer:
                tell_answer(db, record_id, mailer, storage)
            else:
                tell_question(db, record_id, mailer)
        except Exception:  # one company's trouble never stops the others
            logger.exception("the answer %s could not be told", record_id)
            db.rollback()
    unscope_session(db)
    return len(waiting)
