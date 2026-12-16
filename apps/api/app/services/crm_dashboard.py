"""The CRM's dashboard (ADR-058): four figures, then what needs doing, each line leading to
the screen where to act."""

from datetime import date, datetime, timedelta
from typing import Literal

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.db.models import Bid, CrmClient, CrmContract, CrmVisit, CrmVisitAgent, Organization
from app.modules import has_module
from app.schemas.crm import CrmDashboardOut, CrmQuoteOut, DashboardCardsOut, TodoOut
from app.schemas.crm_execution import VisitOut
from app.services import crm_contracts, crm_quotes, crm_visits
from app.services.documents import PARIS


def _day(value: date) -> str:
    return f"{value:%d/%m}"


def _quote_title(q: CrmQuoteOut) -> str:
    return " — ".join(x for x in (f"Devis {q.number}", q.client_name or q.title) if x)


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


def build(db: Session, org: Organization, now: datetime) -> CrmDashboardOut:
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
    todo = [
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
    todo += _visits_to_handle(db, today, now)
    day = crm_visits.today_out(db, now)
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
        ),
        todo=todo,
        empty=not (has_client or quotes.items or contracts.items),
    )
