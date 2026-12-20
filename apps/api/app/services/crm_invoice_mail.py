"""Sending a CRM invoice by e-mail and reminding a late one (lot 3, ADR-060). The texts are
proposed, the user reads and changes them; nothing leaves without their click. The e-mail goes
from Pilao's address « {company} via Pilao », answers go to the company, which gets a hidden
copy."""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.email import Attachment, Email, Mailer
from app.core.errors import ApiError
from app.db.models import (
    AuditLog,
    CrmClient,
    CrmContact,
    CrmInvoice,
    CrmInvoicePayment,
    CrmInvoiceReminder,
    File,
    Organization,
    User,
)
from app.exports.quote_docx import money
from app.schemas.crm_billing import (
    EmailDraftOut,
    InvoiceMailIn,
    InvoiceOut,
    MailPurpose,
    MarkSentIn,
    RecipientOut,
)
from app.services.crm_billing_settings import paris_today
from app.services.crm_invoices import get_invoice, invoice_out
from app.storage.objects import ObjectStorage

NOT_ISSUED = "Seule une facture émise s'envoie."
NOT_READY = "Le fichier de la facture n'est pas prêt : attendez-le ou refaites-le."
PAID = "Cette facture est payée : il n'y a rien à relancer."
CREDIT = "Un avoir ne se relance pas."
PDF_MIME = "application/pdf"


def _fr(day: date | None) -> str:
    return day.strftime("%d/%m/%Y") if day else ""


def _paid(db: Session, invoice: CrmInvoice) -> int:
    total = db.scalar(
        select(func.coalesce(func.sum(CrmInvoicePayment.amount_cents), 0)).where(
            CrmInvoicePayment.invoice_id == invoice.id
        )
    )
    return int(total or 0)


def _level(db: Session, invoice: CrmInvoice) -> int:
    count = db.scalar(
        select(func.count(CrmInvoiceReminder.id)).where(CrmInvoiceReminder.invoice_id == invoice.id)
    )
    return int(count or 0) + 1


def _company_email(org: Organization, user: User) -> str:
    """Where the answers and the hidden copy go: the company's address, else the user's."""
    return org.contact_email or user.email


def _signature(org: Organization) -> str:
    """The signatory then the company, the company alone without one (never twice)."""
    return f"{org.signatory_name}\n{org.name}" if org.signatory_name else org.name


def recipients(db: Session, client: CrmClient | None) -> list[RecipientOut]:
    """The client's address, then its contacts' (each address once)."""
    if client is None:
        return []
    out: list[RecipientOut] = []
    seen: set[str] = set()

    def add(name: str, email: str | None) -> None:
        if email and email.casefold() not in seen:
            seen.add(email.casefold())
            out.append(RecipientOut(name=name, email=email))

    add(client.name, client.email)
    contacts = db.scalars(
        select(CrmContact).where(CrmContact.client_id == client.id).order_by(CrmContact.created_at)
    )
    for contact in contacts:
        add(contact.name, contact.email)
    return out


def _send_text(invoice: CrmInvoice, org: Organization) -> tuple[str, str]:
    if invoice.kind == "credit":
        subject = f"Avoir {invoice.number} — {org.name}"
        body = (
            f"Veuillez trouver ci-joint notre avoir {invoice.number} du {_fr(invoice.issued_on)}, "
            f"d'un montant de {money(abs(invoice.total_ttc_cents))} TTC."
        )
    else:
        subject = f"Facture {invoice.number} — {org.name}"
        body = (
            f"Veuillez trouver ci-joint notre facture {invoice.number} du "
            f"{_fr(invoice.issued_on)}, d'un montant de {money(invoice.total_ttc_cents)} TTC, "
            f"à régler avant le {_fr(invoice.due_on)}."
        )
    return subject, body


def _reminder_text(invoice: CrmInvoice, level: int, left: int) -> tuple[str, str]:
    terms = (invoice.mentions or {}).get("terms") or {}
    if level == 1:
        subject = f"Rappel : facture {invoice.number}"
        body = (
            f"Sauf erreur de notre part, la facture {invoice.number} du "
            f"{_fr(invoice.issued_on)}, échue le {_fr(invoice.due_on)}, reste à régler "
            f"({money(left)} TTC). Pourriez-vous nous indiquer la date prévue du règlement ? "
            "Si le paiement a été fait entre-temps, merci de ne pas tenir compte de ce message."
        )
        return subject, body
    penalty = terms.get("penalty_text") or "trois fois le taux d'intérêt légal"
    fees = (
        " et l'indemnité forfaitaire de 40 € pour frais de recouvrement"
        if terms.get("indemnity")
        else ""
    )
    subject = f"Deuxième relance : facture {invoice.number}"
    body = (
        f"Malgré notre précédent rappel, la facture {invoice.number} du "
        f"{_fr(invoice.issued_on)} reste impayée ({money(left)} TTC). Merci de procéder au "
        f"règlement sous 8 jours. Passé ce délai, des pénalités de retard ({penalty}){fees} "
        "pourront être appliquées."
    )
    return subject, body


def draft_email(
    db: Session, org: Organization, user: User, invoice: CrmInvoice, purpose: MailPurpose
) -> EmailDraftOut:
    del user  # the texts do not depend on who sends them
    client = db.get(CrmClient, invoice.client_id)
    found = recipients(db, client)
    if purpose == "send":
        subject, body = _send_text(invoice, org)
        level = None
    else:
        level = _level(db, invoice)
        subject, body = _reminder_text(
            invoice, level, max(invoice.total_ttc_cents - _paid(db, invoice), 0)
        )
    return EmailDraftOut(
        to=found[0].email if found else None,
        recipients=found,
        subject=subject,
        message=f"Bonjour,\n\n{body}\n\nCordialement,\n{_signature(org)}",
        level=level,
    )


def one_draft(
    db: Session, user: User, invoice_id: uuid.UUID, purpose: MailPurpose
) -> EmailDraftOut:
    invoice = get_invoice(db, invoice_id)
    _check_issued(invoice)
    org = db.get_one(Organization, invoice.org_id)
    return draft_email(db, org, user, invoice, purpose)


def _check_issued(invoice: CrmInvoice) -> None:
    if invoice.status != "issued":
        raise ApiError(409, "not_issued", NOT_ISSUED)


def _pdf(db: Session, invoice: CrmInvoice, storage: ObjectStorage) -> Attachment:
    record = db.get(File, invoice.pdf_file_id) if invoice.pdf_file_id else None
    if record is None or invoice.file_status != "ready":
        raise ApiError(409, "not_ready", NOT_READY)
    return Attachment(record.filename, storage.get(record.storage_key).read(), PDF_MIME)


def _mail(
    db: Session,
    user: User,
    invoice: CrmInvoice,
    data: InvoiceMailIn,
    mailer: Mailer,
    storage: ObjectStorage,
) -> None:
    """Sends it (a 503 when the mail server refuses: nothing is recorded then)."""
    org = db.get_one(Organization, invoice.org_id)
    attachment = _pdf(db, invoice, storage)
    company = _company_email(org, user)
    mailer.send(
        Email(
            to=str(data.to),
            subject=data.subject,
            body=data.message,
            attachments=(attachment,),
            reply_to=company,
            bcc=company,
            sender_name=f"{org.name} via Pilao",
        )
    )


def _audit(db: Session, user: User, action: str, invoice: CrmInvoice, to: str) -> None:
    db.add(
        AuditLog(
            org_id=invoice.org_id,
            user_id=user.id,
            action=action,
            entity="crm_invoice",
            entity_id=invoice.id,
            meta={"number": invoice.number, "to": to},
        )
    )


def send(
    db: Session,
    user: User,
    invoice_id: uuid.UUID,
    data: InvoiceMailIn,
    mailer: Mailer,
    storage: ObjectStorage,
) -> InvoiceOut:
    invoice = get_invoice(db, invoice_id)
    _check_issued(invoice)
    _mail(db, user, invoice, data, mailer, storage)
    invoice.sent_at = datetime.now(UTC)
    invoice.sent_to = str(data.to)
    invoice.sent_how = "email"
    _audit(db, user, "send", invoice, str(data.to))
    db.commit()
    return invoice_out(db, invoice, paris_today())


def remind(
    db: Session,
    user: User,
    invoice_id: uuid.UUID,
    data: InvoiceMailIn,
    mailer: Mailer,
    storage: ObjectStorage,
) -> InvoiceOut:
    invoice = get_invoice(db, invoice_id)
    _check_issued(invoice)
    if invoice.kind == "credit":
        raise ApiError(409, "credit_note", CREDIT)
    if invoice.total_ttc_cents - _paid(db, invoice) <= 0:
        raise ApiError(409, "paid", PAID)
    level = _level(db, invoice)
    _mail(db, user, invoice, data, mailer, storage)
    db.add(
        CrmInvoiceReminder(
            org_id=invoice.org_id,
            invoice_id=invoice.id,
            sent_at=datetime.now(UTC),
            sent_to=str(data.to),
            level=level,
        )
    )
    if invoice.sent_at is None:  # a reminder is a sending too
        invoice.sent_at, invoice.sent_to, invoice.sent_how = (
            datetime.now(UTC),
            str(data.to),
            "email",
        )
    _audit(db, user, "remind", invoice, str(data.to))
    db.commit()
    return invoice_out(db, invoice, paris_today())


def mark_sent(db: Session, user: User, invoice_id: uuid.UUID, data: MarkSentIn) -> InvoiceOut:
    """« Marquer comme envoyée »: by post or by hand, or put on Chorus Pro."""
    invoice = get_invoice(db, invoice_id)
    _check_issued(invoice)
    invoice.sent_at = datetime.now(UTC)
    invoice.sent_how = data.how
    _audit(db, user, "mark_sent", invoice, data.how)
    db.commit()
    return invoice_out(db, invoice, paris_today())
