"""CRM one-off works (« chantiers », ADR-059)."""

import uuid

from fastapi import APIRouter, Depends, Response, status

from app.core.deps import PRICES, CurrentAuth, ScopedDb, require_module
from app.schemas.crm_execution import (
    ProjectFiguresOut,
    ProjectFilter,
    ProjectIn,
    ProjectOut,
    ProjectsOut,
    VisitIn,
    VisitOut,
)
from app.schemas.crm_search import From, Search, To
from app.services import crm_follow_up, crm_quotes
from app.services import crm_projects as svc

router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm"))])


@router.get("/projects")
def list_projects(
    _: CurrentAuth,
    db: ScopedDb,
    status: ProjectFilter | None = None,
    client_id: uuid.UUID | None = None,
    q: Search = None,
    start: From = None,
    end: To = None,
) -> ProjectsOut:
    return svc.list_projects(db, status, client_id, q, start, end)


@router.post("/projects", status_code=status.HTTP_201_CREATED)
def create_project(data: ProjectIn, ctx: CurrentAuth, db: ScopedDb) -> ProjectOut:
    return svc.create_project(db, ctx.user, data)


@router.get("/projects/{project_id}")
def get_project(project_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> ProjectOut:
    return svc.one_project(db, project_id)


@router.put("/projects/{project_id}")
def update_project(
    project_id: uuid.UUID, data: ProjectIn, ctx: CurrentAuth, db: ScopedDb
) -> ProjectOut:
    return svc.update_project(db, ctx.user, project_id, data)


@router.get("/projects/{project_id}/figures")
def project_figures(project_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> ProjectFiguresOut:
    return crm_follow_up.project_figures(db, project_id)


@router.post("/projects/{project_id}/visits", status_code=status.HTTP_201_CREATED)
def add_project_visit(
    project_id: uuid.UUID, data: VisitIn, ctx: CurrentAuth, db: ScopedDb
) -> VisitOut:
    return svc.add_project_visit(db, ctx.user, project_id, data)


@router.post("/projects/{project_id}/finish")
def finish_project(project_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> ProjectOut:
    return svc.finish_project(db, ctx.user, project_id)


@router.post("/projects/{project_id}/cancel")
def cancel_project(project_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> ProjectOut:
    return svc.cancel_project(db, ctx.user, project_id)


@router.post("/projects/{project_id}/reopen")
def reopen_project(project_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> ProjectOut:
    return svc.reopen_project(db, ctx.user, project_id)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> Response:
    svc.delete_project(db, ctx.user, project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/quotes/{quote_id}/project", status_code=status.HTTP_201_CREATED, dependencies=[PRICES]
)
def project_from_quote(
    quote_id: uuid.UUID, response: Response, ctx: CurrentAuth, db: ScopedDb
) -> ProjectOut:
    """« Planifier le chantier » on an accepted quote: the same work when it is already made."""
    project, made = svc.from_quote(db, ctx.user, crm_quotes.get_quote(db, quote_id))
    if not made:
        response.status_code = status.HTTP_200_OK
    return project
