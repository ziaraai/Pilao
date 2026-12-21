"""CRM lists « à emporter » (ADR-061)."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.schemas.crm_logistics import (
    DayLoadIn,
    ExtraIn,
    GiveBackIn,
    PickDayOut,
    PickItemOut,
    PickItemsIn,
    VisitPickOut,
)
from app.services import crm_picks as svc

router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm"))])


@router.get("/contracts/{contract_id}/picks")
def contract_picks(contract_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> list[PickItemOut]:
    return svc.list_items(db, contract_id=contract_id)


@router.put("/contracts/{contract_id}/picks")
def set_contract_picks(
    contract_id: uuid.UUID, data: PickItemsIn, ctx: CurrentAuth, db: ScopedDb
) -> list[PickItemOut]:
    return svc.set_items(db, ctx.user, data, contract_id=contract_id)


@router.get("/projects/{project_id}/picks")
def project_picks(project_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> list[PickItemOut]:
    return svc.list_items(db, project_id=project_id)


@router.put("/projects/{project_id}/picks")
def set_project_picks(
    project_id: uuid.UUID, data: PickItemsIn, ctx: CurrentAuth, db: ScopedDb
) -> list[PickItemOut]:
    return svc.set_items(db, ctx.user, data, project_id=project_id)


@router.get("/visits/{visit_id}/picks")
def visit_picks(visit_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> list[VisitPickOut]:
    return svc.visit_picks(db, visit_id)


@router.post("/visits/{visit_id}/picks")
def add_extra(
    visit_id: uuid.UUID, data: ExtraIn, ctx: CurrentAuth, db: ScopedDb
) -> list[VisitPickOut]:
    return svc.add_extra(db, ctx.user, visit_id, data)


@router.delete("/visits/{visit_id}/picks/extras/{extra_id}")
def remove_extra(
    visit_id: uuid.UUID, extra_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb
) -> list[VisitPickOut]:
    return svc.remove_extra(db, ctx.user, visit_id, extra_id)


@router.post("/visits/{visit_id}/picks/{product_id}/load")
def load(
    visit_id: uuid.UUID, product_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb
) -> list[VisitPickOut]:
    return svc.office_load(db, ctx.user, visit_id, product_id)


@router.delete("/visits/{visit_id}/picks/{product_id}/load")
def unload(
    visit_id: uuid.UUID, product_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb
) -> list[VisitPickOut]:
    return svc.office_unload(db, ctx.user, visit_id, product_id)


@router.post("/visits/{visit_id}/picks/{product_id}/return")
def give_back(
    visit_id: uuid.UUID, product_id: uuid.UUID, data: GiveBackIn, ctx: CurrentAuth, db: ScopedDb
) -> list[VisitPickOut]:
    return svc.office_give_back(db, ctx.user, visit_id, product_id, data.quantity)


@router.get("/picks")
def day_picks(
    _: CurrentAuth, db: ScopedDb, day: date, agent_id: uuid.UUID | None = None
) -> PickDayOut:
    return svc.day_out(db, day, agent_id)


@router.post("/picks/load")
def day_load(
    data: DayLoadIn, ctx: CurrentAuth, db: ScopedDb, agent_id: uuid.UUID | None = None
) -> PickDayOut:
    """``agent_id``: the agent the page shows (none: the whole team), as ``GET /picks``."""
    return svc.day_load(db, ctx.user, data, agent_id)
