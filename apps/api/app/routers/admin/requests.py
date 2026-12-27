"""Administration: the clients' requests (ADR-095)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.admin_deps import AdminDb, AdminReadDb, CurrentAdmin
from app.core.net import client_ip
from app.schemas.admin import AdminRequestOut, AdminRequestsOut, RequestSwitchesIn
from app.services.admin import requests as svc
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(prefix="/admin/requests", tags=["admin"])


@router.get("")
def list_requests(db: AdminReadDb) -> AdminRequestsOut:
    return svc.overview(db)


@router.put("/settings")
def switch(
    data: RequestSwitchesIn, request: Request, ctx: CurrentAdmin, db: AdminDb
) -> AdminRequestsOut:
    """The page open to everyone or not, to private persons or not."""
    return svc.switch(db, ctx.admin, data, client_ip(request))


@router.post("/{request_id}/stop")
def stop(
    request_id: uuid.UUID,
    request: Request,
    ctx: CurrentAdmin,
    db: AdminDb,
    queue: Annotated[JobQueue, Depends(get_job_queue)],
) -> AdminRequestOut:
    """A request that should not be there: closed, everyone told."""
    return svc.stop(db, ctx.admin, request_id, client_ip(request), queue)
