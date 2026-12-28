"""The CRM's dashboard (ADR-058, ADR-060): the figures, then what needs doing, each line
leading to the screen where to act, then the works under way and their budget."""

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Literal

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.db.lookup import by_id
from app.db.models import (
    Bid,
    CrmClient,
    CrmContract,
    CrmInvoice,
    CrmInvoiceReminder,
    CrmOrder,
    CrmProduct,
    CrmProject,
    CrmSupplier,
    CrmVisit,
    CrmVisitAgent,
    Organization,
    Quote,
    QuoteLink,
    QuoteQuestion,
)
from app.domain.crm_billing import reminder_due
from app.modules import has_module
from app.schemas.crm import (
    CrmDashboardOut,
    CrmQuoteOut,
    DashboardCardsOut,
    ProjectProgressOut,
    TodoOut,
)
from app.schemas.crm_execution import VisitOut
from app.services import (
    crm_contracts,
    crm_follow_up,
    crm_invoice_sources,
    crm_invoices,
    crm_picks,
    crm_quotes,
    crm_stock,
    crm_visits,
)
from app.services.crm_orders import OPEN
from app.services.documents import PARIS
from app.services.requests import offers


def _day(value: date) -> str:
    return f"{value:%d/%m}"


def _quote_title(q: CrmQuoteOut) -> str:
    return " — ".join(x for x in (f"Devis {q.number}", q.client_name or q.title) if x)


def _clients_answers(db: Session, items: Sequence[CrmQuoteOut]) -> list[TodoOut]:
    """What the clients did from the link of their quote (ADR-093): signed or refused, until its
    page is opened; asked, until « J'ai répondu »."""
    by_quote = {q.id: q for q in items}
    out: list[TodoOut] = []
    for asked in db.scalars(
        select(QuoteQuestion)
        .where(QuoteQuestion.answered_at.is_(None))
        .order_by(QuoteQuestion.created_at)
    ):
        q = by_quote.get(asked.quote_id)
        if q is not None and not any(t.id == q.id for t in out):  # one line for each quote
            out.append(
                TodoOut(
                    kind="quote_question",
                    id=q.id,
                    title=_quote_title(q),
                    detail=f"« {asked.text[:120]}{'…' if len(asked.text) > 120 else ''} »",
                    href=f"/crm/devis/{q.id}",
                )
            )
    answers = select(QuoteLink).where(
        QuoteLink.answered_at.is_not(None), QuoteLink.seen_at.is_(None)
    )
    for link in db.scalars(answers.order_by(QuoteLink.answered_at.desc())):
        q = by_quote.get(link.quote_id)
        if q is None or link.answered_at is None:
            continue
        day = _day(link.answered_at.astimezone(PARIS).date())
        signed = link.answer == "accepted"
        out.append(
            TodoOut(
                kind="quote_accepted" if signed else "quote_refused",
                id=q.id,
                title=_quote_title(q),
                detail=(
                    f"Signé en ligne par {link.signer_name} le {day}"
                    if signed
                    else f"Refusé par le client le {day}"
                ),
                href=f"/crm/devis/{q.id}",
            )
        )
    return out


def _requests(db: Session, org: Organization) -> list[TodoOut]:
    """The requests waiting for an answer (ADR-095), the most pressing first."""
    if not has_module(org, "demandes"):
        return []
    return [
        TodoOut(
            kind="client_request",
            id=item.id,
            title=f"Une demande : {item.title}",
            detail=(
                f"{item.city} · à répondre avant le"
                f" {item.answer_by.astimezone(PARIS):%d/%m à %H h %M}"
            ),
            href=f"/crm/demandes/{item.id}",
        )
        for item in offers.waiting(db)
    ]


def _visits_to_handle(db: Session, today: date, now: datetime) -> list[TodoOut]:
    """Lot 2: the visits of the last 7 days still planned, then those of the next 7 days with
    nobody on them; each leads to the visit in the planning."""
    nobody = ~exists().where(CrmVisitAgent.visit_id == CrmVisit.id)
    missed = db.scalars(
        select(CrmVisit)
        .where(
            CrmVisit.status == "planned",
            CrmVisit.day >= today - timedelta(days=7),
            CrmVisit.day < today,
        )
        .order_by(CrmVisit.day, CrmVisit.start_time)
    ).all()
    alone = db.scalars(
        select(CrmVisit)
        .where(
            CrmVisit.status == "planned",
            CrmVisit.day >= today,
            CrmVisit.day <= today + timedelta(days=7),
            nobody,
        )
        .order_by(CrmVisit.day, CrmVisit.start_time)
    ).all()
    rows: list[TodoOut] = []
    for v in crm_visits.visits_out(db, missed, now):
        rows.append(_visit_row("visit_not_clocked", v, "non pointé"))
    for v in crm_visits.visits_out(db, alone, now):
        rows.append(_visit_row("visit_without_agent", v, "sans agent"))
    return rows


def _visit_row(
    kind: Literal["visit_not_clocked", "visit_without_agent"], v: VisitOut, what: str
) -> TodoOut:
    return TodoOut(
        kind=kind,
        id=v.id,
        title=f"{v.client_name} — {v.title}",
        detail=f"Passage du {_day(v.day)} à {v.start_time:%H:%M}, {what}",
        href=f"/crm/planning?passage={v.id}",
    )


def _money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    euros, rest = divmod(abs(cents), 100)
    return f"{sign}{euros:,}".replace(",", " ") + f",{rest:02d} €"


def _same_day_last_year(today: date) -> date:
    try:
        return today.replace(year=today.year - 1)
    except ValueError:  # the 29th of February
        return today.replace(year=today.year - 1, day=28)


def _revenue(db: Session, first: date, last: date) -> int:
    """HT issued between two days: invoices, credit notes deducted."""
    total = db.scalar(
        select(func.coalesce(func.sum(CrmInvoice.total_ht_cents), 0)).where(
            CrmInvoice.status != "draft",
            CrmInvoice.issued_on >= first,
            CrmInvoice.issued_on <= last,
        )
    )
    return int(total or 0)


def _invoices_to_handle(db: Session, today: date) -> list[TodoOut]:
    """Lot 3: the drafts the night prepared, then the invoices a reminder is due for."""
    clients = {c.id: c.name for c in db.scalars(select(CrmClient))}
    ready = db.scalars(
        select(CrmInvoice)
        .where(CrmInvoice.status == "draft", CrmInvoice.created_by.is_(None))
        .order_by(CrmInvoice.created_at)
    ).all()
    rows = [
        TodoOut(
            kind="invoice_ready",
            id=i.id,
            title=f"Facture prête à émettre — {clients.get(i.client_id, '')}",
            detail=f"{i.title}, {_money(i.total_ht_cents)} HT",
            href=f"/crm/factures/{i.id}",
        )
        for i in ready
    ]
    late = crm_invoices.late_invoices(db, today)
    sent = dict(
        db.execute(
            select(CrmInvoiceReminder.invoice_id, func.count()).group_by(
                CrmInvoiceReminder.invoice_id
            )
        ).all()
    )
    for invoice, remaining in late:
        assert invoice.due_on is not None
        if reminder_due(invoice.due_on, today, int(sent.get(invoice.id, 0))) is None:
            continue
        rows.append(
            TodoOut(
                kind="invoice_late",
                id=invoice.id,
                title=f"Facture {invoice.number} en retard : relancer",
                detail=(
                    f"{clients.get(invoice.client_id, '')} — échue le {_day(invoice.due_on)}, "
                    f"reste {_money(remaining)} TTC"
                ),
                href=f"/crm/factures/{invoice.id}?relancer=1",
            )
        )
    return rows


def _projects_to_invoice(db: Session) -> list[TodoOut]:
    """Lot 3: a finished work with something left to invoice — its quote not fully invoiced
    (nor invoiced at the time spent), or, without a quote, no invoice at all."""
    rows: list[TodoOut] = []
    projects = db.scalars(
        select(CrmProject)
        .where(
            CrmProject.status == "done",
            ~exists().where(
                CrmInvoice.project_id == CrmProject.id, CrmInvoice.status != "cancelled"
            ),
        )
        .order_by(CrmProject.updated_at)
    ).all()
    quotes = by_id(db, Quote, [p.quote_id for p in projects])
    left = crm_invoice_sources.remaining_of(db, list(quotes.values()))
    clients = by_id(db, CrmClient, [p.client_id for p in projects])
    for project in projects:
        if project.quote_id in quotes and not (left[project.quote_id] or 0) > 0:
            continue
        client = clients.get(project.client_id)
        rows.append(
            TodoOut(
                kind="project_to_invoice",
                id=project.id,
                title=f"{client.name if client else ''} — {project.title}",
                detail="Chantier terminé : reste à facturer",
                href=f"/crm/chantiers/{project.id}",
            )
        )
    return rows


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' if n > 1 else ''}"


def _logistics_to_handle(db: Session, org: Organization, today: date) -> list[TodoOut]:
    """Lot 4: the articles to order and to count (one line each), the late orders, the missing
    with no planned visit to carry them."""
    rows: list[TodoOut] = []
    stock = crm_stock.stock_list(db, "all", today)
    if stock.to_order:
        rows.append(
            TodoOut(
                kind="stock_to_order",
                id=org.id,
                title=f"{_plural(stock.to_order, 'article')} à commander",
                detail="Préparez les commandes en un clic.",
                href="/crm/stock?filtre=commander",
            )
        )
    if stock.to_count:
        rows.append(
            TodoOut(
                kind="stock_to_count",
                id=org.id,
                title=f"{_plural(stock.to_count, 'article')} à compter",
                detail="Leur quantité au dépôt est sous zéro.",
                href="/crm/stock?filtre=compter",
            )
        )
    late = db.execute(
        select(CrmOrder, CrmSupplier.name)
        .join(CrmSupplier, CrmSupplier.id == CrmOrder.supplier_id)
        .where(CrmOrder.status.in_(OPEN), CrmOrder.expected_on < today)
        .order_by(CrmOrder.expected_on, CrmOrder.year, CrmOrder.seq)
    ).all()
    for order, supplier in late:
        expected = order.expected_on or today
        rows.append(
            TodoOut(
                kind="order_late",
                id=order.id,
                title=f"Commande {order.number} en retard",
                detail=f"{supplier} · attendue le {expected:%d/%m/%Y}",
                href=f"/crm/commandes/{order.id}",
            )
        )
    missing = crm_picks.missing_without_visit(db, today)
    products = by_id(db, CrmProduct, [e.product_id for e in missing])
    contracts = by_id(db, CrmContract, [e.contract_id for e in missing])
    projects = by_id(db, CrmProject, [e.project_id for e in missing])
    owners: list[CrmContract | CrmProject] = [*contracts.values(), *projects.values()]
    clients = by_id(db, CrmClient, [o.client_id for o in owners])
    for extra in missing:
        product = products.get(extra.product_id)
        owner: CrmContract | CrmProject | None
        if extra.contract_id is not None:
            owner = contracts.get(extra.contract_id)
            href = f"/crm/contrats/{extra.contract_id}"
        else:
            owner = projects.get(extra.project_id) if extra.project_id else None
            href = f"/crm/chantiers/{extra.project_id}"
        client = clients.get(owner.client_id) if owner is not None else None
        rows.append(
            TodoOut(
                kind="missing_without_visit",
                id=extra.id,
                title=f"Il manque {product.name if product else ''} chez "
                f"{client.name if client else ''}".strip(),
                detail="Aucun passage prévu.",
                href=href,
            )
        )
    return rows


def _projects_under_way(db: Session) -> list[ProjectProgressOut]:
    out = []
    projects = db.scalars(
        select(CrmProject).where(CrmProject.status == "in_progress").order_by(CrmProject.title)
    ).all()
    of_each = crm_follow_up.figures_of(db, projects)
    clients = by_id(db, CrmClient, [p.client_id for p in projects])
    for project in projects:
        figures = of_each[project.id]
        client = clients.get(project.client_id)
        out.append(
            ProjectProgressOut(
                id=project.id,
                title=project.title,
                client_name=client.name if client else "",
                cost_cents=figures.cost_cents,
                planned_cost_cents=figures.planned_cost_cents,
                budget_bp=figures.budget_bp,
            )
        )
    return out


# « À traiter » for an account without the prices (ADR-066): what it can do itself. The quotes,
# the invoices, the orders and the contracts to create are the work of those who see the prices.
WITHOUT_PRICES = frozenset(
    {
        "contract_notice",
        "visit_not_clocked",
        "visit_without_agent",
        "stock_to_count",
        "missing_without_visit",
    }
)


def build(
    db: Session, org: Organization, now: datetime, sees_prices: bool = True
) -> CrmDashboardOut:
    today = now.astimezone(PARIS).date()
    quotes = crm_quotes.list_quotes(db, org.id)
    contracts = crm_contracts.list_contracts(db, org.id)
    accepted_month = sum(
        q.total_ht_cents or 0
        for q in quotes.items
        if q.stage == "accepted"
        and q.decided_at is not None
        and (q.decided_at.astimezone(PARIS).year, q.decided_at.astimezone(PARIS).month)
        == (today.year, today.month)
    )
    notices = sorted(
        (k for k in contracts.items if "notice_soon" in k.flags),
        key=lambda k: k.notice_deadline or today,
    )
    # a quote is listed once: waiting for an answer first, else about to expire
    follow_ups = sorted(
        (q for q in quotes.items if "follow_up" in q.flags), key=lambda q: q.sent_at or now
    )
    expiring = sorted(
        (q for q in quotes.items if "expiring" in q.flags and "follow_up" not in q.flags),
        key=lambda q: q.valid_until or today,
    )
    todo = _requests(db, org) + _clients_answers(db, quotes.items)
    todo += [
        TodoOut(
            kind="contract_notice",
            id=k.id,
            title=f"Contrat {k.number} — {k.client_name}",
            detail=f"Résiliation possible jusqu'au {_day(k.notice_deadline or today)}",
            href=f"/crm/contrats/{k.id}",
        )
        for k in notices
    ]
    todo += [
        TodoOut(
            kind="quote_follow_up",
            id=q.id,
            title=_quote_title(q),
            detail=f"Envoyé le {_day((q.sent_at or now).astimezone(PARIS).date())}, sans réponse",
            href=f"/crm/devis/{q.id}",
        )
        for q in follow_ups
    ]
    todo += [
        TodoOut(
            kind="quote_expiring",
            id=q.id,
            title=_quote_title(q),
            detail=f"Valable jusqu'au {_day(q.valid_until or today)}",
            href=f"/crm/devis/{q.id}",
        )
        for q in expiring
    ]
    if has_module(org, "reponse"):
        won = db.scalars(
            select(Bid)
            .where(
                Bid.org_id == org.id,
                Bid.status == "won",
                Bid.archived_at.is_(None),
                ~exists().where(CrmContract.bid_id == Bid.id),
            )
            .order_by(Bid.updated_at.desc())
        )
        todo += [
            TodoOut(
                kind="won_without_contract",
                id=b.id,
                title=b.title,
                detail="Marché gagné, aucun contrat dans le CRM",
                href=f"/dossiers/{b.id}",
            )
            for b in won
        ]
    todo += _invoices_to_handle(db, today)
    todo += _projects_to_invoice(db)
    todo += _visits_to_handle(db, today, now)
    todo += _logistics_to_handle(db, org, today)
    if not sees_prices:
        todo = [t for t in todo if t.kind in WITHOUT_PRICES]
    day = crm_visits.today_out(db, now)
    money = crm_invoices.list_invoices(db, "draft").stats
    year_ago = _same_day_last_year(today)
    has_client = db.scalar(select(exists().where(CrmClient.org_id == org.id)))
    return CrmDashboardOut(
        cards=DashboardCardsOut(
            pending_count=quotes.stats.pending_count,
            pending_ht_cents=quotes.stats.pending_ht_cents,
            accepted_month_ht_cents=accepted_month,
            active_contracts=contracts.stats.active_count,
            active_yearly_cents=contracts.stats.active_yearly_cents,
            success_rate_bp=quotes.stats.success_rate_bp,
            today_count=day.count,
            today_done=day.done,
            draft_ht_cents=money.draft_ht_cents,
            to_collect_ttc_cents=money.to_collect_ttc_cents,
            late_ttc_cents=money.late_ttc_cents,
            collected_month_cents=money.collected_month_cents,
            revenue_year_ht_cents=_revenue(db, today.replace(month=1, day=1), today),
            revenue_last_year_same_day_ht_cents=_revenue(
                db, year_ago.replace(month=1, day=1), year_ago
            ),
        ),
        todo=todo,
        projects=_projects_under_way(db),
        empty=not (has_client or quotes.items or contracts.items),
    )
