"""A file opened on the screen (ADR-077): a PDF by its pages, a picture as it is, a Word or
Excel piece of a DCE by the text Pilao read in it; anything else is downloaded."""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import DceFile, DcePage, File
from app.documents import render
from app.domain.filetypes import JPEG, PDF, PNG
from app.schemas.files import FileViewOut, TextPageOut
from app.storage.objects import ObjectStorage

logger = logging.getLogger("pilao.files")
TEXT_PAGES = 200
VIEWED = (PDF.mime, PNG.mime, JPEG.mime)  # what every browser opens by itself
UNREADABLE = "Ce PDF ne s'ouvre pas ici : téléchargez-le."


def _texts(db: Session, record: File) -> list[TextPageOut]:
    piece = db.scalars(select(DceFile.id).where(DceFile.file_id == record.id)).first()
    if piece is None:
        return []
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
        out.shown = "text" if out.texts else "none"
    return out


def _busy() -> ApiError:
    return ApiError(503, "busy", "D'autres pages sont en cours d'ouverture : réessayez.")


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
