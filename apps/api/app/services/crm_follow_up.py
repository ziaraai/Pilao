"""Hours and real margin (ADR-059): what a contract or a work really cost — the clocked hours at
each agent's hourly cost (else the company's loaded labour cost) plus the products used — set
against what it brings. A missing cost gives « coûts à compléter », never a guessed figure."""

import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Bid, CrmAgent, CrmProduct, CrmUsage, CrmVisit, CrmVisitAgent, Quote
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


class Costs:
    """Minutes and cost of a set of visits."""

    def __init__(self, db: Session, visits: Sequence[CrmVisit], labour: int | None) -> None:
        ids = [v.id for v in visits]
        self.minutes = 0
        self.missing = False
        cost = Decimal(0)
        if ids:
            clocks = db.execute(
                select(CrmVisitAgent, CrmAgent.hourly_cost_cents)
                .join(CrmAgent, CrmAgent.id == CrmVisitAgent.agent_id)
                .where(CrmVisitAgent.visit_id.in_(ids))
            ).all()
            for clock, own in clocks:
                minutes = worked_minutes(clock.arrived_at, clock.left_at)
                if not minutes:
                    continue
                self.minutes += minutes
                rate = own if own is not None else labour
                if rate is None:
                    self.missing = True
                else:
                    cost += Decimal(minutes) * rate / 60
            for quantity, unit_cost in db.execute(
                select(CrmUsage.quantity, CrmProduct.cost_cents)
                .join(CrmProduct, CrmProduct.id == CrmUsage.product_id)
                .where(CrmUsage.visit_id.in_(ids))
            ):
                cost += quantity * unit_cost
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

    period = Costs(db, visits(start, yesterday), labour)
    month = Costs(db, visits(today.replace(day=1), today), labour)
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
    project = crm_projects.get_project(db, project_id)
    visits = db.scalars(select(CrmVisit).where(CrmVisit.project_id == project.id)).all()
    labour = _labour(db, project.org_id)
    costs = Costs(db, visits, labour)
    quote = db.get(Quote, project.quote_id) if project.quote_id else None
    sold = _sold_minutes(quote.added_lines) if quote is not None else None
    amount = crm_quotes.quote_total(db, quote) if quote is not None else None
    planned = None
    if quote is not None:  # a quote with a price file has no typed costs, like its margin
        bid = db.get(Bid, quote.bid_id) if quote.bid_id else None
        if bid is None or quotes._sheet(db, bid) is None:
            planned = planned_cost_cents(quote.added_lines, labour)
    purchases = project_purchases(db, [project.id]).get(project.id, 0)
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
