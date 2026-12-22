"""A company's DCE sent in small parts (ADR-065): announce the files, send each part, finish; the
worker then checks everything and the version appears in ``GET /bids/{id}/dce``."""

import io
import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Response

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.core.errors import ApiError
from app.db.models import Bid
from app.routers.files import Storage
from app.schemas.dce_upload import DceUploadIn, DceUploadOut, DceUploadStartOut
from app.services import dce_upload as svc
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(
    prefix="/bids/{bid_id}/dce/uploads",
    tags=["bids"],
    dependencies=[Depends(require_module("reponse"))],
)
Part = Annotated[bytes, Body(media_type="application/octet-stream")]


def _bid(db: ScopedDb, bid_id: uuid.UUID) -> Bid:
    bid = db.get(Bid, bid_id)
    if bid is None:
        raise ApiError(404, "not_found", "Dossier introuvable.")
    return bid


@router.post("", status_code=201)
def start(
    bid_id: uuid.UUID, data: DceUploadIn, ctx: CurrentAuth, db: ScopedDb, storage: Storage
) -> DceUploadStartOut:
    """``mode`` and ``analyse``: as in ``POST /bids/{id}/dce``."""
    files = [f.announced() for f in data.files]
    upload = svc.for_dossier(
        db, ctx.user, _bid(db, bid_id), files, storage, data.mode, data.analyse
    )
    return DceUploadStartOut(id=upload.id, part_bytes=upload.part_bytes, received=upload.received)


@router.get("")
def current(bid_id: uuid.UUID, db: ScopedDb) -> DceUploadOut | None:
    upload = svc.of_dossier(db, _bid(db, bid_id))
    if upload is None:
        return None
    return DceUploadOut.model_validate(upload, from_attributes=True)


@router.put("/{upload_id}/parts/{number}", status_code=204)
def part(
    bid_id: uuid.UUID, upload_id: uuid.UUID, number: int, db: ScopedDb, storage: Storage, data: Part
) -> Response:
    svc.receive(db, upload_id, _bid(db, bid_id), number, io.BytesIO(data), len(data), storage)
    return Response(status_code=204)


@router.post("/{upload_id}/complete", status_code=202)
def complete(
    bid_id: uuid.UUID,
    upload_id: uuid.UUID,
    db: ScopedDb,
    storage: Storage,
    queue: Annotated[JobQueue, Depends(get_job_queue)],
) -> Response:
    svc.complete(db, upload_id, _bid(db, bid_id), storage, queue)
    return Response(status_code=202)


@router.delete("/{upload_id}", status_code=204)
def cancel(bid_id: uuid.UUID, upload_id: uuid.UUID, db: ScopedDb, storage: Storage) -> Response:
    """« Fermer » on a refusal."""
    svc.cancel(db, upload_id, _bid(db, bid_id), storage)
    return Response(status_code=204)
