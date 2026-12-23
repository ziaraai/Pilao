"""A PDF shown page by page as pictures (ADR-077): it reads the same on every phone and
computer, and opens at the page asked for. PDFium cannot be used by two threads at once."""

import io
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from typing import BinaryIO

import pypdfium2

WIDTH = 1600.0  # pixels: an A4 read at ease on a sharp screen
LONGEST = 4200.0  # a plan (A0): large enough to zoom in, never a gigantic picture
QUALITY = 82
WAIT_SECONDS = 25.0

_ONE_AT_A_TIME = threading.Lock()


class Busy(Exception):
    """Other pages are being drawn: ask again in a moment."""


class Unreadable(Exception):
    """Not a PDF PDFium can open (damaged, or closed by a password)."""


class NoSuchPage(Exception):
    pass


@contextmanager
def _document(fileobj: BinaryIO) -> Iterator[pypdfium2.PdfDocument]:
    if not _ONE_AT_A_TIME.acquire(timeout=WAIT_SECONDS):
        raise Busy
    try:
        try:
            document = pypdfium2.PdfDocument(fileobj, autoclose=False)
        except pypdfium2.PdfiumError as exc:
            raise Unreadable from exc
        with closing(document):
            yield document
    finally:
        _ONE_AT_A_TIME.release()


def page_count(fileobj: BinaryIO) -> int:
    with _document(fileobj) as document:
        return len(document)


def draw(fileobj: BinaryIO, page: int) -> bytes:
    """The page (from 1) as a WebP picture."""
    with _document(fileobj) as document:
        if not 1 <= page <= len(document):
            raise NoSuchPage
        try:
            with closing(document[page - 1]) as sheet:
                width, height = sheet.get_size()
                scale = min(WIDTH / max(width, 1.0), LONGEST / max(width, height, 1.0))
                if max(width, height) > WIDTH / 1.3:  # a plan keeps its small print
                    scale = LONGEST / max(width, height)
                with closing(sheet.render(scale=scale)) as bitmap:
                    image = bitmap.to_pil().convert("RGB")
        except pypdfium2.PdfiumError as exc:
            raise Unreadable from exc
    out = io.BytesIO()
    image.save(out, "WEBP", quality=QUALITY, method=2)
    return out.getvalue()
