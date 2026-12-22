"""« Tous les DCE » (ADR-063): the DCE of every open notice, worked in the administration and
available to every company (ADR-064)."""

import io
import uuid
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, Query, Request, Response, UploadFile
from fastapi.responses import StreamingResponse

from app.core.admin_deps import AdminDb, AdminReadDb, CurrentAdmin
from app.core.errors import ApiError
from app.core.net import client_ip
from app.domain.dce_library import Rank, Trade
from app.routers.files import Storage, _scanner
from app.schemas.admin import DceLibraryOut, DceTradeSwitchIn
from app.schemas.dce_upload import DceUploadStartOut, LibraryUploadIn
from app.schemas.files import DownloadUrlOut
from app.services import dce_collect, dce_upload
from app.services.admin import audit
from app.services.admin import dce_library as svc
from app.storage.antivirus import VirusScanner
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(prefix="/admin/dce-library", tags=["admin"])
WINDOWS = (7, 30, 90)  # days
Days = Annotated[int, Query()]


def _window(days: int) -> int:
    if days not in WINDOWS:
        raise ApiError(422, "invalid_window", "Période : 7, 30 ou 90 jours.")
    return days


@router.get("")
def library(
    db: AdminReadDb,
    storage: Storage,
    trade: Trade = "cleaning",
    days: Days = 30,
    rank: Rank | None = None,
) -> DceLibraryOut:
    """``rank``: only these notices in the list to take by hand (ADR-064)."""
    now = datetime.now(UTC)
    collecting = dce_collect.running(db, now) is not None
    return svc.library(db, trade, _window(days), now, collecting, storage, rank)


@router.put("/trades/{trade}", status_code=204)
def switch_trade(
    trade: Trade, data: DceTradeSwitchIn, request: Request, ctx: CurrentAdmin, db: AdminDb
) -> Response:
    svc.set_trade(db, ctx.admin, trade, data.enabled, client_ip(request))
    return Response(status_code=204)


@router.post("/collect", status_code=202)
def collect(
    request: Request,
    ctx: CurrentAdmin,
    db: AdminDb,
    storage: Storage,
    queue: Annotated[JobQueue, Depends(get_job_queue)],
) -> Response:
    """« Lancer le robot maintenant »: two hours at most."""
    if svc.full(db, storage):
        raise ApiError(409, "library_full", svc.FULL)
    now = datetime.now(UTC)
    audit.record(db, "dce_library_collected", admin=ctx.admin, ip=client_ip(request))
    dce_collect.start(db, now + dce_collect.BY_HAND, queue, now)
    return Response(status_code=202)


@router.post("/make-room", status_code=204)
def make_room(request: Request, ctx: CurrentAdmin, db: AdminDb, storage: Storage) -> Response:
    svc.make_room(db, ctx.admin, storage, client_ip(request))
    return Response(status_code=204)


@router.get("/archive")
def archive(
    ctx: CurrentAdmin,
    db: AdminDb,
    storage: Storage,
    trade: Trade = "cleaning",
    days: Days = 30,
    only_new: bool = False,
) -> StreamingResponse:
    """« Tout télécharger »: sent as it is written."""
    name, chunks = svc.archive(db, storage, trade, _window(days), only_new, datetime.now(UTC))
    return StreamingResponse(
        chunks,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


@router.get("/{tender_id}/download-url")
def download_url(tender_id: uuid.UUID, db: AdminReadDb, storage: Storage) -> DownloadUrlOut:
    return svc.download_url(db, tender_id, storage)


@router.put("/{tender_id}/file", status_code=204)
def deposit(
    tender_id: uuid.UUID,
    files: list[UploadFile],
    request: Request,
    ctx: CurrentAdmin,
    db: AdminDb,
    storage: Storage,
    scanner: Annotated[VirusScanner, Depends(_scanner)],
    queue: Annotated[JobQueue, Depends(get_job_queue)],
) -> Response:
    """The DCE taken by hand; several files make one ZIP. A new deposit replaces the file. It is
    then available to every company (ADR-064)."""
    sent = [(f.file, f.filename) for f in files]
    svc.deposit(db, ctx.admin, tender_id, sent, storage, scanner, queue, client_ip(request))
    return Response(status_code=204)


# The same deposit in small parts (ADR-065): what the page sends


@router.post("/{tender_id}/uploads", status_code=201)
def start_upload(
    tender_id: uuid.UUID,
    data: LibraryUploadIn,
    request: Request,
    ctx: CurrentAdmin,
    db: AdminDb,
    storage: Storage,
) -> DceUploadStartOut:
    files = [f.model_dump() for f in data.files]
    upload = dce_upload.for_notice(db, ctx.admin, tender_id, files, storage, client_ip(request))
    return DceUploadStartOut(id=upload.id, part_bytes=upload.part_bytes)


@router.put("/uploads/{upload_id}/parts/{number}", status_code=204)
def upload_part(
    upload_id: uuid.UUID,
    number: int,
    ctx: CurrentAdmin,
    db: AdminDb,
    storage: Storage,
    data: Annotated[bytes, Body(media_type="application/octet-stream")],
) -> Response:
    dce_upload.receive(db, upload_id, None, number, io.BytesIO(data), len(data), storage)
    return Response(status_code=204)


@router.post("/uploads/{upload_id}/complete", status_code=202)
def complete_upload(
    upload_id: uuid.UUID,
    ctx: CurrentAdmin,
    db: AdminDb,
    storage: Storage,
    queue: Annotated[JobQueue, Depends(get_job_queue)],
) -> Response:
    """Everything is sent: the worker checks it, then deposits it as above."""
    dce_upload.complete(db, upload_id, None, storage, queue)
    return Response(status_code=202)


@router.delete("/uploads/{upload_id}", status_code=204)
def cancel_upload(
    upload_id: uuid.UUID, ctx: CurrentAdmin, db: AdminDb, storage: Storage
) -> Response:
    """« Fermer » on a refusal."""
    dce_upload.cancel(db, upload_id, None, storage)
    return Response(status_code=204)


@router.post("/{tender_id}/skip", status_code=204)
def skip(tender_id: uuid.UUID, request: Request, ctx: CurrentAdmin, db: AdminDb) -> Response:
    svc.skip(db, ctx.admin, tender_id, client_ip(request))
    return Response(status_code=204)


@router.delete("/{tender_id}", status_code=204)
def reset(
    tender_id: uuid.UUID, request: Request, ctx: CurrentAdmin, db: AdminDb, storage: Storage
) -> Response:
    svc.reset(db, ctx.admin, tender_id, storage, client_ip(request))
    return Response(status_code=204)
