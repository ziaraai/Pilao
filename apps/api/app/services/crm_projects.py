"""The one-off works of the CRM (« chantiers », ADR-059): made by hand or from an accepted quote;
their dates are visits, clocked like the contracts' ones."""

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import (
    AuditLog,
    Bid,
    CrmClient,
    CrmInvoice,
    CrmOrder,
    CrmProject,
    CrmSite,
    CrmVisit,
    CrmVisitAgent,
    Quote,
    User,
)
from app.domain.crm import matches, within
from app.schemas.crm_execution import (
    ProjectFilter,
    ProjectIn,
    ProjectOut,
    ProjectsOut,
    VisitIn,
    VisitOut,
)
from app.services import credits, crm_quotes, crm_visits, profile_sources
from app.services.crm_clients import ensure_bid_client
from app.services.documents import PARIS

NOT_FOUND = "Chantier introuvable."
NOT_ACCEPTED = "Le devis doit être accepté."
NO_CLIENT = "Ce devis n'a pas de client : choisissez-le d'abord."
CLOSED = "Ce chantier est terminé : rouvrez-le pour ajouter une date."
USED = (
    "Ce chantier a déjà des passages faits, une facture ou une commande : terminez-le ou "
    "annulez-le, son historique reste."
)
OPEN = ("planned", "in_progress")


def _now() -> datetime:
    return datetime.now(UTC)


def get_project(db: Session, project_id: uuid.UUID) -> CrmProject:
    project = db.get(CrmProject, project_id)  # the session is scoped
    if project is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    return project


def _audit(db: Session, user: User, action: str, project: CrmProject) -> None:
    db.add(
        AuditLog(
            org_id=project.org_id,
            user_id=user.id,
            action=action,
            entity="crm_project",
            entity_id=project.id,
            meta={"title": project.title},
        )
    )


# ---------- reading ------------------------------------------------------------------------


def projects_out(db: Session, projects: Sequence[CrmProject]) -> list[ProjectOut]:
    """The works with their dates, in a few queries."""
    if not projects:
        return []
    now = _now()
    today = now.astimezone(PARIS).date()
    rows = db.scalars(
        select(CrmVisit)
        .where(CrmVisit.project_id.in_([p.id for p in projects]))
        .order_by(CrmVisit.day, CrmVisit.start_time)
    ).all()
    by_project: dict[uuid.UUID, list[VisitOut]] = {}
    for visit in crm_visits.visits_out(db, rows, now):
        assert visit.project_id is not None
        by_project.setdefault(visit.project_id, []).append(visit)
    clients = {
        c.id: c.name
        for c in db.scalars(
            select(CrmClient).where(CrmClient.id.in_({p.client_id for p in projects}))
        )
    }
    sites = {
        s.id: s.name
        for s in db.scalars(
            select(CrmSite).where(CrmSite.id.in_({p.site_id for p in projects if p.site_id}))
        )
    }
    out = []
    for p in projects:
        visits = by_project.get(p.id, [])
        coming = [v.day for v in visits if v.status == "planned" and v.day >= today]
        out.append(
            ProjectOut(
                id=p.id,
                client_id=p.client_id,
                client_name=clients[p.client_id],
                site_id=p.site_id,
                site_name=sites.get(p.site_id) if p.site_id else None,
                title=p.title,
                notes=p.notes,
                status=p.status,
                quote_id=p.quote_id,
                next_day=min(coming) if coming and p.status in OPEN else None,
                worked_minutes=sum(v.worked_minutes for v in visits),
                visits=visits,
            )
        )
    return out


def one_project(db: Session, project_id: uuid.UUID) -> ProjectOut:
    return projects_out(db, [get_project(db, project_id)])[0]


def list_projects(
    db: Session,
    status: ProjectFilter | None = None,
    client_id: uuid.UUID | None = None,
    q: str | None = None,
    start: date | None = None,
    end: date | None = None,
) -> ProjectsOut:
    """The works under way first (the nearest date first), then the finished ones. With dates:
    those with a visit of the period, the cancelled visits left out."""
    query = select(CrmProject).order_by(CrmProject.created_at.desc())
    if status is not None:
        query = query.where(CrmProject.status.in_(OPEN if status == "open" else (status,)))
    if client_id is not None:
        query = query.where(CrmProject.client_id == client_id)
    items = [
        p
        for p in projects_out(db, db.scalars(query).all())
        if matches(q, [p.title, p.client_name, p.site_name])
        and (
            (start is None and end is None)
            or any(within(v.day, start, end) for v in p.visits if v.status != "cancelled")
        )
    ]

    def rank(p: ProjectOut) -> tuple[int, date]:
        return (0 if p.status in OPEN else 1, p.next_day or date.max)

    return ProjectsOut(items=sorted(items, key=rank))


# ---------- writing ------------------------------------------------------------------------


def create_project(db: Session, user: User, data: ProjectIn) -> ProjectOut:
    client = crm_quotes.client_for(db, data.client_id)
    project = CrmProject(
        org_id=user.org_id,
        client_id=client.id,
        site_id=crm_quotes.site_for(db, client, data.site_id),
        title=data.title,
        notes=data.notes,
        created_by=user.id,
    )
    db.add(project)
    db.flush()
    _audit(db, user, "create", project)
    db.commit()
    return one_project(db, project.id)


def update_project(db: Session, user: User, project_id: uuid.UUID, data: ProjectIn) -> ProjectOut:
    project = get_project(db, project_id)
    watched = profile_sources.watch_references(db, work=project)
    client = crm_quotes.client_for(db, data.client_id, keep=project.client_id)
    project.site_id = crm_quotes.site_for(db, client, data.site_id)
    project.client_id = client.id
    project.title = data.title
    project.notes = data.notes
    profile_sources.follow_references(db, watched)
    _audit(db, user, "update", project)
    db.commit()
    return one_project(db, project.id)


def add_project_visit(db: Session, user: User, project_id: uuid.UUID, data: VisitIn) -> VisitOut:
    project = get_project(db, project_id)
    if project.status not in OPEN:
        raise ApiError(409, "project_closed", CLOSED)
    visit = crm_visits.add_visit(db, project=project, data=data)
    _audit(db, user, "visit_added", project)
    db.commit()
    return crm_visits.visit_out(db, visit)


def _close(db: Session, user: User, project_id: uuid.UUID, status: str) -> ProjectOut:
    """Finish or cancel: the dates still planned are cancelled, those already clocked are
    done (their hours are real)."""
    project = get_project(db, project_id)
    project.status = status
    clocked = exists(
        select(CrmVisitAgent.id).where(
            CrmVisitAgent.visit_id == CrmVisit.id, CrmVisitAgent.arrived_at.is_not(None)
        )
    )
    planned = select(CrmVisit).where(
        CrmVisit.project_id == project.id, CrmVisit.status == "planned"
    )
    for visit in db.scalars(planned.where(clocked)).all():
        visit.status = "done"
    for visit in db.scalars(planned.where(~clocked)).all():
        visit.status, visit.closed_by_work = "cancelled", True
    _audit(db, user, "finish" if status == "done" else "cancel", project)
    db.commit()
    return one_project(db, project.id)


def finish_project(db: Session, user: User, project_id: uuid.UUID) -> ProjectOut:
    return _close(db, user, project_id, "done")


def cancel_project(db: Session, user: User, project_id: uuid.UUID) -> ProjectOut:
    return _close(db, user, project_id, "cancelled")


def reopen_project(db: Session, user: User, project_id: uuid.UUID) -> ProjectOut:
    """« Rouvrir »: closed too soon, it takes dates again. The dates to come that its closing
    cancelled are planned again; those cancelled by hand, or gone by, stay as they are."""
    project = get_project(db, project_id)
    if project.status in OPEN:
        return one_project(db, project.id)
    begun = crm_visits.has_worked(db, project)
    project.status = "in_progress" if begun else "planned"
    closed = select(CrmVisit).where(CrmVisit.project_id == project.id, CrmVisit.closed_by_work)
    for visit in db.scalars(closed):
        visit.closed_by_work = False
        if visit.day >= _now().astimezone(PARIS).date():
            visit.status = "planned"
    _audit(db, user, "reopen", project)
    db.commit()
    return one_project(db, project.id)


def delete_project(db: Session, user: User, project_id: uuid.UUID) -> None:
    """A work made by mistake goes, with its planned dates. Once someone worked there, or
    something was invoiced or ordered for it, it is finished or cancelled instead."""
    credits.lock_org(db, user.org_id)
    project = get_project(db, project_id)
    linked = db.scalar(
        select(
            or_(
                exists(
                    select(CrmInvoice.id).where(
                        CrmInvoice.org_id == project.org_id, CrmInvoice.project_id == project.id
                    )
                ),
                exists(
                    select(CrmOrder.id).where(
                        CrmOrder.org_id == project.org_id, CrmOrder.project_id == project.id
                    )
                ),
            )
        )
    )
    if linked or crm_visits.has_worked(db, project):
        raise ApiError(409, "project_used", USED)
    _audit(db, user, "delete", project)
    db.delete(project)
    db.commit()


def from_quote(db: Session, user: User, quote: Quote) -> tuple[ProjectOut, bool]:
    """« Planifier le chantier » on an accepted quote: its client, site and object; the same
    work when it is already made."""
    credits.lock_org(db, quote.org_id)
    existing = db.scalar(select(CrmProject).where(CrmProject.quote_id == quote.id).limit(1))
    if existing is not None:
        return one_project(db, existing.id), False
    if quote.stage != "accepted":
        raise ApiError(409, "not_accepted", NOT_ACCEPTED)
    bid = db.get(Bid, quote.bid_id) if quote.bid_id else None
    if quote.client_id is None and bid is not None:
        quote.client_id = ensure_bid_client(db, bid).id
    client = db.get(CrmClient, quote.client_id) if quote.client_id else None
    if client is None:
        raise ApiError(409, "no_client", NO_CLIENT)
    project = CrmProject(
        org_id=quote.org_id,
        client_id=client.id,
        site_id=quote.site_id,
        title=quote.title or (bid.title if bid else None) or "Chantier",
        quote_id=quote.id,
        created_by=user.id,
    )
    db.add(project)
    db.flush()
    _audit(db, user, "create", project)
    db.commit()
    return one_project(db, project.id), True
