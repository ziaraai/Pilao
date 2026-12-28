"""« Tous les DCE » (ADR-063): the DCE of every open notice, worked in the administration and
available to every company (ADR-064)."""

import io
import uuid
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, Query, Request, Response
from fastapi.responses import StreamingResponse

from app.core.admin_deps import AdminDb, AdminReadDb, CurrentAdmin
from app.core.errors import ApiError
from app.core.net import ApiBase, client_ip
from app.domain.dce_library import Rank, Trade
from app.routers.files import Storage
from app.schemas.admin import DceContentsOut, DceLibraryOut, DceTradeSwitchIn
from app.schemas.dce_upload import DceUploadStartOut, LibraryUploadIn
from app.schemas.files import DownloadUrlOut
from app.services import dce_collect, dce_upload
from app.services.admin import audit
from app.services.admin import dce_library as svc
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(prefix="/admin/dce-library", tags=["admin"])
WINDOWS = (7, 30, 90)  # days
Days = Annotated[int, Query()]


def checked_window(days: int) -> int:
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
    return svc.library(db, trade, checked_window(days), now, collecting, storage, rank)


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
    name, chunks = svc.archive(
        db, storage, trade, checked_window(days), only_new, datetime.now(UTC)
    )
    return StreamingResponse(
        chunks,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


@router.get("/{tender_id}")
def contents(tender_id: uuid.UUID, db: AdminReadDb) -> DceContentsOut:
    """A notice opened: every file of its DCE, by type (ADR-067)."""
    return svc.contents(db, tender_id, datetime.now(UTC))


@router.get("/{tender_id}/download-url")
def download_url(
    tender_id: uuid.UUID, db: AdminReadDb, storage: Storage, api: ApiBase
) -> DownloadUrlOut:
    return svc.download_url(db, tender_id, storage, api)


@router.get("/{tender_id}/files/{file_id}/download-url")
def file_url(
    tender_id: uuid.UUID, file_id: uuid.UUID, db: AdminReadDb, storage: Storage
) -> DownloadUrlOut:
    return svc.file_url(db, tender_id, file_id, storage)


@router.delete("/{tender_id}/files/{file_id}", status_code=204)
def remove_file(
    tender_id: uuid.UUID,
    file_id: uuid.UUID,
    request: Request,
    ctx: CurrentAdmin,
    db: AdminDb,
    storage: Storage,
) -> Response:
    svc.remove_file(db, ctx.admin, tender_id, file_id, storage, client_ip(request))
    return Response(status_code=204)


@router.post("/{tender_id}/finish", status_code=204)
def finish(
    tender_id: uuid.UUID,
    request: Request,
    ctx: CurrentAdmin,
    db: AdminDb,
    queue: Annotated[JobQueue, Depends(get_job_queue)],
) -> Response:
    """« DCE complet »: available to every company from now on (ADR-064)."""
    svc.finish(db, ctx.admin, tender_id, queue, client_ip(request))
    return Response(status_code=204)


# The files taken by hand, each in small parts (ADR-065, ADR-067)


@router.post("/{tender_id}/uploads", status_code=201)
def start_upload(
    tender_id: uuid.UUID,
    data: LibraryUploadIn,
    request: Request,
    ctx: CurrentAdmin,
    db: AdminDb,
    storage: Storage,
) -> DceUploadStartOut:
    files = [f.announced() for f in data.files]
    upload = dce_upload.for_notice(db, ctx.admin, tender_id, files, storage, client_ip(request))
    return DceUploadStartOut(id=upload.id, part_bytes=upload.part_bytes, received=upload.received)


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
    """Everything is sent: the worker checks it, then puts it in the notice's DCE."""
    dce_upload.complete(db, upload_id, None, storage, queue)
    return Response(status_code=202)


@router.delete("/uploads/{upload_id}", status_code=204)
def cancel_upload(
    upload_id: uuid.UUID, ctx: CurrentAdmin, db: AdminDb, storage: Storage
) -> Response:
    """« Fermer » on a refusal, « Annuler » on a file being sent."""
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
