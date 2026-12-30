"""Chiffrage (ADR-049): read the buyer's price file, take the company's hours, fill the file.

« Lire le fichier » (paid, in the background): the AI lists the lines to price, the server
keeps what the file confirms. The company then types hours or prices; Pilao computes with its
rates and hands back the buyer's own file, filled cell by cell. The hours also feed the memoir.
"""

import logging
import re
import unicodedata
import uuid
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.prompts import load_prompt
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.models import (
    AuditLog,
    Bid,
    ConsultationRead,
    DceFile,
    DcePage,
    DceVersion,
    File,
    Job,
    Organization,
    PriceService,
    PriceSheet,
    PricingRates,
    User,
)
from app.documents.convert import ConversionUnavailable, soffice_convert
from app.domain.dce import PRICE_KINDS
from app.domain.price_grid import PriceFileError, grid_text, read_workbook
from app.domain.pricing import (
    DocPriceReadOut,
    MatchOut,
    Priced,
    PriceLine,
    PriceReadOut,
    Rates,
    ServiceRef,
    asked_in_document,
    broken_links,
    complete_reading,
    compute,
    default_excluded,
    effective,
    fill_writes,
    hours_summary,
    parse_hours,
    parse_quantity,
    validate_document_lines,
    validate_lines,
    validate_matches,
)
from app.domain.surface_hours import line_refs
from app.exports.dpgf_xlsx import DpgfHeader, build_dpgf
from app.exports.xlsx_fill import XlsxFillError, fill_xlsx
from app.schemas.files import DownloadUrlOut
from app.schemas.pricing import (
    PriceFileOut,
    PriceLineOut,
    PriceSheetOut,
    PricesOut,
    RatesIn,
    RatesOut,
    ServiceOut,
    ServicesIn,
    SheetUpdateIn,
)
from app.services import bid_facts, credits
from app.services.assistant import follow
from app.services.files import delete_file, discard_object, store_generated
from app.services.jobs import set_job_status
from app.services.surface_estimates import (
    cadences_out,
    estimates_for,
    ready_sheets,
    surfaces_out,
)
from app.storage.objects import ObjectStorage
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.pricing")

JOB_READ = "read_prices"
TASK = "price_read"
PROMPT = "lecture_bordereau_prix"
DOCUMENT_PROMPT = "lecture_prix_document"  # a PDF or Word price file (25/11)
MAX_DOCUMENT_CHARS = 60_000
MATCH_PROMPT = "rapprochement_prestations"  # ADR-052
MATCH_FAILED = (
    "Le rapprochement avec votre liste de prix n'a pas abouti : saisissez les prix ou relisez "
    "le fichier."
)
MAX_OUTPUT_TOKENS = 32_000  # a 300-line DPGF answers with short lines (cells only)
STALE_AFTER = timedelta(minutes=15)  # past the queue's timeout (600 s): the reading is dead
FILLABLE = ("xlsx", "xlsm")
CONVERTIBLE = ("xls", "ods")
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

QUEUE_DOWN = "File d'attente indisponible : réessayez."
PROVIDER_DOWN = "Service d'IA indisponible : réessayez."
FAILED = "La lecture du fichier de prix n'a pas abouti : réessayez."
INTERRUPTED = "La lecture du fichier de prix a été interrompue : réessayez."
NO_LINES = "Pilao n'a trouvé aucune ligne à chiffrer dans ce fichier."
NOT_FILLABLE = (
    "Pilao n'a pas pu lire le texte de ce document : déposez la version Excel du bordereau, "
    "ou une version PDF où le texte se sélectionne."
)
NOT_READY = "Lisez d'abord le fichier de prix."
QUANTITY_GIVEN = "La quantité de cette ligne est donnée par l'acheteur : elle ne se change pas."


def _ext(path: str) -> str:
    return path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""


def _stem(path: str) -> str:
    name = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def fillable(path: str) -> bool:
    return _ext(path) in FILLABLE + CONVERTIBLE


def document_pages(db: Session, dce_file: DceFile) -> dict[int, str]:
    """The text of a document's pages (OCR included), as the DCE processing kept it."""
    rows = db.scalars(
        select(DcePage).where(DcePage.dce_file_id == dce_file.id).order_by(DcePage.page)
    )
    return {p.page: p.text for p in rows if p.text and p.text.strip()}


def readable(db: Session, dce_file: DceFile) -> bool:
    return fillable(dce_file.path) or bool(document_pages(db, dce_file))


# ---------- the company's rates -------------------------------------------------------------


def rates_row(db: Session, org_id: uuid.UUID) -> PricingRates | None:
    return db.scalar(select(PricingRates).where(PricingRates.org_id == org_id))


def rates_of(db: Session, org_id: uuid.UUID) -> Rates:
    row = rates_row(db, org_id)
    if row is None:
        return Rates(None, None, None, None)
    return Rates(row.hourly_rate_cents, row.night_pct, row.sunday_pct, row.holiday_pct)


def rates_out(db: Session, org_id: uuid.UUID) -> RatesOut:
    r = rates_of(db, org_id)
    return RatesOut(
        hourly_rate_cents=r.hourly_rate_cents,
        night_pct=r.night_pct,
        sunday_pct=r.sunday_pct,
        holiday_pct=r.holiday_pct,
        labour_cost_cents=labour_cost(db, org_id),
    )


def labour_cost(db: Session, org_id: uuid.UUID) -> int | None:
    """The hourly cost of the staff (CRM): the cost of an hour line of a quote."""
    row = rates_row(db, org_id)
    return row.labour_cost_cents if row is not None else None


def save_rates(db: Session, user: User, org_id: uuid.UUID, data: RatesIn) -> RatesOut:
    row = rates_row(db, org_id)
    if row is None:
        row = PricingRates(org_id=org_id)
        db.add(row)
    row.hourly_rate_cents = data.hourly_rate_cents
    if "labour_cost_cents" in data.model_fields_set:  # only the CRM's screens send it
        row.labour_cost_cents = data.labour_cost_cents
    row.night_pct, row.sunday_pct, row.holiday_pct = (
        data.night_pct,
        data.sunday_pct,
        data.holiday_pct,
    )
    db.add(AuditLog(user_id=user.id, action="update_rates", entity="pricing_rates", meta={}))
    db.commit()
    return rates_out(db, org_id)


# ---------- the price files of a dossier ----------------------------------------------------


def price_files_of(db: Session, bid_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, list[DceFile]]:
    """The BPU / DPGF / DQE of the latest processed DCE of each dossier."""
    found: dict[uuid.UUID, list[DceFile]] = {i: [] for i in bid_ids}
    if not found:
        return found
    latest = (
        select(DceVersion.id, DceVersion.bid_id)
        .ext(distinct_on(DceVersion.bid_id))
        .where(DceVersion.bid_id.in_(found), DceVersion.status == "ready")
        .order_by(DceVersion.bid_id, DceVersion.version.desc())
        .subquery()
    )
    rows = db.execute(
        select(latest.c.bid_id, DceFile)
        .join(DceFile, DceFile.dce_version_id == latest.c.id)
        .where(DceFile.detected_kind.in_(PRICE_KINDS))
        .order_by(DceFile.path)
    )
    for bid_id, dce_file in rows:
        found[bid_id].append(dce_file)
    return found


def price_files(db: Session, bid: Bid) -> list[DceFile]:
    """The BPU / DPGF / DQE of the latest processed DCE."""
    return price_files_of(db, [bid.id])[bid.id]


def _lines(sheet: PriceSheet) -> list[PriceLine]:
    return [PriceLine.from_dict(d) for d in sheet.lines]


def priced_sheet(
    db: Session, sheet: PriceSheet, rates: Rates | None = None
) -> tuple[list[PriceLine], Priced]:
    """The lines, each with the quantity it is counted with, and their prices.
    ``rates``: the company's, when they are already read (a list)."""
    lines = _lines(sheet)
    rates = rates or rates_of(db, sheet.org_id)
    excluded = set(sheet.excluded_sections or [])
    priced = compute(lines, sheet.entries, rates, sheet.rate_cents, excluded)
    return effective(lines, priced), priced


def sheet_out(db: Session, sheet: PriceSheet) -> PriceSheetOut:
    lines, priced = priced_sheet(db, sheet)
    by_id = {p.id: p for p in priced.lines}
    names = {str(s.id): s.name for s in services_of(db, sheet.org_id)}
    estimates = estimates_for(db, sheet)

    def service_name(line_id: str) -> str | None:
        entry = sheet.entries.get(line_id) or {}
        if by_id[line_id].source != "price":
            return None
        return names.get(str(entry.get("service_id") or ""))

    return PriceSheetOut(
        id=sheet.id,
        status=sheet.status,
        mode="document" if sheet.mode == "document" else "grid",
        error=sheet.error,
        warnings=sheet.warnings,
        notes=sheet.notes,
        rate_cents=sheet.rate_cents,
        lines=[
            PriceLineOut(
                id=ln.id,
                section=ln.section,
                label=ln.label,
                unit=ln.unit,
                quantity=None if ln.quantity is None else format(ln.quantity.normalize(), "f"),
                quantity_from=by_id[ln.id].quantity_from,
                hourly=ln.hourly,
                surcharge=ln.surcharge,
                option=ln.option,
                hours=None if by_id[ln.id].hours is None else str(sheet.entries[ln.id]["hours"]),
                price_cents=by_id[ln.id].price_cents,
                total_cents=by_id[ln.id].total_cents,
                source=by_id[ln.id].source,
                excluded=by_id[ln.id].source == "excluded",
                service_name=service_name(ln.id),
                estimate=estimates.get(ln.id),
            )
            for ln in lines
        ],
        total_cents=priced.total_cents,
        excluded_sections=list(sheet.excluded_sections or []),
        options_total_cents=priced.options_cents,
        missing_count=priced.missing_count,
        missing_prices=priced.missing_prices,
        missing_quantities=priced.missing_quantities,
    )


def shown_price_files(db: Session, bid: Bid) -> list[DceFile]:
    """The price files the company fills: an Excel file hides its PDF twin."""
    files = price_files(db, bid)
    excel_stems = {_stem(f.path) for f in files if fillable(f.path)}
    return [f for f in files if fillable(f.path) or _stem(f.path) not in excel_stems]


def prices_ready(db: Session, bid: Bid, files: list[DceFile]) -> bool:
    """Every price file read, and no line left to complete (the guided dossier's step)."""
    if not files:
        return False
    sheets = {
        s.dce_file_id: s
        for s in db.scalars(
            select(PriceSheet).where(
                PriceSheet.bid_id == bid.id,
                PriceSheet.dce_file_id.in_([f.id for f in files]),
                PriceSheet.status == "ready",
            )
        )
    }
    return all(
        f.id in sheets and priced_sheet(db, sheets[f.id])[1].missing_count == 0 for f in files
    )


def prices_for_bid(db: Session, bid: Bid) -> PricesOut:
    files = shown_price_files(db, bid)
    sheets = {
        s.dce_file_id: s
        for s in db.scalars(
            select(PriceSheet).where(
                PriceSheet.bid_id == bid.id, PriceSheet.dce_file_id.in_([f.id for f in files])
            )
        )
    }
    out = []
    for f in files:
        sheet = sheets.get(f.id)
        out.append(
            PriceFileOut(
                dce_file_id=f.id,
                path=f.path,
                kind=f.detected_kind,
                fillable=fillable(f.path),
                readable=readable(db, f),
                sheet=sheet_out(db, sheet) if sheet is not None else None,
            )
        )
    return PricesOut(
        rates=rates_out(db, bid.org_id),
        files=out,
        cadences=cadences_out(db, bid.org_id),
        surfaces=surfaces_out(db, bid),
    )


# ---------- reading (paid, in the background) -----------------------------------------------


def read_included(db: Session, bid: Bid) -> bool:
    """The reading of a consultation's documents also pays for one price file (25/11): until
    a price file read that way is reading or read. One that failed leaves it to the next."""
    if bid.kind != "consultation":
        return False
    read = db.scalar(select(ConsultationRead).where(ConsultationRead.bid_id == bid.id))
    if read is None or read.status != "ready":
        return False
    used = db.scalar(
        select(PriceSheet.id).where(
            PriceSheet.bid_id == bid.id,
            PriceSheet.included.is_(True),
            PriceSheet.status.in_(("reading", "ready")),
        )
    )
    return used is None


def close_stale(db: Session, sheet: PriceSheet) -> None:
    """A reading left for dead: failed, its credit given back (caller commits)."""
    sheet.status, sheet.error = "error", INTERRUPTED
    set_job_status(db, JOB_READ, sheet.id, "error", INTERRUPTED)
    follow.tell(db, sheet.id, INTERRUPTED)  # asked to the assistant (ADR-084)


def start_read(
    db: Session, user: User, bid: Bid, dce_file_id: uuid.UUID, queue: JobQueue
) -> PriceSheet:
    credits.lock_org(db, bid.org_id)  # a second click waits here, then finds the first one
    dce_file = next((f for f in price_files(db, bid) if f.id == dce_file_id), None)
    if dce_file is None:
        raise ApiError(404, "not_found", "Fichier de prix introuvable.")
    mode = "grid" if fillable(dce_file.path) else "document"
    if mode == "document" and not document_pages(db, dce_file):
        raise ApiError(422, "not_fillable", NOT_FILLABLE)
    sheet = db.scalar(select(PriceSheet).where(PriceSheet.dce_file_id == dce_file.id))
    if sheet is not None and sheet.status == "reading":
        if sheet.updated_at >= datetime.now(UTC) - STALE_AFTER:
            return sheet  # already on its way: never charged twice
        close_stale(db, sheet)
    included = read_included(db, bid)
    if sheet is None:
        sheet = PriceSheet(org_id=bid.org_id, bid_id=bid.id, dce_file_id=dce_file.id)
        db.add(sheet)
    sheet.status, sheet.error, sheet.created_by = "reading", None, user.id
    sheet.mode, sheet.included = mode, included
    db.flush()
    db.add(Job(kind=JOB_READ, ref_id=sheet.id, org_id=bid.org_id, status="pending"))
    db.add(
        AuditLog(
            user_id=user.id,
            action="read_prices",
            entity="price_sheet",
            entity_id=sheet.id,
            meta={"file": dce_file.path},
        )
    )
    if not included:
        credits.charge(
            db,
            db.get_one(Organization, bid.org_id),
            "price_read",
            user_id=user.id,
            bid_id=bid.id,
            ref_id=sheet.id,
        )
    db.commit()
    try:
        queue.enqueue_read_prices(sheet.id)
    except Exception:
        logger.exception("could not enqueue price reading %s", sheet.id)
        _fail(db, sheet, QUEUE_DOWN)
    return sheet


def _fail(db: Session, sheet: PriceSheet, message: str) -> None:
    sheet.status, sheet.error = "error", message
    set_job_status(db, JOB_READ, sheet.id, "error", message)  # gives the credit back
    db.commit()


def _source_bytes(
    db: Session, sheet: PriceSheet, dce_file: DceFile, storage: ObjectStorage
) -> tuple[bytes, bool]:
    """The .xlsx to read and fill: the buyer's, or its conversion (stored once)."""
    if sheet.source_file_id is not None:
        source = db.get(File, sheet.source_file_id)
        if source is not None:
            return storage.get(source.storage_key).read(), _ext(dce_file.path) in CONVERTIBLE
    original = db.get_one(File, dce_file.file_id)
    data = storage.get(original.storage_key).read()
    ext = _ext(dce_file.path)
    if ext in FILLABLE:
        sheet.source_file_id = original.id
        return data, False
    converted = soffice_convert(data, ext, "xlsx", get_settings().pdf_timeout_seconds)
    name = dce_file.path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    record = store_generated(
        db,
        db.get_one(Organization, sheet.org_id),
        None,
        converted,
        name,
        XLSX_MIME,
        "xlsx",
        storage,
    )
    sheet.source_file_id = record.id
    return converted, True


def _siblings(db: Session, sheet: PriceSheet, lock: bool = False) -> list[PriceSheet]:
    query = select(PriceSheet).where(
        PriceSheet.bid_id == sheet.bid_id, PriceSheet.id != sheet.id, PriceSheet.status == "ready"
    )
    return list(db.scalars(query.with_for_update() if lock else query))


def _file_name(db: Session, sheet: PriceSheet) -> str:
    return db.get_one(DceFile, sheet.dce_file_id).path.rsplit("/", 1)[-1]


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' if n > 1 else ''}"


def _read_grid(
    db: Session, sheet: PriceSheet, dce_file: DceFile, storage: ObjectStorage
) -> tuple[list[PriceLine], list[str], list[str], dict[str, list[str]]] | None:
    """An Excel price file: the cells to fill, checked against the file itself."""
    data, converted = _source_bytes(db, sheet, dce_file, storage)
    sheets = read_workbook(data)
    filled = [s for s in sheets if not s.hidden and s.cells]
    if not filled:
        raise PriceFileError("Ce fichier ne contient aucune case remplie.")
    prompt = load_prompt(PROMPT)
    file_name, org_id, bid_id = dce_file.path.replace("<", "‹"), sheet.org_id, sheet.bid_id
    grids = [grid_text([part]) for part in filled]  # one call per sheet: often one per lot

    def read(grid: str) -> llm.LlmResult[PriceReadOut]:
        system, user_msg = prompt.render(file_name=file_name, grid=grid.replace("</grid", "‹/grid"))
        return llm.complete(
            db,
            org_id=org_id,
            task=TASK,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_msg},
            ],
            response_model=PriceReadOut,
            prompt_version=prompt.version,
            bid_id=bid_id,
            max_tokens=MAX_OUTPUT_TOKENS,
        )

    answers = [r.data for r in llm.together([partial(read, grid) for grid, _ in grids])]
    proposed = [line for answer in answers for line in answer.lines]
    notes = list(dict.fromkeys(note for answer in answers for note in answer.notes))
    cut = any(part_cut for _, part_cut in grids)
    lines, warnings = validate_lines(proposed, sheets)
    if not lines:
        _fail(db, sheet, NO_LINES)
        return None
    mirrors = broken_links(lines, sheets)
    labels = {ln.id: ln for ln in lines}
    for line_id, cells in mirrors.items():
        ln = labels[line_id]
        where = f"{ln.section} · {ln.label}" if ln.section else ln.label
        warnings.append(
            f"« {where} » : dans le fichier de l'acheteur, la case {', '.join(cells)} ne "
            "reprenait pas le prix (valeur fixe). Pilao y écrira aussi le prix."
        )
    if cut:
        warnings.append(
            "Fichier très grand : seule sa première partie a été lue. Vérifiez qu'aucune "
            "ligne ne manque."
        )
    if converted:
        warnings.append(
            "Le fichier de l'acheteur a été converti au format .xlsx : le fichier rempli "
            "sera un .xlsx. Vérifiez sa mise en page avant de le déposer."
        )
    return lines, warnings, notes, mirrors


def _read_document(
    db: Session, sheet: PriceSheet, dce_file: DceFile
) -> tuple[list[PriceLine], list[str], list[str], dict[str, list[str]]] | None:
    """A PDF or Word price file (25/11): its lines read on its pages (OCR included), kept only
    where the page has them; the prices will go to a DPGF Pilao writes."""
    pages = document_pages(db, dce_file)
    warnings: list[str] = []
    text, sent = "", {}
    for number, page_text in pages.items():
        block = f"[p.{number}]\n{page_text}\n"
        if len(text) + len(block) > MAX_DOCUMENT_CHARS:
            warnings.append(
                "Document très long : seules ses premières pages ont été lues. Vérifiez "
                "qu'aucune ligne ne manque."
            )
            break
        text += block
        sent[number] = page_text
    if not sent:
        _fail(db, sheet, NOT_FILLABLE)
        return None
    prompt = load_prompt(DOCUMENT_PROMPT)
    system, user_msg = prompt.render(
        file_name=dce_file.path.replace("<", "‹"),
        pages=text.strip().replace("</pages", "‹/pages"),
    )
    result = llm.complete(
        db,
        org_id=sheet.org_id,
        task=TASK,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user_msg}],
        response_model=DocPriceReadOut,
        prompt_version=prompt.version,
        bid_id=sheet.bid_id,
        max_tokens=MAX_OUTPUT_TOKENS,
    )
    lines, found = validate_document_lines(result.data.lines, sent)
    if not lines:
        _fail(db, sheet, NO_LINES)
        return None
    return lines, [*found, *warnings], list(result.data.notes), {}


def run_read_prices(db: Session, sheet_id: uuid.UUID, storage: ObjectStorage) -> None:
    sheet = db.get(PriceSheet, sheet_id)
    if sheet is None or sheet.status != "reading":
        return
    scope_session(db, sheet.org_id)
    set_job_status(db, JOB_READ, sheet.id, "running")
    sheet.updated_at = datetime.now(UTC)
    db.commit()
    dce_file = db.get_one(DceFile, sheet.dce_file_id)
    try:
        if sheet.mode == "document":
            read = _read_document(db, sheet, dce_file)
        else:
            read = _read_grid(db, sheet, dce_file, storage)
        if read is None:
            return
        lines, warnings, notes, mirrors = read
        labels = {ln.id: ln for ln in lines}
        sheet.lines = [ln.to_dict() for ln in lines]
        sheet.mirrors = mirrors
        sheet.notes = [re.sub(r"\s+", " ", n).strip()[:300] for n in notes[:5]]
        entries = {k: v for k, v in sheet.entries.items() if k in labels}
        by_ref = {ref: line_id for line_id, ref in line_refs(lines).items()}
        for other in _siblings(db, sheet):
            copied = 0
            for other_id, ref in line_refs(_lines(other)).items():
                target = by_ref.get(ref)
                entry = other.entries.get(other_id)
                shared = _without_quantity(entry or {})
                if target and shared and target not in entries:
                    entries[target] = shared
                    copied += 1
            if copied:
                warnings.append(
                    f"Heures et prix repris de « {_file_name(db, other)} » pour "
                    f"{_plural(copied, 'ligne')} identique{'s' if copied > 1 else ''}."
                )
        matched: dict[str, str] = {}
        services = services_of(db, sheet.org_id)
        if services:
            try:
                matched = _match(db, sheet, lines, services)
            except llm.LlmError:
                warnings.append(MATCH_FAILED)
            prices_of = {str(s.id): s.price_cents for s in services}
            prefilled = 0
            for line_id, service_id in matched.items():
                if line_id not in entries:
                    entries[line_id] = {
                        "price_cents": prices_of[service_id],
                        "service_id": service_id,
                    }
                    prefilled += 1
            if prefilled:
                check = "vérifiez-les" if prefilled > 1 else "vérifiez-le"
                warnings.append(f"{prefilled} prix repris de votre liste de prix : {check}.")
        bid = db.get_one(Bid, sheet.bid_id)
        consultation = bid.kind == "consultation"
        sheet.excluded_sections = default_excluded(lines, matched) if consultation else []
        sheet.entries = entries  # a new object: an in-place change of JSONB is not saved
        sheet.warnings = list(warnings)
        sheet.status, sheet.error = "ready", None
        set_job_status(db, JOB_READ, sheet.id, "done")
        db.commit()
    except llm.LlmProviderError:
        db.rollback()
        _fail(db, sheet, PROVIDER_DOWN)
    except llm.LlmError:
        db.rollback()
        _fail(db, sheet, FAILED)
    except PriceFileError as exc:
        db.rollback()
        _fail(db, sheet, str(exc))
    except ConversionUnavailable:
        db.rollback()
        _fail(db, sheet, "La conversion du fichier en .xlsx n'a pas abouti : réessayez.")
    except Exception:
        logger.exception("price reading %s failed", sheet_id)
        db.rollback()
        _fail(db, sheet, FAILED)


def complete_old_readings(db: Session, storage: ObjectStorage, limit: int = 20) -> int:
    """The files read before ADR-107 get the cells of their empty quantities, from the file
    itself: no AI, no credit, nothing the company typed is touched. Each one once."""
    asked = ~PriceSheet.lines[0].has_key("quantity_asked")
    waiting = db.scalars(
        select(PriceSheet.id).where(PriceSheet.status == "ready", asked).limit(limit)
    ).all()
    for sheet_id in waiting:
        sheet = db.get_one(PriceSheet, sheet_id, with_for_update=True)
        lines = _lines(sheet)
        try:
            if sheet.mode == "document":
                lines = asked_in_document(lines)
            else:
                dce_file = db.get_one(DceFile, sheet.dce_file_id)
                lines = complete_reading(
                    lines, read_workbook(_source_bytes(db, sheet, dce_file, storage)[0])
                )
        except Exception:  # one lost file never stops the others: it stays as it was read
            logger.exception("price file %s not completed", sheet_id)
            db.rollback()
            sheet = db.get_one(PriceSheet, sheet_id, with_for_update=True)
        sheet.lines = [ln.to_dict() for ln in lines]
        db.commit()
    return len(waiting)


# ---------- what the company types ----------------------------------------------------------


def get_sheet(db: Session, sheet_id: uuid.UUID) -> PriceSheet:
    sheet = db.get(PriceSheet, sheet_id)
    if sheet is None:
        raise ApiError(404, "not_found", "Fichier de prix introuvable.")
    return sheet


def _without_quantity(entry: dict[str, Any]) -> dict[str, Any]:
    """What the twin files share: a quantity typed stays with the file that lacks it."""
    return {key: value for key, value in entry.items() if key != "quantity"}


def update_sheet(db: Session, user: User, sheet: PriceSheet, data: SheetUpdateIn) -> PriceSheetOut:
    locked = db.get_one(PriceSheet, sheet.id, with_for_update=True, populate_existing=True)
    if locked.status != "ready":
        raise ApiError(409, "not_ready", NOT_READY)
    known = {d["id"]: d for d in locked.lines}
    entries: dict[str, dict[str, Any]] = dict(locked.entries)
    for line_id, entry in data.entries.items():
        if line_id not in known:
            raise ApiError(422, "unknown_line", "Cette ligne n'existe plus : rechargez la page.")
        before = entries.get(line_id) or {}
        value: dict[str, Any] = {}
        if entry.hours is not None and entry.hours.strip():
            if parse_hours(entry.hours) is None:
                raise ApiError(422, "bad_hours", "Nombre d'heures invalide.")
            value["hours"] = entry.hours.strip().replace(",", ".")
        if entry.price_cents is not None:
            value["price_cents"] = entry.price_cents
        if "quantity" not in entry.model_fields_set:
            if "quantity" in before:
                value["quantity"] = before["quantity"]
        else:
            if entry.quantity is not None and entry.quantity.strip():
                if not known[line_id].get("quantity_asked"):
                    raise ApiError(422, "quantity_given", QUANTITY_GIVEN)
                quantity = parse_quantity(entry.quantity)
                if quantity is None:
                    raise ApiError(422, "bad_quantity", "Quantité invalide.")
                value["quantity"] = format(quantity.normalize(), "f")
            if "service_id" in before and before.get("price_cents") == entry.price_cents:
                value["service_id"] = before["service_id"]  # only the quantity changed
        if value:
            entries[line_id] = value
        else:
            entries.pop(line_id, None)
    locked.entries = entries
    refs = line_refs(_lines(locked))
    changed = {refs[i]: _without_quantity(entries.get(i) or {}) for i in data.entries}
    for other in _siblings(db, locked, lock=True):
        synced = dict(other.entries)
        for other_id, ref in line_refs(_lines(other)).items():
            if ref in changed:
                own = (synced.pop(other_id, None) or {}).get("quantity")
                entry_there = changed[ref] | ({} if own is None else {"quantity": own})
                if entry_there:
                    synced[other_id] = entry_there
        other.entries = synced
    if data.set_rate:
        locked.rate_cents = data.rate_cents
    if data.excluded_sections is not None:
        sections = {d.get("section") or "" for d in locked.lines}
        if any(s not in sections for s in data.excluded_sections):
            raise ApiError(
                422, "unknown_section", "Cette rubrique n'existe plus : rechargez la page."
            )
        locked.excluded_sections = list(dict.fromkeys(data.excluded_sections))
    db.add(
        AuditLog(
            user_id=user.id,
            action="update_prices",
            entity="price_sheet",
            entity_id=locked.id,
            meta={"lines": len(data.entries)},
        )
    )
    bid_facts.begun(db.get_one(Bid, locked.bid_id))
    db.commit()
    return sheet_out(db, locked)


def _kept(sheet: PriceSheet) -> dict[str, Any]:
    return {
        "entries": sheet.entries,
        "rate_cents": sheet.rate_cents,
        "excluded_sections": list(sheet.excluded_sections or []),
    }


def typed_of(db: Session, bid: Bid) -> dict[str, Any]:
    """All that the company typed in the price files of a dossier, to come back to it."""
    return {str(s.id): _kept(s) for s in ready_sheets(db, bid)}


def put_back(db: Session, user: User, bid: Bid, typed: dict[str, Any]) -> None:
    """The price files as they were (``typed_of``)."""
    for sheet in ready_sheets(db, bid, lock=True):
        kept = typed.get(str(sheet.id))
        if kept is not None:
            sheet.entries, sheet.rate_cents = kept["entries"], kept["rate_cents"]
            sheet.excluded_sections = kept["excluded_sections"]
    db.add(
        AuditLog(user_id=user.id, action="restore_prices", entity="bid", entity_id=bid.id, meta={})
    )
    db.commit()


def _dpgf(db: Session, sheet: PriceSheet, dce_file: DceFile) -> tuple[bytes, str]:
    """A document's lines and the company's prices in a DPGF Pilao writes (25/11)."""
    bid = db.get_one(Bid, sheet.bid_id)
    org = db.get_one(Organization, sheet.org_id)
    lines, priced = priced_sheet(db, sheet)
    file_name = dce_file.path.rsplit("/", 1)[-1]
    header = DpgfHeader(
        title=bid.title,
        client=bid.buyer_name,
        site=bid.site_address,
        reference=bid.reference,
        source=file_name,
        company=org.name,
    )
    return build_dpgf(header, lines, priced), f"DPGF - {file_name.rsplit('.', 1)[0]}"


def filled_file(db: Session, sheet: PriceSheet, storage: ObjectStorage) -> tuple[bytes, str]:
    """The buyer's .xlsx with the company's prices, and its name without extension; for a
    document (PDF, Word), the DPGF Pilao writes with them."""
    if sheet.status != "ready":
        raise ApiError(409, "not_ready", NOT_READY)
    dce_file = db.get_one(DceFile, sheet.dce_file_id)
    if sheet.mode == "document":
        return _dpgf(db, sheet, dce_file)
    data, _ = _source_bytes(db, sheet, dce_file, storage)
    lines, priced = priced_sheet(db, sheet)
    try:
        filled = fill_xlsx(data, fill_writes(lines, priced, sheet.mirrors))
    except XlsxFillError as exc:
        raise ApiError(422, "fill_failed", f"Le fichier n'a pas pu être rempli : {exc}") from exc
    return filled, dce_file.path.rsplit("/", 1)[-1].rsplit(".", 1)[0]


def export_filled(
    db: Session, org: Organization, user: User, sheet: PriceSheet, storage: ObjectStorage
) -> DownloadUrlOut:
    """The buyer's file with the company's prices, as a short-lived download link."""
    filled, name = filled_file(db, sheet, storage)
    shown = name if sheet.mode == "document" else f"{name} - rempli"
    record = store_generated(db, org, user.id, filled, shown, XLSX_MIME, "xlsx", storage)
    previous = db.get(File, sheet.filled_file_id) if sheet.filled_file_id else None
    sheet.filled_file_id = record.id
    try:
        db.commit()
    except Exception:
        discard_object(storage, record.storage_key)
        raise
    if previous is not None:
        delete_file(db, user, previous, storage)
    ttl = get_settings().signed_url_ttl_seconds
    return DownloadUrlOut(
        url=storage.signed_download_url(record.storage_key, record.filename, ttl),
        expires_in=ttl,
        file_id=record.id,
    )


# ---------- for the memoir ------------------------------------------------------------------


def bid_hours(db: Session, bid: Bid) -> dict[str, Any] | None:
    """The hours the company typed in this dossier's price files (never a price)."""
    rows: list[dict[str, Any]] = []
    total = 0.0
    for sheet in db.scalars(
        select(PriceSheet)
        .where(PriceSheet.bid_id == bid.id, PriceSheet.status == "ready")
        .order_by(PriceSheet.created_at)
    ):
        lines, priced = priced_sheet(db, sheet)
        summary = hours_summary(lines, priced)
        if summary is not None:
            rows.extend(summary["lignes"])
            total += float(summary["heures_totales"])
    if not rows:
        return None
    return {"lignes": rows, "heures_totales": format(total, "g")}


# ---------- « Ma liste de prix » (ADR-052) -------------------------------------------------


def services_of(db: Session, org_id: uuid.UUID) -> list[PriceService]:
    return list(
        db.scalars(
            select(PriceService)
            .where(PriceService.org_id == org_id)
            .order_by(PriceService.position, PriceService.created_at)
        )
    )


def services_out(db: Session, org_id: uuid.UUID) -> list[ServiceOut]:
    return [
        ServiceOut(
            id=s.id,
            name=s.name,
            unit=s.unit,
            price_cents=s.price_cents,
            description=s.description,
            cost_cents=s.cost_cents,
        )
        for s in services_of(db, org_id)
    ]


def save_services(db: Session, user: User, org_id: uuid.UUID, data: ServicesIn) -> list[ServiceOut]:
    """The whole list is replaced: what the screen shows is what is saved."""
    for row in services_of(db, org_id):
        db.delete(row)
    db.flush()
    for position, item in enumerate(data.services):
        db.add(
            PriceService(
                org_id=org_id,
                name=item.name.strip(),
                unit=item.unit,
                price_cents=item.price_cents,
                description=(item.description or "").strip() or None,
                cost_cents=item.cost_cents,
                position=position,
            )
        )
    db.add(
        AuditLog(
            user_id=user.id,
            action="update",
            entity="price_services",
            meta={"count": len(data.services)},
        )
    )
    db.commit()
    return services_out(db, org_id)


MAX_SERVICES = 100
LIST_FULL = "Votre liste de prix est pleine (100 prestations) : retirez-en une dans le Profil."


def keep_service(
    db: Session,
    org_id: uuid.UUID,
    name: str,
    unit: str,
    price_cents: int,
    cost_cents: int | None = None,
) -> None:
    """A quote line kept in « Ma liste de prix » (30/11): the service of the same name and
    unit takes the new price (and the line's cost, when it gives one: ADR-058), else one more
    service at the end. Caller commits."""
    services = services_of(db, org_id)
    folded = " ".join(name.split()).casefold()
    for service in services:
        if service.unit == unit and " ".join(service.name.split()).casefold() == folded:
            service.price_cents = price_cents
            if cost_cents is not None:
                service.cost_cents = cost_cents
            return
    if len(services) >= MAX_SERVICES:
        raise ApiError(422, "price_list_full", LIST_FULL)
    position = max((s.position for s in services), default=-1) + 1
    db.add(
        PriceService(
            org_id=org_id,
            name=name,
            unit=unit,
            price_cents=price_cents,
            cost_cents=cost_cents,
            position=position,
        )
    )
    db.flush()


def _match(
    db: Session, sheet: PriceSheet, lines: list[PriceLine], services: list[PriceService]
) -> dict[str, str]:
    """Line id → service id: the model proposes, the server keeps known ids of the same unit."""
    short = {f"S{i}": str(s.id) for i, s in enumerate(services, start=1)}
    listed = "\n".join(
        f"S{i} · {s.name} · {s.unit}" + (f" · {s.description}" if s.description else "")
        for i, s in enumerate(services, start=1)
    )
    rows = "\n".join(f"{ln.id} · {ln.section} · {ln.label} · {ln.unit}" for ln in lines)
    prompt = load_prompt(MATCH_PROMPT)
    system, user_msg = prompt.render(
        services=listed.replace("</services", "‹/services"),
        lines=rows.replace("</lines", "‹/lines"),
    )
    result = llm.complete(
        db,
        org_id=sheet.org_id,
        task=TASK,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user_msg}],
        response_model=MatchOut,
        prompt_version=prompt.version,
        bid_id=sheet.bid_id,
        max_tokens=8_000,
    )
    proposals = [
        m.model_copy(update={"service": short.get(m.service, "")}) for m in result.data.matches
    ]
    refs = [ServiceRef(str(s.id), s.name, s.unit, s.price_cents) for s in services]
    return validate_matches(proposals, lines, refs)
