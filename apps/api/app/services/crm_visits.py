"""The visits of the CRM (ADR-059): a contract's rhythm makes them 8 weeks ahead, a visit added by
hand joins them, the night keeps the window full.

A visit moved by hand (``edited``), clocked, cancelled or noted stays when the rhythm changes:
only the intact visits to come are taken away and made again."""

import logging
import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Select, exists, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.tenancy import scope_session, unscope_session
from app.db.models import (
    AuditLog,
    CrmAgent,
    CrmClient,
    CrmContract,
    CrmPickLoad,
    CrmProduct,
    CrmProject,
    CrmSite,
    CrmSlot,
    CrmUsage,
    CrmVisit,
    CrmVisitAgent,
    Organization,
    User,
)
from app.domain.crm_schedule import (
    last_planned_day,
    monthly_planned_minutes,
    slot_dates,
    visit_state,
    worked_minutes,
)
from app.schemas.crm_execution import (
    ClockIn,
    ScheduleIn,
    ScheduleOut,
    SlotOut,
    TodayOut,
    UsageIn,
    UsageOut,
    VisitAgentOut,
    VisitDetailOut,
    VisitIn,
    VisitOut,
)
from app.services import credits
from app.services.documents import PARIS

WINDOW_WEEKS = 8
MAX_RANGE_DAYS = 62
MAX_AGENTS = 10
MAX_USAGES = 30
CONTRACT_NOT_FOUND = "Contrat introuvable."
VISIT_NOT_FOUND = "Passage introuvable."
UNKNOWN_AGENT = "Agent inconnu."
UNKNOWN_PRODUCT = "Produit inconnu."

log = logging.getLogger("pilao.crm")


def _now() -> datetime:
    return datetime.now(UTC)


def today() -> date:
    """Today in Paris."""
    return _now().astimezone(PARIS).date()


def get_contract(db: Session, contract_id: uuid.UUID) -> CrmContract:
    contract = db.get(CrmContract, contract_id)  # the session is scoped
    if contract is None:
        raise ApiError(404, "not_found", CONTRACT_NOT_FOUND)
    return contract


def check_agents(db: Session, org_id: uuid.UUID, ids: Iterable[uuid.UUID]) -> None:
    """The agents of a slot or a visit: of this company and not archived."""
    wanted = set(ids)
    if not wanted:
        return
    found = set(
        db.scalars(
            select(CrmAgent.id).where(
                CrmAgent.id.in_(wanted),
                CrmAgent.org_id == org_id,
                CrmAgent.archived_at.is_(None),
            )
        )
    )
    if found != wanted:
        raise ApiError(422, "unknown_agent", UNKNOWN_AGENT)


def _slots(db: Session, contract: CrmContract) -> list[CrmSlot]:
    return list(
        db.scalars(
            select(CrmSlot)
            .where(CrmSlot.contract_id == contract.id)
            .order_by(CrmSlot.position, CrmSlot.created_at)
        )
    )


# ---------- making the visits --------------------------------------------------------------


def generate(db: Session, contract: CrmContract, today: date) -> int:
    """The visits of the rhythm in ``[today, today + 8 weeks[`` that are not made yet; nothing for
    a contract that is not running. Returns how many were made."""
    if contract.status != "active":
        return 0
    slots = _slots(db, contract)
    if not slots:
        return 0
    window_end = today + timedelta(weeks=WINDOW_WEEKS) - timedelta(days=1)
    last_day = last_planned_day(contract.ends_on, contract.tacit_renewal)
    taken = {
        (slot_id, slot_date)
        for slot_id, slot_date in db.execute(
            select(CrmVisit.slot_id, CrmVisit.slot_date).where(
                CrmVisit.slot_id.in_([s.id for s in slots]), CrmVisit.slot_date >= today
            )
        )
    }
    present = set(
        db.scalars(
            select(CrmAgent.id).where(
                CrmAgent.org_id == contract.org_id, CrmAgent.archived_at.is_(None)
            )
        )
    )
    made = 0
    for slot in slots:
        days = slot_dates(
            weekday=slot.weekday,
            every_weeks=contract.every_weeks,
            starts_on=contract.starts_on,
            last_day=last_day,
            window_start=today,
            window_end=window_end,
            skip_holidays=contract.holidays == "skip",
        )
        for day in days:
            if (slot.id, day) in taken:
                continue
            visit = CrmVisit(
                id=uuid.uuid4(),
                org_id=contract.org_id,
                contract_id=contract.id,
                day=day,
                start_time=slot.start_time,
                duration_minutes=slot.duration_minutes,
                slot_id=slot.id,
                slot_date=day,
            )
            db.add(visit)
            for agent_id in slot.agent_ids:
                if agent_id in present:
                    db.add(
                        CrmVisitAgent(org_id=contract.org_id, visit_id=visit.id, agent_id=agent_id)
                    )
            made += 1
    db.flush()
    return made


def clear_future(db: Session, contract: CrmContract, today: date) -> int:
    """Take away the visits to come that the rhythm made and nobody touched (not moved, still
    planned, not clocked, without note or product). Returns how many."""
    touched = or_(
        exists(
            select(CrmVisitAgent.id).where(
                CrmVisitAgent.visit_id == CrmVisit.id, CrmVisitAgent.arrived_at.is_not(None)
            )
        ),
        exists(select(CrmUsage.id).where(CrmUsage.visit_id == CrmVisit.id)),
    )
    rows = db.scalars(
        select(CrmVisit).where(
            CrmVisit.contract_id == contract.id,
            CrmVisit.day >= today,
            CrmVisit.slot_id.is_not(None),
            CrmVisit.edited.is_(False),
            CrmVisit.status == "planned",
            CrmVisit.agent_note.is_(None),
            ~touched,
        )
    ).all()
    for row in rows:
        db.delete(row)
    db.flush()
    return len(rows)


def has_worked(db: Session, work: CrmContract | CrmProject) -> bool:
    """Something real was done there: a visit done or clocked, a product used or loaded."""
    link = CrmVisit.contract_id if isinstance(work, CrmContract) else CrmVisit.project_id
    real = or_(
        CrmVisit.status == "done",
        exists(
            select(CrmVisitAgent.id).where(
                CrmVisitAgent.visit_id == CrmVisit.id, CrmVisitAgent.arrived_at.is_not(None)
            )
        ),
        exists(select(CrmUsage.id).where(CrmUsage.visit_id == CrmVisit.id)),
        exists(select(CrmPickLoad.id).where(CrmPickLoad.visit_id == CrmVisit.id)),
    )
    return db.scalar(select(CrmVisit.id).where(link == work.id, real).limit(1)) is not None


def replan(db: Session, contract: CrmContract, today: date) -> None:
    """After a change of the rhythm, the state or the dates of a contract."""
    clear_future(db, contract, today)
    generate(db, contract, today)


def plan_all(db: Session, today: date) -> int:
    """Every night: the window of 8 weeks kept full for each running contract of each company
    that has the CRM and is not suspended (an unscoped session). Returns how many were made."""
    org_ids = list(
        db.scalars(
            select(Organization.id).where(
                Organization.modules.contains(["crm"]), Organization.suspended_at.is_(None)
            )
        )
    )
    total = 0
    try:
        for org_id in org_ids:
            scope_session(db, org_id)
            try:
                credits.lock_org(db, org_id)
                contracts = db.scalars(
                    select(CrmContract).where(
                        CrmContract.status == "active",
                        exists(select(CrmSlot.id).where(CrmSlot.contract_id == CrmContract.id)),
                    )
                ).all()
                for contract in contracts:
                    total += generate(db, contract, today)
                db.commit()
            except Exception:
                db.rollback()
                log.exception("CRM visits not planned for %s", org_id)
    finally:
        unscope_session(db)
    return total


# ---------- the rhythm ---------------------------------------------------------------------


def schedule_out(db: Session, contract: CrmContract) -> ScheduleOut:
    slots = _slots(db, contract)
    return ScheduleOut(
        every_weeks=contract.every_weeks,
        holidays="keep" if contract.holidays == "keep" else "skip",
        slots=[
            SlotOut(
                id=s.id,
                weekday=s.weekday,
                start_time=s.start_time,
                duration_minutes=s.duration_minutes,
                agent_ids=list(s.agent_ids),
            )
            for s in slots
        ],
        planned_minutes_per_month=monthly_planned_minutes(
            [(s.duration_minutes, len(s.agent_ids)) for s in slots], contract.every_weeks
        ),
    )


def get_schedule(db: Session, contract_id: uuid.UUID) -> ScheduleOut:
    return schedule_out(db, get_contract(db, contract_id))


def set_schedule(
    db: Session, user: User, contract_id: uuid.UUID, data: ScheduleIn, today: date
) -> ScheduleOut:
    """Replace the rhythm: the slots keep their place (a visit moved by hand stays tied to its
    slot and its first date, so it is never made twice), the visits to come are made again."""
    credits.lock_org(db, user.org_id)
    contract = get_contract(db, contract_id)
    check_agents(db, contract.org_id, (a for s in data.slots for a in s.agent_ids))
    clear_future(db, contract, today)
    contract.every_weeks = data.every_weeks
    contract.holidays = data.holidays
    existing = _slots(db, contract)
    for position, wanted in enumerate(data.slots):
        if position < len(existing):
            row = existing[position]
        else:
            row = CrmSlot(org_id=contract.org_id, contract_id=contract.id)
            db.add(row)
        row.position = position
        row.weekday = wanted.weekday
        row.start_time = wanted.start_time
        row.duration_minutes = wanted.duration_minutes
        row.agent_ids = list(wanted.agent_ids)
    for extra in existing[len(data.slots) :]:
        db.delete(extra)
    db.flush()
    generate(db, contract, today)
    db.add(
        AuditLog(
            org_id=contract.org_id,
            user_id=user.id,
            action="schedule",
            entity="crm_contract",
            entity_id=contract.id,
            meta={"number": contract.number, "slots": len(data.slots)},
        )
    )
    db.commit()
    return schedule_out(db, contract)


# ---------- one visit ----------------------------------------------------------------------


def _address(row: CrmSite | CrmClient | None) -> str | None:
    if row is None:
        return None
    town = " ".join(p for p in (row.postal_code, row.city) if p)
    parts = [p for p in (row.address_line, town) if p]
    return ", ".join(parts) or None


def visits_out(db: Session, visits: Sequence[CrmVisit], now: datetime) -> list[VisitOut]:
    """The visits as the planning shows them (agents, address, state), in a few queries."""
    if not visits:
        return []
    ids = [v.id for v in visits]
    links = db.execute(
        select(CrmVisitAgent, CrmAgent.name)
        .join(CrmAgent, CrmAgent.id == CrmVisitAgent.agent_id)
        .where(CrmVisitAgent.visit_id.in_(ids))
        .order_by(CrmAgent.name)
    ).all()
    by_visit: dict[uuid.UUID, list[CrmVisitAgent]] = {}
    names: dict[uuid.UUID, str] = {}
    for link, name in links:
        by_visit.setdefault(link.visit_id, []).append(link)
        names[link.agent_id] = name
    contracts = {
        c.id: c
        for c in db.scalars(
            select(CrmContract).where(
                CrmContract.id.in_({v.contract_id for v in visits if v.contract_id})
            )
        )
    }
    projects = {
        p.id: p
        for p in db.scalars(
            select(CrmProject).where(
                CrmProject.id.in_({v.project_id for v in visits if v.project_id})
            )
        )
    }
    owners: list[CrmContract | CrmProject] = [*contracts.values(), *projects.values()]
    clients = {
        c.id: c
        for c in db.scalars(
            select(CrmClient).where(CrmClient.id.in_({o.client_id for o in owners}))
        )
    }
    sites = {
        s.id: s
        for s in db.scalars(
            select(CrmSite).where(CrmSite.id.in_({o.site_id for o in owners if o.site_id}))
        )
    }
    out = []
    for v in visits:
        owner: CrmContract | CrmProject = (
            contracts[v.contract_id] if v.contract_id else projects[v.project_id]  # type: ignore[index]
        )
        client = clients[owner.client_id]
        site = sites.get(owner.site_id) if owner.site_id else None
        agents = by_visit.get(v.id, [])
        clocks = [(a.arrived_at, a.left_at) for a in agents]
        out.append(
            VisitOut(
                id=v.id,
                day=v.day,
                start_time=v.start_time,
                duration_minutes=v.duration_minutes,
                status=v.status,
                state=visit_state(v.status, v.day, v.start_time, clocks, now),
                contract_id=v.contract_id,
                project_id=v.project_id,
                client_name=client.name,
                title=owner.title,
                address=_address(site) or _address(client),
                agents=[
                    VisitAgentOut(
                        agent_id=a.agent_id,
                        name=names[a.agent_id],
                        arrived_at=a.arrived_at,
                        left_at=a.left_at,
                        corrected=a.corrected,
                    )
                    for a in agents
                ],
                office_note=v.office_note,
                agent_note=v.agent_note,
                edited=v.edited,
                worked_minutes=sum(worked_minutes(a.arrived_at, a.left_at) for a in agents),
            )
        )
    return out


def visit_out(db: Session, visit: CrmVisit) -> VisitOut:
    return visits_out(db, [visit], _now())[0]


def add_visit(
    db: Session,
    *,
    contract: CrmContract | None = None,
    project: CrmProject | None = None,
    data: VisitIn,
) -> CrmVisit:
    """A visit added by hand to a contract or a date of a project (exactly one of the two)."""
    owner = contract or project
    assert owner is not None and (contract is None) != (project is None)
    check_agents(db, owner.org_id, data.agent_ids)
    visit = CrmVisit(
        id=uuid.uuid4(),
        org_id=owner.org_id,
        contract_id=contract.id if contract else None,
        project_id=project.id if project else None,
        day=data.day,
        start_time=data.start_time,
        duration_minutes=data.duration_minutes,
        office_note=data.office_note,
    )
    db.add(visit)
    for agent_id in data.agent_ids:
        db.add(CrmVisitAgent(org_id=owner.org_id, visit_id=visit.id, agent_id=agent_id))
    db.flush()
    return visit


def add_contract_visit(db: Session, user: User, contract_id: uuid.UUID, data: VisitIn) -> VisitOut:
    contract = get_contract(db, contract_id)
    visit = add_visit(db, contract=contract, data=data)
    db.add(
        AuditLog(
            org_id=contract.org_id,
            user_id=user.id,
            action="visit_added",
            entity="crm_contract",
            entity_id=contract.id,
            meta={"number": contract.number, "day": data.day.isoformat()},
        )
    )
    db.commit()
    return visit_out(db, visit)


# ---------- the planning -------------------------------------------------------------------


def get_visit(db: Session, visit_id: uuid.UUID) -> CrmVisit:
    visit = db.get(CrmVisit, visit_id)  # the session is scoped
    if visit is None:
        raise ApiError(404, "not_found", VISIT_NOT_FOUND)
    return visit


def _links(db: Session, visit: CrmVisit) -> list[CrmVisitAgent]:
    return list(db.scalars(select(CrmVisitAgent).where(CrmVisitAgent.visit_id == visit.id)))


def _audit(db: Session, user: User, action: str, visit: CrmVisit) -> None:
    db.add(
        AuditLog(
            org_id=visit.org_id,
            user_id=user.id,
            action=action,
            entity="crm_visit",
            entity_id=visit.id,
            meta={"day": visit.day.isoformat()},
        )
    )


def _ordered(query: Select[CrmVisit]) -> Select[CrmVisit]:
    return query.order_by(CrmVisit.day, CrmVisit.start_time, CrmVisit.created_at)


def list_visits(
    db: Session,
    start: date,
    end: date,
    agent_id: uuid.UUID | None = None,
    contract_id: uuid.UUID | None = None,
) -> list[VisitOut]:
    """The visits of a few days (a week, a month at most), by day and hour; one agent's or one
    contract's when asked."""
    if end < start or (end - start).days >= MAX_RANGE_DAYS:
        raise ApiError(422, "bad_range", f"Choisissez au plus {MAX_RANGE_DAYS} jours.")
    query = select(CrmVisit).where(CrmVisit.day >= start, CrmVisit.day <= end)
    if contract_id is not None:
        query = query.where(CrmVisit.contract_id == contract_id)
    if agent_id is not None:
        query = query.where(
            exists(
                select(CrmVisitAgent.id).where(
                    CrmVisitAgent.visit_id == CrmVisit.id, CrmVisitAgent.agent_id == agent_id
                )
            )
        )
    return visits_out(db, db.scalars(_ordered(query)).all(), _now())


def today_out(db: Session, now: datetime | None = None) -> TodayOut:
    """« Aujourd'hui »: the day's visits and where they stand."""
    now = now or _now()
    day = now.astimezone(PARIS).date()
    visits = visits_out(
        db, db.scalars(_ordered(select(CrmVisit).where(CrmVisit.day == day))).all(), now
    )
    live = [v for v in visits if v.state != "cancelled"]
    return TodayOut(
        day=day,
        visits=visits,
        count=len(live),
        done=sum(v.state == "done" for v in live),
        in_progress=sum(v.state == "in_progress" for v in live),
        late=sum(v.state == "late" for v in live),
    )


def _quantity(value: Decimal) -> str:
    return format(value.normalize(), "f")


def usages_out(db: Session, visit: CrmVisit) -> list[UsageOut]:
    rows = db.execute(
        select(CrmUsage, CrmProduct, CrmAgent.name)
        .join(CrmProduct, CrmProduct.id == CrmUsage.product_id)
        .outerjoin(CrmAgent, CrmAgent.id == CrmUsage.agent_id)
        .where(CrmUsage.visit_id == visit.id)
        .order_by(CrmUsage.created_at)
    ).all()
    return [
        UsageOut(
            id=u.id,
            product_id=p.id,
            product_name=p.name,
            unit=p.unit,
            quantity=_quantity(u.quantity),
            agent_name=name,
        )
        for u, p, name in rows
    ]


def visit_detail(db: Session, visit_id: uuid.UUID) -> VisitDetailOut:
    visit = get_visit(db, visit_id)
    return VisitDetailOut(**visit_out(db, visit).model_dump(), usages=usages_out(db, visit))


def move_visit(db: Session, user: User, visit_id: uuid.UUID, data: VisitIn) -> VisitDetailOut:
    """The office moves a visit or changes its agents: the rhythm leaves it as it is from now
    on. An agent who already clocked stays on it (the hours are real)."""
    visit = get_visit(db, visit_id)
    check_agents(db, visit.org_id, data.agent_ids)
    links = _links(db, visit)
    wanted = set(data.agent_ids)
    kept = {link.agent_id for link in links if link.agent_id in wanted or link.arrived_at}
    if len(kept | wanted) > MAX_AGENTS:
        raise ApiError(422, "too_many_agents", f"{MAX_AGENTS} agents au plus.")
    for link in links:
        if link.agent_id not in kept:
            db.delete(link)
    for agent_id in data.agent_ids:
        if agent_id not in kept:
            db.add(CrmVisitAgent(org_id=visit.org_id, visit_id=visit.id, agent_id=agent_id))
    visit.day = data.day
    visit.start_time = data.start_time
    visit.duration_minutes = data.duration_minutes
    visit.office_note = data.office_note
    visit.edited = True
    _audit(db, user, "visit_moved", visit)
    db.commit()
    return visit_detail(db, visit.id)


def set_status(db: Session, user: User, visit_id: uuid.UUID, status: str) -> VisitDetailOut:
    """« Annuler », « Rétablir » (back to planned), « Marquer fait »."""
    visit = get_visit(db, visit_id)
    visit.status = status
    visit.closed_by_work = False
    _audit(db, user, f"visit_{status}", visit)
    db.commit()
    return visit_detail(db, visit.id)


def close_if_done(visit: CrmVisit, links: Sequence[CrmVisitAgent]) -> None:
    """Everyone on the visit came and left: it is done."""
    if visit.status == "planned" and links and all(l.arrived_at and l.left_at for l in links):
        visit.status = "done"


def project_started(db: Session, visit: CrmVisit) -> None:
    """The first clock on a work's date: the work is under way."""
    if visit.project_id is None:
        return
    project = db.get(CrmProject, visit.project_id)
    if project is not None and project.status == "planned":
        project.status = "in_progress"


def correct_clock(
    db: Session, user: User, visit_id: uuid.UUID, agent_id: uuid.UUID, data: ClockIn
) -> VisitDetailOut:
    visit = get_visit(db, visit_id)
    links = _links(db, visit)
    link = next((l for l in links if l.agent_id == agent_id), None)
    if link is None:
        raise ApiError(404, "not_found", "Cet agent n'est pas sur ce passage.")
    link.arrived_at = data.arrived_at
    link.left_at = data.left_at
    link.corrected = True
    if data.arrived_at is not None:
        project_started(db, visit)
    close_if_done(visit, links)
    _audit(db, user, "visit_clock", visit)
    db.commit()
    return visit_detail(db, visit.id)


def check_product(db: Session, org_id: uuid.UUID, product_id: uuid.UUID) -> CrmProduct:
    product = db.get(CrmProduct, product_id)
    if product is None or product.org_id != org_id or product.archived_at is not None:
        raise ApiError(422, "unknown_product", UNKNOWN_PRODUCT)
    return product


def add_usage(
    db: Session, visit: CrmVisit, data: UsageIn, agent_id: uuid.UUID | None = None
) -> CrmUsage:
    """A product line on a visit (by the office, or by an agent from the phone). Never a machine:
    it comes back, and its cost would land in the margin."""
    if check_product(db, visit.org_id, data.product_id).kind == "equipment":
        raise ApiError(422, "equipment", "Un matériel ne se consomme pas : il part et revient.")
    count = db.scalar(select(func.count(CrmUsage.id)).where(CrmUsage.visit_id == visit.id)) or 0
    if count >= MAX_USAGES:
        raise ApiError(422, "usages_full", f"{MAX_USAGES} lignes au plus.")
    usage = CrmUsage(
        org_id=visit.org_id,
        visit_id=visit.id,
        product_id=data.product_id,
        quantity=data.quantity,
        agent_id=agent_id,
    )
    db.add(usage)
    db.flush()
    return usage


def add_office_usage(db: Session, user: User, visit_id: uuid.UUID, data: UsageIn) -> UsageOut:
    visit = get_visit(db, visit_id)
    usage = add_usage(db, visit, data)
    _audit(db, user, "visit_usage", visit)
    db.commit()
    return next(u for u in usages_out(db, visit) if u.id == usage.id)


def remove_usage(db: Session, user: User, visit_id: uuid.UUID, usage_id: uuid.UUID) -> None:
    visit = get_visit(db, visit_id)
    usage = db.get(CrmUsage, usage_id)
    if usage is None or usage.visit_id != visit.id:
        raise ApiError(404, "not_found", "Ligne introuvable.")
    db.delete(usage)
    _audit(db, user, "visit_usage_removed", visit)
    db.commit()
