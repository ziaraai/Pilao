"""Where the CRM invoices come from (lot 3, ADR-060): the contracts (by hand for a period, and
every night for the periods fallen due), the quotes and the projects."""

import logging
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.tenancy import scope_session, unscope_session
from app.db.models import (
    CrmClient,
    CrmContract,
    CrmInvoice,
    CrmVisit,
    CrmVisitAgent,
    Organization,
    User,
)
from app.domain.crm_billing import Period, billing_period, due_periods, period_amount
from app.domain.crm_schedule import last_planned_day, visit_state
from app.domain.dashboard import MONTHS
from app.schemas.crm_billing import InvoiceOut
from app.services import credits
from app.services.crm_billing_settings import paris_today
from app.services.crm_contracts import get_contract
from app.services.crm_invoices import invoice_out, new_draft

log = logging.getLogger("pilao.crm")

STOPPED = "Ce contrat est arrêté : il ne se facture plus."
OUT_OF_CONTRACT = "Ce jour est en dehors du contrat."

Clock = tuple[datetime | None, datetime | None]


def _fr(day: date) -> str:
    return day.strftime("%d/%m/%Y")


def period_text(billing: str, period: Period, billed: Period, days: int, total: int) -> str:
    """« janvier 2027 », « 1er trimestre 2027 », « année 2027 », and the days billed when the
    contract starts or ends inside the period."""
    start = period[0]
    if billing == "monthly":
        text = f"{MONTHS[start.month - 1]} {start.year}"
    elif billing == "quarterly":
        n = (start.month - 1) // 3 + 1
        text = f"{'1er' if n == 1 else f'{n}e'} trimestre {start.year}"
    else:
        text = f"année {start.year}"
    if billed != period:
        text += (
            f" (du {billed[0].strftime('%d/%m')} au {billed[1].strftime('%d/%m')}, "
            f"{days} jours sur {total})"
        )
    return text


def _visits_note(db: Session, contract: CrmContract, billed: Period) -> str:
    """« 3 passages faits du … au … » (billed at the end) or « 4 passages prévus … » (ahead):
    the visits of the contract in the part billed, cancelled ones left out."""
    visits = db.scalars(
        select(CrmVisit).where(
            CrmVisit.contract_id == contract.id,
            CrmVisit.status != "cancelled",
            CrmVisit.day.between(*billed),
        )
    ).all()
    span = f"du {_fr(billed[0])} au {_fr(billed[1])}"
    if contract.billing_timing == "start":
        n = len(visits)
        return f"{n} {'passage prévu' if n <= 1 else 'passages prévus'} {span}"
    clocks: dict[uuid.UUID, list[Clock]] = {}
    if visits:
        agents = db.scalars(
            select(CrmVisitAgent).where(CrmVisitAgent.visit_id.in_([v.id for v in visits]))
        )
        for a in agents:
            clocks.setdefault(a.visit_id, []).append((a.arrived_at, a.left_at))
    now = datetime.now(UTC)
    n = sum(
        1
        for v in visits
        if visit_state(v.status, v.day, v.start_time, clocks.get(v.id, []), now) == "done"
    )
    return f"{n} {'passage fait' if n <= 1 else 'passages faits'} {span}"


def _billed_part(contract: CrmContract, period: Period) -> Period:
    last = last_planned_day(contract.ends_on, contract.tacit_renewal)
    return max(period[0], contract.starts_on), min(period[1], last) if last else period[1]


def _live_invoice(db: Session, contract: CrmContract, billed: Period) -> CrmInvoice | None:
    """The contract's invoice (not cancelled) that already covers part of ``billed``."""
    return db.scalars(
        select(CrmInvoice).where(
            CrmInvoice.contract_id == contract.id,
            CrmInvoice.kind == "contract",
            CrmInvoice.status != "cancelled",
            CrmInvoice.period_start <= billed[1],
            CrmInvoice.period_end >= billed[0],
        )
    ).first()


def contract_draft(
    db: Session, user: User | None, contract: CrmContract, period: Period
) -> CrmInvoice:
    """The draft of one period of a contract (``user`` None: prepared by the night); 409
    ``period_billed`` when that period already has its invoice. Flushed, not committed."""
    billed = _billed_part(contract, period)
    taken = _live_invoice(db, contract, billed)
    if taken is not None:
        start, end = taken.period_start or billed[0], taken.period_end or billed[1]
        raise ApiError(
            409,
            "period_billed",
            f"La période du {_fr(start)} au {_fr(end)} a déjà sa facture.",
        )
    last = last_planned_day(contract.ends_on, contract.tacit_renewal)
    amount, days, total = period_amount(
        contract.annual_price_cents, contract.billing, period, contract.starts_on, last
    )
    when = period_text(contract.billing, period, billed, days, total)
    line = {
        "label": f"{contract.title} — contrat {contract.number} — {when}",
        "unit": "forfait",
        "quantity": "1",
        "price_cents": amount,
        "vat_bp": contract.vat_bp,
        "origin": "contract",
        "flag": None,
    }
    client = db.get(CrmClient, contract.client_id)
    assert client is not None  # a contract always has its client (RESTRICT)
    invoice = new_draft(
        db,
        user,
        client,
        kind="contract",
        title=contract.title,
        lines=[line],
        contract_id=contract.id,
        site_id=contract.site_id,
        period_start=billed[0],
        period_end=billed[1],
        engagement_number=contract.engagement_number,
        service_code=contract.service_code,
        note=_visits_note(db, contract, billed),
    )
    if contract.invoiced_through is None or contract.invoiced_through < billed[1]:
        contract.invoiced_through = billed[1]
    return invoice


def contract_invoice(db: Session, user: User, contract_id: uuid.UUID, day: date) -> InvoiceOut:
    """« Facturer une période » on a contract: the period that holds ``day``; a paused contract
    too, never a stopped one."""
    contract = get_contract(db, contract_id)
    credits.lock_org(db, contract.org_id)
    if contract.status == "stopped":
        raise ApiError(409, "contract_stopped", STOPPED)
    last = last_planned_day(contract.ends_on, contract.tacit_renewal)
    if day < contract.starts_on or (last is not None and day > last):
        raise ApiError(422, "out_of_contract", OUT_OF_CONTRACT)
    invoice = contract_draft(db, user, contract, billing_period(day, contract.billing))
    db.commit()
    return invoice_out(db, invoice, paris_today())


def _prepare_org(db: Session, today: date) -> int:
    made = 0
    contracts = db.scalars(select(CrmContract).where(CrmContract.status == "active")).all()
    for contract in contracts:
        periods = due_periods(
            starts_on=contract.starts_on,
            last_day=last_planned_day(contract.ends_on, contract.tacit_renewal),
            billing=contract.billing,
            timing=contract.billing_timing,
            after=contract.invoiced_through,
            today=today,
        )
        for period in periods:
            billed = _billed_part(contract, period)
            if _live_invoice(db, contract, billed) is not None:  # made by hand already
                if contract.invoiced_through is None or contract.invoiced_through < billed[1]:
                    contract.invoiced_through = billed[1]
                continue
            contract_draft(db, None, contract, period)
            made += 1
    return made


def prepare_contracts(db: Session, today: date) -> int:
    """Every night: the drafts of the contracts' periods fallen due, for each company that has
    the CRM and is not suspended (an unscoped session), one company at a time under its lock;
    a company that fails does not stop the others. Returns how many drafts were made."""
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
                made = _prepare_org(db, today)
                db.commit()
                total += made
            except Exception:
                db.rollback()
                log.exception("CRM contract invoices not prepared for %s", org_id)
    finally:
        unscope_session(db)
    return total
