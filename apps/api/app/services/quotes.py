"""The company's own quote for a consultation (ADR-052).

« Préparer le devis » (paid when a CCTP is read): the AI lists « Prestations comprises » from
the CCTP pages that name the rubriques priced, each bullet citing its page; the worker then
writes the quote in Word and PDF. Changing the validity, the VAT or the bullets only rebuilds
the files (free). The table always comes from the « Prix » tab: a quote waits for every price.
"""

import io
import logging
import uuid
import zipfile
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.prompts import load_prompt
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.models import (
    AuditLog,
    Bid,
    CrmClient,
    CrmContact,
    CrmSite,
    DceFile,
    DcePage,
    DceVersion,
    File,
    Job,
    Organization,
    OrgBillingSettings,
    PriceSheet,
    Quote,
    User,
)
from app.domain.pricing import Priced, PriceLine
from app.domain.quote import (
    InclusionsOut,
    Page,
    QuoteTable,
    fingerprint,
    keep_sourced,
    next_number,
    pick_pages,
    quote_table,
    terms,
    vat_of,
    with_added,
)
from app.exports.commercial_docx import place, where
from app.exports.pdf import PdfConverter, PdfUnavailable
from app.exports.quote_docx import QuoteDocData, build_quote
from app.modules import has_module
from app.schemas.files import DownloadUrlOut
from app.schemas.quotes import (
    AddedLineIn,
    AddedLineOut,
    InclusionItem,
    QuoteOut,
    QuoteSettingsIn,
    QuoteStateOut,
)
from app.services import bid_facts, credits, numbers
from app.services import pricing as pricing_svc
from app.services.crm_billing_settings import settings_row
from app.services.crm_clients import ensure_bid_client
from app.services.document_look import look_of, quote_seller
from app.services.documents import DOCX_MIME, PARIS
from app.services.files import delete_file, discard_object, store_generated
from app.services.jobs import set_job_status
from app.services.quote_signature import refuse_if_signed
from app.storage.objects import ObjectStorage
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.quotes")

JOB_DRAFT = "draft_quote"
TASK = "quote_draft"
PROMPT = "devis_prestations"
PDF_MIME = "application/pdf"
ZIP_MIME = "application/zip"
STALE_AFTER = timedelta(minutes=15)

NOT_CONSULTATION = "Le devis se prépare dans une consultation."
NO_PRICES = (
    "Lisez le fichier de prix dans l'onglet Prix, ou ajoutez ci-dessous les lignes de votre "
    "devis (devis forfaitaire)."
)
NOTHING_PRICED = "Aucune rubrique n'est chiffrée : reprenez-en une dans l'onglet Prix."
NOT_READY = "Le devis n'est pas prêt."
NO_PDF = "Le PDF n'a pas pu être fait : téléchargez le Word."
QUEUE_DOWN = "File d'attente indisponible : réessayez."
PROVIDER_DOWN = "Service d'IA indisponible : réessayez."
FAILED = "Le devis n'a pas pu être préparé : réessayez."
INTERRUPTED = "La préparation du devis a été interrompue : réessayez."


# ---------- what the quote is made of -------------------------------------------------------


PricedSheet = tuple[PriceSheet, list[PriceLine], Priced]


def sheets_of(db: Session, bids: Sequence[Bid]) -> dict[uuid.UUID, PricedSheet]:
    """The price file each dossier's quote is made from: the ready one with the largest total
    (a BPU without quantities totals nothing; a DQE of the same lines does). A dossier without
    any is not there."""
    best: dict[uuid.UUID, PricedSheet] = {}
    files = pricing_svc.price_files_of(db, [b.id for b in bids])
    of_file = {f.id: bid_id for bid_id, found in files.items() for f in found}
    if not of_file:
        return best
    sheets = db.scalars(
        select(PriceSheet)
        .where(PriceSheet.dce_file_id.in_(of_file), PriceSheet.status == "ready")
        .order_by(PriceSheet.created_at)
    ).all()
    rates = {o: pricing_svc.rates_of(db, o) for o in {s.org_id for s in sheets}}
    for sheet in sheets:
        bid_id = of_file[sheet.dce_file_id]
        lines, priced = pricing_svc.priced_sheet(db, sheet, rates[sheet.org_id])
        if bid_id not in best or priced.total_cents > best[bid_id][2].total_cents:
            best[bid_id] = (sheet, lines, priced)
    return best


def _sheet(db: Session, bid: Bid) -> PricedSheet | None:
    return sheets_of(db, [bid]).get(bid.id)


def get_quote(db: Session, bid: Bid) -> Quote | None:
    return db.scalar(select(Quote).where(Quote.bid_id == bid.id))


def table_from(found: PricedSheet | None, added: list[dict[str, Any]]) -> QuoteTable | None:
    """A quote's table: the price file's lines, then the lines the company typed (30/11); the
    typed lines alone make a lump-sum quote, or one of the CRM (ADR-058). None when there is
    neither."""
    if found is None and not added:
        return None
    return with_added(quote_table(found[1], found[2]) if found else None, added)


def table_of(db: Session, quote: Quote, bid: Bid | None) -> QuoteTable | None:
    """The table of any quote: its dossier's, else its typed lines alone."""
    return table_from(_sheet(db, bid) if bid is not None else None, quote.added_lines)


def _added_of(db: Session, bid: Bid) -> list[dict[str, Any]]:
    quote = get_quote(db, bid)
    return list(quote.added_lines) if quote is not None else []


def blocking(
    db: Session, bid: Bid, added: list[dict[str, Any]] | None = None
) -> tuple[str, str] | None:
    """(code, message) when no quote can be prepared now. ``added``: the typed lines about to
    be saved (else the quote's own)."""
    if bid.kind != "consultation":
        return "not_consultation", NOT_CONSULTATION
    return blocked_by(_sheet(db, bid), _added_of(db, bid) if added is None else added)


def blocked_by(found: PricedSheet | None, added: list[dict[str, Any]]) -> tuple[str, str] | None:
    """(code, message) when a consultation's prices make no quote yet."""
    if found is None:
        return None if added else ("no_prices", NO_PRICES)
    _, lines, priced = found
    if priced.missing_count:
        left = [f"{n} prix" for n in (priced.missing_prices,) if n]
        if n := priced.missing_quantities:
            left.append(f"{n} quantité{'s' if n > 1 else ''}")
        return "prices_missing", f"Il reste {' et '.join(left)} à saisir dans l'onglet Prix."
    if not quote_table(lines, priced).rows and not any(not a.get("option") for a in added):
        return "nothing_priced", NOTHING_PRICED
    return None


def _cctp_pages(db: Session, bid: Bid) -> list[Page]:
    version = db.scalars(
        select(DceVersion)
        .where(DceVersion.bid_id == bid.id, DceVersion.status == "ready")
        .order_by(DceVersion.version.desc())
    ).first()
    if version is None:
        return []
    rows = db.execute(
        select(DceFile.path, DcePage.page, DcePage.text)
        .join(DcePage, DcePage.dce_file_id == DceFile.id)
        .where(DceFile.dce_version_id == version.id, DceFile.detected_kind == "cctp")
        .order_by(DceFile.path, DcePage.page)
    ).all()
    return [Page(path.rsplit("/", 1)[-1], page, text) for path, page, text in rows if text.strip()]


def _pages_to_send(db: Session, bid: Bid, table: QuoteTable) -> list[Page]:
    words = terms([r.section for r in table.rows] + [r.label for r in table.rows])
    return pick_pages(_cctp_pages(db, bid), words)


# ---------- reading ------------------------------------------------------------------------


def quote_out(db: Session, bid: Bid | None, quote: Quote) -> QuoteOut:
    return quote_from(quote, _sheet(db, bid) if bid is not None else None)


def quote_from(quote: Quote, found: PricedSheet | None) -> QuoteOut:
    """A quote as the screens show it, the price file of its dossier already read."""
    table = table_from(found, quote.added_lines)
    ht = table.total_ht_cents if table and table.has_totals else None
    vat = vat_of(ht, quote.vat_bp) if ht is not None else None
    stale = (
        table is not None and quote.status == "ready" and quote.priced_hash != fingerprint(table)
    )
    return QuoteOut(
        id=quote.id,
        number=quote.number,
        proposed_number=quote.base_number,
        status=quote.status,
        error=quote.error,
        inclusions=[InclusionItem.model_validate(i) for i in quote.inclusions],
        validity_days=quote.validity_days,
        vat_bp=quote.vat_bp,
        deposit_bp=quote.deposit_bp,
        total_ht_cents=ht,
        vat_cents=vat,
        total_ttc_cents=ht + vat if ht is not None and vat is not None else None,
        options_total_cents=table.options_cents if table else 0,
        has_pdf=quote.file_id is not None,
        has_docx=quote.docx_file_id is not None,
        stale=stale,
        added_lines=[AddedLineOut.model_validate(a) for a in quote.added_lines],
        global_price=quote.global_price,
        updated_at=quote.updated_at,
    )


def quote_state(db: Session, bid: Bid) -> QuoteStateOut:
    quote = get_quote(db, bid)
    blocked = blocking(db, bid)
    proposed = None
    if quote is None:
        proposed = next_quote_number(db, settings_row(db, bid.org_id))
    return QuoteStateOut(
        quote=quote_out(db, bid, quote) if quote is not None else None,
        blocking=blocked[1] if blocked else None,
        blocking_code=blocked[0] if blocked else None,
        cctp=bool(_cctp_pages(db, bid)),
        next_number=proposed,
        price_file=_sheet(db, bid) is not None,
    )


# ---------- preparing (paid when the CCTP is read) ----------------------------------------


def close_stale(db: Session, quote: Quote) -> None:
    """A preparation left for dead: failed, its credit given back (caller commits)."""
    quote.status, quote.error = "error", INTERRUPTED
    set_job_status(db, JOB_DRAFT, quote.id, "error", INTERRUPTED)


def _set_number(db: Session, quote: Quote, number: str | None) -> None:
    """The company's own number (25/11), never one another quote of the company already has
    (typed, or its number in the series); empty, or the number proposed: the one of the series,
    whose next it takes when it had none."""
    if number is None:
        return
    if quote.base_number is None:
        row = settings_row(db, quote.org_id)
        with db.no_autoflush:  # not counted among the others
            seq, proposed = numbers.upcoming(db, row, "quote", quote.year)
        if number in ("", proposed):  # a page sends back the number it was proposed
            quote.seq, quote.base_number = seq, proposed
    if number in ("", quote.base_number):
        quote.custom_number = None
        return
    wanted = number.casefold()
    for other in db.scalars(select(Quote).where(Quote.id != quote.id)):
        # its number in the series too: it comes back when the other quote's field is emptied
        for taken in (other.number, other.base_number):
            if taken and taken.casefold() == wanted:
                title = other.title or (db.get_one(Bid, other.bid_id).title if other.bid_id else "")
                raise ApiError(
                    409,
                    "number_taken",
                    f"Le numéro {taken} est déjà celui du devis « {title} ».",
                )
    quote.custom_number = number


def number_new(db: Session, quote: Quote, number: str | None) -> None:
    """The number of a new quote: the one typed, else the one after the company's own last one
    (30/11), else the next of its series."""
    db.add(quote)
    db.flush()
    if number is None:
        row = settings_row(db, quote.org_id)
        number = following_number(db, row, datetime.now(PARIS).year, but=quote.id)[0]
    _set_number(db, quote, number or "")


def next_quote_number(db: Session, row: OrgBillingSettings) -> str:
    """The number the next quote would take now."""
    year = datetime.now(PARIS).year
    return following_number(db, row, year)[0] or numbers.upcoming(db, row, "quote", year)[1]


def following_number(
    db: Session, row: OrgBillingSettings, year: int, but: uuid.UUID | None = None
) -> tuple[str | None, str | None]:
    """The number after the company's own last one (30/11), and that one: « EG-2026-119 » after
    « EG-2026-118 », skipping one already taken. Nothing when its last quote has a number of
    the series, or was made before the settings took over (ADR-090)."""
    quotes = sorted(  # by their own date: an old quote imported today is not the last one
        db.scalars(select(Quote).where(Quote.org_id == row.org_id, Quote.id != but)),
        key=lambda q: (q.dated_on or q.created_at.astimezone(PARIS).date(), q.created_at),
        reverse=True,
    )
    last = quotes[0] if quotes else None
    if last is None or not last.custom_number:
        return None, None
    if row.quotes_from is not None and last.created_at < row.quotes_from:
        return None, None
    taken = {n.casefold() for q in quotes for n in (q.number, q.base_number) if n}
    candidate = next_number(last.custom_number, last.year, year)
    for _ in range(200):
        if candidate is None or candidate.casefold() not in taken:
            return candidate, last.custom_number if candidate else None
        candidate = next_number(candidate, year, year)
    return None, None


def _apply(
    db: Session,
    quote: Quote,
    added_lines: list[AddedLineIn] | None,
    global_price: bool | None,
) -> None:
    """The typed lines and the « prix global » box, as sent; the lines ticked « Garder dans ma
    liste de prix » join « Ma liste de prix » (same name and unit: its price follows)."""
    if added_lines is not None:
        quote.added_lines = [line.stored() for line in added_lines]  # a new list: saved
        for line in added_lines:
            if line.keep:
                pricing_svc.keep_service(
                    db, quote.org_id, line.label, line.unit, line.price_cents, line.cost_cents
                )
    if global_price is not None:
        quote.global_price = global_price


def starting_terms(row: OrgBillingSettings) -> dict[str, int]:
    """What a new quote starts with (« Devis et factures »): its validity, VAT and deposit."""
    return {
        "validity_days": row.quote_validity_days,
        "vat_bp": 0 if row.vat_regime == "franchise" else row.quote_vat_bp,
        "deposit_bp": row.quote_deposit_bp,
    }


def start_quote(
    db: Session,
    user: User,
    bid: Bid,
    summarize: bool,
    queue: JobQueue,
    number: str | None = None,
    added_lines: list[AddedLineIn] | None = None,
    global_price: bool | None = None,
) -> QuoteOut:
    credits.lock_org(db, bid.org_id)  # a second click waits here; numbers never collide
    quote = get_quote(db, bid)
    if quote is not None:
        db.refresh(quote, with_for_update=True)  # the client may be answering it (ADR-093)
        refuse_if_signed(db, quote)
    added = (
        [line.stored() for line in added_lines]
        if added_lines is not None
        else (list(quote.added_lines) if quote is not None else [])
    )
    blocked = blocking(db, bid, added)
    if blocked is not None:
        code, message = blocked
        raise ApiError(422 if code == "not_consultation" else 409, code, message)
    if quote is not None and quote.status == "drafting":
        if quote.updated_at >= datetime.now(UTC) - STALE_AFTER:
            return quote_out(db, bid, quote)  # already on its way: never charged twice
        close_stale(db, quote)
    if quote is None:
        year = datetime.now(UTC).astimezone(PARIS).year
        quote = Quote(
            org_id=bid.org_id,
            bid_id=bid.id,
            year=year,
            inclusions=[],
            added_lines=[],
            global_price=False,
            created_by=user.id,
            **starting_terms(settings_row(db, bid.org_id)),
        )
        number_new(db, quote, number)
    else:
        _set_number(db, quote, number)
    _apply(db, quote, added_lines, global_price)
    org = db.get_one(Organization, bid.org_id)
    if has_module(org, "crm"):  # the buyer becomes a client of the CRM (ADR-058)
        quote.client_id = ensure_bid_client(db, bid).id
    table = table_of(db, quote, bid)
    assert table is not None  # not blocked
    paid = summarize and bool(_pages_to_send(db, bid, table))
    quote.status, quote.error = "drafting", None
    quote.updated_at = datetime.now(UTC)
    db.flush()
    db.add(Job(kind=JOB_DRAFT, ref_id=quote.id, org_id=bid.org_id, status="pending"))
    db.add(
        AuditLog(
            user_id=user.id,
            action="draft_quote",
            entity="quote",
            entity_id=quote.id,
            meta={"number": quote.number, "cctp": paid},
        )
    )
    bid_facts.begun(bid)
    if paid:
        credits.charge(db, org, TASK, user_id=user.id, bid_id=bid.id, ref_id=quote.id)
    db.commit()
    _enqueue(db, quote, summarize and paid, queue)
    return quote_out(db, bid, quote)


def update_quote(
    db: Session, user: User, bid: Bid, data: QuoteSettingsIn, queue: JobQueue
) -> QuoteOut:
    """New validity, VAT or bullets: the files are made again, for free."""
    credits.lock_org(db, bid.org_id)
    quote = get_quote(db, bid)
    if quote is None:
        raise ApiError(404, "not_found", "Aucun devis pour ce dossier.")
    db.refresh(quote, with_for_update=True)  # the client may be answering it (ADR-093)
    refuse_if_signed(db, quote)
    if quote.status == "drafting" and quote.updated_at >= datetime.now(UTC) - STALE_AFTER:
        raise ApiError(409, "busy", "Le devis est en cours de préparation : réessayez.")
    added = (
        [line.stored() for line in data.added_lines]
        if data.added_lines is not None
        else list(quote.added_lines)
    )
    blocked = blocking(db, bid, added)
    if blocked is not None:
        raise ApiError(409, blocked[0], blocked[1])
    _apply(db, quote, data.added_lines, data.global_price)
    if data.validity_days is not None:
        quote.validity_days = data.validity_days
    if data.vat_bp is not None:
        quote.vat_bp = data.vat_bp
    if data.deposit_bp is not None:
        quote.deposit_bp = data.deposit_bp
    if data.inclusions is not None:
        quote.inclusions = [i.model_dump() for i in data.inclusions]  # a new list: saved
    _set_number(db, quote, data.number)
    quote.status, quote.error = "drafting", None
    quote.updated_at = datetime.now(UTC)
    db.add(Job(kind=JOB_DRAFT, ref_id=quote.id, org_id=bid.org_id, status="pending"))
    db.add(
        AuditLog(
            user_id=user.id,
            action="update",
            entity="quote",
            entity_id=quote.id,
            meta=data.model_dump(
                mode="json", exclude_none=True, exclude={"inclusions", "added_lines"}
            ),
        )
    )
    db.commit()
    _enqueue(db, quote, False, queue)
    return quote_out(db, bid, quote)


def _enqueue(db: Session, quote: Quote, summarize: bool, queue: JobQueue) -> None:
    try:
        queue.enqueue_draft_quote(quote.id, summarize)
    except Exception:
        logger.exception("could not enqueue quote %s", quote.id)
        _fail(db, quote, QUEUE_DOWN)


def _fail(db: Session, quote: Quote, message: str) -> None:
    quote.status, quote.error = "error", message
    set_job_status(db, JOB_DRAFT, quote.id, "error", message)  # gives the credit back
    db.commit()


def _summarize(db: Session, quote: Quote, bid: Bid, org: Organization, table: QuoteTable) -> None:
    sent = _pages_to_send(db, bid, table)
    if not sent:
        quote.inclusions = []
        return
    rubriques: dict[str, list[str]] = {}
    for r in table.rows:
        rubriques.setdefault(r.section or "Sans rubrique", []).append(f"{r.label} ({r.unit})")
    listed = "\n".join(f"{s} : {', '.join(labels)}" for s, labels in rubriques.items())
    passages = "\n\n".join(f"[{p.file} p.{p.page}]\n{p.text.strip()}" for p in sent)
    prompt = load_prompt(PROMPT)
    system, user_msg = prompt.render(
        company=org.name,
        rubriques=listed.replace("</rubriques", "‹/rubriques"),
        passages=passages.replace("</passages", "‹/passages"),
    )
    result = llm.complete(
        db,
        org_id=org.id,
        task=TASK,
        bid_id=bid.id,
        prompt_version=prompt.version,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user_msg}],
        response_model=InclusionsOut,
        max_tokens=3_000,
    )
    quote.inclusions = keep_sourced(result.data.inclusions, sent)


def _buyer(db: Session, quote: Quote, bid: Bid | None) -> dict[str, Any]:
    """Who the quote is for: what its dossier says, else the CRM client, its first contact and
    where the work is done."""
    if bid is not None:
        address = [x.strip() for x in (bid.client_address or "").splitlines() if x.strip()]
        site = bid.site_address if bid.site_address != bid.client_address else None
        return {
            "name": bid.buyer_name,
            "contact": bid.contact_name,
            "address": address,
            "phone": bid.contact_phone,
            "email": bid.contact_email,
            "site": site,
        }
    client = db.get(CrmClient, quote.client_id) if quote.client_id else None
    if client is None:
        return {}
    first = db.scalars(
        select(CrmContact)
        .where(CrmContact.client_id == client.id)
        .order_by(CrmContact.created_at)
        .limit(1)
    ).first()
    spot = db.get(CrmSite, quote.site_id) if quote.site_id else None
    home = {
        "address_line": client.address_line,
        "postal_code": client.postal_code,
        "city": client.city,
    }
    fields = ("name", "address_line", "postal_code", "city")
    return {
        "name": client.name,
        "contact": first.name if first else None,
        "address": place(home),
        "phone": (first.phone if first else None) or client.phone,
        "email": (first.email if first else None) or client.email,
        "site": where({f: getattr(spot, f) for f in fields} if spot else None, home),
    }


def _doc_data(
    db: Session,
    quote: Quote,
    bid: Bid | None,
    org: Organization,
    table: QuoteTable,
    storage: ObjectStorage,
    issued: date,
    *,
    client_file: bool = True,
) -> QuoteDocData:
    row = settings_row(db, org.id)
    return QuoteDocData(
        number=quote.number,
        issued=issued,
        validity_days=quote.validity_days,
        vat_bp=quote.vat_bp,
        seller=quote_seller(org, row),
        buyer=_buyer(db, quote, bid),
        subject=bid.title if bid is not None else (quote.title or "Devis"),
        reference=(bid.lot_label or bid.reference) if bid is not None else None,
        inclusions=list(quote.inclusions),
        table=table,
        look=look_of(db, org, row, storage),
        global_price=quote.global_price,
        client_file=client_file,
        mediator=_mediator(db, quote) if bid is None else None,
        franchise=row.vat_regime == "franchise",
        deposit_bp=quote.deposit_bp,
        terms=row.quote_terms,
        payment_methods=row.payment_methods,
    )


MEDIATOR_MISSING = "[À COMPLÉTER : médiateur de la consommation]"


def _mediator(db: Session, quote: Quote) -> str | None:
    """A quote of the CRM to a person names the consumer mediator (Code de la consommation,
    L. 616-1): the text of the billing settings, never invented."""
    client = db.get(CrmClient, quote.client_id) if quote.client_id else None
    if client is None or client.kind != "individual":
        return None
    settings = db.scalar(
        select(OrgBillingSettings).where(OrgBillingSettings.org_id == quote.org_id)
    )
    text = (settings.mediator or "").strip() if settings is not None else ""
    return text or MEDIATOR_MISSING


def _written(quote: Quote) -> tuple[object, ...]:
    """What the company wrote in it: its files are made from this."""
    return (
        quote.number,
        quote.title,
        quote.client_id,
        quote.site_id,
        quote.added_lines,
        quote.vat_bp,
        quote.deposit_bp,
        quote.validity_days,
        quote.global_price,
        quote.dated_on,
    )


def run_draft_quote(
    db: Session,
    quote_id: uuid.UUID,
    storage: ObjectStorage,
    converter: PdfConverter,
    summarize: bool,
) -> None:
    quote = db.get(Quote, quote_id)
    if quote is None or quote.status != "drafting":
        return
    scope_session(db, quote.org_id)
    bid = db.get_one(Bid, quote.bid_id) if quote.bid_id else None  # None: a quote of the CRM
    org = db.get_one(Organization, quote.org_id)
    set_job_status(db, JOB_DRAFT, quote.id, "running")
    db.commit()
    asked = _written(quote)
    stored: list[str] = []
    previous = [f for f in (quote.file_id, quote.docx_file_id, quote.zip_file_id) if f]
    try:
        table = table_of(db, quote, bid)
        if table is None:
            raise ApiError(409, "no_prices", NO_PRICES)
        found = _sheet(db, bid) if bid is not None else None
        if summarize and bid is not None:
            _summarize(db, quote, bid, org, table)
        made_at = datetime.now(UTC)  # the quote's date, and newer than its prices
        issued = quote.dated_on or made_at.astimezone(PARIS).date()
        docx = build_quote(
            _doc_data(db, quote, bid, org, table, storage, issued, client_file=found is not None)
        ).to_bytes()
        name = f"Devis {quote.number}"
        entries: list[tuple[str, bytes]] = [(f"{name}.docx", docx)]
        pdf: bytes | None = None
        try:
            pdf = converter.convert(docx)
        except PdfUnavailable as exc:
            logger.warning("quote %s: no PDF (%s)", quote.id, exc)
        else:
            entries.append((f"{name}.pdf", pdf))
        if found is not None:  # a lump-sum quote has no price file to hand back
            filled, filled_name = pricing_svc.filled_file(db, found[0], storage)
            suffix = "" if found[0].mode == "document" else " - rempli"  # a DPGF Pilao wrote
            entries.append((f"{filled_name}{suffix}.xlsx", filled))

        def store(data: bytes, mime: str, extension: str) -> File:
            record = store_generated(
                db, org, quote.created_by, data, name, mime, extension, storage
            )
            stored.append(record.storage_key)
            return record

        # once all are made: the first one stored holds the company until the end
        word = store(docx, DOCX_MIME, "docx")
        pdf_record = store(pdf, PDF_MIME, "pdf") if pdf is not None else None
        bundle = store(_zip(entries), ZIP_MIME, "zip")
        db.refresh(quote, with_for_update=True)  # held until it is ready: no change in between
        if _written(quote) != asked:  # changed meanwhile (ADR-083): its next work makes it
            db.rollback()
            for key in stored:
                discard_object(storage, key)
            return
        quote.updated_at, quote.issued_on = made_at, issued
        quote.total_ht_cents = table.total_ht_cents if table.has_totals else None
        quote.docx_file_id, quote.zip_file_id = word.id, bundle.id
        quote.priced_hash = fingerprint(table)
        quote.file_id = pdf_record.id if pdf_record else None
        quote.status, quote.error = "ready", None
        set_job_status(db, JOB_DRAFT, quote.id, "done")
        db.commit()
    except Exception as exc:
        db.rollback()
        for key in stored:
            discard_object(storage, key)
        if isinstance(exc, llm.LlmProviderError):
            message = PROVIDER_DOWN
        elif isinstance(exc, llm.LlmError):
            message = str(exc)
        elif isinstance(exc, ApiError):
            message = exc.message
        else:
            logger.exception("quote %s failed", quote_id)
            message = FAILED
        failed = db.get(Quote, quote_id)
        if failed is not None:  # None: deleted while its files were made
            _fail(db, failed, message)
        return
    for file_id in previous:
        record = db.get(File, file_id)
        if record is not None:
            delete_file(db, None, record, storage)


def _zip(entries: list[tuple[str, bytes]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for entry_name, data in entries:
            zf.writestr(entry_name, data)
    return buf.getvalue()


# ---------- downloads ----------------------------------------------------------------------


def download(db: Session, bid: Bid, fmt: str, storage: ObjectStorage) -> DownloadUrlOut:
    quote = get_quote(db, bid)
    if quote is None:
        raise ApiError(409, "not_ready", NOT_READY)
    return download_file(db, quote, fmt, storage)


def download_file(db: Session, quote: Quote, fmt: str, storage: ObjectStorage) -> DownloadUrlOut:
    """A signed link to the quote's Word, PDF or ZIP, once its files are made."""
    if quote.status != "ready":
        raise ApiError(409, "not_ready", NOT_READY)
    file_id = {"pdf": quote.file_id, "docx": quote.docx_file_id, "zip": quote.zip_file_id}[fmt]
    record = db.get(File, file_id) if file_id else None
    if record is None:
        raise ApiError(409, "no_pdf", NO_PDF)
    ttl = get_settings().signed_url_ttl_seconds
    url = storage.signed_download_url(record.storage_key, record.filename, ttl)
    return DownloadUrlOut(url=url, expires_in=ttl, file_id=record.id)
