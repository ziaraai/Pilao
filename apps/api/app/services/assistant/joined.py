"""The files given to the assistant (ADR-085): kept as they are, looked at quickly to know what
they are, then placed by a tool. Nothing is paid before a file is known to be a quote. Each
person only finds the files they gave."""

import logging
import threading
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.tenancy import scope_session, unscope_session
from app.db.models import AssistantEntry, AssistantFile, File
from app.documents.ocr import OcrEngine, TesseractOcr
from app.documents.pages import first_text, quick_pages
from app.domain.assistant import ref_in, ref_of, said_words
from app.domain.crm import matches
from app.domain.filetypes import DOCX, JPEG, PDF, PNG, XLSX
from app.domain.given_files import Seen, seen
from app.schemas.assistant import CardOut, GivenFileOut
from app.services import files as files_svc
from app.services.assistant.asker import Asker
from app.services.company_word import tagless
from app.services.quote_import import one_paper
from app.storage.antivirus import VirusScanner
from app.storage.objects import ObjectStorage

logger = logging.getLogger("pilao.assistant")

FILE = "file"  # the kind of its card
_GIVEN = frozenset({FILE, "import"})  # « import »: a quote of « Importer un devis »
KEPT = timedelta(days=30)
HEAD_CHARS = 3000
HEAD_SHOWN = 500  # to the model, with the question
_SHEET_BYTES = 3_000_000  # a bigger workbook is told by its name
CLOSED = "Ce compte ne range pas de fichiers : il lui faut les appels d'offres, ou les prix."

_reading = threading.Semaphore(2)  # OCR of a photo: seconds of processor, a few at a time


def allowed(ask: Asker) -> bool:
    return ask.bids or (ask.crm and ask.prices)


# ---------- given --------------------------------------------------------------------------


def quick_ocr() -> OcrEngine:
    return TesseractOcr(timeout_seconds=20)


def _head(fileobj: BinaryIO, mime: str, size: int) -> str:
    text = ""
    if mime in (PDF.mime, DOCX.mime):
        text = first_text(fileobj, mime)
    if mime == XLSX.mime and size <= _SHEET_BYTES:
        text = "\n".join(p.text for p in quick_pages(fileobj, mime, None, 0, 1))
    if not text.strip() and mime in (PDF.mime, PNG.mime, JPEG.mime):
        if not _reading.acquire(timeout=8):
            return ""  # its name will do
        try:
            text = "\n".join(p.text for p in quick_pages(fileobj, mime, quick_ocr(), 1, 1))
        finally:
            _reading.release()
    return text[:HEAD_CHARS].replace("\x00", "")


def deposit(
    ask: Asker, given: list[tuple[BinaryIO, str | None]], scanner: VirusScanner
) -> GivenFileOut:
    """One paper: a file, or the photos of its pages in one PDF."""
    if not allowed(ask):
        raise ApiError(403, "not_allowed", CLOSED)
    fileobj, filename = given[0]
    if len(given) > 1:
        fileobj, filename = one_paper([f for f, _ in given]), "Photos jointes.pdf"
    record = files_svc.upload_file(
        ask.db, ask.org, ask.user, fileobj, filename, ask.means.storage, scanner
    )
    head = None
    try:
        head = _head(fileobj, record.mime, record.size_bytes) or None
    except Exception:  # what it looks like is only a convenience
        logger.exception("could not look at file %s", record.id)
    item = AssistantFile(file_id=record.id, created_by=ask.user.id, head=head)
    ask.db.add(item)
    ask.db.commit()
    return GivenFileOut(
        id=item.id,
        filename=record.filename,
        seen=looks(item, record).label,
        href=f"/fichier/{record.id}",
    )


def looks(item: AssistantFile, record: File) -> Seen:
    return seen(record.filename, item.head or "")


# ---------- found again --------------------------------------------------------------------


def all_mine(ask: Asker) -> list[tuple[AssistantFile, File]]:
    """The files this person gave, the last one first."""
    rows = ask.db.execute(
        select(AssistantFile, File)
        .join(File, File.id == AssistantFile.file_id)
        .where(AssistantFile.created_by == ask.user.id)
        .order_by(AssistantFile.created_at.desc())
    )
    return [(item, record) for item, record in rows]


def mine(ask: Asker, given_id: uuid.UUID) -> tuple[AssistantFile, File] | None:
    return next((k for k in all_mine(ask) if k[0].id == given_id), None)


def last_given(ask: Asker) -> list[uuid.UUID]:
    """Those of the last question that had any."""
    if ask.talk is None:
        return []
    asked = ask.db.scalars(
        select(AssistantEntry)
        .where(AssistantEntry.conversation_id == ask.talk.id, AssistantEntry.kind == "user")
        .order_by(AssistantEntry.seq.desc())
    )
    for entry in asked:
        ids = [uuid.UUID(c["id"]) for c in entry.cards if c["kind"] in _GIVEN]
        if ids:
            return ids
    return []


def named(ask: Asker, words: str | None) -> list[tuple[AssistantFile, File]]:
    """By its reference or its name; else (« ce fichier ») those just given: the ones still
    without a place, if there are any."""
    known = all_mine(ask)
    ref = ref_in(words) if words else None
    if ref is not None:
        return [k for k in known if k[0].id.hex.startswith(ref)]
    ids = last_given(ask)
    last = [k for k in known if k[0].id in ids]
    if words is not None:
        looked = said_words(words) or words
        called = [k for k in known if matches(looked, [k[1].filename])]
        if called:
            return [k for k in called if k in last] or called[:1]
    return [k for k in last if k[0].went_to is None] or last


# ---------- shown --------------------------------------------------------------------------


def card_of(item: AssistantFile, record: File) -> CardOut:
    label = looks(item, record).label
    return CardOut(
        kind=FILE,
        id=item.id,
        title=record.filename,
        detail=label[:1].upper() + label[1:] or "Fichier joint",
        href=f"/fichier/{record.id}",
    )


def described(ask: Asker, cards: Sequence[CardOut]) -> str:
    """The files of a question for the model: their references, what they look like, how they
    begin. Their words cannot open nor close a tag."""
    lines = []
    known = {item.id: (item, record) for item, record in all_mine(ask)}
    for c in cards:
        line = f"- « {c.title} », référence {ref_of(c.id)}"
        if c.id in known:
            item, record = known[c.id]
            label = looks(item, record).label
            line += f" ; on dirait : {label}" if label else " ; Pilao ne sait pas ce que c'est"
            if item.head:
                line += f" ; il commence par : {' '.join(item.head.split())[:HEAD_SHOWN]}"
        else:
            line += " ; un devis à lire"
        lines.append(line)
    return tagless("\n".join(lines)) or "(aucun)"


# ---------- thrown away --------------------------------------------------------------------


def drop(ask: Asker, record: File) -> str:
    name = record.filename
    files_svc.delete_file(ask.db, ask.user, record, ask.means.storage)  # its row goes with it
    return f"« {name} » est supprimé."


def purge(db: Session, storage: ObjectStorage, now: datetime | None = None) -> int:
    """The files nobody placed, after ``KEPT`` (every night, unscoped session)."""
    before = (now or datetime.now(UTC)) - KEPT
    old = db.execute(
        select(AssistantFile.file_id, AssistantFile.org_id).where(
            AssistantFile.went_to.is_(None), AssistantFile.created_at < before
        )
    ).all()
    for file_id, org_id in old:
        scope_session(db, org_id)
        files_svc.delete_file(db, None, db.get_one(File, file_id), storage)
    unscope_session(db)
    return len(old)
