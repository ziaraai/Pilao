"""A file opened on the screen (ADR-077, ADR-082): a PDF by its pages, a Word through the PDF
LibreOffice makes of it, a workbook by its sheets, a picture as it is; anything else is
downloaded. What LibreOffice makes is kept a while in the memory of the server, never on its
disk: a file erased leaves nothing behind."""

import json
import logging
import re
import threading
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import DceFile, DcePage, File, QuoteImport
from app.documents import render, workbook
from app.documents.convert import ConversionUnavailable, soffice_convert
from app.domain.filetypes import (
    DOCX,
    JPEG,
    PDF,
    PNG,
    SHEETS_TO_CONVERT,
    TEXT_TO_CONVERT,
    XLSX,
    DetectedType,
)
from app.schemas.files import FileViewOut, TextPageOut
from app.storage.objects import ObjectStorage

logger = logging.getLogger("pilao.files")
TEXT_PAGES = 200
VIEWED = (PDF.mime, PNG.mime, JPEG.mime)  # what every browser opens by itself
UNREADABLE = "Ce PDF ne s'ouvre pas ici : téléchargez-le."
WORDS = {kind.mime: kind for kind in (DOCX, *TEXT_TO_CONVERT)}
SHEETS = {kind.mime: kind for kind in (XLSX, *SHEETS_TO_CONVERT)}
WAIT_SECONDS = 40.0  # behind the file of somebody else
OFFICE_SECONDS = 60  # one conversion: beyond, the file is downloaded
KEPT_BYTES = 48 * 1024 * 1024


class _Kept:
    """The last files prepared: going back to one of them is immediate."""

    def __init__(self, limit: int) -> None:
        self._limit, self._size = limit, 0
        self._all: OrderedDict[tuple[str, str], bytes] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: tuple[str, str]) -> bytes | None:
        with self._lock:
            if key in self._all:
                self._all.move_to_end(key)
            return self._all.get(key)

    def put(self, key: tuple[str, str], data: bytes) -> None:
        with self._lock:
            if len(data) > self._limit:
                return
            self._size += len(data) - len(self._all.pop(key, b""))
            self._all[key] = data
            while self._size > self._limit:
                self._size -= len(self._all.popitem(last=False)[1])


_KEPT = _Kept(KEPT_BYTES)
_OFFICE = threading.Lock()  # LibreOffice and the workbooks are heavy: one file at a time


@contextmanager
def _my_turn() -> Iterator[None]:
    if not _OFFICE.acquire(timeout=WAIT_SECONDS):
        raise _busy()
    try:
        yield
    finally:
        _OFFICE.release()


def _texts(db: Session, record: File) -> list[TextPageOut]:
    piece = db.scalars(select(DceFile.id).where(DceFile.file_id == record.id)).first()
    if piece is None:
        imported = select(QuoteImport.text).where(QuoteImport.file_id == record.id)
        parts = re.split(r"^\[p\.(\d+)\]\n", db.scalar(imported.limit(1)) or "", flags=re.MULTILINE)
        return [
            TextPageOut(page=int(number), text=text.strip())
            for number, text in zip(parts[1::2], parts[2::2], strict=True)
        ][:TEXT_PAGES]
    pages = db.scalars(
        select(DcePage).where(DcePage.dce_file_id == piece).order_by(DcePage.page).limit(TEXT_PAGES)
    )
    return [TextPageOut(page=p.page, text=p.text) for p in pages if p.text.strip()]


def view(db: Session, record: File, storage: ObjectStorage) -> FileViewOut:
    out = FileViewOut(id=record.id, filename=record.filename, shown="none")
    ttl = get_settings().signed_url_ttl_seconds
    if record.mime in VIEWED:
        out.url = storage.signed_view_url(record.storage_key, record.filename, record.mime, ttl)
    if record.mime == PDF.mime:
        try:
            with storage.get(record.storage_key) as fileobj:
                out.pages = render.page_count(fileobj)
            out.shown = "pages"
        except render.Unreadable:
            out.note = UNREADABLE
        except render.Busy as exc:
            raise _busy() from exc
    elif record.mime in (PNG.mime, JPEG.mime):
        out.shown = "image"
    else:
        out.texts = _texts(db, record)
        if record.mime in WORDS:
            out.shown = "word"
        elif record.mime in SHEETS:
            out.shown = "sheets"
        elif out.texts:
            out.shown = "text"
    return out


def _busy() -> ApiError:
    return ApiError(503, "busy", "D'autres fichiers sont en cours d'ouverture : réessayez.")


def word_as_pdf(record: File, storage: ObjectStorage) -> bytes:
    """The PDF LibreOffice makes of a Word: the pages, the tables and the pictures of the file."""
    kind = WORDS.get(record.mime)
    if kind is None:
        raise ApiError(409, "not_a_document", "Ce fichier ne s'ouvre pas page par page.")
    key = (str(record.id), "pdf")
    with _my_turn():  # the second person to ask finds it ready
        if (kept := _KEPT.get(key)) is not None:
            return kept
        with storage.get(record.storage_key) as fileobj:
            data = fileobj.read()
        try:
            made = soffice_convert(data, kind.extension, "pdf", timeout=OFFICE_SECONDS)
        except ConversionUnavailable as exc:
            raise ApiError(
                422, "unreadable", "Ce document ne s'ouvre pas ici : téléchargez-le."
            ) from exc
    _KEPT.put(key, made)
    return made


def as_writable(record: File, storage: ObjectStorage) -> bytes:
    """The PDF or the Word file itself, or the one LibreOffice makes of an older Word, to write in
    (the buyer's act, ADR-098)."""
    kind = WORDS.get(record.mime)
    if kind is None and record.mime != PDF.mime:
        raise ApiError(409, "not_a_document", "Ce fichier n'est ni un PDF ni un document Word.")
    if kind is None or kind == DOCX:
        with storage.get(record.storage_key) as fileobj:
            return fileobj.read()
    key = (str(record.id), "docx")
    with _my_turn():  # asked again at each answer: made once
        if (kept := _KEPT.get(key)) is None:
            with storage.get(record.storage_key) as fileobj:
                data = fileobj.read()
            try:
                kept = soffice_convert(data, kind.extension, "docx", timeout=OFFICE_SECONDS)
            except ConversionUnavailable as exc:
                raise ApiError(
                    422, "unreadable", "Ce document ne s'ouvre pas ici : remplissez-le à la main."
                ) from exc
            _KEPT.put(key, kept)
    return kept


def sheets(record: File, storage: ObjectStorage) -> bytes:
    """A workbook as the page draws it (JSON of ``app/documents/workbook.py``)."""
    kind = SHEETS.get(record.mime)
    if kind is None:
        raise ApiError(409, "not_a_workbook", "Ce fichier n'est pas un classeur.")
    key = (str(record.id), "sheets")
    with _my_turn():
        if (kept := _KEPT.get(key)) is not None:
            return kept
        with storage.get(record.storage_key) as fileobj:
            data = fileobj.read()
        try:
            book = _read(data, kind)
        except workbook.TooBig as exc:
            raise ApiError(
                422, "too_big", "Ce classeur est trop grand pour s'afficher ici : téléchargez-le."
            ) from exc
        except (workbook.Unreadable, ConversionUnavailable) as exc:
            raise ApiError(
                422, "unreadable", "Ce classeur ne s'ouvre pas ici : téléchargez-le."
            ) from exc
    made = json.dumps(book, ensure_ascii=False, separators=(",", ":")).encode()
    if not book["uncounted"]:  # LibreOffice may count it the next time
        _KEPT.put(key, made)
    return made


def _read(data: bytes, kind: DetectedType) -> dict[str, object]:
    if kind != XLSX:
        data = soffice_convert(data, kind.extension, "xlsx", timeout=OFFICE_SECONDS)
    book = workbook.read(data)
    if not book["uncounted"]:
        return book
    try:
        counted = soffice_convert(data, "xlsx", "xlsx", timeout=OFFICE_SECONDS)
        return workbook.read(data, computed=counted) | {"uncounted": False}
    except (ConversionUnavailable, workbook.Unreadable, workbook.TooBig):
        logger.warning("a workbook shown without its totals: LibreOffice could not count them")
        return book


def page(record: File, number: int, storage: ObjectStorage) -> bytes:
    if record.mime != PDF.mime:
        raise ApiError(409, "not_a_pdf", "Ce fichier ne s'ouvre pas page par page.")
    try:
        with storage.get(record.storage_key) as fileobj:
            return render.draw(fileobj, number)
    except render.NoSuchPage as exc:
        raise ApiError(404, "not_found", "Cette page n'existe pas.") from exc
    except render.Unreadable as exc:
        raise ApiError(422, "unreadable", UNREADABLE) from exc
    except render.Busy as exc:
        raise _busy() from exc
