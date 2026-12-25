"""Where the CRM invoices come from (lot 3, ADR-060): the contracts (by hand for a period, and
every night for the periods fallen due), the quotes and the projects."""

import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.tenancy import scope_session, unscope_session
from app.db.models import (
    Bid,
    CrmClient,
    CrmContract,
    CrmInvoice,
    CrmProduct,
    CrmProject,
    CrmUsage,
    CrmVisit,
    CrmVisitAgent,
    Organization,
    PricingRates,
    Quote,
    User,
)
from app.domain.crm_billing import (
    Period,
    billing_period,
    due_periods,
    line_total_cents,
    period_amount,
    quote_part_amount,
    round_cents,
)
from app.domain.crm_schedule import last_planned_day, visit_state, worked_minutes
from app.domain.dashboard import MONTHS
from app.exports.quote_docx import money
from app.schemas.crm_billing import (
    InvoiceOut,
    ProjectProductOut,
    ProjectTimeIn,
    ProjectTimeOut,
    QuoteBillingOut,
    QuotePartIn,
)
from app.services import credits, crm_quotes, quotes
from app.services.crm_billing_settings import paris_today, settings_row
from app.services.crm_contracts import get_contract
from app.services.crm_invoices import invoice_out, list_invoices, new_draft
from app.services.crm_projects import get_project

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


def contract_period_draft(db: Session, user: User, contract_id: uuid.UUID, day: date) -> CrmInvoice:
    """The draft of the period that holds ``day``; a paused contract too, never a stopped one.
    Flushed, not committed."""
    contract = get_contract(db, contract_id)
    credits.lock_org(db, contract.org_id)
    if contract.status == "stopped":
        raise ApiError(409, "contract_stopped", STOPPED)
    last = last_planned_day(contract.ends_on, contract.tacit_renewal)
    if day < contract.starts_on or (last is not None and day > last):
        raise ApiError(422, "out_of_contract", OUT_OF_CONTRACT)
    return contract_draft(db, user, contract, billing_period(day, contract.billing))


def contract_invoice(db: Session, user: User, contract_id: uuid.UUID, day: date) -> InvoiceOut:
    """« Facturer une période » on a contract."""
    invoice = contract_period_draft(db, user, contract_id, day)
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


# ---------- quotes: advance, progress, balance ---------------------------------------------

NO_TOTAL = "Ce devis n'a pas de montant total : faites une facture libre."
NOT_ACCEPTED = "Ce devis n'est pas accepté : passez-le à « Accepté » avant de le facturer."
NOTHING_LEFT = "Tout le devis est déjà facturé."
NO_CLIENT = "Ce devis n'a pas de client : choisissez-le avant de le facturer."
ALREADY = "Ce montant est déjà facturé : choisissez un pourcentage plus grand."
DRAFTS = (
    "Émettez ou supprimez d'abord le brouillon de ce devis : le solde déduit les factures émises."
)


def _percent(bp: int) -> str:
    """3000 → « 30 », 1250 → « 12,5 »."""
    text = format((Decimal(bp) / 100).normalize(), "f")
    return text.replace(".", ",")


def _quote_invoices(db: Session, *quotes_asked: Quote) -> Sequence[CrmInvoice]:
    """The invoices of a quote (or of some) that count: drafts and issued ones, cancelled ones
    left out."""
    return db.scalars(
        select(CrmInvoice)
        .where(
            CrmInvoice.quote_id.in_([q.id for q in quotes_asked]),
            CrmInvoice.kind == "quote",
            CrmInvoice.status != "cancelled",
        )
        .order_by(CrmInvoice.issued_on, CrmInvoice.created_at)
    ).all()


def quote_remaining(db: Session, quote: Quote) -> int | None:
    return remaining_of(db, [quote])[quote.id]


def remaining_of(db: Session, rows: Sequence[Quote]) -> dict[uuid.UUID, int | None]:
    """What is left to invoice on each quote (HT): agreed − issued − drafts; None without
    total."""
    left = crm_quotes.totals_of(db, rows)
    for invoice in _quote_invoices(db, *rows):
        agreed = left[invoice.quote_id] if invoice.quote_id else None
        if invoice.quote_id and agreed is not None:
            left[invoice.quote_id] = agreed - invoice.total_ht_cents
    return left


def quote_billing(db: Session, quote: Quote) -> QuoteBillingOut:
    agreed = crm_quotes.quote_total(db, quote)
    rows = _quote_invoices(db, quote)
    invoiced = sum(i.total_ht_cents for i in rows if i.status != "draft")
    drafts = sum(i.total_ht_cents for i in rows if i.status == "draft")
    return QuoteBillingOut(
        agreed_cents=agreed,
        invoiced_cents=invoiced,
        drafts_cents=drafts,
        remaining_cents=None if agreed is None else agreed - invoiced - drafts,
        deposit_bp=quote.deposit_bp,
        invoices=list_invoices(db, "all", quote_id=quote.id).items,
    )


def _quote_title(db: Session, quote: Quote) -> str:
    if quote.title:
        return quote.title
    bid = db.get(Bid, quote.bid_id) if quote.bid_id else None
    return bid.title if bid is not None else f"Devis {quote.number}"


def _balance_lines(db: Session, quote: Quote, issued: Sequence[CrmInvoice]) -> list[dict[str, Any]]:
    """The quote's lines (options and lines without a price left out; one line when it shows
    only its global price), then one deduction per invoice issued and per rate."""
    base = {"vat_bp": quote.vat_bp, "origin": "quote", "flag": None}
    lines: list[dict[str, Any]] = []
    bid = db.get(Bid, quote.bid_id) if quote.bid_id else None
    table = quotes.table_of(db, quote, bid)
    if quote.global_price or table is None:
        total = crm_quotes.quote_total(db, quote) or 0
        label = f"{_quote_title(db, quote)} — devis {quote.number}"
        lines.append(
            {**base, "label": label, "unit": "forfait", "quantity": "1", "price_cents": total}
        )
    else:
        for row in table.rows:
            if row.total_cents is None:
                continue
            if row.quantity is None or row.price_cents is None:
                quantity, price = "1", row.total_cents
            else:
                quantity, price = format(row.quantity.normalize(), "f"), row.price_cents
            label = " ".join(row.label.split())[:500] or "Prestation"
            unit = (row.unit or "u").strip()[:30] or "u"
            lines.append(
                {**base, "label": label, "unit": unit, "quantity": quantity, "price_cents": price}
            )
    for invoice in issued:
        by_rate: dict[int, int] = {}
        for line in invoice.lines:
            rate = int(line["vat_bp"])
            amount = line_total_cents(line["quantity"], int(line["price_cents"]))
            by_rate[rate] = by_rate.get(rate, 0) + amount
        when = invoice.issued_on.strftime("%d/%m/%Y") if invoice.issued_on else ""
        for rate, amount in by_rate.items():
            if amount == 0:
                continue
            lines.append(
                {
                    "label": f"Déjà facturé : facture {invoice.number} du {when}",
                    "unit": "forfait",
                    "quantity": "1",
                    "price_cents": -amount,
                    "vat_bp": rate,
                    "origin": "deduction",
                    "flag": None,
                }
            )
    return lines


def quote_draft(db: Session, user: User, quote: Quote, data: QuotePartIn) -> CrmInvoice:
    """An advance, a progress invoice or the balance of an accepted quote. Flushed."""
    if quote.stage != "accepted":
        raise ApiError(409, "not_accepted", NOT_ACCEPTED)
    if quote.client_id is None:
        raise ApiError(409, "no_client", NO_CLIENT)
    agreed = crm_quotes.quote_total(db, quote)
    if agreed is None:
        raise ApiError(409, "no_total", NO_TOTAL)
    rows = _quote_invoices(db, quote)
    issued = [i for i in rows if i.status != "draft"]
    invoiced = sum(i.total_ht_cents for i in issued)
    drafts = sum(i.total_ht_cents for i in rows if i.status == "draft")
    left = agreed - invoiced - drafts
    if left <= 0 and (data.part == "balance" or not drafts):
        raise ApiError(409, "nothing_left", NOTHING_LEFT)
    if data.part == "balance" and drafts:
        raise ApiError(409, "drafts_pending", DRAFTS)
    amount = quote_part_amount(
        data.part,
        agreed_cents=agreed,
        invoiced_cents=invoiced + drafts,
        percent_bp=data.percent_bp,
        amount_cents=data.amount_cents,
    )
    if amount <= 0:
        raise ApiError(422, "too_little", ALREADY)
    if amount > left:
        reste = money(max(left, 0))
        raise ApiError(422, "too_much", f"Le montant dépasse le reste à facturer ({reste}).")
    number = quote.number
    if data.part == "balance":
        lines = _balance_lines(db, quote, issued)
    else:
        if data.part == "advance" and data.percent_bp is None:
            label = f"Acompte du devis {number}"
        elif data.part == "advance":
            label = f"Acompte de {_percent(data.percent_bp or 0)} % du devis {number}"
        else:
            label = f"Situation à {_percent(data.percent_bp or 0)} % du devis {number}"
        lines = [
            {
                "label": label,
                "unit": "forfait",
                "quantity": "1",
                "price_cents": amount,
                "vat_bp": quote.vat_bp,
                "origin": "quote",
                "flag": None,
            }
        ]
    client = db.get(CrmClient, quote.client_id)
    assert client is not None  # the quote's client is never deleted (RESTRICT)
    project = db.scalar(select(CrmProject.id).where(CrmProject.quote_id == quote.id))
    return new_draft(
        db,
        user,
        client,
        kind="quote",
        title=_quote_title(db, quote),
        lines=lines,
        quote_id=quote.id,
        quote_part=data.part,
        project_id=project,
        site_id=quote.site_id,
    )


def quote_invoice(db: Session, user: User, quote_id: uuid.UUID, data: QuotePartIn) -> InvoiceOut:
    quote = crm_quotes.get_quote(db, quote_id)
    credits.lock_org(db, quote.org_id)
    invoice = quote_draft(db, user, quote, data)
    db.commit()
    return invoice_out(db, invoice, paris_today())


def one_quote_billing(db: Session, quote_id: uuid.UUID) -> QuoteBillingOut:
    return quote_billing(db, crm_quotes.get_quote(db, quote_id))


# ---------- projects: the time spent ------------------------------------------------------

HOUR_UNITS = frozenset({"heure", "heures", "h"})
NOTHING_TO_BILL = "Aucune heure pointée ni aucun produit sur cette période."


def sale_price(product: CrmProduct, markup_bp: int) -> int | None:
    """Its sale price, else its cost raised by the company's markup; None without either."""
    if product.price_cents is not None:
        return product.price_cents
    if product.cost_cents > 0:
        return round_cents(Decimal(product.cost_cents) * (10_000 + markup_bp) / 10_000)
    return None


def _hour_rate(db: Session, project: CrmProject) -> int | None:
    """The price of the first hour line of the project's quote (options left out), else the
    Profile's hourly rate."""
    quote = db.get(Quote, project.quote_id) if project.quote_id else None
    if quote is not None:
        for line in quote.added_lines:
            unit = str(line.get("unit") or "").strip().casefold()
            if not line.get("option") and unit in HOUR_UNITS and line.get("price_cents"):
                return int(line["price_cents"])
    return db.scalar(
        select(PricingRates.hourly_rate_cents).where(PricingRates.org_id == project.org_id)
    )


def _last_billed(db: Session, project: CrmProject) -> date | None:
    return db.scalar(
        select(CrmInvoice.period_end)
        .where(
            CrmInvoice.project_id == project.id,
            CrmInvoice.kind == "project",
            CrmInvoice.status != "cancelled",
        )
        .order_by(CrmInvoice.period_end.desc().nulls_last())
        .limit(1)
    )


def _time_of(
    db: Session, project: CrmProject, start: date, end: date
) -> tuple[int, list[tuple[CrmProduct, Decimal]]]:
    """Minutes clocked on the project's visits of these days, and each product used (summed)."""
    visit_ids = list(
        db.scalars(
            select(CrmVisit.id).where(
                CrmVisit.project_id == project.id,
                CrmVisit.status != "cancelled",
                CrmVisit.day.between(start, end),
            )
        )
    )
    if not visit_ids:
        return 0, []
    minutes = sum(
        worked_minutes(a.arrived_at, a.left_at)
        for a in db.scalars(select(CrmVisitAgent).where(CrmVisitAgent.visit_id.in_(visit_ids)))
    )
    used: dict[uuid.UUID, Decimal] = {}
    for usage in db.scalars(select(CrmUsage).where(CrmUsage.visit_id.in_(visit_ids))):
        used[usage.product_id] = used.get(usage.product_id, Decimal(0)) + usage.quantity
    products = [
        (p, used[p.id]) for p in db.scalars(select(CrmProduct).where(CrmProduct.id.in_(used)))
    ]
    products.sort(key=lambda pair: pair[0].name.casefold())
    return minutes, products


def _quantity(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.001")).normalize(), "f")


def project_time(
    db: Session, project_id: uuid.UUID, start: date | None, end: date | None
) -> ProjectTimeOut:
    """The preview: by default from the day after the last time invoice (else the first
    visit) to today."""
    project = get_project(db, project_id)
    today = paris_today()
    if start is None:
        last = _last_billed(db, project)
        first = db.scalar(select(func.min(CrmVisit.day)).where(CrmVisit.project_id == project.id))
        start = last + timedelta(days=1) if last else (first or today)
    end = end or max(today, start)
    minutes, products = _time_of(db, project, start, end)
    markup = settings_row(db, project.org_id).products_markup_bp
    return ProjectTimeOut(
        start=start,
        end=end,
        minutes=minutes,
        rate_cents=_hour_rate(db, project),
        products=[
            ProjectProductOut(
                name=p.name, unit=p.unit, quantity=_quantity(q), price_cents=sale_price(p, markup)
            )
            for p, q in products
        ],
    )


def project_draft(
    db: Session, user: User, project: CrmProject, start: date, end: date
) -> CrmInvoice:
    """« Facturer le temps passé »: the hours clocked at the hour price, then the products at
    their sale price; a missing price is 0 and flagged, never guessed. Flushed."""
    taken = db.scalar(
        select(CrmInvoice).where(
            CrmInvoice.project_id == project.id,
            CrmInvoice.kind == "project",
            CrmInvoice.status != "cancelled",
            CrmInvoice.period_start <= end,
            CrmInvoice.period_end >= start,
        )
    )
    if taken is not None and taken.period_start and taken.period_end:
        raise ApiError(
            409,
            "period_billed",
            f"La période du {_fr(taken.period_start)} au {_fr(taken.period_end)} a déjà sa "
            "facture.",
        )
    minutes, products = _time_of(db, project, start, end)
    if not minutes and not products:
        raise ApiError(409, "nothing_to_bill", NOTHING_TO_BILL)
    quote = db.get(Quote, project.quote_id) if project.quote_id else None
    vat = quote.vat_bp if quote is not None else 2000
    lines: list[dict[str, Any]] = []
    if minutes:
        rate = _hour_rate(db, project)
        lines.append(
            {
                "label": (f"Main-d'œuvre du {start.strftime('%d/%m')} au {end.strftime('%d/%m')}"),
                "unit": "heure",
                "quantity": _quantity(Decimal(minutes) / 60),
                "price_cents": rate or 0,
                "vat_bp": vat,
                "origin": "hours",
                "flag": None if rate else "no_price",
            }
        )
    markup = settings_row(db, project.org_id).products_markup_bp
    for product, quantity in products:
        price = sale_price(product, markup)
        lines.append(
            {
                "label": product.name,
                "unit": product.unit[:30] or "u",
                "quantity": _quantity(quantity),
                "price_cents": price or 0,
                "vat_bp": vat,
                "origin": "product",
                "flag": None if price else "no_price",
            }
        )
    client = db.get(CrmClient, project.client_id)
    assert client is not None
    return new_draft(
        db,
        user,
        client,
        kind="project",
        title=project.title,
        lines=lines,
        project_id=project.id,
        site_id=project.site_id,
        period_start=start,
        period_end=end,
    )


def project_invoice(
    db: Session, user: User, project_id: uuid.UUID, data: ProjectTimeIn
) -> InvoiceOut:
    project = get_project(db, project_id)
    credits.lock_org(db, project.org_id)
    invoice = project_draft(db, user, project, data.start, data.end)
    db.commit()
    return invoice_out(db, invoice, paris_today())
