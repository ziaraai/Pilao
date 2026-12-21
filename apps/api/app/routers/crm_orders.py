"""CRM suppliers and orders (ADR-061)."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.schemas.crm_logistics import (
    OrderIn,
    OrderNewIn,
    OrderOut,
    OrderTermsIn,
    SupplierIn,
    SupplierOut,
)
from app.services import crm_orders as orders
from app.services import crm_suppliers as suppliers
from app.services.crm_billing_settings import paris_today
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm"))])
Queue = Annotated[JobQueue, Depends(get_job_queue)]
OrderStatus = Literal["draft", "ordered", "partial", "received", "cancelled"]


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


# ---------- orders --------------------------------------------------------------------------


@router.get("/orders")
def list_orders(
    _: CurrentAuth, db: ScopedDb, status: Annotated[OrderStatus | None, Query()] = None
) -> list[OrderOut]:
    return orders.list_orders(db, status, paris_today())


@router.post("/orders", status_code=status.HTTP_201_CREATED)
def new_order(data: OrderNewIn, ctx: CurrentAuth, db: ScopedDb) -> OrderOut:
    return orders.new_draft(db, ctx.user, data)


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
