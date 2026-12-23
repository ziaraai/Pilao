"""The invoices of the CRM (ADR-060): drafts, their totals and missing mentions, the list.

A draft reads the Profil and the client of the moment; an issued invoice reads only its
frozen ``mentions``. An issued invoice never changes: it is cancelled by a credit note."""

import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import (
    AuditLog,
    CrmClient,
    CrmInvoice,
    CrmInvoicePayment,
    CrmInvoiceReminder,
    CrmSite,
    Organization,
    OrgBillingSettings,
    User,
)
from app.domain.crm import matches, within
from app.domain.crm_billing import (
    InvoiceState,
    format_number,
    invoice_state,
    is_late,
    line_total_cents,
    missing_mentions,
    next_seq,
    reminder_due,
    totals,
    vat_breakdown,
)
from app.schemas.crm_billing import (
    InvoiceFilter,
    InvoiceIn,
    InvoiceItemOut,
    InvoiceLineOut,
    InvoiceOut,
    InvoicesOut,
    InvoiceStatsOut,
    MissingOut,
    PaymentIn,
    PaymentOut,
    ReminderOut,
    VatRowOut,
)
from app.services import credits
from app.services.crm_billing_settings import last_seq, paris_today, settings_row
from app.workers.queue import JobQueue

ISSUED = "Une facture émise ne se modifie plus : annulez-la par un avoir."
NOT_FOUND = "Facture introuvable."
_IDENTITY = "/profil?onglet=identite"
_BILLING = "/profil?onglet=facturation"
_HREFS = {
    "company_address": _IDENTITY,
    "legal_form": _IDENTITY,
    "capital": _BILLING,
    "registry": _BILLING,
    "vat_number": _BILLING,
    "mediator": _BILLING,
}
_OPEN = ("issued", "sent", "partly_paid")
INTERRUPTED = "La préparation du fichier a été interrompue : réessayez."
STALE_AFTER = timedelta(minutes=15)


def _now() -> datetime:
    return datetime.now(UTC)


def stale(invoice: CrmInvoice, now: datetime) -> bool:
    """A file « in the making » for 15 minutes: its work was lost (a worker restarted)."""
    return invoice.file_status == "making" and now - invoice.updated_at > STALE_AFTER


def get_invoice(db: Session, invoice_id: uuid.UUID) -> CrmInvoice:
    invoice = db.get(CrmInvoice, invoice_id)  # the session is scoped
    if invoice is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    return invoice


def audit(db: Session, user: User | None, action: str, invoice: CrmInvoice) -> None:
    db.add(
        AuditLog(
            org_id=invoice.org_id,
            user_id=user.id if user else None,
            action=action,
            entity="crm_invoice",
            entity_id=invoice.id,
            meta={"title": invoice.title, "number": invoice.number},
        )
    )


def recount(invoice: CrmInvoice, regime: str) -> None:
    """Totals again from the lines; no VAT under the franchise or a reverse charge."""
    if regime == "franchise" or invoice.reverse_charge:
        invoice.lines = [{**line, "vat_bp": 0} for line in invoice.lines]
    ht, vat, ttc = totals(invoice.lines)
    invoice.total_ht_cents, invoice.total_vat_cents, invoice.total_ttc_cents = ht, vat, ttc


def _check_client(db: Session, client_id: uuid.UUID) -> CrmClient:
    client = db.get(CrmClient, client_id)
    if client is None:
        raise ApiError(404, "not_found", "Client introuvable.")
    return client


def _check_site(db: Session, client: CrmClient, site_id: uuid.UUID | None) -> None:
    if site_id is None:
        return
    site = db.get(CrmSite, site_id)
    if site is None or site.client_id != client.id:
        raise ApiError(422, "bad_site", "Cette adresse d'intervention n'est pas celle du client.")


def new_draft(
    db: Session,
    user: User | None,
    client: CrmClient,
    *,
    kind: str,
    title: str,
    lines: Sequence[Mapping[str, Any]],
    **links: Any,
) -> CrmInvoice:
    """A draft for ``client`` (``user`` None: prepared by the night). Flushed, not committed."""
    invoice = CrmInvoice(
        org_id=client.org_id,
        kind=kind,
        status="draft",
        series="credit" if kind == "credit" else "invoice",
        client_id=client.id,
        title=title,
        lines=[dict(line) for line in lines],
        created_by=user.id if user else None,
        **links,
    )
    recount(invoice, settings_row(db, client.org_id).vat_regime)
    db.add(invoice)
    db.flush()
    audit(db, user, "create", invoice)
    return invoice


# ---------- reading ------------------------------------------------------------------------


def _paid(db: Session, invoice_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not invoice_ids:
        return {}
    rows = db.execute(
        select(CrmInvoicePayment.invoice_id, func.sum(CrmInvoicePayment.amount_cents))
        .where(CrmInvoicePayment.invoice_id.in_(invoice_ids))
        .group_by(CrmInvoicePayment.invoice_id)
    )
    return {invoice_id: int(total or 0) for invoice_id, total in rows}


def _remaining(invoice: CrmInvoice, state: InvoiceState, paid: int) -> int:
    if invoice.kind == "credit" or state not in _OPEN:
        return 0
    return max(invoice.total_ttc_cents - paid, 0)


def _buyer_name(invoice: CrmInvoice, client: CrmClient | None) -> tuple[str, str]:
    """The client's name and kind: frozen at issue, read from its record before."""
    buyer = (invoice.mentions or {}).get("buyer") if invoice.status != "draft" else None
    if buyer:
        return str(buyer.get("name") or ""), str(buyer.get("kind") or "company")
    if client is None:
        return "", "company"
    return client.name, client.kind


def seller_of(org: Organization) -> dict[str, Any]:
    return {
        "name": org.name,
        "legal_form": org.legal_form,
        "address_line": org.address_line,
        "postal_code": org.postal_code,
        "city": org.city,
        "siret": org.siret,
        "siren": org.siren,
        "phone": org.phone,
        "email": org.contact_email,
    }


def buyer_of(client: CrmClient) -> dict[str, Any]:
    return {
        "name": client.name,
        "kind": client.kind,
        "address_line": client.address_line,
        "postal_code": client.postal_code,
        "city": client.city,
        "siret": client.siret,
        "vat_number": client.vat_number,
        "email": client.email,
    }


def settings_of(db: Session, org_id: uuid.UUID) -> dict[str, Any]:
    row = settings_row(db, org_id)
    return {
        "vat_number": row.vat_number,
        "capital": row.capital,
        "registry": row.trade_registry,
        "iban": row.iban,
        "bic": row.bic,
        "payment_days": row.payment_days,
        "penalty_text": row.penalty_text,
        "vat_regime": row.vat_regime,
        "vat_on_debits": row.vat_on_debits,
        "mediator": row.mediator,
        "insurer": row.insurer,
        "footer": row.footer,
    }


def missing_of(db: Session, invoice: CrmInvoice, client: CrmClient) -> list[MissingOut]:
    org = db.get_one(Organization, invoice.org_id)
    found = missing_mentions(seller_of(org), settings_of(db, invoice.org_id), buyer_of(client))
    return [
        MissingOut(key=m.key, label=m.label, href=_HREFS.get(m.key, f"/crm/clients/{client.id}"))
        for m in found
    ]


def invoice_out(db: Session, invoice: CrmInvoice, today: date) -> InvoiceOut:
    client = db.get(CrmClient, invoice.client_id)
    payments = list(
        db.scalars(
            select(CrmInvoicePayment)
            .where(CrmInvoicePayment.invoice_id == invoice.id)
            .order_by(CrmInvoicePayment.paid_on, CrmInvoicePayment.created_at)
        )
    )
    reminders = list(
        db.scalars(
            select(CrmInvoiceReminder)
            .where(CrmInvoiceReminder.invoice_id == invoice.id)
            .order_by(CrmInvoiceReminder.sent_at)
        )
    )
    paid = sum(p.amount_cents for p in payments)
    state = invoice_state(invoice.status, invoice.sent_at, invoice.total_ttc_cents, paid)
    late = invoice.kind != "credit" and is_late(state, invoice.due_on, today)
    due = (
        reminder_due(invoice.due_on, today, len(reminders))
        if late and invoice.due_on is not None
        else None
    )
    credit_note = db.scalar(
        select(CrmInvoice.id).where(CrmInvoice.credited_invoice_id == invoice.id)
    )
    credited = (
        db.get(CrmInvoice, invoice.credited_invoice_id) if invoice.credited_invoice_id else None
    )
    name, kind = _buyer_name(invoice, client)
    interrupted = stale(invoice, _now())
    missing = (
        missing_of(db, invoice, client) if invoice.status == "draft" and client is not None else []
    )
    return InvoiceOut(
        id=invoice.id,
        kind=invoice.kind,
        status=invoice.status,
        state=state,
        late=late,
        number=invoice.number,
        title=invoice.title,
        client_id=invoice.client_id,
        client_name=name,
        client_kind=kind,
        site_id=invoice.site_id,
        contract_id=invoice.contract_id,
        quote_id=invoice.quote_id,
        project_id=invoice.project_id,
        credited_invoice_id=invoice.credited_invoice_id,
        credit_note_id=credit_note,
        credited_number=credited.number if credited else None,
        quote_part=invoice.quote_part,
        period_start=invoice.period_start,
        period_end=invoice.period_end,
        issued_on=invoice.issued_on,
        due_on=invoice.due_on,
        lines=[
            InvoiceLineOut(
                label=line["label"],
                unit=line["unit"],
                quantity=str(line["quantity"]),
                price_cents=int(line["price_cents"]),
                vat_bp=int(line["vat_bp"]),
                origin=line.get("origin") or "free",
                flag=line.get("flag"),
                total_cents=line_total_cents(line["quantity"], line["price_cents"]),
            )
            for line in invoice.lines
        ],
        vat=[
            VatRowOut(vat_bp=r, base_cents=b, vat_cents=v)
            for r, b, v in vat_breakdown(invoice.lines)
        ],
        total_ht_cents=invoice.total_ht_cents,
        total_vat_cents=invoice.total_vat_cents,
        total_ttc_cents=invoice.total_ttc_cents,
        paid_cents=paid,
        remaining_cents=_remaining(invoice, state, paid),
        note=invoice.note,
        engagement_number=invoice.engagement_number,
        service_code=invoice.service_code,
        reverse_charge=invoice.reverse_charge,
        file_status="error" if interrupted else invoice.file_status,
        file_error=INTERRUPTED if interrupted else invoice.file_error,
        sent_at=invoice.sent_at,
        sent_to=invoice.sent_to,
        sent_how=invoice.sent_how,
        missing=missing,
        payments=[
            PaymentOut(
                id=p.id,
                paid_on=p.paid_on,
                amount_cents=p.amount_cents,
                method=p.method,
                note=p.note,
                created_at=p.created_at,
            )
            for p in payments
        ],
        reminders=[
            ReminderOut(id=r.id, sent_at=r.sent_at, sent_to=r.sent_to, level=r.level)
            for r in reminders
        ],
        reminder_due=due,
        by_assistant=invoice.by_assistant,
        created_at=invoice.created_at,
    )


def one_invoice(db: Session, invoice_id: uuid.UUID) -> InvoiceOut:
    return invoice_out(db, get_invoice(db, invoice_id), paris_today())


def list_invoices(
    db: Session,
    filter_: InvoiceFilter = "all",
    q: str | None = None,
    *,
    client_id: uuid.UUID | None = None,
    contract_id: uuid.UUID | None = None,
    quote_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    start: date | None = None,
    end: date | None = None,
) -> InvoicesOut:
    today = paris_today()
    invoices = list(db.scalars(select(CrmInvoice).order_by(CrmInvoice.created_at.desc())))
    paid = _paid(db, [i.id for i in invoices])
    clients = {c.id: c for c in db.scalars(select(CrmClient))}
    month = today.replace(day=1)
    collected = db.scalar(
        select(func.coalesce(func.sum(CrmInvoicePayment.amount_cents), 0)).where(
            CrmInvoicePayment.paid_on >= month, CrmInvoicePayment.paid_on <= today
        )
    )
    stats = {
        "draft_count": 0,
        "draft_ht_cents": 0,
        "to_collect_ttc_cents": 0,
        "late_count": 0,
        "late_ttc_cents": 0,
    }
    items: list[InvoiceItemOut] = []
    for invoice in invoices:
        got = paid.get(invoice.id, 0)
        state = invoice_state(invoice.status, invoice.sent_at, invoice.total_ttc_cents, got)
        credit = invoice.kind == "credit"
        late = not credit and is_late(state, invoice.due_on, today)
        remaining = _remaining(invoice, state, got)
        if state == "draft":
            stats["draft_count"] += 1
            stats["draft_ht_cents"] += invoice.total_ht_cents
        if remaining:
            stats["to_collect_ttc_cents"] += remaining
        if late:
            stats["late_count"] += 1
            stats["late_ttc_cents"] += remaining
        name, _ = _buyer_name(invoice, clients.get(invoice.client_id))
        if filter_ == "draft" and state != "draft":
            continue
        if filter_ == "to_collect" and not remaining:
            continue
        if filter_ == "late" and not late:
            continue
        if filter_ == "paid" and state != "paid":
            continue
        links = (
            (client_id, invoice.client_id),
            (contract_id, invoice.contract_id),
            (quote_id, invoice.quote_id),
            (project_id, invoice.project_id),
        )
        if any(want is not None and want != have for want, have in links):
            continue
        if not matches(q, [invoice.number, invoice.title, name]):
            continue
        if not within(invoice.issued_on, start, end):  # a draft has no date yet
            continue
        items.append(
            InvoiceItemOut(
                id=invoice.id,
                kind=invoice.kind,
                state=state,
                late=late,
                number=invoice.number,
                title=invoice.title,
                client_id=invoice.client_id,
                client_name=name,
                issued_on=invoice.issued_on,
                due_on=invoice.due_on,
                total_ht_cents=invoice.total_ht_cents,
                total_ttc_cents=invoice.total_ttc_cents,
                remaining_cents=remaining,
                created_at=invoice.created_at,
            )
        )
    return InvoicesOut(
        stats=InvoiceStatsOut(**stats, collected_month_cents=int(collected or 0)), items=items
    )


def late_invoices(db: Session, today: date) -> list[tuple[CrmInvoice, int]]:
    """The invoices past their due date and still waiting to be paid, with what remains (TTC)."""
    rows = list(
        db.scalars(
            select(CrmInvoice)
            .where(
                CrmInvoice.kind != "credit",
                CrmInvoice.status.not_in(("draft", "cancelled")),
                CrmInvoice.due_on < today,
            )
            .order_by(CrmInvoice.due_on, CrmInvoice.created_at)
        )
    )
    paid = _paid(db, [i.id for i in rows])
    out: list[tuple[CrmInvoice, int]] = []
    for invoice in rows:
        got = paid.get(invoice.id, 0)
        state = invoice_state(invoice.status, invoice.sent_at, invoice.total_ttc_cents, got)
        if is_late(state, invoice.due_on, today):
            out.append((invoice, _remaining(invoice, state, got)))
    return out


def client_money(db: Session, today: date) -> dict[uuid.UUID, tuple[int, int]]:
    """Each client's (HT issued over the last 365 days, credit notes deducted; TTC still to
    collect)."""
    since = today - timedelta(days=365)
    rows = list(db.scalars(select(CrmInvoice).where(CrmInvoice.status != "draft")))
    paid = _paid(db, [i.id for i in rows])
    issued: dict[uuid.UUID, int] = {}
    to_collect: dict[uuid.UUID, int] = {}
    for invoice in rows:
        if invoice.issued_on is not None and since < invoice.issued_on <= today:
            issued[invoice.client_id] = issued.get(invoice.client_id, 0) + invoice.total_ht_cents
        got = paid.get(invoice.id, 0)
        state = invoice_state(invoice.status, invoice.sent_at, invoice.total_ttc_cents, got)
        left = _remaining(invoice, state, got)
        if left:
            to_collect[invoice.client_id] = to_collect.get(invoice.client_id, 0) + left
    return {
        client: (issued.get(client, 0), to_collect.get(client, 0))
        for client in issued.keys() | to_collect.keys()
    }


# ---------- writing ------------------------------------------------------------------------


def _draft(invoice: CrmInvoice) -> None:
    if invoice.status != "draft":
        raise ApiError(409, "invoice_issued", ISSUED)


def _fields(data: InvoiceIn) -> dict[str, Any]:
    return {
        "site_id": data.site_id,
        "period_start": data.period_start,
        "period_end": data.period_end,
        "note": data.note,
        "engagement_number": data.engagement_number,
        "service_code": data.service_code,
        "reverse_charge": data.reverse_charge,
    }


def _usable_client(db: Session, client_id: uuid.UUID) -> CrmClient:
    client = _check_client(db, client_id)
    if client.archived_at is not None:
        raise ApiError(409, "client_archived", "Ce client est archivé : réactivez-le d'abord.")
    return client


def create_invoice(db: Session, user: User, data: InvoiceIn) -> InvoiceOut:
    client = _usable_client(db, data.client_id)
    _check_site(db, client, data.site_id)
    invoice = new_draft(
        db,
        user,
        client,
        kind="free",
        title=data.title,
        lines=[line.stored() for line in data.lines],
        **_fields(data),
    )
    db.commit()
    return invoice_out(db, invoice, paris_today())


def update_invoice(db: Session, user: User, invoice_id: uuid.UUID, data: InvoiceIn) -> InvoiceOut:
    invoice = get_invoice(db, invoice_id)
    _draft(invoice)
    client = (
        _check_client(db, data.client_id)
        if data.client_id == invoice.client_id
        else _usable_client(db, data.client_id)
    )
    _check_site(db, client, data.site_id)
    invoice.client_id = client.id
    invoice.title = data.title
    invoice.lines = [line.stored() for line in data.lines]
    for key, value in _fields(data).items():
        setattr(invoice, key, value)
    recount(invoice, settings_row(db, invoice.org_id).vat_regime)
    audit(db, user, "update", invoice)
    db.commit()
    return invoice_out(db, invoice, paris_today())


def delete_invoice(db: Session, user: User, invoice_id: uuid.UUID) -> None:
    """Only a draft goes; an issued invoice keeps its number for good."""
    invoice = get_invoice(db, invoice_id)
    _draft(invoice)
    audit(db, user, "delete", invoice)
    db.delete(invoice)
    db.commit()


# ---------- issuing ------------------------------------------------------------------------

QUEUE_DOWN = "File d'attente indisponible : refaites le fichier."
CREDIT_PREFIX = "AV"


def take_number(
    db: Session,
    org_id: uuid.UUID,
    series: str,
    prefix: str,
    settings: OrgBillingSettings,
    year: int,
) -> tuple[int, str]:
    """The next number of the series and the year. The caller holds the company's lock until
    it commits, so two issues never read the same last number."""
    last = last_seq(db, org_id, series, year)
    if series == "invoice":
        seq = next_seq(last, settings.start_year, settings.start_seq, year)
    else:
        seq = next_seq(last, None, None, year)
    return seq, format_number(prefix, year, seq)


def snapshot(
    db: Session, invoice: CrmInvoice, org: Organization, settings: OrgBillingSettings
) -> dict[str, Any]:
    """What the invoice says for good: the company, the client and the terms of the day."""
    client = db.get_one(CrmClient, invoice.client_id)
    site = db.get(CrmSite, invoice.site_id) if invoice.site_id else None
    seller = {
        **seller_of(org),
        "capital": settings.capital,
        "registry": settings.trade_registry,
        "vat_number": settings.vat_number,
        "iban": settings.iban,
        "bic": settings.bic,
        "insurer": settings.insurer,
    }
    buyer = {
        **buyer_of(client),
        "siren": client.siret[:9] if client.siret else None,
        "site": (
            {
                "name": site.name,
                "address_line": site.address_line,
                "postal_code": site.postal_code,
                "city": site.city,
            }
            if site
            else None
        ),
    }
    terms = {
        "payment_days": settings.payment_days,
        "penalty_text": settings.penalty_text,
        "vat_regime": settings.vat_regime,
        "vat_on_debits": settings.vat_on_debits,
        "mediator": settings.mediator,
        "footer": settings.footer,
        "indemnity": client.kind in ("company", "public"),  # the 40 € of the professionals
    }
    return {"seller": seller, "buyer": buyer, "terms": terms, "credited": None}


def queue_file(db: Session, invoice: CrmInvoice, queue: JobQueue) -> None:
    """Ask the worker for the file; a queue down leaves the invoice issued, file to redo."""
    try:
        queue.enqueue_invoice_file(invoice.id)
    except Exception:  # noqa: BLE001 — Redis down: the invoice stays issued
        invoice.file_status = "error"
        invoice.file_error = QUEUE_DOWN
        db.commit()


def issue(db: Session, user: User, invoice_id: uuid.UUID, queue: JobQueue) -> InvoiceOut:
    credits.lock_org(db, user.org_id)
    invoice = get_invoice(db, invoice_id)
    _draft(invoice)
    settings = settings_row(db, invoice.org_id)
    recount(invoice, settings.vat_regime)
    if invoice.total_ht_cents == 0:
        raise ApiError(
            422, "empty_invoice", "La facture est à 0 € : ajoutez une ligne avec un prix."
        )
    client = db.get_one(CrmClient, invoice.client_id)
    missing = missing_of(db, invoice, client)
    if missing:
        labels = ", ".join(m.label for m in missing)
        raise ApiError(409, "mentions_missing", f"À compléter avant d'émettre : {labels}.")
    org = db.get_one(Organization, invoice.org_id)
    today = paris_today()
    prefix = CREDIT_PREFIX if invoice.series == "credit" else settings.invoice_prefix
    invoice.seq, invoice.number = take_number(
        db, invoice.org_id, invoice.series, prefix, settings, today.year
    )
    invoice.year = today.year
    invoice.issued_on = today
    invoice.due_on = (
        None if invoice.kind == "credit" else today + timedelta(days=settings.payment_days)
    )
    invoice.mentions = snapshot(db, invoice, org, settings)
    invoice.status = "issued"
    invoice.issued_by = user.id
    invoice.file_status = "making"
    invoice.file_error = None
    audit(db, user, "issue", invoice)
    db.commit()
    queue_file(db, invoice, queue)
    return invoice_out(db, invoice, today)


# ---------- payments, credit notes, copies -------------------------------------------------

NOT_PAYABLE = "Seule une facture émise s'encaisse."
FUTURE_PAYMENT = "La date du paiement est dans le futur."
HAS_PAYMENTS = (
    "Cette facture a des paiements : supprimez-les d'abord (remboursés, ou reportés sur la "
    "facture qui la remplace)."
)


def _money(cents: int) -> str:
    """« 1 875,00 € »."""
    sign = "-" if cents < 0 else ""
    euros, rest = divmod(abs(cents), 100)
    return f"{sign}{euros:,}".replace(",", " ") + f",{rest:02d} €"


def add_payment(db: Session, user: User, invoice_id: uuid.UUID, data: PaymentIn) -> InvoiceOut:
    """A payment received; never more than what is left to pay (the company's lock keeps two
    clicks from both passing)."""
    credits.lock_org(db, user.org_id)
    invoice = get_invoice(db, invoice_id)
    if invoice.status != "issued" or invoice.kind == "credit":
        raise ApiError(409, "not_payable", NOT_PAYABLE)
    today = paris_today()
    if data.paid_on > today:
        raise ApiError(422, "future_payment", FUTURE_PAYMENT)
    paid = _paid(db, [invoice.id]).get(invoice.id, 0)
    left = max(invoice.total_ttc_cents - paid, 0)
    if data.amount_cents > left:
        raise ApiError(422, "overpaid", f"Le paiement dépasse le reste à payer ({_money(left)}).")
    db.add(
        CrmInvoicePayment(
            org_id=invoice.org_id,
            invoice_id=invoice.id,
            paid_on=data.paid_on,
            amount_cents=data.amount_cents,
            method=data.method,
            note=data.note,
            created_by=user.id,
        )
    )
    audit(db, user, "payment", invoice)
    db.commit()
    return invoice_out(db, invoice, today)


def delete_payment(db: Session, user: User, invoice_id: uuid.UUID, payment_id: uuid.UUID) -> None:
    invoice = get_invoice(db, invoice_id)
    payment = db.get(CrmInvoicePayment, payment_id)  # the session is scoped
    if payment is None or payment.invoice_id != invoice.id:
        raise ApiError(404, "not_found", "Paiement introuvable.")
    db.add(
        AuditLog(
            org_id=invoice.org_id,
            user_id=user.id,
            action="payment_deleted",
            entity="crm_invoice",
            entity_id=invoice.id,
            meta={
                "number": invoice.number,
                "amount_cents": payment.amount_cents,
                "paid_on": payment.paid_on.isoformat(),
                "method": payment.method,
            },
        )
    )
    db.delete(payment)
    db.commit()


def cancel(db: Session, user: User, invoice_id: uuid.UUID, queue: JobQueue) -> InvoiceOut:
    """« Annuler par un avoir »: a credit note numbered AV-AAAA-NNNN, issued today with the
    invoice's lines negated and its frozen mentions; the invoice is cancelled. Returns the
    credit note."""
    credits.lock_org(db, user.org_id)
    invoice = get_invoice(db, invoice_id)
    if invoice.kind == "credit":
        raise ApiError(409, "credit_note", "Un avoir ne s'annule pas.")
    if invoice.status == "draft":
        raise ApiError(409, "not_issued", "Un brouillon se supprime : il ne s'annule pas.")
    if invoice.status == "cancelled":
        raise ApiError(409, "invoice_cancelled", "Cette facture est déjà annulée par un avoir.")
    if _paid(db, [invoice.id]).get(invoice.id, 0):
        raise ApiError(409, "has_payments", HAS_PAYMENTS)
    settings = settings_row(db, invoice.org_id)
    today = paris_today()
    credit = CrmInvoice(
        org_id=invoice.org_id,
        kind="credit",
        status="issued",
        series="credit",
        client_id=invoice.client_id,
        site_id=invoice.site_id,
        contract_id=invoice.contract_id,
        quote_id=invoice.quote_id,
        project_id=invoice.project_id,
        credited_invoice_id=invoice.id,
        title=f"Avoir sur la facture {invoice.number}",
        lines=[
            {**line, "price_cents": -int(line["price_cents"]), "origin": "credit", "flag": None}
            for line in invoice.lines
        ],
        period_start=invoice.period_start,
        period_end=invoice.period_end,
        engagement_number=invoice.engagement_number,
        service_code=invoice.service_code,
        reverse_charge=invoice.reverse_charge,
        created_by=user.id,
        issued_by=user.id,
    )
    ht, vat, ttc = totals(credit.lines)
    credit.total_ht_cents, credit.total_vat_cents, credit.total_ttc_cents = ht, vat, ttc
    credit.seq, credit.number = take_number(
        db, invoice.org_id, "credit", CREDIT_PREFIX, settings, today.year
    )
    credit.year = today.year
    credit.issued_on = today
    credit.due_on = None
    credit.mentions = {
        **(invoice.mentions or {}),
        "credited": {
            "number": invoice.number,
            "issued_on": invoice.issued_on.isoformat() if invoice.issued_on else None,
        },
    }
    credit.file_status = "making"
    db.add(credit)
    invoice.status = "cancelled"
    db.flush()
    audit(db, user, "cancel", invoice)
    audit(db, user, "issue", credit)
    db.commit()
    queue_file(db, credit, queue)
    return invoice_out(db, credit, today)


def copy(db: Session, user: User, invoice_id: uuid.UUID) -> InvoiceOut:
    """A new draft like this invoice (same kind, links, period, lines and note): to correct a
    cancelled invoice, or to bill the same again."""
    credits.lock_org(db, user.org_id)
    invoice = get_invoice(db, invoice_id)
    if invoice.kind == "credit":
        raise ApiError(409, "credit_note", "Un avoir ne se copie pas.")
    client = _usable_client(db, invoice.client_id)
    if invoice.kind == "contract" and invoice.contract_id is not None:
        taken = db.scalar(
            select(CrmInvoice.id).where(
                CrmInvoice.contract_id == invoice.contract_id,
                CrmInvoice.kind == "contract",
                CrmInvoice.status != "cancelled",
                CrmInvoice.period_start == invoice.period_start,
            )
        )
        if taken is not None and invoice.period_start and invoice.period_end:
            raise ApiError(
                409,
                "period_billed",
                f"La période du {invoice.period_start:%d/%m/%Y} au "
                f"{invoice.period_end:%d/%m/%Y} a déjà sa facture.",
            )
    if invoice.kind == "quote" and invoice.quote_id is not None:
        from app.services import crm_invoice_sources, crm_quotes  # sources import this module

        quote = crm_quotes.get_quote(db, invoice.quote_id)
        left = crm_invoice_sources.quote_billing(db, quote).remaining_cents
        if left is not None and invoice.total_ht_cents > left:
            raise ApiError(
                422,
                "too_much",
                f"Le montant dépasse le reste à facturer ({_money(max(left, 0))}).",
            )
    draft = new_draft(
        db,
        user,
        client,
        kind=invoice.kind,
        title=invoice.title,
        lines=invoice.lines,
        site_id=invoice.site_id,
        contract_id=invoice.contract_id,
        quote_id=invoice.quote_id,
        project_id=invoice.project_id,
        quote_part=invoice.quote_part,
        period_start=invoice.period_start,
        period_end=invoice.period_end,
        note=invoice.note,
        engagement_number=invoice.engagement_number,
        service_code=invoice.service_code,
        reverse_charge=invoice.reverse_charge,
    )
    db.commit()
    return invoice_out(db, draft, paris_today())
