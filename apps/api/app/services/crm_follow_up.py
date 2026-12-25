"""Hours and real margin (ADR-059): what a contract or a work really cost — the clocked hours at
each agent's hourly cost (else the company's loaded labour cost) plus the products used — set
against what it brings. A missing cost gives « coûts à compléter », never a guessed figure."""

import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.lookup import by_id
from app.db.models import (
    Bid,
    CrmAgent,
    CrmProduct,
    CrmProject,
    CrmUsage,
    CrmVisit,
    CrmVisitAgent,
    Quote,
)
from app.domain.crm import budget_bp, planned_cost_cents
from app.domain.crm_schedule import (
    margin_bp,
    period_revenue_cents,
    worked_minutes,
)
from app.schemas.crm_execution import ContractFollowUpOut, ProjectFiguresOut
from app.services import crm_projects, crm_quotes, crm_visits, quotes
from app.services.crm_orders import project_purchases
from app.services.documents import PARIS

YEAR = 365


def _today() -> date:
    return datetime.now(UTC).astimezone(PARIS).date()


def _cents(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


class Spent:
    """What some visits took, read in one go (ADR-089): the hours clocked, with each agent's own
    cost, and the products used."""

    def __init__(self, db: Session, visits: Sequence[CrmVisit]) -> None:
        self.hours: dict[uuid.UUID, list[tuple[int, int | None]]] = defaultdict(list)
        self.used: dict[uuid.UUID, list[Decimal]] = defaultdict(list)
        ids = [v.id for v in visits]
        if not ids:
            return
        for visit_id, arrived, left, own in db.execute(
            select(
                CrmVisitAgent.visit_id,
                CrmVisitAgent.arrived_at,
                CrmVisitAgent.left_at,
                CrmAgent.hourly_cost_cents,
            )
            .join(CrmAgent, CrmAgent.id == CrmVisitAgent.agent_id)
            .where(CrmVisitAgent.visit_id.in_(ids))
        ):
            minutes = worked_minutes(arrived, left)
            if minutes:
                self.hours[visit_id].append((minutes, own))
        for visit_id, quantity, unit_cost in db.execute(
            select(CrmUsage.visit_id, CrmUsage.quantity, CrmProduct.cost_cents)
            .join(CrmProduct, CrmProduct.id == CrmUsage.product_id)
            .where(CrmUsage.visit_id.in_(ids))
        ):
            self.used[visit_id].append(quantity * unit_cost)


class Costs:
    """Minutes and cost of a set of visits, among those read."""

    def __init__(self, spent: Spent, visits: Sequence[CrmVisit], labour: int | None) -> None:
        self.minutes = 0
        self.missing = False
        cost = Decimal(0)
        for visit in visits:
            for minutes, own in spent.hours.get(visit.id, ()):
                self.minutes += minutes
                rate = own if own is not None else labour
                if rate is None:
                    self.missing = True
                else:
                    cost += Decimal(minutes) * rate / 60
            cost += sum(spent.used.get(visit.id, ()), Decimal(0))
        self.cost = None if self.missing else _cents(cost)


def with_purchases(costs: Costs, purchases_cents: int) -> int | None:
    """Lot 4: a work's cost is its visits' cost plus what was delivered on it, only when the
    visits' cost is known."""
    return None if costs.cost is None else costs.cost + purchases_cents


def _labour(db: Session, org_id: uuid.UUID) -> int | None:
    from app.services import pricing  # pricing reads the DCE: imported when used

    return pricing.labour_cost(db, org_id)


def contract_follow_up(db: Session, contract_id: uuid.UUID) -> ContractFollowUpOut:
    from app.services import pricing

    contract = crm_visits.get_contract(db, contract_id)
    today = _today()
    yesterday = today - timedelta(days=1)
    start = max(contract.starts_on, today - timedelta(days=YEAR))
    days = max(0, (yesterday - start).days + 1)
    labour = _labour(db, contract.org_id)

    def visits(first: date, last: date) -> Sequence[CrmVisit]:
        return db.scalars(
            select(CrmVisit).where(
                CrmVisit.contract_id == contract.id, CrmVisit.day >= first, CrmVisit.day <= last
            )
        ).all()

    of_period, of_month = visits(start, yesterday), visits(today.replace(day=1), today)
    spent = Spent(db, [*of_period, *of_month])
    period = Costs(spent, of_period, labour)
    month = Costs(spent, of_month, labour)
    revenue = period_revenue_cents(contract.annual_price_cents, days)
    planned = crm_visits.schedule_out(db, contract).planned_minutes_per_month

    quote_margin = None
    quote = db.get(Quote, contract.quote_id) if contract.quote_id else None
    if quote is not None:
        quote_margin = crm_quotes.quote_out(db, quote, labour, today).margin_bp
    bid_hours = None
    bid = db.get(Bid, contract.bid_id) if contract.bid_id else None
    if bid is not None:
        hours = pricing.bid_hours(db, bid)
        bid_hours = str(hours["heures_totales"]) if hours else None

    return ContractFollowUpOut(
        planned_minutes_per_month=planned,
        worked_minutes_month=month.minutes,
        worked_minutes_12m=period.minutes,
        period_start=start,
        period_days=days,
        revenue_cents=revenue,
        cost_cents=period.cost,
        margin_bp=(
            margin_bp(revenue, period.cost)
            if period.cost is not None and period.minutes > 0
            else None
        ),
        costs_missing=period.missing,
        quote_margin_bp=quote_margin,
        bid_hours=bid_hours,
    )


def _sold_minutes(lines: Sequence[Mapping[str, Any]]) -> int:
    hours = sum(
        (
            Decimal(str(line.get("quantity") or "0"))
            for line in lines
            if line.get("unit") == "heure" and not line.get("option")
        ),
        Decimal(0),
    )
    return _cents(hours * 60)


def project_figures(db: Session, project_id: uuid.UUID) -> ProjectFiguresOut:
    return figures_of(db, [crm_projects.get_project(db, project_id)])[project_id]


def figures_of(db: Session, projects: Sequence[CrmProject]) -> dict[uuid.UUID, ProjectFiguresOut]:
    """The figures of some works, what they lean on being read in one go."""
    if not projects:
        return {}
    ids = [p.id for p in projects]
    visits: dict[uuid.UUID, list[CrmVisit]] = defaultdict(list)
    for visit in db.scalars(select(CrmVisit).where(CrmVisit.project_id.in_(ids))):
        assert visit.project_id is not None
        visits[visit.project_id].append(visit)
    spent = Spent(db, [v for of_one in visits.values() for v in of_one])
    sold = by_id(db, Quote, [p.quote_id for p in projects])
    bids = by_id(db, Bid, [q.bid_id for q in sold.values()])
    sheets = quotes.sheets_of(db, list(bids.values()))
    totals = crm_quotes.totals_of(db, list(sold.values()))
    purchases = project_purchases(db, ids)
    labour = _labour(db, projects[0].org_id)
    return {
        p.id: _figures(
            Costs(spent, visits.get(p.id, []), labour),
            sold.get(p.quote_id) if p.quote_id else None,
            totals,
            sheets,
            purchases.get(p.id, 0),
            labour,
        )
        for p in projects
    }


def _figures(
    costs: Costs,
    quote: Quote | None,
    totals: Mapping[uuid.UUID, int | None],
    sheets: Mapping[uuid.UUID, quotes.PricedSheet],
    purchases: int,
    labour: int | None,
) -> ProjectFiguresOut:
    sold = _sold_minutes(quote.added_lines) if quote is not None else None
    amount = totals[quote.id] if quote is not None else None
    planned = None
    # a quote with a price file has no typed costs, like its margin
    if quote is not None and (quote.bid_id is None or quote.bid_id not in sheets):
        planned = planned_cost_cents(quote.added_lines, labour)
    cost = with_purchases(costs, purchases)
    margin = budget = None
    if cost is not None and costs.minutes > 0:
        margin = margin_bp(amount, cost) if amount else None
        budget = budget_bp(cost, planned)
    return ProjectFiguresOut(
        sold_minutes=sold,
        worked_minutes=costs.minutes,
        cost_cents=cost,
        amount_ht_cents=amount,
        margin_bp=margin,
        costs_missing=costs.missing,
        planned_cost_cents=planned,
        budget_bp=budget,
        purchases_cents=purchases,
    )
