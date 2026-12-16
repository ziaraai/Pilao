"""CRM planning (ADR-059): a contract's rhythm and its visits."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.schemas.crm_execution import (
    ClockIn,
    ContractFollowUpOut,
    ScheduleIn,
    ScheduleOut,
    TodayOut,
    UsageIn,
    UsageOut,
    VisitDetailOut,
    VisitIn,
    VisitOut,
)
from app.services import crm_follow_up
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


@router.get("/contracts/{contract_id}/follow-up")
def contract_follow_up(contract_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> ContractFollowUpOut:
    return crm_follow_up.contract_follow_up(db, contract_id)


@router.post("/contracts/{contract_id}/visits", status_code=status.HTTP_201_CREATED)
def add_contract_visit(
    contract_id: uuid.UUID, data: VisitIn, ctx: CurrentAuth, db: ScopedDb
) -> VisitOut:
    return svc.add_contract_visit(db, ctx.user, contract_id, data)


@router.get("/visits")
def list_visits(
    _: CurrentAuth,
    db: ScopedDb,
    start: Annotated[date, Query(alias="from")],
    end: Annotated[date, Query(alias="to")],
    agent_id: uuid.UUID | None = None,
    contract_id: uuid.UUID | None = None,
) -> list[VisitOut]:
    return svc.list_visits(db, start, end, agent_id, contract_id)


@router.get("/visits/today")
def today(_: CurrentAuth, db: ScopedDb) -> TodayOut:
    return svc.today_out(db)


@router.get("/visits/{visit_id}")
def get_visit(visit_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> VisitDetailOut:
    return svc.visit_detail(db, visit_id)


@router.put("/visits/{visit_id}")
def move_visit(
    visit_id: uuid.UUID, data: VisitIn, ctx: CurrentAuth, db: ScopedDb
) -> VisitDetailOut:
    return svc.move_visit(db, ctx.user, visit_id, data)


@router.post("/visits/{visit_id}/cancel")
def cancel_visit(visit_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> VisitDetailOut:
    return svc.set_status(db, ctx.user, visit_id, "cancelled")


@router.post("/visits/{visit_id}/restore")
def restore_visit(visit_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> VisitDetailOut:
    return svc.set_status(db, ctx.user, visit_id, "planned")


@router.post("/visits/{visit_id}/done")
def visit_done(visit_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> VisitDetailOut:
    return svc.set_status(db, ctx.user, visit_id, "done")


@router.put("/visits/{visit_id}/clock/{agent_id}")
def correct_clock(
    visit_id: uuid.UUID, agent_id: uuid.UUID, data: ClockIn, ctx: CurrentAuth, db: ScopedDb
) -> VisitDetailOut:
    return svc.correct_clock(db, ctx.user, visit_id, agent_id, data)


@router.post("/visits/{visit_id}/usages", status_code=status.HTTP_201_CREATED)
def add_usage(visit_id: uuid.UUID, data: UsageIn, ctx: CurrentAuth, db: ScopedDb) -> UsageOut:
    return svc.add_office_usage(db, ctx.user, visit_id, data)


@router.delete("/visits/{visit_id}/usages/{usage_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_usage(
    visit_id: uuid.UUID, usage_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb
) -> Response:
    svc.remove_usage(db, ctx.user, visit_id, usage_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
