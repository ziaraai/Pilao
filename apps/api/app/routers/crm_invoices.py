"""CRM invoices (ADR-060): the billing settings, the invoices and credit notes, their file,
their payments and reminders."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.schemas.crm_billing import (
    BillingSettingsIn,
    BillingSettingsOut,
    InvoiceFilter,
    InvoiceIn,
    InvoiceOut,
    InvoicesOut,
)
from app.services import crm_billing_settings as settings_svc
from app.services import crm_invoices as svc
from app.workers.queue import JobQueue, get_job_queue

Queue = Annotated[JobQueue, Depends(get_job_queue)]
router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm"))])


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
    q: str | None = None,
    client_id: uuid.UUID | None = None,
    contract_id: uuid.UUID | None = None,
    quote_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
) -> InvoicesOut:
    return svc.list_invoices(
        db,
        filter,
        q,
        client_id=client_id,
        contract_id=contract_id,
        quote_id=quote_id,
        project_id=project_id,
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
