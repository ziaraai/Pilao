"""The quotes of the CRM (ADR-058): one register with the consultations' quotes.

A quote of the CRM is a ``Quote`` without dossier: a client, an object, typed lines (the
lump-sum quote of ADR-057). It shares the numbering, the Word / PDF and the ``draft_quote`` job
with the consultations' quotes, which the list shows too. Making its files is free.
"""

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.lookup import by_id
from app.db.models import (
    AuditLog,
    Bid,
    CrmClient,
    CrmContract,
    CrmInvoice,
    CrmProject,
    CrmSite,
    File,
    Job,
    Quote,
    User,
)
from app.domain.crm import (
    line_cost_cents,
    matches,
    quote_flags,
    quote_margin_bp,
    success_rate_bp,
    valid_until,
    weighted_margin_bp,
    within,
)
from app.schemas.crm import (
    CrmQuoteIn,
    CrmQuoteOut,
    CrmQuotesOut,
    CrmQuoteStatsOut,
    QuoteCopyIn,
    StageIn,
)
from app.services import credits, quote_links, quotes
from app.services import pricing as pricing_svc
from app.services.assistant import follow
from app.services.crm_billing_settings import settings_row
from app.services.documents import PARIS
from app.services.files import delete_file
from app.services.jobs import set_job_status
from app.services.quote_signature import refuse_if_signed, signed, signed_files, take_back
from app.storage.objects import ObjectStorage
from app.workers.queue import JobQueue

NOT_FOUND = "Devis introuvable."
ARCHIVED = "Ce client est archivé."
IN_DOSSIER = "Ce devis se modifie dans son dossier."
NOT_DRAFT = "Seul un devis en brouillon se supprime."
USED = "Un contrat, un chantier ou une facture vient de ce devis : il ne se supprime pas."
BAD_SITE = "Cette adresse n'est pas celle de ce client."
CHANGED = "Le devis {} a changé entre-temps : il n'est pas parti."
YEAR_WINDOW = timedelta(days=365)


def _today() -> date:
    return datetime.now(UTC).astimezone(PARIS).date()


def get_quote(db: Session, quote_id: uuid.UUID) -> Quote:
    quote = db.get(Quote, quote_id)  # the session is scoped: another company's is None
    if quote is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    return quote


def client_for(db: Session, client_id: uuid.UUID, keep: uuid.UUID | None = None) -> CrmClient:
    """The quote's client: this company's, never an archived one (unless already the quote's)."""
    client = db.get(CrmClient, client_id)
    if client is None:
        raise ApiError(404, "not_found", "Client introuvable.")
    if client.archived_at is not None and client.id != keep:
        raise ApiError(409, "client_archived", ARCHIVED)
    return client


def site_for(db: Session, client: CrmClient, site_id: uuid.UUID | None) -> uuid.UUID | None:
    if site_id is None:
        return None
    site = db.get(CrmSite, site_id)
    if site is None or site.client_id != client.id:
        raise ApiError(422, "bad_site", BAD_SITE)
    return site.id


# ---------- reading ------------------------------------------------------------------------


@dataclass(frozen=True)
class Around:
    """What some quotes lean on, read in one go (ADR-089): their dossiers and the price file of
    each, their clients, the contracts made from them."""

    bids: dict[uuid.UUID, Bid]
    sheets: dict[uuid.UUID, quotes.PricedSheet]
    clients: dict[uuid.UUID, CrmClient]
    contracts: dict[uuid.UUID, uuid.UUID]  # by quote


def around(db: Session, rows: Sequence[Quote]) -> Around:
    bids = by_id(db, Bid, [q.bid_id for q in rows])
    made = db.execute(
        select(CrmContract.quote_id, CrmContract.id)
        .where(CrmContract.quote_id.in_([q.id for q in rows]))
        .order_by(CrmContract.created_at.desc())  # the first one made is kept
    )
    return Around(
        bids=bids,
        sheets=quotes.sheets_of(db, list(bids.values())),
        clients=by_id(db, CrmClient, [q.client_id for q in rows]),
        contracts={quote_id: contract for quote_id, contract in made if quote_id is not None},
    )


def totals_of(db: Session, rows: Sequence[Quote]) -> dict[uuid.UUID, int | None]:
    """The amount HT of each: the one saved with its files, else counted now (a consultation's
    quote made before the CRM has none saved). Nothing is written."""
    unsaved = [q for q in rows if q.total_ht_cents is None]
    bids = by_id(db, Bid, [q.bid_id for q in unsaved])
    sheets = quotes.sheets_of(db, list(bids.values()))
    totals = {q.id: q.total_ht_cents for q in rows}
    for quote in unsaved:
        found = sheets.get(quote.bid_id) if quote.bid_id else None
        table = quotes.table_from(found, quote.added_lines)
        if table is not None and table.has_totals:
            totals[quote.id] = table.total_ht_cents
    return totals


def quote_total(db: Session, quote: Quote) -> int | None:
    return totals_of(db, [quote])[quote.id]


def quote_out(
    db: Session, quote: Quote, labour: int | None, today: date, known: Around | None = None
) -> CrmQuoteOut:
    """``known``: what the quotes of the list lean on, already read."""
    known = known or around(db, [quote])
    bid = known.bids.get(quote.bid_id) if quote.bid_id else None
    found = known.sheets.get(bid.id) if bid else None
    base = quotes.quote_from(quote, found)
    client = known.clients.get(quote.client_id) if quote.client_id else None
    lines = quote.added_lines
    has_file = found is not None
    margin = None if has_file else quote_margin_bp(lines, labour)
    missing = not has_file and any(
        line_cost_cents(line, labour) is None for line in lines if not line.get("option")
    )
    until = valid_until(quote.issued_on, quote.validity_days)
    sent = quote.sent_at.astimezone(PARIS) if quote.sent_at else None
    return CrmQuoteOut(
        **base.model_dump(),
        client_id=quote.client_id,
        client_name=client.name if client else (bid.buyer_name if bid else None),
        site_id=quote.site_id,
        title=quote.title or (bid.title if bid else None),
        stage=quote.stage,
        sent_at=quote.sent_at,
        sent_to=quote.sent_to,
        decided_at=quote.decided_at,
        lost_reason=quote.lost_reason,
        issued_on=quote.issued_on,
        valid_until=until,
        flags=quote_flags(quote.stage, sent, until, today),
        margin_bp=margin,
        costs_missing=missing,
        bid_id=quote.bid_id,
        contract_id=known.contracts.get(quote.id),
        by_assistant=quote.by_assistant,
        source_file_id=quote.source_file_id,
    )


def one_quote(db: Session, quote_id: uuid.UUID) -> CrmQuoteOut:
    quote = get_quote(db, quote_id)
    out = quote_out(db, quote, pricing_svc.labour_cost(db, quote.org_id), _today())
    return quote_links.with_answer(db, quote, out)


def _stats(items: list[CrmQuoteOut], today: date) -> CrmQuoteStatsOut:
    since = datetime.now(UTC) - YEAR_WINDOW
    pending = [i for i in items if i.stage == "sent"]
    decided = [i for i in items if i.decided_at is not None and i.decided_at >= since]
    accepted = [i for i in decided if i.stage == "accepted"]
    lost = [i for i in decided if i.stage == "lost"]
    this_year = [
        i
        for i in items
        if i.stage == "accepted"
        and i.decided_at is not None
        and i.decided_at.astimezone(PARIS).year == today.year
    ]
    # weighted by the totals: a big quote counts more than a small one
    average = weighted_margin_bp([(i.margin_bp, i.total_ht_cents) for i in accepted])
    return CrmQuoteStatsOut(
        pending_count=len(pending),
        pending_ht_cents=sum(i.total_ht_cents or 0 for i in pending),
        accepted_year_ht_cents=sum(i.total_ht_cents or 0 for i in this_year),
        success_rate_bp=success_rate_bp(len(accepted), len(lost)),
        average_margin_bp=average,
    )


def quote_day(quote: Quote) -> date:
    """The date of a quote: its document's, or the day it was written until it has one."""
    return quote.issued_on or quote.created_at.astimezone(PARIS).date()


def list_quotes(
    db: Session,
    org_id: uuid.UUID,
    stage: str | None = None,
    client_id: uuid.UUID | None = None,
    q: str | None = None,
    start: date | None = None,
    end: date | None = None,
) -> CrmQuotesOut:
    """Every quote of the company, newest first; the figures cover the client asked for (or
    all), whatever the stage, the words or the dates shown."""
    query = select(Quote).where(Quote.org_id == org_id).order_by(Quote.created_at.desc())
    if client_id is not None:
        query = query.where(Quote.client_id == client_id)
    labour = pricing_svc.labour_cost(db, org_id)
    today = _today()
    rows = list(db.scalars(query))
    known = around(db, rows)
    items = [quote_out(db, row, labour, today, known) for row in rows]
    return CrmQuotesOut(
        stats=_stats(items, today),
        items=[
            i
            for i, row in zip(items, rows, strict=True)
            if (stage is None or i.stage == stage)
            and matches(q, [i.number, i.title, i.client_name])
            and within(quote_day(row), start, end)
        ],
    )


# ---------- writing ------------------------------------------------------------------------


def _audit(db: Session, user: User, action: str, quote: Quote, meta: dict[str, object]) -> None:
    db.add(
        AuditLog(
            org_id=quote.org_id,
            user_id=user.id,
            action=action,
            entity="quote",
            entity_id=quote.id,
            meta=meta,
        )
    )


def _make_files(db: Session, user: User, quote: Quote, action: str, queue: JobQueue) -> None:
    """The Word and PDF made (again) by the worker: free, nothing is read."""
    quote.status, quote.error = "drafting", None
    quote.updated_at = datetime.now(UTC)
    if quote.mail_waiting is not None:  # changed since the « oui »: it does not leave by itself
        follow.tell(db, uuid.UUID(quote.mail_waiting["work"]), CHANGED.format(quote.number))
        quote.mail_waiting = None
    db.flush()
    set_job_status(db, quotes.JOB_DRAFT, quote.id, "done")  # one still under way gives way
    db.add(Job(kind=quotes.JOB_DRAFT, ref_id=quote.id, org_id=quote.org_id, status="pending"))
    _audit(db, user, action, quote, {"number": quote.number})
    db.commit()
    quotes._enqueue(db, quote, False, queue)


def create_quote(
    db: Session,
    user: User,
    data: CrmQuoteIn,
    queue: JobQueue,
    *,
    by_assistant: bool = False,
    then: Callable[[Quote], None] | None = None,
) -> CrmQuoteOut:
    """``then``: what is written with the quote, in the same go (the request it answers)."""
    credits.lock_org(db, user.org_id)  # a second click waits here; numbers never collide
    client = client_for(db, data.client_id)
    site_id = site_for(db, client, data.site_id)
    quote = Quote(
        org_id=user.org_id,
        client_id=client.id,
        site_id=site_id,
        title=data.title,
        stage="draft",
        year=_today().year,
        inclusions=[],
        added_lines=[],
        global_price=data.global_price,
        created_by=user.id,
        by_assistant=by_assistant,
        **{**quotes.starting_terms(settings_row(db, user.org_id)), **data.terms()},
    )
    quotes.number_new(db, quote, data.number)
    quotes._apply(db, quote, data.lines, data.global_price)
    if then is not None:
        db.flush()
        then(quote)
    _make_files(db, user, quote, "create", queue)
    return one_quote(db, quote.id)


def update_quote(
    db: Session,
    user: User,
    quote_id: uuid.UUID,
    data: CrmQuoteIn,
    queue: JobQueue,
    *,
    making: bool = False,
) -> CrmQuoteOut:
    """``making``: even while its files are being made (the assistant, just after it wrote the
    quote): the work under way sees the change and leaves it to the next one (ADR-083)."""
    credits.lock_org(db, user.org_id)
    quote = get_quote(db, quote_id)
    db.refresh(quote, with_for_update=True)
    if quote.bid_id is not None:
        raise ApiError(409, "in_dossier", IN_DOSSIER)
    refuse_if_signed(db, quote)
    under_way = quote.updated_at >= datetime.now(UTC) - quotes.STALE_AFTER
    if quote.status == "drafting" and under_way and not making:
        raise ApiError(409, "busy", "Le devis est en cours de préparation : réessayez.")
    client = client_for(db, data.client_id, keep=quote.client_id)
    quote.site_id = site_for(db, client, data.site_id)
    quote.client_id, quote.title = client.id, data.title
    for name, value in data.terms().items():
        setattr(quote, name, value)
    if quote.dated_on is not None and data.dated_on is not None:  # a quote imported (ADR-080)
        quote.dated_on = data.dated_on
    quotes._set_number(db, quote, data.number)
    quotes._apply(db, quote, data.lines, data.global_price)
    _make_files(db, user, quote, "update", queue)
    return one_quote(db, quote.id)


def copy_quote(
    db: Session, user: User, quote_id: uuid.UUID, data: QuoteCopyIn, queue: JobQueue
) -> CrmQuoteOut:
    """« Copier »: a new draft with the same object, lines, VAT, validity and global price, for
    the same client or another one, under the next number; its files made again."""
    credits.lock_org(db, user.org_id)  # a second click waits here; numbers never collide
    source = get_quote(db, quote_id)
    if source.bid_id is not None:
        raise ApiError(409, "in_dossier", IN_DOSSIER)
    client_id = data.client_id or source.client_id
    if client_id is None:
        raise ApiError(409, "no_client", "Choisissez le client du nouveau devis.")
    client = client_for(db, client_id)
    quote = Quote(
        org_id=user.org_id,
        client_id=client.id,
        site_id=source.site_id if client.id == source.client_id else None,
        title=source.title,
        stage="draft",
        year=_today().year,
        inclusions=list(source.inclusions),
        added_lines=[dict(line) for line in source.added_lines],
        validity_days=source.validity_days,
        vat_bp=source.vat_bp,
        deposit_bp=source.deposit_bp,
        global_price=source.global_price,
        created_by=user.id,
    )
    quotes.number_new(db, quote, None)
    db.flush()
    _audit(db, user, "copy", source, {"to": str(quote.id)})
    _make_files(db, user, quote, "create", queue)
    return one_quote(db, quote.id)


def delete_quote(db: Session, user: User, quote_id: uuid.UUID, storage: ObjectStorage) -> None:
    """Only a draft goes, with its files: a quote sent, or from which something was made, stays."""
    credits.lock_org(db, user.org_id)
    quote = get_quote(db, quote_id)
    if quote.bid_id is not None:
        raise ApiError(409, "in_dossier", IN_DOSSIER)
    if quote.stage != "draft":
        raise ApiError(409, "quote_not_draft", NOT_DRAFT)
    made = (CrmContract, CrmProject, CrmInvoice)
    if any(db.scalar(select(m.id).where(m.quote_id == quote.id).limit(1)) for m in made):
        raise ApiError(409, "quote_used", USED)
    made_files = (quote.file_id, quote.docx_file_id, quote.zip_file_id, quote.source_file_id)
    files = [f for f in made_files if f] + signed_files(db, quote.id)
    _audit(db, user, "delete", quote, {"number": quote.number})
    set_job_status(db, quotes.JOB_DRAFT, quote.id, "done")  # nothing left to prepare
    db.delete(quote)
    db.commit()
    for file_id in files:
        record = db.get(File, file_id)
        if record is not None:
            delete_file(db, user, record, storage)


def set_stage(db: Session, user: User, quote_id: uuid.UUID, data: StageIn) -> CrmQuoteOut:
    """Where the sale stands: sent (its files made), accepted, lost (with why), or a draft
    again (the dates and the reason cleared)."""
    quote = quote_links.locked(db, quote_id)
    now = datetime.now(UTC)
    if data.stage == "sent":
        refuse_if_signed(db, quote)
        if quote.status != "ready":
            raise ApiError(409, "not_ready", quotes.NOT_READY)
        quote.sent_at, quote.decided_at, quote.lost_reason = now, None, None
    elif data.stage == "draft":
        quote.sent_at, quote.decided_at, quote.lost_reason = None, None, None
        quote.sent_to = None
        take_back(db, quote)
    elif data.stage != "accepted" or signed(db, quote) is None:  # its date is the signature's
        quote.decided_at, quote.lost_reason = now, data.lost_reason
    quote.stage = data.stage
    _audit(db, user, "stage", quote, data.model_dump(exclude_none=True))
    db.commit()
    return one_quote(db, quote.id)
