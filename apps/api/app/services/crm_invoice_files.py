"""The file of an issued invoice (ADR-060), made in the worker: the Word, then the PDF/A-3 with
its Factur-X XML attached. The files of an issued invoice are never deleted."""

import logging
import uuid
from datetime import UTC, datetime
from typing import Literal

import facturx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.models import CrmInvoice, File, Organization, User
from app.domain.crm_billing import vat_breakdown
from app.exports.facturx_xml import invoice_xml
from app.exports.invoice_docx import InvoiceDocData, build_invoice
from app.exports.pdf import ArchiveConverter, PdfUnavailable
from app.schemas.crm_billing import InvoiceOut
from app.schemas.files import DownloadUrlOut
from app.services.crm_billing_settings import paris_today, settings_row
from app.services.crm_invoices import audit, get_invoice, invoice_out, queue_file, stale
from app.services.document_look import look_of
from app.services.documents import DOCX_MIME
from app.services.files import discard_object, store_generated
from app.storage.objects import ObjectStorage
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.crm.invoices")
PDF_MIME = "application/pdf"
FAILED = "Le fichier n'a pas pu être fait : réessayez."
NOT_READY = "Le fichier de la facture n'est pas prêt."


def file_name(invoice: CrmInvoice) -> str:
    kind = "Avoir" if invoice.kind == "credit" else "Facture"
    buyer = (invoice.mentions or {}).get("buyer") or {}
    name = f"{kind} {invoice.number}"
    return f"{name} - {buyer['name']}" if buyer.get("name") else name


def doc_data(
    db: Session, invoice: CrmInvoice, org: Organization, storage: ObjectStorage
) -> InvoiceDocData:
    mentions = invoice.mentions or {}
    period = (
        (invoice.period_start, invoice.period_end)
        if invoice.period_start and invoice.period_end
        else None
    )
    assert invoice.number is not None and invoice.issued_on is not None
    return InvoiceDocData(
        number=invoice.number,
        credit=invoice.kind == "credit",
        issued=invoice.issued_on,
        due=invoice.due_on,
        period=period,
        title=invoice.title,
        seller=mentions.get("seller") or {},
        buyer=mentions.get("buyer") or {},
        terms=mentions.get("terms") or {},
        credited=mentions.get("credited"),
        lines=list(invoice.lines),
        vat=vat_breakdown(invoice.lines),
        total_ht_cents=invoice.total_ht_cents,
        total_vat_cents=invoice.total_vat_cents,
        total_ttc_cents=invoice.total_ttc_cents,
        note=invoice.note,
        engagement_number=invoice.engagement_number,
        service_code=invoice.service_code,
        reverse_charge=invoice.reverse_charge,
        look=look_of(db, org, settings_row(db, org.id), storage),
    )


def _fail(db: Session, invoice_id: uuid.UUID, message: str) -> None:
    invoice = db.get_one(CrmInvoice, invoice_id)
    invoice.file_status, invoice.file_error = "error", message
    db.commit()


def run_invoice_file(
    db: Session, invoice_id: uuid.UUID, storage: ObjectStorage, converter: ArchiveConverter
) -> None:
    invoice = db.get(CrmInvoice, invoice_id)
    if invoice is None or invoice.status == "draft" or invoice.file_status != "making":
        return
    scope_session(db, invoice.org_id)
    org = db.get_one(Organization, invoice.org_id)
    data = doc_data(db, invoice, org, storage)
    name = file_name(invoice)
    stored: list[str] = []
    try:
        docx = build_invoice(data).to_bytes()
        word = store_generated(db, org, invoice.issued_by, docx, name, DOCX_MIME, "docx", storage)
        stored.append(word.storage_key)
        invoice.docx_file_id = word.id
        db.commit()
        stored.clear()  # the Word is kept, whatever happens to the PDF
        pdf = converter.convert_archive(docx)
        factur_x = facturx.generate_from_binary(
            pdf,
            invoice_xml(data),
            flavor="factur-x",
            level="en16931",
            check_xsd=True,
            lang="fr-FR",
        )
        record = store_generated(
            db, org, invoice.issued_by, factur_x, name, PDF_MIME, "pdf", storage
        )
        stored.append(record.storage_key)
        invoice.pdf_file_id = record.id
        invoice.file_status, invoice.file_error = "ready", None
        db.commit()
    except Exception as exc:
        db.rollback()
        for key in stored:
            discard_object(storage, key)
        if isinstance(exc, PdfUnavailable):
            message = str(exc)
        else:
            logger.exception("invoice file %s failed", invoice_id)
            message = FAILED
        _fail(db, invoice_id, message)


def remake(db: Session, user: User, invoice_id: uuid.UUID, queue: JobQueue) -> InvoiceOut:
    invoice = get_invoice(db, invoice_id)
    now = datetime.now(UTC)
    if invoice.status == "draft" or not (invoice.file_status == "error" or stale(invoice, now)):
        raise ApiError(409, "not_failed", "Le fichier de cette facture n'est pas à refaire.")
    invoice.file_status, invoice.file_error = "making", None
    audit(db, user, "file", invoice)
    db.commit()
    queue_file(db, invoice, queue)
    return invoice_out(db, invoice, paris_today())


def download(
    db: Session, invoice_id: uuid.UUID, fmt: Literal["pdf", "docx"], storage: ObjectStorage
) -> DownloadUrlOut:
    invoice = get_invoice(db, invoice_id)
    file_id = invoice.pdf_file_id if fmt == "pdf" else invoice.docx_file_id
    record = db.get(File, file_id) if file_id and invoice.status != "draft" else None
    if record is None:
        raise ApiError(409, "not_ready", NOT_READY)
    ttl = get_settings().signed_url_ttl_seconds
    url = storage.signed_download_url(record.storage_key, record.filename, ttl)
    return DownloadUrlOut(url=url, expires_in=ttl, file_id=record.id)
