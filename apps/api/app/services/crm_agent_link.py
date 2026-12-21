"""The agent's page (ADR-059): opened by a personal link, without account. The link's token is
looked up by its hash, then the session is scoped to the agent's company: the agent reaches only
their own visits, never a price, a cost, a phone or an e-mail.

A press made without network waits on the phone with its time; that time is kept when it falls
on the visit's day (the next day for a departure after midnight), is not in the future and is
less than 24 hours old. Otherwise the time of reception counts."""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.security import hash_token
from app.core.tenancy import scope_session
from app.db.models import (
    CrmAgent,
    CrmPickExtra,
    CrmProduct,
    CrmUsage,
    CrmVisit,
    CrmVisitAgent,
    Organization,
)
from app.modules import has_module
from app.schemas.crm_execution import (
    AgentDayOut,
    AgentLoadIn,
    AgentMissingOut,
    AgentPageOut,
    AgentPickDayOut,
    AgentPickLineOut,
    AgentProductOut,
    AgentUsageOut,
    AgentVisitOut,
    MissingIn,
    UsageIn,
)
from app.services import crm_picks, crm_visits
from app.services.crm_stock import qty
from app.services.documents import PARIS

CLOSED = "Ce lien ne fonctionne plus. Demandez un nouveau lien à votre responsable."
NOT_FOUND = "Passage introuvable."
NOT_TODAY = "Ce passage n'est pas aujourd'hui."
NOT_ARRIVED = "Appuyez d'abord sur « J'arrive »."
NOT_PLANNED = "Ce passage n'est plus prévu : voyez avec votre responsable."
AHEAD_DAYS = 6
MAX_MISSING = 20  # « Il manque… » reported from one visit
MAX_WAIT = timedelta(hours=24)


def _now() -> datetime:
    return datetime.now(UTC)


def _day(at: datetime) -> date:
    return at.astimezone(PARIS).date()


def agent_by_token(db: Session, token: str) -> CrmAgent:
    """The agent of a link (an unscoped session), then the session scoped to their company. The
    same answer for an unknown token, a cut link, an archived agent, a suspended company or one
    without the CRM: nothing is told about which."""
    agent = db.scalar(select(CrmAgent).where(CrmAgent.link_token_hash == hash_token(token)))
    org = db.get(Organization, agent.org_id) if agent is not None else None
    if (
        agent is None
        or agent.archived_at is not None
        or org is None
        or org.suspended_at is not None
        or not has_module(org, "crm")
    ):
        raise ApiError(404, "link_closed", CLOSED)
    scope_session(db, org.id)
    return agent


def _mine(db: Session, agent: CrmAgent, visit_id: uuid.UUID) -> tuple[CrmVisit, CrmVisitAgent]:
    row = db.execute(
        select(CrmVisit, CrmVisitAgent)
        .join(CrmVisitAgent, CrmVisitAgent.visit_id == CrmVisit.id)
        .where(CrmVisit.id == visit_id, CrmVisitAgent.agent_id == agent.id)
    ).first()
    if row is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    return row[0], row[1]


def _press_time(at: datetime | None, now: datetime, visit_day: date, leaving: bool) -> datetime:
    """The time of the press kept on the phone, when it can be believed; else now."""
    if at is None or at.tzinfo is None or at > now or now - at >= MAX_WAIT:
        return now
    days = {visit_day, visit_day + timedelta(days=1)} if leaving else {visit_day}
    return at if _day(at) in days else now


def _usages(
    db: Session, agent: CrmAgent, visit_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[AgentUsageOut]]:
    rows = db.execute(
        select(CrmUsage, CrmProduct)
        .join(CrmProduct, CrmProduct.id == CrmUsage.product_id)
        .where(CrmUsage.visit_id.in_(visit_ids), CrmUsage.agent_id == agent.id)
        .order_by(CrmUsage.created_at)
    ).all()
    out: dict[uuid.UUID, list[AgentUsageOut]] = {}
    for usage, product in rows:
        out.setdefault(usage.visit_id, []).append(
            AgentUsageOut(
                id=usage.id,
                product_name=product.name,
                unit=product.unit,
                quantity=format(usage.quantity.normalize(), "f"),
            )
        )
    return out


def _missing(
    db: Session, agent: CrmAgent, visit_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[AgentMissingOut]]:
    """What this agent reported missing from these visits; loaded once a visit took it."""
    rows = db.execute(
        select(CrmPickExtra, CrmProduct)
        .join(CrmProduct, CrmProduct.id == CrmPickExtra.product_id)
        .where(
            CrmPickExtra.kind == "missing",
            CrmPickExtra.reported_visit_id.in_(visit_ids),
            CrmPickExtra.agent_id == agent.id,
        )
        .order_by(CrmPickExtra.created_at, CrmPickExtra.id)
    ).all()
    out: dict[uuid.UUID, list[AgentMissingOut]] = {}
    for extra, product in rows:
        assert extra.reported_visit_id is not None
        out.setdefault(extra.reported_visit_id, []).append(
            AgentMissingOut(
                id=extra.id,
                product_name=product.name,
                unit=product.unit,
                quantity=qty(extra.quantity),
                note=extra.note,
                loaded=extra.loaded_visit_id is not None,
            )
        )
    return out


def _visits_out(
    db: Session, agent: CrmAgent, rows: list[tuple[CrmVisit, CrmVisitAgent]], now: datetime
) -> list[AgentVisitOut]:
    if not rows:
        return []
    today = _day(now)
    shown = {v.id: v for v in crm_visits.visits_out(db, [visit for visit, _ in rows], now)}
    usages = _usages(db, agent, [visit.id for visit, _ in rows])
    missing = _missing(db, agent, [visit.id for visit, _ in rows])
    out = []
    for visit, link in rows:
        seen = shown[visit.id]
        start = datetime.combine(visit.day, visit.start_time)
        recent = visit.day in (today, today - timedelta(days=1))
        arrived, left = link.arrived_at, link.left_at
        out.append(
            AgentVisitOut(
                id=visit.id,
                day=visit.day,
                start_time=visit.start_time,
                end_time=(start + timedelta(minutes=visit.duration_minutes)).time(),
                client_name=seen.client_name,
                title=seen.title,
                address=seen.address,
                colleagues=[a.name for a in seen.agents if a.agent_id != agent.id],
                office_note=visit.office_note,
                my_arrived_at=arrived,
                my_left_at=left,
                agent_note=visit.agent_note,
                usages=usages.get(visit.id, []),
                can_arrive=visit.day == today and visit.status == "planned" and arrived is None,
                can_leave=recent and arrived is not None and left is None,
                can_note=recent and arrived is not None,
                missing=missing.get(visit.id, []),
                can_report=recent and arrived is not None,
            )
        )
    return out


def page(db: Session, agent: CrmAgent) -> AgentPageOut:
    """Today and the 6 days after; yesterday only for a visit not left yet (after midnight)."""
    now = _now()
    today = _day(now)
    rows = db.execute(
        select(CrmVisit, CrmVisitAgent)
        .join(CrmVisitAgent, CrmVisitAgent.visit_id == CrmVisit.id)
        .where(
            CrmVisitAgent.agent_id == agent.id,
            CrmVisit.status != "cancelled",
            or_(
                and_(CrmVisit.day >= today, CrmVisit.day <= today + timedelta(days=AHEAD_DAYS)),
                and_(
                    CrmVisit.day == today - timedelta(days=1),
                    CrmVisitAgent.arrived_at.is_not(None),
                    CrmVisitAgent.left_at.is_(None),
                ),
            ),
        )
        .order_by(CrmVisit.day, CrmVisit.start_time, CrmVisit.created_at)
    ).all()
    days: dict[date, list[AgentVisitOut]] = {}
    for visit in _visits_out(db, agent, [(v, link) for v, link in rows], now):
        days.setdefault(visit.day, []).append(visit)
    products = db.scalars(
        select(CrmProduct).where(CrmProduct.archived_at.is_(None)).order_by(CrmProduct.name)
    )
    return AgentPageOut(
        agent_name=agent.name,
        days=[AgentDayOut(day=d, visits=v) for d, v in days.items()],
        products=[
            AgentProductOut(id=p.id, name=p.name, unit=p.unit, kind=p.kind) for p in products
        ],
        picks=_picks(db, agent, today),
    )


def _picks(db: Session, agent: CrmAgent, today: date) -> list[AgentPickDayOut]:
    """Today's and tomorrow's lists « à emporter » of this agent, in depot order; no price."""
    out = []
    for day in (today, today + timedelta(days=1)):
        lines = [
            AgentPickLineOut(
                product_id=line.product_id,
                name=line.name,
                unit=line.unit,
                kind=line.kind,
                storage=line.storage,
                quantity=line.quantity,
                loaded=line.loaded,
                clients=list(dict.fromkeys(part.client_name for part in line.parts)),
                missing=line.missing,
            )
            for found in crm_picks.day_lists(db, day, today, agent.id)
            for line in found.lines
        ]
        out.append(AgentPickDayOut(day=day, lines=lines))
    return out


def load(db: Session, agent: CrmAgent, data: AgentLoadIn) -> list[AgentPickDayOut]:
    """« Chargé » ticked (or unticked) by the agent, for today or tomorrow only: the article on
    each of their visits of that day that has it."""
    today = _day(_now())
    if data.day not in (today, today + timedelta(days=1)):
        raise ApiError(409, "not_today", "Seuls aujourd'hui et demain se chargent.")
    visits = crm_picks.visits_of_agent(db, data.day, agent.id)
    crm_picks.tick(db, visits, data.product_id, data.loaded, today, agent_id=agent.id)
    db.commit()
    return _picks(db, agent, today)


def _one(db: Session, agent: CrmAgent, visit_id: uuid.UUID) -> AgentVisitOut:
    visit, link = _mine(db, agent, visit_id)
    return _visits_out(db, agent, [(visit, link)], _now())[0]


def arrive(db: Session, agent: CrmAgent, visit_id: uuid.UUID, at: datetime | None) -> AgentVisitOut:
    """« J'arrive »: a second press keeps the first time."""
    visit, link = _mine(db, agent, visit_id)
    if link.arrived_at is None:
        when = _press_time(at, _now(), visit.day, leaving=False)
        if _day(when) != visit.day:
            raise ApiError(409, "not_today", NOT_TODAY)
        if visit.status != "planned":
            raise ApiError(409, "not_planned", NOT_PLANNED)
        link.arrived_at = when
        crm_visits.project_started(db, visit)
        db.commit()
    return _one(db, agent, visit_id)


def leave(db: Session, agent: CrmAgent, visit_id: uuid.UUID, at: datetime | None) -> AgentVisitOut:
    """« Je pars »: a second press keeps the first time; the visit is done when everyone left."""
    visit, link = _mine(db, agent, visit_id)
    if link.left_at is None:
        if link.arrived_at is None:
            raise ApiError(409, "not_arrived", NOT_ARRIVED)
        when = _press_time(at, _now(), visit.day, leaving=True)
        if _day(when) not in (visit.day, visit.day + timedelta(days=1)):
            raise ApiError(409, "not_today", NOT_TODAY)
        link.left_at = max(when, link.arrived_at)
        links = db.scalars(select(CrmVisitAgent).where(CrmVisitAgent.visit_id == visit.id)).all()
        crm_visits.close_if_done(visit, links)
        db.commit()
    return _one(db, agent, visit_id)


def _writable(db: Session, agent: CrmAgent, visit_id: uuid.UUID) -> CrmVisit:
    """A note or a product: once arrived, the day of the visit (or the next one)."""
    visit, link = _mine(db, agent, visit_id)
    if link.arrived_at is None:
        raise ApiError(409, "not_arrived", NOT_ARRIVED)
    if _day(_now()) not in (visit.day, visit.day + timedelta(days=1)):
        raise ApiError(409, "not_today", NOT_TODAY)
    return visit


def set_note(db: Session, agent: CrmAgent, visit_id: uuid.UUID, note: str | None) -> AgentVisitOut:
    visit = _writable(db, agent, visit_id)
    visit.agent_note = note
    db.commit()
    return _one(db, agent, visit_id)


def add_usage(db: Session, agent: CrmAgent, visit_id: uuid.UUID, data: UsageIn) -> AgentVisitOut:
    visit = _writable(db, agent, visit_id)
    crm_visits.add_usage(db, visit, data, agent_id=agent.id)
    db.commit()
    return _one(db, agent, visit_id)


def remove_usage(
    db: Session, agent: CrmAgent, visit_id: uuid.UUID, usage_id: uuid.UUID
) -> AgentVisitOut:
    """Only a line this agent noted."""
    visit = _writable(db, agent, visit_id)
    usage = db.get(CrmUsage, usage_id)
    if usage is None or usage.visit_id != visit.id or usage.agent_id != agent.id:
        raise ApiError(404, "not_found", "Ligne introuvable.")
    db.delete(usage)
    db.commit()
    return _one(db, agent, visit_id)


def report_missing(
    db: Session, agent: CrmAgent, visit_id: uuid.UUID, data: MissingIn
) -> AgentVisitOut:
    """« Il manque… »: goes to the next planned visit of the contract or the work."""
    visit = _writable(db, agent, visit_id)
    product = db.get(CrmProduct, data.product_id)
    if product is None or product.archived_at is not None:
        raise ApiError(422, "unknown_product", "Produit inconnu.")
    count = db.scalar(
        select(func.count(CrmPickExtra.id)).where(
            CrmPickExtra.kind == "missing", CrmPickExtra.reported_visit_id == visit.id
        )
    )
    if (count or 0) >= MAX_MISSING:
        raise ApiError(422, "missing_full", f"{MAX_MISSING} manques au plus par passage.")
    db.add(
        CrmPickExtra(
            org_id=visit.org_id,
            contract_id=visit.contract_id,
            project_id=visit.project_id,
            product_id=product.id,
            quantity=data.quantity,
            kind="missing",
            note=data.note,
            reported_visit_id=visit.id,
            agent_id=agent.id,
        )
    )
    db.commit()
    return _one(db, agent, visit_id)


def remove_missing(
    db: Session, agent: CrmAgent, visit_id: uuid.UUID, extra_id: uuid.UUID
) -> AgentVisitOut:
    """Only a missing this agent reported from this visit, and not yet loaded."""
    visit = _writable(db, agent, visit_id)
    extra = db.get(CrmPickExtra, extra_id)
    if (
        extra is None
        or extra.kind != "missing"
        or extra.reported_visit_id != visit.id
        or extra.agent_id != agent.id
    ):
        raise ApiError(404, "not_found", "Ligne introuvable.")
    if extra.loaded_visit_id is not None:
        raise ApiError(409, "loaded", "Déjà chargé : il ne se retire plus.")
    db.delete(extra)
    db.commit()
    return _one(db, agent, visit_id)
