"""CRM stock (ADR-061): count, inventory, corrections and moves of the depot's articles."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.schemas.crm_execution import ProductOut
from app.schemas.crm_logistics import (
    AdjustIn,
    CountIn,
    InventoryIn,
    InventoryOut,
    MovesOut,
    StockFilter,
    StockOut,
)
from app.schemas.profile import ProfileLineOut, ProfileLinesIn
from app.services import crm_stock as svc
from app.services import stock_from_profile
from app.services.crm_billing_settings import paris_today

router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm"))])


@router.post("/products/{product_id}/count")
def count(product_id: uuid.UUID, data: CountIn, ctx: CurrentAuth, db: ScopedDb) -> ProductOut:
    return svc.count(db, ctx.user, product_id, data)


@router.post("/products/{product_id}/adjust")
def adjust(product_id: uuid.UUID, data: AdjustIn, ctx: CurrentAuth, db: ScopedDb) -> ProductOut:
    return svc.adjust(db, ctx.user, product_id, data)


@router.get("/products/{product_id}/moves")
def moves(
    product_id: uuid.UUID, _: CurrentAuth, db: ScopedDb, before: datetime | None = None
) -> MovesOut:
    return svc.moves(db, product_id, before)


@router.get("/stock")
def stock(_: CurrentAuth, db: ScopedDb, filter: StockFilter = "all") -> StockOut:
    return svc.stock_list(db, filter, paris_today())


@router.get("/stock/profile-lines")
def profile_lines(_: CurrentAuth, db: ScopedDb) -> list[ProfileLineOut]:
    """The machines and the products of the profile the stock does not have (ADR-099)."""
    return stock_from_profile.profile_lines(db)


@router.post("/stock/profile-lines")
def take_profile_lines(
    data: ProfileLinesIn, ctx: CurrentAuth, db: ScopedDb
) -> list[ProfileLineOut]:
    return stock_from_profile.take_lines(db, ctx.org, ctx.user, data.ids)


@router.post("/stock/inventory")
def inventory(data: InventoryIn, ctx: CurrentAuth, db: ScopedDb) -> InventoryOut:
    return svc.inventory(db, ctx.user, data)
