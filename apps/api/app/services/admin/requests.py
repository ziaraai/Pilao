"""Administration: « Demandes » (ADR-095): the page opened or closed, the requests followed, one
stopped. The administration follows the work: the client's name and contacts are not shown."""

import uuid
from collections import defaultdict

from sqlalchemy import any_, func, literal, select
from sqlalchemy.orm import Session

from app.core import runtime
from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import ClientRequest, Organization, PlatformAdmin, RequestOffer
from app.domain.trades import TRADES
from app.platform_settings import BY_NAME, REQUESTS, REQUESTS_INDIVIDUALS
from app.schemas.admin import (
    AdminRequestOut,
    AdminRequestsOut,
    RequestCompanyOut,
    RequestSwitchesIn,
)
from app.services.admin import audit
from app.services.admin.settings import done, store
from app.services.requests import access, closing
from app.services.requests.intake import follow, for_company
from app.workers.queue import JobQueue

SHOWN = 200


def _out(
    request: ClientRequest, companies: list[RequestCompanyOut], quotes: int
) -> AdminRequestOut:
    need = for_company(request)
    trade = TRADES.get(need.trade or "") if need else None
    return AdminRequestOut(
        id=request.id,
        title=need.title if need else "Demande",
        trade=trade.label if trade else None,
        city=need.city if need else None,
        kind=request.kind,
        status=request.status,
        end_reason=request.end_reason,
        trial=request.trial,
        opened_at=request.opened_at or request.created_at,
        companies=companies,
        quotes=quotes,
    )


def _with_companies(db: Session, requests: list[ClientRequest]) -> list[AdminRequestOut]:
    rows = db.execute(
        select(
            RequestOffer.request_id, Organization.name, RequestOffer.status, RequestOffer.sent_at
        )
        .join(Organization, Organization.id == RequestOffer.org_id)
        .where(RequestOffer.request_id.in_([r.id for r in requests]))
        .order_by(RequestOffer.created_at, Organization.name)
    ).all()
    companies: dict[uuid.UUID, list[RequestCompanyOut]] = defaultdict(list)
    quotes: dict[uuid.UUID, int] = defaultdict(int)
    for request_id, name, status, sent_at in rows:
        companies[request_id].append(RequestCompanyOut(name=name, status=status))
        quotes[request_id] += sent_at is not None
    return [_out(r, companies[r.id], quotes[r.id]) for r in requests]


def overview(db: Session) -> AdminRequestsOut:
    sent = db.scalars(
        select(ClientRequest)
        .where(ClientRequest.opened_at.is_not(None))
        .order_by(ClientRequest.opened_at.desc())
        .limit(SHOWN)
    ).all()
    companies = select(func.count(Organization.id)).where(
        literal("crm") == any_(Organization.modules),
        literal("demandes") == any_(Organization.modules),
        Organization.suspended_at.is_(None),
    )
    drafts = select(func.count(ClientRequest.id)).where(ClientRequest.opened_at.is_(None))
    return AdminRequestsOut(
        open=bool(runtime.effective(REQUESTS)),
        individuals=bool(runtime.effective(REQUESTS_INDIVIDUALS)),
        trial_url=f"{get_settings().app_base_url}/demande?essai={access.trial_code()}",
        companies=db.scalar(companies) or 0,
        drafts=db.scalar(drafts) or 0,
        items=_with_companies(db, list(sent)),
    )


def switch(
    db: Session, admin: PlatformAdmin, data: RequestSwitchesIn, ip: str | None
) -> AdminRequestsOut:
    for name, value in ((REQUESTS, data.open), (REQUESTS_INDIVIDUALS, data.individuals)):
        before = bool(runtime.effective(name))
        if before == value:
            continue
        store(db, name, admin, value=value)
        meta = {"setting": name, "label": BY_NAME[name].label, "from": before, "to": value}
        audit.record(db, "setting_changed", admin=admin, ip=ip, meta=meta)
    done(db)
    return overview(db)


def stop(
    db: Session, admin: PlatformAdmin, request_id: uuid.UUID, ip: str | None, queue: JobQueue
) -> AdminRequestOut:
    request = db.get(ClientRequest, request_id, with_for_update=True)
    if request is None or request.opened_at is None:
        raise ApiError(404, "not_found", "Demande introuvable.")
    if request.status != "open":
        raise ApiError(409, "request_over", "Cette demande est déjà terminée.")
    closing.stop(request, "admin")
    need = for_company(request)
    meta = {"request": str(request.id), "title": need.title if need else None}
    audit.record(db, "request_stopped", admin=admin, ip=ip, meta=meta)
    db.commit()
    follow(queue, request.id)
    return _with_companies(db, [request])[0]
