"""« Importer un devis » (ADR-080): deposit, reading, review, saving."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, UploadFile, status

from app.core.deps import PRICES, CurrentAuth, ScopedDb, require_module
from app.core.errors import ApiError
from app.routers.files import Storage, _scanner
from app.schemas.crm import CrmQuoteOut
from app.schemas.quote_import import QuoteImportOut, QuoteImportSaveIn
from app.services import quote_import as svc
from app.storage.antivirus import VirusScanner
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(
    prefix="/crm/quote-imports",
    tags=["crm"],
    dependencies=[Depends(require_module("crm")), PRICES],
)
Queue = Annotated[JobQueue, Depends(get_job_queue)]


@router.get("")
def list_imports(_: CurrentAuth, db: ScopedDb) -> list[QuoteImportOut]:
    """The ones read, or being read, not saved yet."""
    return svc.waiting(db)


@router.post("", status_code=status.HTTP_201_CREATED)
def start_import(
    files: list[UploadFile],
    ctx: CurrentAuth,
    db: ScopedDb,
    storage: Storage,
    queue: Queue,
    scanner: Annotated[VirusScanner, Depends(_scanner)],
) -> QuoteImportOut:
    """One quote: a file, or the photos of its pages in their order."""
    if not files:
        raise ApiError(422, "no_file", "Déposez un fichier.")
    deposited = [(f.file, f.filename) for f in files]
    item = svc.start_import(db, ctx.org, ctx.user, deposited, storage, scanner, queue)
    return svc.import_out(db, item)


@router.get("/{import_id}")
def get_import(import_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> QuoteImportOut:
    return svc.import_out(db, svc.get_import(db, import_id))


@router.post("/{import_id}/read")
def read_again(
    import_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, queue: Queue
) -> QuoteImportOut:
    return svc.read_again(db, ctx.user, import_id, queue)


@router.post("/{import_id}/save", status_code=status.HTTP_201_CREATED)
def save_import(
    import_id: uuid.UUID, data: QuoteImportSaveIn, ctx: CurrentAuth, db: ScopedDb, queue: Queue
) -> CrmQuoteOut:
    return svc.save_import(db, ctx.user, import_id, data, queue)


@router.delete("/{import_id}", status_code=status.HTTP_204_NO_CONTENT)
def drop_import(import_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, storage: Storage) -> Response:
    svc.drop_import(db, ctx.user, import_id, storage)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
