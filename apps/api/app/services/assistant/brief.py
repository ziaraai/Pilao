"""« Le point du jour » (ADR-086): what waits this morning, gathered from what the screens already
know, with the rights of the person. No AI, no credit. The order is in ``domain/brief``."""

from datetime import UTC, datetime, time, timedelta
from typing import Any

from sqlalchemy import or_, select

from app.db.models import CompanyProfile, Tender, TenderMatch
from app.domain.assistant import long_day, ref_of
from app.domain.brief import Line, shortened
from app.modules import has_module
from app.schemas.assistant import BriefLineOut, BriefOut
from app.services import crm_dashboard, crm_visits, dashboard
from app.services.alerts import DEFAULT_THRESHOLD
from app.services.assistant import reminders
from app.services.assistant.asker import Asker
from app.services.documents import PARIS

SHOWN = 10  # reminders given to the model
FRESH = timedelta(days=3)  # on Monday, those of the weekend


def _reminders(ask: Asker, now: datetime) -> list[Line]:
    """Those whose time has come, and those of the day."""
    tonight = datetime.combine(ask.today, time.max, PARIS)
    return [
        Line("reminder", r.text, reminders.soon(r.due_at, now), r.href, str(r.id))
        for r in reminders.waiting(ask.db, ask.user)
        if r.due_at <= tonight
    ]


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _visits(ask: Asker, now: datetime) -> list[Line]:
    day = crm_visits.today_out(ask.db, now)
    if not day.count:
        return []
    parts = [
        _count(day.done, "fait", "faits") if day.done else "",
        f"{day.in_progress} en cours" if day.in_progress else "",
        f"{day.late} en retard" if day.late else "",
    ]
    if not any(parts):  # nobody has begun: the first one
        first = next(v for v in day.visits if v.state != "cancelled")
        parts = [f"Le premier à {first.start_time:%H:%M}, chez {first.client_name}"]
    title = _count(day.count, "passage aujourd'hui", "passages aujourd'hui")
    return [Line("visits", title, ", ".join(p for p in parts if p), "/crm/planning")]


def _notices(ask: Asker, now: datetime) -> list[Line]:
    """The good notices nobody has opened yet."""
    threshold = ask.db.scalar(select(CompanyProfile.min_score_alert))
    titles = ask.db.scalars(
        select(Tender.title)
        .join(TenderMatch, TenderMatch.tender_id == Tender.id)
        .where(
            TenderMatch.status == "new",
            TenderMatch.viewed_at.is_(None),
            TenderMatch.scored_at >= now - FRESH,
            TenderMatch.score >= (DEFAULT_THRESHOLD if threshold is None else threshold),
            or_(Tender.deadline_at.is_(None), Tender.deadline_at > now),
        )
        .order_by(TenderMatch.score.desc(), Tender.deadline_at.asc().nulls_last(), Tender.id)
    ).all()
    if not titles:
        return []
    said = _count(len(titles), "nouvelle annonce pour vous", "nouvelles annonces pour vous")
    return [Line("notices", said, titles[0], "/annonces")]


def lines(ask: Asker) -> list[Line]:
    now = datetime.now(UTC)
    out = _reminders(ask, now)
    if ask.bids:
        out += [
            Line(a.level, a.title, a.detail or "", a.href)
            for a in dashboard.build(ask.db, ask.org).actions
        ]
    if has_module(ask.org, "veille"):
        out += _notices(ask, now)
    if ask.crm:
        out += _visits(ask, now)
        out += [
            Line(t.kind, t.title, t.detail, t.href)
            for t in crm_dashboard.build(ask.db, ask.org, now, ask.prices).todo
        ]
    return out


def beside(ask: Asker, now: datetime) -> dict[str, Any]:
    """The same for a question (« fais-moi le point »), next to what there is to handle."""
    kept = [
        {"rappel": r.text, "quand": reminders.when(r.due_at), "reference": ref_of(r.id)}
        for r in reminders.waiting(ask.db, ask.user)[:SHOWN]
    ]
    more = [
        *(_visits(ask, now) if ask.crm else []),
        *(_notices(ask, now) if has_module(ask.org, "veille") else []),
    ]
    out: dict[str, Any] = {"rappels": kept} if kept else {}
    return out | ({"aussi": [{"quoi": x.title, "detail": x.detail} for x in more]} if more else {})


def of_the_day(ask: Asker) -> BriefOut:
    shown, more = shortened(lines(ask))
    return BriefOut(
        day=long_day(ask.today) or "",
        lines=[
            BriefLineOut(kind=x.kind, title=x.title, detail=x.detail, href=x.href, id=x.id or None)
            for x in shown
        ],
        more=more,
        more_href="/tableau-de-bord" if ask.bids else "/crm",
    )
