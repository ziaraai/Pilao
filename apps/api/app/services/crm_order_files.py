"""The bon de commande (ADR-061), made in the worker (Word, then PDF), and how it reaches the
supplier: by e-mail on the user's click only, or « commandée autrement »."""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.email import Attachment, Email, Mailer
from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.models import CrmOrder, CrmOrderLine, CrmSupplier, File, Organization, User
from app.exports.order_docx import OrderDocData, build_order
from app.exports.pdf import PdfConverter, PdfUnavailable
from app.schemas.crm_billing import EmailDraftOut, InvoiceMailIn, RecipientOut
from app.schemas.crm_logistics import OrderOut
from app.schemas.files import DownloadUrlOut
from app.services.crm_billing_settings import paris_today, settings_row
from app.services.crm_invoice_mail import company_email, signature
from app.services.crm_orders import audit, get_order, order_out, queue_file
from app.services.document_look import look_of, quote_seller
from app.services.documents import DOCX_MIME
from app.services.files import discard_object, store_generated
from app.storage.objects import ObjectStorage
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.crm.orders")
PDF_MIME = "application/pdf"
FAILED = "Le bon de commande n'a pas pu être fait : réessayez."
NOT_READY = "Le bon de commande n'est pas prêt : attendez-le ou refaites-le."
NOT_PLACED = "Passez d'abord la commande."
STALE = timedelta(minutes=15)  # a file « en cours » longer than this was lost


def file_name(order: CrmOrder, supplier: CrmSupplier) -> str:
    return f"Bon de commande {order.number} - {supplier.name}"


def _placed(order: CrmOrder) -> None:
    if order.status in ("draft", "cancelled"):
        raise ApiError(409, "not_placed", NOT_PLACED)


def doc_data(
    db: Session, order: CrmOrder, org: Organization, storage: ObjectStorage
) -> OrderDocData:
    supplier = db.get_one(CrmSupplier, order.supplier_id)
    lines = db.scalars(
        select(CrmOrderLine)
        .where(CrmOrderLine.order_id == order.id)
        .order_by(CrmOrderLine.position)
    )
    assert order.number is not None and order.ordered_on is not None
    row = settings_row(db, org.id)
    return OrderDocData(
        number=order.number,
        ordered_on=order.ordered_on,
        expected_on=order.expected_on,
        seller=quote_seller(org, row),
        supplier={
            "name": supplier.name,
            "contact_name": supplier.contact_name,
            "email": supplier.email,
            "phone": supplier.phone,
        },
        delivery_address=order.delivery_address,
        lines=[
            {
                "supplier_ref": line.supplier_ref,
                "label": line.label,
                "unit": line.unit,
                "quantity": str(line.quantity),
                "unit_cost_cents": line.unit_cost_cents,
            }
            for line in lines
        ],
        total_ht_cents=order.total_ht_cents,
        note=order.note,
        look=look_of(db, org, row, storage),
    )


def _fail(db: Session, order_id: uuid.UUID, message: str) -> None:
    order = db.get_one(CrmOrder, order_id)
    order.file_status, order.file_error = "error", message
    db.commit()


def run_order_file(
    db: Session, order_id: uuid.UUID, storage: ObjectStorage, converter: PdfConverter
) -> None:
    order = db.get(CrmOrder, order_id)
    if order is None or order.status == "draft" or order.file_status != "making":
        return
    scope_session(db, order.org_id)
    org = db.get_one(Organization, order.org_id)
    supplier = db.get_one(CrmSupplier, order.supplier_id)
    name = file_name(order, supplier)
    stored: list[str] = []
    try:
        docx = build_order(doc_data(db, order, org, storage)).to_bytes()
        word = store_generated(db, org, order.created_by, docx, name, DOCX_MIME, "docx", storage)
        stored.append(word.storage_key)
        order.docx_file_id = word.id
        db.commit()
        stored.clear()  # the Word is kept, whatever happens to the PDF
        pdf = converter.convert(docx)
        record = store_generated(db, org, order.created_by, pdf, name, PDF_MIME, "pdf", storage)
        stored.append(record.storage_key)
        order.pdf_file_id = record.id
        order.file_status, order.file_error = "ready", None
        db.commit()
    except Exception as exc:
        db.rollback()
        for key in stored:
            discard_object(storage, key)
        if isinstance(exc, PdfUnavailable):
            message = str(exc)
        else:
            logger.exception("order file %s failed", order_id)
            message = FAILED
        _fail(db, order_id, message)


def remake(db: Session, user: User, order_id: uuid.UUID, queue: JobQueue) -> OrderOut:
    order = get_order(db, order_id)
    _placed(order)
    lost = order.file_status == "making" and datetime.now(UTC) - order.updated_at > STALE
    if not (order.file_status == "error" or lost):
        raise ApiError(409, "not_failed", "Le bon de commande n'est pas à refaire.")
    audit(db, user, "order_file", order)
    queue_file(db, order, queue)
    return order_out(db, order, paris_today())


def download(
    db: Session, order_id: uuid.UUID, fmt: Literal["pdf", "docx"], storage: ObjectStorage
) -> DownloadUrlOut:
    order = get_order(db, order_id)
    file_id = order.pdf_file_id if fmt == "pdf" else order.docx_file_id
    record = db.get(File, file_id) if file_id and order.status != "draft" else None
    if record is None:
        raise ApiError(409, "not_ready", NOT_READY)
    ttl = get_settings().signed_url_ttl_seconds
    url = storage.signed_download_url(record.storage_key, record.filename, ttl)
    return DownloadUrlOut(url=url, expires_in=ttl, file_id=record.id)


def draft_email(db: Session, order_id: uuid.UUID) -> EmailDraftOut:
    order = get_order(db, order_id)
    _placed(order)
    org = db.get_one(Organization, order.org_id)
    supplier = db.get_one(CrmSupplier, order.supplier_id)
    when = f" le {order.expected_on.strftime('%d/%m/%Y')}" if order.expected_on else ""
    where = order.delivery_address or "à convenir"
    body = (
        f"Veuillez trouver ci-joint notre bon de commande {order.number}, à livrer{when} à "
        f"l'adresse : {where}.\nMerci de rappeler ce numéro sur le bon de livraison et la facture."
    )
    found = [RecipientOut(name=supplier.name, email=supplier.email)] if supplier.email else []
    return EmailDraftOut(
        to=supplier.email,
        recipients=found,
        subject=f"Commande {order.number} — {org.name}",
        message=f"Bonjour,\n\n{body}\n\nCordialement,\n{signature(org)}",
        level=None,
    )


def send(
    db: Session,
    user: User,
    order_id: uuid.UUID,
    data: InvoiceMailIn,
    mailer: Mailer,
    storage: ObjectStorage,
) -> OrderOut:
    """Sends it (a 503 when the mail server refuses: nothing is recorded then)."""
    order = get_order(db, order_id)
    _placed(order)
    record = db.get(File, order.pdf_file_id) if order.pdf_file_id else None
    if record is None or order.file_status != "ready":
        raise ApiError(409, "not_ready", NOT_READY)
    org = db.get_one(Organization, order.org_id)
    company = company_email(org, user)
    mailer.send(
        Email(
            to=str(data.to),
            subject=data.subject,
            body=data.message,
            attachments=(
                Attachment(record.filename, storage.get(record.storage_key).read(), PDF_MIME),
            ),
            reply_to=company,
            bcc=company,
            sender_name=f"{org.name} via Pilao",
        )
    )
    order.sent_at = datetime.now(UTC)
    order.sent_to = str(data.to)
    order.sent_how = "email"
    audit(db, user, "order_send", order)
    db.commit()
    return order_out(db, order, paris_today())


def ordered_other(db: Session, user: User, order_id: uuid.UUID) -> OrderOut:
    """« Commandée autrement » (by phone, on the supplier's site): only the way is noted."""
    order = get_order(db, order_id)
    _placed(order)
    order.sent_at = datetime.now(UTC)
    order.sent_to = None
    order.sent_how = "other"
    audit(db, user, "order_send", order)
    db.commit()
    return order_out(db, order, paris_today())
