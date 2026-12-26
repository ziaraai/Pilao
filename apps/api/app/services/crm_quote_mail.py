"""A quote sent by e-mail (ADR-077), like the invoices: the text is proposed, the user reads and
changes it, nothing leaves without their click or their « oui »; the answers go to the company,
which gets a hidden copy. A consultation's quote leaves with the buyer's price file filled."""

import io
import uuid
import zipfile
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.email import Attachment, Mailer
from app.core.errors import ApiError
from app.db.models import AuditLog, Bid, CrmClient, File, Organization, Quote, User
from app.domain.crm import valid_until
from app.domain.quote_acceptance import MARK, with_link
from app.exports.quote_docx import money
from app.schemas.crm import CrmQuoteOut
from app.schemas.crm_billing import EmailDraftOut, InvoiceMailIn, RecipientOut
from app.services import crm_quotes, mailbox, quote_links, quotes
from app.services.crm_invoice_mail import PDF_MIME, company_email, recipients, signature
from app.services.documents import today_paris
from app.storage.objects import ObjectStorage

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def who(db: Session, quote: Quote) -> list[RecipientOut]:
    """The client's addresses, then the one of the consultation it answers."""
    found = recipients(db, db.get(CrmClient, quote.client_id) if quote.client_id else None)
    bid = db.get(Bid, quote.bid_id) if quote.bid_id else None
    if bid is not None and bid.contact_email:
        known = {r.email.casefold() for r in found}
        if bid.contact_email.casefold() not in known:
            name = bid.contact_name or bid.buyer_name or bid.contact_email
            found.append(RecipientOut(name=name, email=bid.contact_email))
    return found


def one_draft(db: Session, quote_id: uuid.UUID) -> EmailDraftOut:
    quote = crm_quotes.get_quote(db, quote_id)
    org = db.get_one(Organization, quote.org_id)
    bid = db.get(Bid, quote.bid_id) if quote.bid_id else None
    found = who(db, quote)
    title = quote.title or (bid.title if bid is not None else None)
    total = crm_quotes.quote_total(db, quote)
    until = valid_until(quote.issued_on, quote.validity_days)
    body = f"Veuillez trouver ci-joint notre devis {quote.number}"
    body += f" pour « {title} »" if title else ""
    body += f", d'un montant de {money(total)} HT." if total is not None else "."
    if until is not None and until >= today_paris():  # an old one says nothing of it
        body += f" Il est valable jusqu'au {until.strftime('%d/%m/%Y')}."
    if until is None or until >= today_paris():  # nor can it be accepted any more
        body += (
            "\n\nVous pouvez le lire, l'accepter et le signer en ligne, sans créer de compte :\n"
            f"{MARK}"
        )
    return EmailDraftOut(
        to=found[0].email if found else None,
        recipients=found,
        subject=f"Devis {quote.number} — {org.name}",
        message=f"Bonjour,\n\n{body}\n\nCordialement,\n{signature(org)}",
        sender=mailbox.sender_of(db, org),
        level=None,
    )


def _attached(db: Session, quote: Quote, storage: ObjectStorage) -> tuple[Attachment, ...]:
    record = db.get(File, quote.file_id) if quote.file_id else None
    if record is None or quote.status != "ready":
        raise ApiError(409, "not_ready", quote_links.NOT_READY)
    bid = db.get(Bid, quote.bid_id) if quote.bid_id else None
    if quotes.quote_out(db, bid, quote).stale:
        raise ApiError(409, "stale", quote_links.STALE)
    files = [Attachment(record.filename, storage.get(record.storage_key).read(), PDF_MIME)]
    bundle = db.get(File, quote.zip_file_id) if bid is not None and quote.zip_file_id else None
    if bundle is not None:
        with zipfile.ZipFile(io.BytesIO(storage.get(bundle.storage_key).read())) as packed:
            files += [
                Attachment(name, packed.read(name), XLSX_MIME)
                for name in packed.namelist()
                if name.endswith(".xlsx")
            ]
    return tuple(files)


def _with_link(db: Session, quote: Quote, user: User, message: str) -> str:
    """The client's link in place of its mark (ADR-093), saved with the sending: an e-mail that
    does not leave makes no link. The mark taken off by the person: no link leaves."""
    if with_link(message, "") is None:
        return message
    url = quote_links.ensure(db, quote_links.locked(db, quote.id), user.id)
    return with_link(message, url) or message


def send(
    db: Session,
    user: User,
    quote_id: uuid.UUID,
    data: InvoiceMailIn,
    mailer: Mailer,
    storage: ObjectStorage,
) -> CrmQuoteOut:
    """Sends it (a 503 when the mail server refuses: nothing is recorded then); a draft
    becomes « envoyé »."""
    quote = crm_quotes.get_quote(db, quote_id)
    org = db.get_one(Organization, quote.org_id)
    files = _attached(db, quote, storage)
    body = _with_link(db, quote, user, data.message)
    mailbox.post(
        db,
        org,
        mailer,
        company_email(org, user),
        to=str(data.to),
        subject=data.subject,
        body=body,
        attachments=files,
    )
    quote.sent_at, quote.sent_to = datetime.now(UTC), str(data.to)
    if quote.stage == "draft":
        quote.stage = "sent"
    db.add(
        AuditLog(
            org_id=quote.org_id,
            user_id=user.id,
            action="send",
            entity="quote",
            entity_id=quote.id,
            meta={"number": quote.number, "to": str(data.to)},
        )
    )
    db.commit()
    return crm_quotes.one_quote(db, quote.id)
