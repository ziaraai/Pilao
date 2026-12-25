"""« Devis et factures » (ADR-090): the settings of the company's documents. Not tied to the CRM:
the quotes of the consultations follow them too."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.core.deps import PRICES, CurrentAuth, ScopedDb
from app.exports.pdf import PdfConverter, get_pdf_converter
from app.schemas.document_settings import (
    DocumentPreviewIn,
    DocumentSettingsIn,
    DocumentSettingsOut,
)
from app.services import document_settings as svc
from app.storage.objects import ObjectStorage, get_storage
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(prefix="/document-settings", tags=["documents"], dependencies=[PRICES])
Queue = Annotated[JobQueue, Depends(get_job_queue)]
Storage = Annotated[ObjectStorage, Depends(get_storage)]
Converter = Annotated[PdfConverter, Depends(get_pdf_converter)]


@router.get("")
def get_document_settings(ctx: CurrentAuth, db: ScopedDb) -> DocumentSettingsOut:
    return svc.get_settings(db, ctx.org)


@router.put("")
def put_document_settings(
    data: DocumentSettingsIn, ctx: CurrentAuth, db: ScopedDb, queue: Queue
) -> DocumentSettingsOut:
    return svc.save_settings(db, ctx.user, ctx.org, data, queue)


@router.post("/preview")
def preview_document(
    data: DocumentPreviewIn, ctx: CurrentAuth, db: ScopedDb, storage: Storage, converter: Converter
) -> Response:
    """The first page of an example, as a picture; nothing is saved."""
    picture = svc.preview(db, ctx.org, data, storage, converter)
    return Response(picture, media_type="image/webp", headers={"Cache-Control": "no-store"})
