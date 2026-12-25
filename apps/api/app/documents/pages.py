"""Page-by-page text of DCE pieces (US-3.1 CA3), with OCR for scanned pages.

Every page keeps its number so that each extracted fact can cite "file + page"
(CLAUDE.md §5.2). DOCX has no pages: its text is stored as page 1 and ``paginated`` is False.
"""

import io
import os
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field
from functools import partial
from typing import Any, BinaryIO

import pdfplumber
import pypdfium2
from docx import Document
from openpyxl import load_workbook
from PIL import Image

from app.documents import render
from app.documents.convert import ConversionUnavailable, readable_form
from app.documents.ocr import OcrEngine, OcrUnavailable
from app.domain.filetypes import (
    DOCX,
    JPEG,
    PDF,
    PNG,
    SHEETS_TO_CONVERT,
    TEXT_TO_CONVERT,
    XLSX,
)

MAX_PAGES = 600
MAX_OCR_PAGES = 200  # per file: a 300-page DCE is rarely more than a few scanned pieces
MIN_TEXT_CHARS = 40  # a page with less text is treated as scanned
STRIP_MAX_HEIGHT = 60.0  # points: a line or two of text drawn as an image
STRIP_MIN_RATIO = 3.0
OCR_RESOLUTION = 200
# Scanned pages of a file read at the same time (ADR-089), one processor each: one is left to
# the others, and no more images wait in memory
AT_ONCE = max(1, min(3, (os.cpu_count() or 1) - 1))
SCAN_SIDE = 2400  # pixels: a page read while someone waits
PLAN_MIN_SIDE = 1200.0  # points: beyond an A3 (1191), the sheet is a plan
MAX_SHEET_ROWS = 5000
MAX_CHARS = 5_000_000
FIRST_CHARS = 5000


@dataclass
class PageText:
    page: int
    text: str
    ocr_used: bool = False


@dataclass
class Extraction:
    pages: list[PageText] = field(default_factory=list)
    status: str = "ready"  # ready | error | unsupported | ocr_unavailable
    error: str | None = None
    paginated: bool = True

    @property
    def ocr_used(self) -> bool:
        return any(p.ocr_used for p in self.pages)


def _ocr(ocr: OcrEngine | None, image: Image.Image) -> str | None:
    """Text of an image, or None if no OCR engine can run."""
    if ocr is None:
        return None
    try:
        return ocr.image_to_text(image).strip()
    except OcrUnavailable:
        return None


def _drawn_text(page: Any) -> bool:
    """Lines of text drawn as images on a page that has a text layer too: a CCTB « fiche
    d'intervention » writes each description as a small picture (25/11). Two thin strips at
    least (much wider than high, a line's height): a logo or a photo is not text."""
    strips = 0
    for image in page.images:
        width = float(image["x1"]) - float(image["x0"])
        height = float(image["bottom"]) - float(image["top"])
        if 0 < height <= STRIP_MAX_HEIGHT and width >= STRIP_MIN_RATIO * height:
            strips += 1
    return strips >= 2


def _missing_lines(text: str, read: str) -> str:
    """The lines OCR found that the text layer does not have (spacing and case ignored)."""

    def norm(line: str) -> str:
        return " ".join(line.lower().split())

    known = norm(text)
    return "\n".join(
        line.strip() for line in read.splitlines() if norm(line) and norm(line) not in known
    )


def _plan_text(fileobj: BinaryIO, number: int) -> str:
    """The text written on a plan, read by PDFium without its drawing: pdfplumber takes apart
    every line of it (13 s and 530 MB measured for one A0 of 3 MB, 0.1 s here), and an OCR of
    such a sheet takes a minute for a few labels."""
    with closing(pypdfium2.PdfDocument(fileobj)) as pdf:
        text: str = pdf[number - 1].get_textpage().get_text_range()
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def first_text(fileobj: BinaryIO, mime: str) -> str:
    """The beginning of a PDF or a Word, to tell what it is: quick, without OCR nor layout. A
    file that does not open gives nothing. Leaves the cursor at 0."""
    try:
        if mime == PDF.mime:
            fileobj.seek(0)
            with render.opened(fileobj) as pdf:
                pages = [pdf[n].get_textpage().get_text_range() for n in range(min(len(pdf), 2))]
            return "\n".join(pages)[:FIRST_CHARS]
        if mime == DOCX.mime:
            fileobj.seek(0)
            lines = (p.text for p in Document(fileobj).paragraphs[:80])
            return "\n".join(line for line in lines if line.strip())[:FIRST_CHARS]
    except Exception:  # noqa: BLE001 - corrupt or protected: its type is only a convenience
        return ""
    finally:
        fileobj.seek(0)
    return ""


def quick_pages(
    fileobj: BinaryIO, mime: str, ocr: OcrEngine | None, scanned: int, most: int = MAX_PAGES
) -> list[PageText]:
    """What a file says, while someone waits for the answer: the text of the first ``most``
    pages, and an OCR of the first ``scanned`` ones without any. Unreadable: nothing."""
    if mime != PDF.mime:
        return [p for p in extract_pages(fileobj, mime, ocr).pages if p.text][:most]
    pages: list[PageText] = []
    images: dict[int, Image.Image] = {}
    fileobj.seek(0)
    try:
        with render.opened(fileobj) as pdf:
            for n in range(min(len(pdf), most)):
                page = pdf[n]
                text = page.get_textpage().get_text_range().strip()
                if len(text) < MIN_TEXT_CHARS and len(images) < scanned:
                    scale = min(OCR_RESOLUTION / 72, SCAN_SIDE / max(page.get_size()))
                    images[n] = page.render(scale=scale).to_pil()
                pages.append(PageText(n + 1, text))
    except render.Busy:
        raise
    except Exception:  # noqa: BLE001 - corrupt or protected
        return []
    finally:
        fileobj.seek(0)
    with ThreadPoolExecutor(AT_ONCE) as pool:  # PDFium is free again: an OCR takes seconds
        for n, read in zip(images, pool.map(partial(_ocr, ocr), images.values()), strict=True):
            if read:
                pages[n] = PageText(n + 1, read, True)
    return [p for p in pages if p.text]


def _joined(text: str, read: str | None) -> tuple[str, bool]:
    """The text of a page once read by OCR, and whether the OCR gave some of it."""
    if read is None:
        return text, False
    if len(read) > len(text):
        return read, True  # the whole page read, in its order
    if len(text) < MIN_TEXT_CHARS:
        return text, False
    extra = _missing_lines(text, read)
    return (f"{text}\n{extra}", True) if extra else (text, False)


def _pdf(fileobj: BinaryIO, ocr: OcrEngine | None) -> Extraction:
    result = Extraction()
    ocr_budget, ocr_missing, total = MAX_OCR_PAGES, False, 0
    reading: deque[tuple[PageText, Future[str | None]]] = deque()

    def settle(most: int) -> None:
        """The oldest readings waited for, until ``most`` are left under way."""
        nonlocal ocr_missing, total
        while len(reading) > most:
            page, answer = reading.popleft()
            read, before = answer.result(), len(page.text)
            ocr_missing = ocr_missing or read is None
            page.text, page.ocr_used = _joined(page.text, read)
            total += len(page.text) - before

    try:
        with (
            ThreadPoolExecutor(AT_ONCE) as pool,
            pdfplumber.open(fileobj) as pdf,  # type: ignore[arg-type]
        ):
            if len(pdf.pages) > MAX_PAGES:
                return Extraction(status="error", error=f"Plus de {MAX_PAGES} pages.")
            for number, page in enumerate(pdf.pages, start=1):
                plan = max(page.width, page.height) > PLAN_MIN_SIDE
                text = _plan_text(fileobj, number) if plan else (page.extract_text() or "").strip()
                found = PageText(number, text)
                if not plan and (len(text) < MIN_TEXT_CHARS or _drawn_text(page)):
                    if ocr_budget > 0:
                        ocr_budget -= 1
                        settle(AT_ONCE - 1)
                        image = page.to_image(resolution=OCR_RESOLUTION).original
                        reading.append((found, pool.submit(_ocr, ocr, image)))
                    else:
                        ocr_missing = True
                page.close()  # frees the page's parsed objects: memory stays flat on long PDFs
                total += len(text)
                result.pages.append(found)
                if total > MAX_CHARS:
                    break
            settle(0)
            if total > MAX_CHARS:
                return Extraction(status="error", error="Document trop volumineux.")
    except Exception:  # noqa: BLE001 - corrupt or encrypted PDF
        return Extraction(status="error", error="PDF illisible (corrompu ou protégé).")
    if ocr_missing:
        result.status = "ocr_unavailable"
    return result


def _docx(fileobj: BinaryIO) -> Extraction:
    try:
        doc = Document(fileobj)
    except Exception:  # noqa: BLE001
        return Extraction(status="error", error="Document Word illisible.")
    parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(dict.fromkeys(cells)))
    text = "\n".join(parts)[:MAX_CHARS]
    return Extraction(pages=[PageText(1, text)], paginated=False)


def _xlsx(fileobj: BinaryIO) -> Extraction:
    """One "page" per sheet: BPU, DPGF and DQE are spreadsheets."""
    try:
        wb = load_workbook(fileobj, read_only=True, data_only=True)
    except Exception:  # noqa: BLE001
        return Extraction(status="error", error="Classeur Excel illisible.")
    result, total = Extraction(), 0
    try:
        for number, ws in enumerate(wb.worksheets, start=1):
            lines = [f"Feuille : {ws.title}"]
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if i >= MAX_SHEET_ROWS:
                    lines.append("[… lignes suivantes non lues]")
                    break
                cells = [str(v).strip() for v in row if v is not None and str(v).strip()]
                if cells:
                    lines.append(" | ".join(cells))
            text = "\n".join(lines)
            total += len(text)
            if total > MAX_CHARS:
                return Extraction(status="error", error="Classeur trop volumineux.")
            result.pages.append(PageText(number, text))
    except Exception:  # noqa: BLE001
        return Extraction(status="error", error="Classeur Excel illisible.")
    finally:
        wb.close()
    return result


def _image(fileobj: BinaryIO, ocr: OcrEngine | None) -> Extraction:
    try:
        image = Image.open(fileobj)
        image.load()
    except Exception:  # noqa: BLE001
        return Extraction(status="error", error="Image illisible.")
    read = _ocr(ocr, image)
    if read is None:
        return Extraction(pages=[PageText(1, "")], status="ocr_unavailable")
    return Extraction(pages=[PageText(1, read, True)])


def extract_pages(fileobj: BinaryIO, mime: str, ocr: OcrEngine | None) -> Extraction:
    fileobj.seek(0)
    to_convert = {t.mime: t for t in (*TEXT_TO_CONVERT, *SHEETS_TO_CONVERT)}
    if mime in to_convert:  # LibreOffice / Office 97-2003: a PDF keeps the pages (ADR-034)
        try:
            converted, kind = readable_form(fileobj.read(), to_convert[mime], text_target="pdf")
        except ConversionUnavailable as exc:
            return Extraction(status="error", error=f"Lecture impossible : {exc}")
        fileobj, mime = io.BytesIO(converted), kind.mime
    data: BinaryIO = io.BytesIO(fileobj.read()) if mime != PDF.mime else fileobj
    if mime == PDF.mime:
        return _pdf(data, ocr)
    if mime == DOCX.mime:
        return _docx(data)
    if mime == XLSX.mime:
        return _xlsx(data)
    if mime in (PNG.mime, JPEG.mime):
        return _image(data, ocr)
    return Extraction(status="unsupported")
