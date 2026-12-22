"""CRM invoices (ADR-060): the billing settings, the invoices and credit notes, their file,
their payments and reminders."""

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.deps import PRICES, CurrentAuth, ScopedDb, require_module
from app.core.email import Mailer, get_mailer
from app.schemas.crm_billing import (
    BillingSettingsIn,
    BillingSettingsOut,
    ContractInvoiceIn,
    EmailDraftOut,
    InvoiceDownloadIn,
    InvoiceFilter,
    InvoiceIn,
    InvoiceMailIn,
    InvoiceOut,
    InvoicesOut,
    MailPurpose,
    MarkSentIn,
    PaymentIn,
    ProjectTimeIn,
    ProjectTimeOut,
    QuoteBillingOut,
    QuotePartIn,
)
from app.schemas.crm_search import From, Search, To
from app.schemas.files import DownloadUrlOut
from app.services import crm_billing_settings as settings_svc
from app.services import crm_invoice_exports as exports_svc
from app.services import crm_invoice_files as files_svc
from app.services import crm_invoice_mail as mail_svc
from app.services import crm_invoice_sources as sources_svc
from app.services import crm_invoices as svc
from app.storage.objects import ObjectStorage, get_storage
from app.workers.queue import JobQueue, get_job_queue

Queue = Annotated[JobQueue, Depends(get_job_queue)]
Storage = Annotated[ObjectStorage, Depends(get_storage)]
MailerDep = Annotated[Mailer, Depends(get_mailer)]
router = APIRouter(
    prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm")), PRICES]
)


@router.get("/billing-settings")
def get_billing_settings(ctx: CurrentAuth, db: ScopedDb) -> BillingSettingsOut:
    return settings_svc.get_settings(db, ctx.user)


@router.put("/billing-settings")
def put_billing_settings(
    data: BillingSettingsIn, ctx: CurrentAuth, db: ScopedDb
) -> BillingSettingsOut:
    return settings_svc.save_settings(db, ctx.user, data)


@router.get("/invoices")
def list_invoices(
    _: CurrentAuth,
    db: ScopedDb,
    filter: InvoiceFilter = "all",
    q: Search = None,
    client_id: uuid.UUID | None = None,
    contract_id: uuid.UUID | None = None,
    quote_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    start: From = None,
    end: To = None,
) -> InvoicesOut:
    return svc.list_invoices(
        db,
        filter,
        q,
        client_id=client_id,
        contract_id=contract_id,
        quote_id=quote_id,
        project_id=project_id,
        start=start,
        end=end,
    )


# Declared before "/invoices/{invoice_id}" so these names are not read as an id.
@router.get("/invoices/export.xlsx")
def export_invoices(
    _: CurrentAuth,
    db: ScopedDb,
    filter: InvoiceFilter = "all",
    q: Search = None,
    client_id: uuid.UUID | None = None,
    contract_id: uuid.UUID | None = None,
    quote_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    start: From = None,
    end: To = None,
) -> Response:
    content = exports_svc.list_xlsx(
        db,
        filter,
        q,
        client_id=client_id,
        contract_id=contract_id,
        quote_id=quote_id,
        project_id=project_id,
        start=start,
        end=end,
    )
    return _attachment(content, exports_svc.XLSX_MIME, "factures.xlsx")


@router.get("/invoices/accounting")
def export_accounting(
    ctx: CurrentAuth,
    db: ScopedDb,
    start: Annotated[date, Query(alias="from")],
    end: Annotated[date, Query(alias="to")],
    format: Literal["xlsx", "csv"] = "xlsx",
    part: Literal["sales", "payments"] = "sales",
) -> Response:
    """The accountant's file: the sales per rate and the payments of a period (a year at most)."""
    exports_svc.check_range(start, end)
    if format == "xlsx":
        content = exports_svc.accounting_xlsx(db, ctx.org.id, start, end)
        name = exports_svc.accounting_name("comptabilite", start, end, "xlsx")
        return _attachment(content, exports_svc.XLSX_MIME, name)
    content = exports_svc.accounting_csv(db, ctx.org.id, start, end, part)
    prefix = "ventes" if part == "sales" else "encaissements"
    name = exports_svc.accounting_name(prefix, start, end, "csv")
    return _attachment(content, "text/csv; charset=utf-8", name)


def _attachment(content: bytes, mime: str, name: str) -> Response:
    return Response(
        content, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'}
    )


@router.post("/invoices", status_code=status.HTTP_201_CREATED)
def create_invoice(data: InvoiceIn, ctx: CurrentAuth, db: ScopedDb) -> InvoiceOut:
    return svc.create_invoice(db, ctx.user, data)


@router.get("/invoices/{invoice_id}")
def get_invoice(invoice_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> InvoiceOut:
    return svc.one_invoice(db, invoice_id)


@router.put("/invoices/{invoice_id}")
def update_invoice(
    invoice_id: uuid.UUID, data: InvoiceIn, ctx: CurrentAuth, db: ScopedDb
) -> InvoiceOut:
    return svc.update_invoice(db, ctx.user, invoice_id, data)


@router.delete("/invoices/{invoice_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_invoice(invoice_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> Response:
    svc.delete_invoice(db, ctx.user, invoice_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/invoices/{invoice_id}/issue")
def issue_invoice(
    invoice_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, queue: Queue
) -> InvoiceOut:
    return svc.issue(db, ctx.user, invoice_id, queue)


@router.post("/invoices/{invoice_id}/file")
def remake_file(invoice_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, queue: Queue) -> InvoiceOut:
    return files_svc.remake(db, ctx.user, invoice_id, queue)


@router.post("/invoices/{invoice_id}/download")
def download_invoice(
    invoice_id: uuid.UUID, data: InvoiceDownloadIn, _: CurrentAuth, db: ScopedDb, storage: Storage
) -> DownloadUrlOut:
    return files_svc.download(db, invoice_id, data.format, storage)


@router.post("/contracts/{contract_id}/invoices", status_code=status.HTTP_201_CREATED)
def invoice_contract(
    contract_id: uuid.UUID, data: ContractInvoiceIn, ctx: CurrentAuth, db: ScopedDb
) -> InvoiceOut:
    return sources_svc.contract_invoice(db, ctx.user, contract_id, data.day)


@router.get("/quotes/{quote_id}/billing")
def quote_billing(quote_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> QuoteBillingOut:
    return sources_svc.one_quote_billing(db, quote_id)


@router.post("/quotes/{quote_id}/invoices", status_code=status.HTTP_201_CREATED)
def invoice_quote(
    quote_id: uuid.UUID, data: QuotePartIn, ctx: CurrentAuth, db: ScopedDb
) -> InvoiceOut:
    return sources_svc.quote_invoice(db, ctx.user, quote_id, data)


@router.get("/projects/{project_id}/time")
def project_time(
    project_id: uuid.UUID,
    _: CurrentAuth,
    db: ScopedDb,
    start: date | None = None,
    end: date | None = None,
) -> ProjectTimeOut:
    return sources_svc.project_time(db, project_id, start, end)


@router.post("/projects/{project_id}/invoices", status_code=status.HTTP_201_CREATED)
def invoice_project(
    project_id: uuid.UUID, data: ProjectTimeIn, ctx: CurrentAuth, db: ScopedDb
) -> InvoiceOut:
    return sources_svc.project_invoice(db, ctx.user, project_id, data)


@router.post("/invoices/{invoice_id}/payments", status_code=status.HTTP_201_CREATED)
def add_payment(
    invoice_id: uuid.UUID, data: PaymentIn, ctx: CurrentAuth, db: ScopedDb
) -> InvoiceOut:
    return svc.add_payment(db, ctx.user, invoice_id, data)


@router.delete(
    "/invoices/{invoice_id}/payments/{payment_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_payment(
    invoice_id: uuid.UUID, payment_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb
) -> Response:
    svc.delete_payment(db, ctx.user, invoice_id, payment_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/invoices/{invoice_id}/cancel", status_code=status.HTTP_201_CREATED)
def cancel_invoice(
    invoice_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, queue: Queue
) -> InvoiceOut:
    return svc.cancel(db, ctx.user, invoice_id, queue)


@router.post("/invoices/{invoice_id}/copy", status_code=status.HTTP_201_CREATED)
def copy_invoice(invoice_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> InvoiceOut:
    return svc.copy(db, ctx.user, invoice_id)


@router.get("/invoices/{invoice_id}/email")
def invoice_email(
    invoice_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, purpose: MailPurpose = "send"
) -> EmailDraftOut:
    return mail_svc.one_draft(db, ctx.user, invoice_id, purpose)


@router.post("/invoices/{invoice_id}/send")
def send_invoice(
    invoice_id: uuid.UUID,
    data: InvoiceMailIn,
    ctx: CurrentAuth,
    db: ScopedDb,
    mailer: MailerDep,
    storage: Storage,
) -> InvoiceOut:
    return mail_svc.send(db, ctx.user, invoice_id, data, mailer, storage)


@router.post("/invoices/{invoice_id}/reminders", status_code=status.HTTP_201_CREATED)
def remind_invoice(
    invoice_id: uuid.UUID,
    data: InvoiceMailIn,
    ctx: CurrentAuth,
    db: ScopedDb,
    mailer: MailerDep,
    storage: Storage,
) -> InvoiceOut:
    return mail_svc.remind(db, ctx.user, invoice_id, data, mailer, storage)


@router.post("/invoices/{invoice_id}/mark-sent")
def mark_invoice_sent(
    invoice_id: uuid.UUID, data: MarkSentIn, ctx: CurrentAuth, db: ScopedDb
) -> InvoiceOut:
    return mail_svc.mark_sent(db, ctx.user, invoice_id, data)
