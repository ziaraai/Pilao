"""CRM planning (ADR-059): a contract's rhythm and its visits."""

import uuid

from fastapi import APIRouter, Depends, status

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.schemas.crm_execution import ScheduleIn, ScheduleOut, VisitIn, VisitOut
from app.services import crm_visits as svc

router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm"))])


@router.get("/contracts/{contract_id}/schedule")
def get_schedule(contract_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> ScheduleOut:
    return svc.get_schedule(db, contract_id)


@router.put("/contracts/{contract_id}/schedule")
def set_schedule(
    contract_id: uuid.UUID, data: ScheduleIn, ctx: CurrentAuth, db: ScopedDb
) -> ScheduleOut:
    return svc.set_schedule(db, ctx.user, contract_id, data, svc.today())


@router.post("/contracts/{contract_id}/visits", status_code=status.HTTP_201_CREATED)
def add_contract_visit(
    contract_id: uuid.UUID, data: VisitIn, ctx: CurrentAuth, db: ScopedDb
) -> VisitOut:
    return svc.add_contract_visit(db, ctx.user, contract_id, data)
