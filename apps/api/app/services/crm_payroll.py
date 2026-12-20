"""The hours for the payroll (lot 3, ADR-060): each person's month from the clocks, with the
night, Sunday and public-holiday minutes as « dont », the clocks to correct, in Excel for the
accountant. The month is the Paris day of the arrival. No pay amount, no bonus in euros."""

import io
import uuid
from collections import defaultdict
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal

from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CrmAgent, CrmClient, CrmContract, CrmProject, CrmVisit, CrmVisitAgent
from app.domain.crm_payroll import split_minutes
from app.schemas.crm_stats import PayrollAgentOut, PayrollLineOut, PayrollOut
from app.services.documents import PARIS


def _labour(db: Session, org_id: uuid.UUID) -> int | None:
    from app.services import pricing  # pricing reads the DCE: imported when used

    return pricing.labour_cost(db, org_id)


def _month_bounds(month: str) -> tuple[date, date]:
    year, number = (int(part) for part in month.split("-"))
    first = date(year, number, 1)
    after = date(year + 1, 1, 1) if number == 12 else date(year, number + 1, 1)
    return first, after


def _cost(minutes: int, rate: int | None) -> int | None:
    if rate is None:
        return None
    return int((Decimal(minutes) * rate / 60).quantize(Decimal(1), ROUND_HALF_UP))


def build(db: Session, org_id: uuid.UUID, month: str) -> PayrollOut:
    first, after = _month_bounds(month)
    rows = db.execute(
        select(CrmVisitAgent, CrmAgent, CrmVisit)
        .join(CrmAgent, CrmAgent.id == CrmVisitAgent.agent_id)
        .join(CrmVisit, CrmVisit.id == CrmVisitAgent.visit_id)
        .where(
            CrmVisitAgent.org_id == org_id,
            CrmVisitAgent.arrived_at >= datetime.combine(first, time(0), PARIS),
            CrmVisitAgent.arrived_at < datetime.combine(after, time(0), PARIS),
        )
    ).all()
    names = _where(db, org_id, [visit for _, _, visit in rows])
    labour = _labour(db, org_id)
    agents: dict[uuid.UUID, CrmAgent] = {}
    lines: dict[uuid.UUID, list[PayrollLineOut]] = defaultdict(list)
    totals: dict[uuid.UUID, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    days: dict[uuid.UUID, set[date]] = defaultdict(set)
    for clock, agent, visit in rows:
        arrived = clock.arrived_at
        assert arrived is not None
        agents[agent.id] = agent
        day = arrived.astimezone(PARIS).date()
        to_fix = clock.left_at is None
        minutes = 0
        if not to_fix:
            assert clock.left_at is not None
            split = split_minutes(arrived, clock.left_at)
            minutes = split.total
            for i, value in enumerate((split.total, split.night, split.sunday, split.holiday)):
                totals[agent.id][i] += value
            if minutes:
                days[agent.id].add(day)
        client_name, title = names.get(visit.id, ("", ""))
        lines[agent.id].append(
            PayrollLineOut(
                visit_id=visit.id,
                day=day,
                client_name=client_name,
                title=title,
                arrived_at=arrived,
                left_at=clock.left_at,
                minutes=minutes,
                corrected=clock.corrected,
                to_fix=to_fix,
            )
        )
    out = []
    for agent_id, agent in agents.items():
        total, night, sunday, holiday = totals[agent_id]
        rate = agent.hourly_cost_cents if agent.hourly_cost_cents is not None else labour
        mine = sorted(lines[agent_id], key=lambda line: line.arrived_at)
        out.append(
            PayrollAgentOut(
                agent_id=agent_id,
                name=agent.name,
                minutes=total,
                night_minutes=night,
                sunday_minutes=sunday,
                holiday_minutes=holiday,
                days=len(days[agent_id]),
                cost_cents=_cost(total, rate),
                to_fix=sum(1 for line in mine if line.to_fix),
                lines=mine,
            )
        )
    out.sort(key=lambda a: a.name.casefold())
    return PayrollOut(month=month, agents=out)


def _where(
    db: Session, org_id: uuid.UUID, visits: list[CrmVisit]
) -> dict[uuid.UUID, tuple[str, str]]:
    """The client's name and the contract's or project's title of each visit."""
    contract_ids = {v.contract_id for v in visits if v.contract_id}
    project_ids = {v.project_id for v in visits if v.project_id}
    contracts = {
        k.id: k
        for k in db.scalars(
            select(CrmContract).where(
                CrmContract.org_id == org_id, CrmContract.id.in_(contract_ids)
            )
        )
    }
    projects = {
        p.id: p
        for p in db.scalars(
            select(CrmProject).where(CrmProject.org_id == org_id, CrmProject.id.in_(project_ids))
        )
    }
    client_ids = {k.client_id for k in contracts.values()} | {
        p.client_id for p in projects.values()
    }
    clients = {
        c.id: c.name
        for c in db.scalars(
            select(CrmClient).where(CrmClient.org_id == org_id, CrmClient.id.in_(client_ids))
        )
    }
    out: dict[uuid.UUID, tuple[str, str]] = {}
    for v in visits:
        source: CrmContract | CrmProject | None = (
            contracts.get(v.contract_id)
            if v.contract_id
            else projects.get(v.project_id) if v.project_id else None
        )
        if source is not None:
            out[v.id] = (clients.get(source.client_id, ""), source.title)
    return out


def _hours(minutes: int) -> float:
    return round(minutes / 60, 2)


def _clock(value: datetime | None) -> str:
    return value.astimezone(PARIS).strftime("%H:%M") if value else ""


def xlsx(payroll: PayrollOut) -> bytes:
    book = Workbook()
    totals = book.active
    assert totals is not None
    totals.title = "Totaux"
    totals.append(
        ["Agent", "Heures", "dont nuit", "dont dimanche", "dont fériés", "Jours", "À corriger"]
    )
    detail = book.create_sheet("Détail")
    detail.append(
        [
            "Agent",
            "Jour",
            "Client",
            "Passage",
            "Arrivée",
            "Départ",
            "Heures",
            "Corrigé",
            "À corriger",
        ]
    )
    for agent in payroll.agents:
        totals.append(
            [
                agent.name,
                _hours(agent.minutes),
                _hours(agent.night_minutes),
                _hours(agent.sunday_minutes),
                _hours(agent.holiday_minutes),
                agent.days,
                agent.to_fix,
            ]
        )
        for line in agent.lines:
            detail.append(
                [
                    agent.name,
                    line.day,
                    line.client_name,
                    line.title,
                    _clock(line.arrived_at),
                    _clock(line.left_at),
                    _hours(line.minutes),
                    "Oui" if line.corrected else "",
                    "Oui" if line.to_fix else "",
                ]
            )
    for row in detail.iter_rows(min_row=2, min_col=2, max_col=2):
        for cell in row:
            cell.number_format = "DD/MM/YYYY"
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()
