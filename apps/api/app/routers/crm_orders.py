"""CRM suppliers and orders (ADR-061)."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.deps import PRICES, CurrentAuth, ScopedDb, require_module
from app.core.email import Mailer, get_mailer
from app.schemas.crm_billing import EmailDraftOut, InvoiceDownloadIn, InvoiceMailIn
from app.schemas.crm_logistics import (
    OrderIn,
    OrderNewIn,
    OrderOut,
    OrderTermsIn,
    PreparedOut,
    ReceivedIn,
    ReceiveIn,
    SupplierIn,
    SupplierOut,
)
from app.schemas.crm_search import From, Search, To
from app.schemas.files import DownloadUrlOut
from app.services import crm_order_files as files
from app.services import crm_orders as orders
from app.services import crm_suppliers as suppliers
from app.services.crm_billing_settings import paris_today
from app.storage.objects import ObjectStorage, get_storage
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(
    prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm")), PRICES]
)
Queue = Annotated[JobQueue, Depends(get_job_queue)]
Storage = Annotated[ObjectStorage, Depends(get_storage)]
MailerDep = Annotated[Mailer, Depends(get_mailer)]
# open: a draft, or something still to receive
OrderFilter = Literal["open", "draft", "ordered", "partial", "received", "cancelled"]


# ---------- suppliers -----------------------------------------------------------------------


@router.get("/suppliers")
def list_suppliers(_: CurrentAuth, db: ScopedDb, archived: bool = False) -> list[SupplierOut]:
    return suppliers.list_suppliers(db, archived)


@router.post("/suppliers", status_code=status.HTTP_201_CREATED)
def create_supplier(data: SupplierIn, ctx: CurrentAuth, db: ScopedDb) -> SupplierOut:
    return suppliers.create_supplier(db, ctx.user, data)


@router.put("/suppliers/{supplier_id}")
def update_supplier(
    supplier_id: uuid.UUID, data: SupplierIn, ctx: CurrentAuth, db: ScopedDb
) -> SupplierOut:
    return suppliers.update_supplier(db, ctx.user, supplier_id, data)


@router.delete("/suppliers/{supplier_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_supplier(supplier_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> Response:
    suppliers.archive_supplier(db, ctx.user, supplier_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/suppliers/{supplier_id}/restore")
def restore_supplier(supplier_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> SupplierOut:
    return suppliers.restore_supplier(db, ctx.user, supplier_id)


# ---------- orders --------------------------------------------------------------------------


@router.get("/orders")
def list_orders(
    _: CurrentAuth,
    db: ScopedDb,
    status: Annotated[OrderFilter | None, Query()] = None,
    q: Search = None,
    start: From = None,
    end: To = None,
) -> list[OrderOut]:
    return orders.list_orders(db, status, paris_today(), q, start, end)


@router.get("/projects/{project_id}/orders")
def project_orders(project_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> list[OrderOut]:
    return orders.project_orders(db, project_id, paris_today())


@router.post("/orders", status_code=status.HTTP_201_CREATED)
def new_order(data: OrderNewIn, ctx: CurrentAuth, db: ScopedDb) -> OrderOut:
    return orders.new_draft(db, ctx.user, data)


@router.post("/orders/prepare")
def prepare_orders(ctx: CurrentAuth, db: ScopedDb) -> PreparedOut:
    return orders.prepare(db, ctx.user)


@router.get("/orders/{order_id}")
def get_order(order_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> OrderOut:
    return orders.one_order(db, order_id)


@router.put("/orders/{order_id}")
def update_order(order_id: uuid.UUID, data: OrderIn, ctx: CurrentAuth, db: ScopedDb) -> OrderOut:
    return orders.update_draft(db, ctx.user, order_id, data)


@router.delete("/orders/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_order(order_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> Response:
    orders.delete_draft(db, ctx.user, order_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/orders/{order_id}/place")
def place_order(order_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, queue: Queue) -> OrderOut:
    return orders.place(db, ctx.user, order_id, queue)


@router.put("/orders/{order_id}/terms")
def order_terms(
    order_id: uuid.UUID, data: OrderTermsIn, ctx: CurrentAuth, db: ScopedDb, queue: Queue
) -> OrderOut:
    return orders.set_terms(db, ctx.user, order_id, data, queue)


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> OrderOut:
    return orders.cancel(db, ctx.user, order_id)


# ---------- reception -----------------------------------------------------------------------


@router.post("/orders/{order_id}/receive")
def receive_order(order_id: uuid.UUID, data: ReceiveIn, ctx: CurrentAuth, db: ScopedDb) -> OrderOut:
    return orders.receive(db, ctx.user, order_id, data)


@router.put("/orders/{order_id}/lines/{line_id}/received")
def correct_received(
    order_id: uuid.UUID, line_id: uuid.UUID, data: ReceivedIn, ctx: CurrentAuth, db: ScopedDb
) -> OrderOut:
    return orders.correct_received(db, ctx.user, order_id, line_id, data)


@router.post("/orders/{order_id}/close")
def close_order(order_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> OrderOut:
    return orders.close(db, ctx.user, order_id)


# ---------- the bon de commande -------------------------------------------------------------


@router.post("/orders/{order_id}/file")
def remake_file(order_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, queue: Queue) -> OrderOut:
    return files.remake(db, ctx.user, order_id, queue)


@router.post("/orders/{order_id}/download")
def download_order(
    order_id: uuid.UUID, data: InvoiceDownloadIn, _: CurrentAuth, db: ScopedDb, storage: Storage
) -> DownloadUrlOut:
    return files.download(db, order_id, data.format, storage)


@router.get("/orders/{order_id}/email")
def order_email(order_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> EmailDraftOut:
    return files.draft_email(db, order_id)


@router.post("/orders/{order_id}/send")
def send_order(
    order_id: uuid.UUID,
    data: InvoiceMailIn,
    ctx: CurrentAuth,
    db: ScopedDb,
    mailer: MailerDep,
    storage: Storage,
) -> OrderOut:
    return files.send(db, ctx.user, order_id, data, mailer, storage)


@router.post("/orders/{order_id}/ordered-other")
def ordered_other(order_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> OrderOut:
    return files.ordered_other(db, ctx.user, order_id)
