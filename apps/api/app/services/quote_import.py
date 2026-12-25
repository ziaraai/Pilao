"""« Importer un devis » (ADR-080): a quote made before Pilao enters the register.

The file (an Excel, a PDF, a Word, or the photos of a paper quote) is read by the AI in the
background; the server keeps what the file really says and checks the sums
(``domain.quote_import``). The company reads it beside the file, corrects, then saves: the
client is found again or created, the quote takes its own number and date, the original file
stays with it. Never saved, an import goes with its file after ``KEPT``.
"""

import base64
import io
import logging
import uuid
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, BinaryIO

import pdfplumber
from PIL import Image, ImageOps
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.prompts import load_prompt
from app.core.errors import ApiError
from app.core.tenancy import scope_session, unscope_session
from app.db.lookup import by_id
from app.db.models import (
    AuditLog,
    CrmClient,
    CrmContact,
    CrmSite,
    File,
    Job,
    Organization,
    Quote,
    QuoteImport,
    User,
)
from app.documents.pages import extract_pages
from app.domain.crm import normalize_name
from app.domain.filetypes import DOC, DOCX, JPEG, ODS, ODT, PDF, PNG, XLS, XLSX, detect
from app.domain.quote_import import Company, Known, QuoteReadOut, check, same_client
from app.schemas.crm import ClientIn, CrmQuoteOut
from app.schemas.quote_import import (
    FoundOut,
    QuoteImportOut,
    QuoteImportSaveIn,
    SameClientOut,
)
from app.services import credits, crm_clients, crm_quotes, quotes
from app.services import files as files_svc
from app.services.assistant import follow
from app.services.documents import PARIS
from app.services.file_view import VIEWED
from app.services.jobs import set_job_status
from app.storage.antivirus import VirusScanner
from app.storage.objects import ObjectStorage
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.quote_import")

JOB = "import_quote"
ACTION = TASK = "quote_import"
PROMPT = "lecture_devis"
STALE_AFTER = timedelta(minutes=15)  # past the queue's timeout (600 s): the reading is dead
KEPT = timedelta(days=30)
IMAGES = frozenset({PNG.mime, JPEG.mime})
ALLOWED_MIMES = IMAGES | {t.mime for t in (PDF, DOCX, XLSX, ODT, ODS, DOC, XLS)}
MAX_PHOTOS = 6
IMAGE_SIDE = 2000  # pixels: a page read well, a request that stays light
MAX_TEXT_CHARS = 40_000
MIN_TEXT_CHARS = 60  # below this a PDF is a scan: its pages are sent as images
MAX_OUTPUT_TOKENS = 8_000

NOT_FOUND = "Import introuvable."
QUEUE_DOWN = "File d'attente indisponible : relancez la lecture."
PROVIDER_DOWN = "Service d'IA indisponible : relancez la lecture."
FAILED = "La lecture n'a pas abouti : relancez-la, ou saisissez le devis à la main."
INTERRUPTED = "La lecture a été interrompue : relancez-la."
NO_TEXT = "Pilao n'a rien pu lire dans ce fichier : saisissez le devis à la main."
READING = "La lecture est en cours : attendez quelques secondes."
SAVED = "Ce devis est déjà enregistré."
ONLY_PHOTOS = "Plusieurs fichiers à la fois : seulement les photos des pages d'un même papier."
TOO_MANY_PHOTOS = "Au plus {} photos pour un papier."
NOT_A_QUOTE = "Un devis se lit dans un Excel, un PDF, un Word ou une photo."
FUTURE = "La date du devis est dans le futur."


# ---------- the deposit --------------------------------------------------------------------


def _open_image(fileobj: BinaryIO) -> Image.Image:
    """The photo upright (the phone writes how it was held), at the size it is read."""
    fileobj.seek(0)
    try:
        image = ImageOps.exif_transpose(Image.open(fileobj)).convert("RGB")
    except Exception as exc:
        raise ApiError(422, "unreadable_image", "Photo illisible : reprenez-la.") from exc
    image.thumbnail((IMAGE_SIDE, IMAGE_SIDE))
    return image


def one_paper(photos: list[BinaryIO]) -> BinaryIO:
    """The pages of one paper, in one PDF."""
    if len(photos) > MAX_PHOTOS:
        raise ApiError(422, "too_many_photos", TOO_MANY_PHOTOS.format(MAX_PHOTOS))
    for photo in photos:
        kind = detect(photo)
        if kind is None or kind.mime not in IMAGES:
            raise ApiError(422, "only_photos", ONLY_PHOTOS)
    pages = [_open_image(photo) for photo in photos]
    out = io.BytesIO()
    pages[0].save(out, "PDF", save_all=True, append_images=pages[1:], resolution=150)
    out.seek(0)
    return out


def start_import(
    db: Session,
    org: Organization,
    user: User,
    deposited: list[tuple[BinaryIO, str | None]],
    storage: ObjectStorage,
    scanner: VirusScanner,
    queue: JobQueue,
) -> QuoteImport:
    """One quote: a file, or the photos of its pages. Read at once (paid)."""
    fileobj, filename = deposited[0]
    if len(deposited) > 1:
        fileobj, filename = one_paper([f for f, _ in deposited]), "Devis photographié.pdf"
    record = files_svc.upload_file(
        db, org, user, fileobj, filename, storage, scanner, allowed_mimes=ALLOWED_MIMES
    )
    item = QuoteImport(org_id=org.id, file_id=record.id, created_by=user.id)
    db.add(item)
    db.flush()
    try:
        _start_reading(db, item, user, queue)
    except ApiError:  # the last credits went meanwhile: nothing is left behind
        db.rollback()
        files_svc.delete_file(db, user, db.get_one(File, record.id), storage)
        raise
    return item


def start_stored(
    db: Session, user: User, record: File, import_id: uuid.UUID, queue: JobQueue
) -> QuoteImport:
    """A quote already stored and scanned (given to the assistant, ADR-085), read at once
    (paid). Refused, the file stays where it was."""
    if record.mime not in ALLOWED_MIMES:
        raise ApiError(415, "unsupported_type", NOT_A_QUOTE)
    item = QuoteImport(id=import_id, org_id=record.org_id, file_id=record.id, created_by=user.id)
    db.add(item)
    db.flush()
    _start_reading(db, item, user, queue)
    return item


def _start_reading(db: Session, item: QuoteImport, user: User, queue: JobQueue) -> None:
    item.status, item.error = "reading", None
    item.updated_at = datetime.now(UTC)
    db.add(Job(kind=JOB, ref_id=item.id, org_id=item.org_id, status="pending"))
    db.flush()
    credits.charge(
        db, db.get_one(Organization, item.org_id), ACTION, user_id=user.id, ref_id=item.id
    )
    db.commit()
    try:
        queue.enqueue_import_quote(item.id)
    except Exception:
        logger.exception("could not enqueue quote import %s", item.id)
        _fail(db, item, QUEUE_DOWN)


def read_again(db: Session, user: User, import_id: uuid.UUID, queue: JobQueue) -> QuoteImportOut:
    credits.lock_org(db, user.org_id)  # a second click waits here
    item = get_import(db, import_id)
    if item.status == "saved":
        raise ApiError(409, "saved", SAVED)
    if item.status != "reading":
        _start_reading(db, item, user, queue)
    return import_out(db, item)


def _fail(db: Session, item: QuoteImport, message: str) -> None:
    item.status, item.error = "error", message
    set_job_status(db, JOB, item.id, "error", message)  # gives the credit back
    db.commit()


def close_stale(db: Session, item: QuoteImport) -> None:
    """A reading left for dead: failed, its credit given back (caller commits)."""
    item.status, item.error = "error", INTERRUPTED
    set_job_status(db, JOB, item.id, "error", INTERRUPTED)
    follow.tell(db, item.id, INTERRUPTED)  # given to the assistant (ADR-081)


# ---------- the reading --------------------------------------------------------------------


def _data_uri(image: Image.Image) -> dict[str, Any]:
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=85)
    content = base64.b64encode(out.getvalue()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:{JPEG.mime};base64,{content}"}}


def _content(fileobj: BinaryIO, mime: str) -> tuple[str | None, list[dict[str, Any]]]:
    """The text of the file, or the images of its pages when it has none."""
    if mime in IMAGES:
        return None, [_data_uri(_open_image(fileobj))]
    pages = extract_pages(fileobj, mime, None).pages
    text = "\n\n".join(f"[p.{p.page}]\n{p.text}" for p in pages if p.text and p.text.strip())
    if mime != PDF.mime or len(text) >= MIN_TEXT_CHARS:
        return text or None, []
    fileobj.seek(0)
    try:
        with pdfplumber.open(fileobj) as pdf:  # type: ignore[arg-type]
            images = [p.to_image(resolution=150).original for p in pdf.pages[:MAX_PHOTOS]]
    except Exception:  # noqa: BLE001 - corrupt or locked: a photo, or typed by hand
        logger.info("quote import: a PDF that does not open")
        return None, []
    for image in images:
        image.thumbnail((IMAGE_SIDE, IMAGE_SIDE))
    return None, [_data_uri(image) for image in images]


def run_import_quote(db: Session, import_id: uuid.UUID, storage: ObjectStorage) -> None:
    item = db.get(QuoteImport, import_id)
    if item is None or item.status != "reading":
        return
    scope_session(db, item.org_id)
    org = db.get_one(Organization, item.org_id)
    record = db.get_one(File, item.file_id)
    set_job_status(db, JOB, item.id, "running")
    db.commit()
    try:
        fileobj = storage.get(record.storage_key)
        try:
            text, images = _content(io.BytesIO(fileobj.read()), record.mime)
        finally:
            fileobj.close()
        item.text = None if record.mime in VIEWED else (text or "")[:MAX_TEXT_CHARS] or None
        db.commit()  # shown beside the form, even when the reading fails
        if text is None and not images:
            _fail(db, item, NO_TEXT)
            return
        prompt = load_prompt(PROMPT)
        shown = text or "(devis photographié : lis les images jointes, dans l'ordre)"
        system, asked = prompt.render(
            company=f"{org.name} (SIREN {org.siren})",
            document=shown[:MAX_TEXT_CHARS].replace("</document", "‹/document"),
        )
        content: Any = [{"type": "text", "text": asked}, *images] if images else asked
        result = llm.complete(
            db,
            org_id=org.id,
            task=TASK,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            response_model=QuoteReadOut,
            prompt_version=prompt.version,
            max_tokens=MAX_OUTPUT_TOKENS,
        )
    except llm.LlmProviderError:
        db.rollback()
        _fail(db, item, PROVIDER_DOWN)
        return
    except Exception as exc:
        if not isinstance(exc, llm.LlmError | ApiError):
            logger.exception("quote import %s failed", import_id)
        db.rollback()
        _fail(db, item, exc.message if isinstance(exc, ApiError) else FAILED)
        return
    found = check(result.data, text, Company(org.name, org.siren), datetime.now(PARIS).date())
    item.photo = text is None
    item.found = FoundOut.model_validate(asdict(found)).model_dump(mode="json")
    item.status, item.error = "ready", None
    item.updated_at = datetime.now(UTC)
    set_job_status(db, JOB, item.id, "done")
    db.commit()


# ---------- what is shown ------------------------------------------------------------------


def get_import(db: Session, import_id: uuid.UUID) -> QuoteImport:
    item = db.get(QuoteImport, import_id)
    if item is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    return item


def known_clients(db: Session) -> list[Known]:
    """The clients a quote may be for, the oldest first."""
    rows = db.execute(
        select(CrmClient.id, CrmClient.name, CrmClient.siret, CrmClient.email)
        .where(CrmClient.archived_at.is_(None))
        .order_by(CrmClient.created_at)
    )
    return [Known(*row) for row in rows]


def _clients(found: FoundOut, known: list[Known]) -> list[SameClientOut]:
    names = {k.id: k.name for k in known}
    return [SameClientOut(id=i, name=names[i]) for i in same_client(found.client, known)]


def numbers(db: Session) -> dict[str, str]:
    """The numbers already given, and what each quote is about (the session is scoped)."""
    out: dict[str, str] = {}
    for quote in db.scalars(select(Quote)):
        out.setdefault(quote.number.casefold(), quote.title or quote.number)
    return out


def taken(db: Session, number: str | None) -> str | None:
    """What the quote that has this number is about."""
    return None if number is None else numbers(db).get(number.casefold())


def import_out(db: Session, item: QuoteImport) -> QuoteImportOut:
    return imports_out(db, [item])[0]


def imports_out(db: Session, items: Sequence[QuoteImport]) -> list[QuoteImportOut]:
    """The imports as the screens show them; the clients and the numbers they are compared with
    are read once for all."""
    files = by_id(db, File, [i.file_id for i in items])
    compared = any(i.found and i.status == "ready" for i in items)
    known = known_clients(db) if compared else []
    given = numbers(db) if compared else {}
    return [_import_out(i, files[i.file_id], known, given) for i in items]


def _import_out(
    item: QuoteImport, record: File, known: list[Known], given: dict[str, str]
) -> QuoteImportOut:
    found = FoundOut.model_validate(item.found) if item.found else None
    asked = found is not None and item.status == "ready"
    return QuoteImportOut(
        id=item.id,
        status=item.status,
        error=item.error,
        file_id=record.id,
        filename=record.filename,
        mime=record.mime,
        photo=item.photo,
        created_at=item.created_at,
        found=found,
        clients=_clients(found, known) if found is not None and asked else [],
        number_taken=given.get((found.number or "").casefold()) if found and asked else None,
        quote_id=item.quote_id,
    )


def waiting(db: Session) -> list[QuoteImportOut]:
    """« À relire »: the imports not saved yet, the last one first."""
    items = db.scalars(
        select(QuoteImport)
        .where(QuoteImport.status != "saved")
        .order_by(QuoteImport.created_at.desc())
    ).all()
    return imports_out(db, items)


# ---------- saving -------------------------------------------------------------------------


def _client_of(db: Session, user: User, data: QuoteImportSaveIn) -> CrmClient:
    """The client chosen, its empty fields filled with what the quote says; or a new one."""
    if data.client_id is None:
        assert data.client is not None  # validated
        return crm_clients.add_client(db, user, data.client)
    client = crm_quotes.client_for(db, data.client_id)
    if data.client is not None:
        for name in ("address_line", "postal_code", "city", "phone", "email"):
            if getattr(client, name) is None:
                setattr(client, name, getattr(data.client, name))
        if client.siret is None and data.client.siret and not _siret_used(db, data.client):
            client.siret = data.client.siret
    return client


def _siret_used(db: Session, data: ClientIn) -> bool:
    return db.scalar(select(CrmClient.id).where(CrmClient.siret == data.siret)) is not None


def _add_contact(db: Session, client: CrmClient, name: str | None) -> None:
    if not name or normalize_name(name) == normalize_name(client.name):
        return
    names = db.scalars(select(CrmContact.name).where(CrmContact.client_id == client.id))
    if normalize_name(name) not in {normalize_name(n) for n in names}:
        db.add(CrmContact(org_id=client.org_id, client_id=client.id, name=name))


def _site_of(db: Session, client: CrmClient, address: str | None) -> uuid.UUID | None:
    if not address:
        return None
    wanted = normalize_name(address)
    for site in db.scalars(select(CrmSite).where(CrmSite.client_id == client.id)):
        whole = " ".join(filter(None, (site.address_line, site.postal_code, site.city)))
        if wanted in (normalize_name(site.name), normalize_name(whole)):
            return site.id
    site = CrmSite(org_id=client.org_id, client_id=client.id, name=address)
    db.add(site)
    db.flush()
    return site.id


def save_import(
    db: Session,
    user: User,
    import_id: uuid.UUID,
    data: QuoteImportSaveIn,
    queue: JobQueue,
    *,
    by_assistant: bool = False,
) -> CrmQuoteOut:
    credits.lock_org(db, user.org_id)  # a second click waits here; numbers never collide
    item = db.get(QuoteImport, import_id, populate_existing=True)
    if item is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    if item.status == "saved":
        raise ApiError(409, "saved", SAVED)
    if item.status == "reading":
        raise ApiError(409, "reading", READING)
    if data.issued_on > datetime.now(PARIS).date():
        raise ApiError(422, "future_date", FUTURE)
    client = _client_of(db, user, data)
    _add_contact(db, client, data.contact_name)
    year = data.issued_on.year
    quote = Quote(
        org_id=user.org_id,
        client_id=client.id,
        site_id=_site_of(db, client, data.site_address),
        title=data.title,
        stage=data.stage,
        lost_reason=data.lost_reason,
        year=year,
        seq=quotes._next_seq(db, user.org_id, year),
        inclusions=[],
        added_lines=[],
        validity_days=data.validity_days,
        vat_bp=data.vat_bp,
        global_price=data.global_price,
        dated_on=data.issued_on,
        issued_on=data.issued_on,
        source_file_id=item.file_id,
        by_assistant=by_assistant,
        created_by=user.id,
    )
    # when it was sent or answered is not known: the quote's own day, so that an old sale does
    # not count in this month's figures
    day = _noon(data.issued_on)
    if data.stage != "draft":
        quote.sent_at = day
    if data.stage in ("accepted", "lost"):
        quote.decided_at = day
    db.add(quote)
    quotes._set_number(db, quote, data.number)
    quotes._apply(db, quote, data.lines, data.global_price)
    db.flush()
    item.status, item.quote_id = "saved", quote.id
    crm_quotes._make_files(db, user, quote, "import", queue)
    return crm_quotes.one_quote(db, quote.id)


def _noon(day: date) -> datetime:
    return datetime.combine(day, time(12), PARIS).astimezone(UTC)


def drop_import(db: Session, user: User, import_id: uuid.UUID, storage: ObjectStorage) -> None:
    """« Ne pas importer »: the file goes. A quote already saved keeps its own."""
    item = get_import(db, import_id)
    if item.status == "saved":
        raise ApiError(409, "saved", SAVED)
    if item.status == "reading":
        raise ApiError(409, "reading", READING)
    _remove(db, user, item, storage)


def _remove(db: Session, user: User | None, item: QuoteImport, storage: ObjectStorage) -> None:
    db.add(
        AuditLog(
            org_id=item.org_id,
            user_id=user.id if user else None,
            action="drop_import",
            entity="quote_import",
            entity_id=item.id,
        )
    )
    files_svc.delete_file(db, user, db.get_one(File, item.file_id), storage)  # the import too


def purge(db: Session, storage: ObjectStorage, now: datetime | None = None) -> int:
    """The imports nobody saved, after ``KEPT`` (every night, unscoped session)."""
    before = (now or datetime.now(UTC)) - KEPT
    old = db.execute(
        select(QuoteImport.id, QuoteImport.org_id).where(
            QuoteImport.status != "saved", QuoteImport.created_at < before
        )
    ).all()
    for import_id, org_id in old:
        scope_session(db, org_id)
        _remove(db, None, db.get_one(QuoteImport, import_id), storage)
    unscope_session(db)
    return len(old)
