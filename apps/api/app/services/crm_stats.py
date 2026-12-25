"""The CRM's figures of a year (lot 3, ADR-060): the turnover (invoices and credit notes issued),
the real cost and margin (hours clocked, products used), what was collected, by month and by
source, the best clients, what each contract and project brings, the hours of each person, the
quotes decided and the recurring revenue. Read only; a missing cost is never guessed."""

import io
import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

from openpyxl import Workbook
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.lookup import by_id
from app.db.models import (
    CrmAgent,
    CrmClient,
    CrmContract,
    CrmInvoice,
    CrmInvoicePayment,
    CrmProject,
    CrmVisit,
    CrmVisitAgent,
    Quote,
)
from app.domain.crm import success_rate_bp, weighted_margin_bp
from app.domain.crm_schedule import (
    last_planned_day,
    margin_bp,
    period_revenue_cents,
    visit_state,
    worked_minutes,
)
from app.schemas.crm_stats import (
    AgentYearOut,
    ClientRevenueOut,
    ContractYearOut,
    FiguresOut,
    MonthOut,
    ProfitRowOut,
    QuoteYearOut,
    SourcesOut,
    StatsOut,
)
from app.services import crm_quotes
from app.services.crm_follow_up import Costs, Spent, with_purchases
from app.services.crm_orders import project_purchases
from app.services.documents import PARIS

TOP_CLIENTS = 10
MONTH_NAMES = (
    "Janvier",
    "Février",
    "Mars",
    "Avril",
    "Mai",
    "Juin",
    "Juillet",
    "Août",
    "Septembre",
    "Octobre",
    "Novembre",
    "Décembre",
)


def _labour(db: Session, org_id: uuid.UUID) -> int | None:
    from app.services import pricing  # pricing reads the DCE: imported when used

    return pricing.labour_cost(db, org_id)


def _source(invoice: CrmInvoice, kinds: dict[uuid.UUID, str]) -> str:
    """contracts, quotes (quotes and projects) or free; a credit note counts where the invoice
    it cancels counted."""
    kind = invoice.kind
    if kind == "credit":
        kind = kinds.get(invoice.credited_invoice_id or uuid.UUID(int=0), "free")
    if kind == "contract":
        return "contracts"
    if kind in ("quote", "project"):
        return "quotes"
    return "free"


def _margin(base: int, costs: Costs, cost: int | None = None) -> int | None:
    """On the visits' cost, or on ``cost`` when given (a work with its purchases)."""
    total = costs.cost if cost is None else cost
    if total is None or costs.minutes <= 0:
        return None
    return margin_bp(base, total)


def _contract_days(contract: CrmContract, first: date, last: date) -> int:
    start = max(contract.starts_on, first)
    end_day = last_planned_day(contract.ends_on, contract.tacit_renewal)
    end = min(last, end_day) if end_day else last
    return max(0, (end - start).days + 1)


def _running(contract: CrmContract, today: date) -> bool:
    end = last_planned_day(contract.ends_on, contract.tacit_renewal)
    return contract.status == "active" and (end is None or end >= today)


def build(db: Session, org_id: uuid.UUID, year: int, today: date) -> StatsOut:
    first, last = date(year, 1, 1), date(year, 12, 31)
    until = min(last, today)  # the year so far
    labour = _labour(db, org_id)

    invoices = db.scalars(
        select(CrmInvoice).where(
            CrmInvoice.org_id == org_id,
            CrmInvoice.status != "draft",
            CrmInvoice.issued_on.between(first, last),
        )
    ).all()
    credited_ids = [i.credited_invoice_id for i in invoices if i.credited_invoice_id]
    kinds = {
        i.id: i.kind for i in db.scalars(select(CrmInvoice).where(CrmInvoice.id.in_(credited_ids)))
    }
    clients = {c.id: c for c in db.scalars(select(CrmClient).where(CrmClient.org_id == org_id))}

    months = [
        MonthOut(month=m, contracts_cents=0, quotes_cents=0, free_cents=0) for m in range(1, 13)
    ]
    sources = {"contracts": 0, "quotes": 0, "free": 0}
    by_client: dict[uuid.UUID, int] = defaultdict(int)
    by_contract: dict[uuid.UUID, int] = defaultdict(int)
    by_project: dict[uuid.UUID, int] = defaultdict(int)
    for invoice in invoices:
        amount = invoice.total_ht_cents
        source = _source(invoice, kinds)
        sources[source] += amount
        month = months[(invoice.issued_on or first).month - 1]
        setattr(month, f"{source}_cents", getattr(month, f"{source}_cents") + amount)
        by_client[invoice.client_id] += amount
        if invoice.contract_id:
            by_contract[invoice.contract_id] += amount
        if invoice.project_id:
            by_project[invoice.project_id] += amount
    revenue = sum(sources.values())

    visits = db.scalars(
        select(CrmVisit).where(CrmVisit.org_id == org_id, CrmVisit.day.between(first, last))
    ).all()
    spent = Spent(db, visits)
    costs = Costs(spent, visits, labour)
    collected = db.scalar(
        select(func.coalesce(func.sum(CrmInvoicePayment.amount_cents), 0)).where(
            CrmInvoicePayment.org_id == org_id, CrmInvoicePayment.paid_on.between(first, last)
        )
    )

    top = sorted(
        (
            ClientRevenueOut(
                client_id=cid, name=clients[cid].name if cid in clients else "", revenue_ht_cents=v
            )
            for cid, v in by_client.items()
            if v
        ),
        key=lambda r: (-r.revenue_ht_cents, r.name.casefold()),
    )[:TOP_CLIENTS]

    return StatsOut(
        year=year,
        figures=FiguresOut(
            revenue_ht_cents=revenue,
            cost_cents=costs.cost,
            costs_missing=costs.missing,
            margin_bp=_margin(revenue, costs),
            collected_cents=int(collected or 0),
        ),
        months=months,
        sources=SourcesOut(
            contracts_cents=sources["contracts"],
            quotes_cents=sources["quotes"],
            free_cents=sources["free"],
        ),
        top_clients=top,
        profitability=_profitability(
            db, org_id, visits, spent, labour, clients, by_contract, by_project, first, until, today
        ),
        agents=_agents(db, org_id, year, labour),
        quotes=_quotes(db, org_id, year, labour, today),
        contracts=_contracts(db, org_id, first, until, today),
    )


def _profitability(
    db: Session,
    org_id: uuid.UUID,
    visits: Sequence[CrmVisit],
    spent: Spent,
    labour: int | None,
    clients: dict[uuid.UUID, CrmClient],
    by_contract: dict[uuid.UUID, int],
    by_project: dict[uuid.UUID, int],
    first: date,
    until: date,
    today: date,
) -> list[ProfitRowOut]:
    rows: list[ProfitRowOut] = []
    of_contract: dict[uuid.UUID, list[CrmVisit]] = defaultdict(list)
    of_project: dict[uuid.UUID, list[CrmVisit]] = defaultdict(list)
    for v in visits:
        if v.contract_id:
            of_contract[v.contract_id].append(v)
        if v.project_id:
            of_project[v.project_id].append(v)

    contracts = db.scalars(
        select(CrmContract).where(
            CrmContract.org_id == org_id,
            or_(CrmContract.status == "active", CrmContract.id.in_(list(by_contract))),
        )
    ).all()
    for k in contracts:
        if k.starts_on > until and k.id not in by_contract:
            continue
        sold = period_revenue_cents(k.annual_price_cents, _contract_days(k, first, until))
        invoiced = by_contract.get(k.id, 0)
        costs = Costs(spent, of_contract.get(k.id, []), labour)
        client = clients.get(k.client_id)
        rows.append(
            ProfitRowOut(
                kind="contract",
                id=k.id,
                label=k.title,
                client_name=client.name if client else "",
                sold_cents=sold,
                invoiced_cents=invoiced,
                cost_cents=costs.cost,
                margin_bp=_margin(invoiced or sold, costs),
                href=f"/crm/contrats/{k.id}",
            )
        )

    project_ids = set(by_project) | set(of_project)
    purchases = project_purchases(db, list(project_ids))
    projects = by_id(db, CrmProject, project_ids).values()
    quotes = by_id(db, Quote, [p.quote_id for p in projects])
    totals = crm_quotes.totals_of(db, list(quotes.values()))
    for p in projects:
        sold_p = totals.get(p.quote_id) if p.quote_id else None
        invoiced = by_project.get(p.id, 0)
        costs = Costs(spent, of_project.get(p.id, []), labour)
        cost = with_purchases(costs, purchases.get(p.id, 0))
        client = clients.get(p.client_id)
        rows.append(
            ProfitRowOut(
                kind="project",
                id=p.id,
                label=p.title,
                client_name=client.name if client else "",
                sold_cents=sold_p,
                invoiced_cents=invoiced,
                cost_cents=cost,
                margin_bp=_margin(invoiced or sold_p or 0, costs, cost),
                href=f"/crm/chantiers/{p.id}",
            )
        )
    rows.sort(key=lambda r: (-(r.invoiced_cents or r.sold_cents or 0), r.label.casefold()))
    return rows


def _agents(db: Session, org_id: uuid.UUID, year: int, labour: int | None) -> list[AgentYearOut]:
    clocks = db.execute(
        select(CrmVisitAgent, CrmAgent)
        .join(CrmAgent, CrmAgent.id == CrmVisitAgent.agent_id)
        .where(CrmVisitAgent.org_id == org_id, CrmVisitAgent.arrived_at.is_not(None))
    ).all()
    minutes: dict[uuid.UUID, int] = defaultdict(int)
    days: dict[uuid.UUID, set[date]] = defaultdict(set)
    agents: dict[uuid.UUID, CrmAgent] = {}
    for clock, agent in clocks:
        assert clock.arrived_at is not None
        day = clock.arrived_at.astimezone(PARIS).date()
        if day.year != year:
            continue
        worked = worked_minutes(clock.arrived_at, clock.left_at)
        if not worked:
            continue
        agents[agent.id] = agent
        minutes[agent.id] += worked
        days[agent.id].add(day)
    out = []
    for agent_id, agent in agents.items():
        rate = agent.hourly_cost_cents if agent.hourly_cost_cents is not None else labour
        cost = (
            None
            if rate is None
            else int((Decimal(minutes[agent_id]) * rate / 60).quantize(Decimal(1), ROUND_HALF_UP))
        )
        out.append(
            AgentYearOut(
                agent_id=agent_id,
                name=agent.name,
                minutes=minutes[agent_id],
                days=len(days[agent_id]),
                cost_cents=cost,
            )
        )
    out.sort(key=lambda a: (-a.minutes, a.name.casefold()))
    return out


def _quotes(
    db: Session, org_id: uuid.UUID, year: int, labour: int | None, today: date
) -> QuoteYearOut:
    decided = [
        q
        for q in db.scalars(
            select(Quote).where(
                Quote.org_id == org_id,
                Quote.decided_at.is_not(None),
                Quote.stage.in_(("accepted", "lost")),
            )
        )
        if q.decided_at is not None and q.decided_at.astimezone(PARIS).year == year
    ]
    won = [q for q in decided if q.stage == "accepted"]
    lost = [q for q in decided if q.stage == "lost"]
    waits = [
        (q.decided_at - q.sent_at).days
        for q in decided
        if q.sent_at is not None and q.decided_at is not None
    ]
    average_days = (
        int((Decimal(sum(waits)) / len(waits)).quantize(Decimal(1), ROUND_HALF_UP))
        if waits
        else None
    )
    totals = crm_quotes.totals_of(db, decided)
    known = crm_quotes.around(db, won)
    won_pairs = [
        (crm_quotes.quote_out(db, q, labour, today, known).margin_bp, totals[q.id]) for q in won
    ]
    return QuoteYearOut(
        success_rate_bp=success_rate_bp(len(won), len(lost)),
        average_decision_days=average_days,
        won_ht_cents=sum(total or 0 for _, total in won_pairs),
        lost_ht_cents=sum(totals[q.id] or 0 for q in lost),
        average_margin_bp=weighted_margin_bp(won_pairs),
    )


def _contracts(
    db: Session, org_id: uuid.UUID, first: date, until: date, today: date
) -> ContractYearOut:
    running = [
        k
        for k in db.scalars(select(CrmContract).where(CrmContract.org_id == org_id))
        if _running(k, today)
    ]
    yearly = sum(k.annual_price_cents for k in running)
    visits = db.scalars(
        select(CrmVisit).where(
            CrmVisit.org_id == org_id,
            CrmVisit.contract_id.is_not(None),
            CrmVisit.status != "cancelled",
            CrmVisit.day.between(first, until),
        )
    ).all()
    clocks: dict[uuid.UUID, list[tuple[datetime | None, datetime | None]]] = defaultdict(list)
    if visits:
        for a in db.scalars(
            select(CrmVisitAgent).where(CrmVisitAgent.visit_id.in_([v.id for v in visits]))
        ):
            clocks[a.visit_id].append((a.arrived_at, a.left_at))
    now = datetime.now(UTC)
    done = sum(
        1
        for v in visits
        if visit_state(v.status, v.day, v.start_time, clocks.get(v.id, []), now) == "done"
    )
    return ContractYearOut(
        recurring_yearly_cents=yearly,
        recurring_monthly_cents=int((Decimal(yearly) / 12).quantize(Decimal(1), ROUND_HALF_UP)),
        visits_done=done,
        visits_planned=len(visits),
    )


# ---------- Excel -----------------------------------------------------------------------------


def _euros(cents: int | None) -> float | None:
    return None if cents is None else round(cents / 100, 2)


def _rate(bp: int | None) -> float | None:
    return None if bp is None else bp / 10_000


def xlsx(stats: StatsOut) -> bytes:
    """Six sheets, in euros: « Synthèse », « Mois », « Clients », « Rentabilité », « Heures »,
    « Devis »."""
    book = Workbook()
    summary = book.active
    assert summary is not None
    summary.title = "Synthèse"
    f, k = stats.figures, stats.contracts
    for row in (
        ("Année", stats.year),
        ("Chiffre d'affaires HT", _euros(f.revenue_ht_cents)),
        ("Coût réel", _euros(f.cost_cents)),
        ("Marge réelle", _rate(f.margin_bp)),
        ("Encaissé", _euros(f.collected_cents)),
        ("Contrats en cours (par an)", _euros(k.recurring_yearly_cents)),
        ("Contrats en cours (par mois)", _euros(k.recurring_monthly_cents)),
        ("Passages faits", k.visits_done),
        ("Passages prévus", k.visits_planned),
    ):
        summary.append(list(row))
    summary["B4"].number_format = "0.0%"

    months = book.create_sheet("Mois")
    months.append(["Mois", "Contrats", "Devis et chantiers", "Factures libres", "Total"])
    for m in stats.months:
        total = m.contracts_cents + m.quotes_cents + m.free_cents
        months.append(
            [
                MONTH_NAMES[m.month - 1],
                _euros(m.contracts_cents),
                _euros(m.quotes_cents),
                _euros(m.free_cents),
                _euros(total),
            ]
        )

    clients = book.create_sheet("Clients")
    clients.append(["Client", "Chiffre d'affaires HT"])
    for c in stats.top_clients:
        clients.append([c.name, _euros(c.revenue_ht_cents)])

    profit = book.create_sheet("Rentabilité")
    profit.append(["Type", "Libellé", "Client", "Vendu HT", "Facturé HT", "Coût", "Marge"])
    for r in stats.profitability:
        profit.append(
            [
                "Contrat" if r.kind == "contract" else "Chantier",
                r.label,
                r.client_name,
                _euros(r.sold_cents),
                _euros(r.invoiced_cents),
                _euros(r.cost_cents),
                _rate(r.margin_bp),
            ]
        )
    for cell in profit["G"][1:]:
        cell.number_format = "0.0%"

    hours = book.create_sheet("Heures")
    hours.append(["Personne", "Heures", "Jours", "Coût"])
    for a in stats.agents:
        hours.append([a.name, round(a.minutes / 60, 2), a.days, _euros(a.cost_cents)])

    quotes = book.create_sheet("Devis")
    q = stats.quotes
    for row2 in (
        ("Taux de réussite", _rate(q.success_rate_bp)),
        ("Délai moyen de décision (jours)", q.average_decision_days),
        ("Gagnés HT", _euros(q.won_ht_cents)),
        ("Perdus HT", _euros(q.lost_ht_cents)),
        ("Marge moyenne", _rate(q.average_margin_bp)),
    ):
        quotes.append(list(row2))
    quotes["B1"].number_format = "0.0%"
    quotes["B5"].number_format = "0.0%"

    for sheet in book.worksheets:
        for letter in "ABCDEFG":
            sheet.column_dimensions[letter].width = 22
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
