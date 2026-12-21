"""CRM lists « à emporter » (ADR-061)."""

import uuid

from fastapi import APIRouter, Depends

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.schemas.crm_logistics import PickItemOut, PickItemsIn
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
