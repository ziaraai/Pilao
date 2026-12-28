"""What the Windows program « Pilao DCE » may do (ADR-105), with its own key: read the notices whose
DCE is to be taken by hand, send their files, say « DCE complet » or set a notice aside. The same
services as the page « Tous les DCE »; no cookie opens these routes, and the key opens no other."""

import io
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request, Response

from app.core.admin_deps import AdminDb
from app.core.errors import ApiError
from app.core.net import client_ip
from app.db.models import PlatformAdmin
from app.domain.dce_library import Trade
from app.routers.admin.dce_library import Days, checked_window
from app.routers.files import Storage
from app.schemas.dce_desk import DeskDceOut, DeskListOut
from app.schemas.dce_upload import DceUploadStartOut, LibraryUploadIn
from app.services import dce_upload
from app.services.admin import dce_desk as svc
from app.services.admin import dce_library
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(prefix="/dce-desk", tags=["dce-desk"])
Queue = Annotated[JobQueue, Depends(get_job_queue)]


def get_desk_admin(request: Request, db: AdminDb) -> PlatformAdmin:
    kind, _, key = request.headers.get("authorization", "").partition(" ")
    admin = svc.who(db, key.strip()) if kind.lower() == "bearer" else None
    if admin is None:
        raise ApiError(
            401,
            "desk_key_refused",
            "Clé refusée. Créez-en une nouvelle dans l'administration, « Tous les DCE ».",
        )
    return admin


DeskAdmin = Annotated[PlatformAdmin, Depends(get_desk_admin)]


@router.get("")
def to_take(_: DeskAdmin, db: AdminDb, trade: Trade = "cleaning", days: Days = 30) -> DeskListOut:
    return svc.to_take(db, trade, checked_window(days), datetime.now(UTC))


@router.get("/{tender_id}")
def standing(tender_id: uuid.UUID, _: DeskAdmin, db: AdminDb) -> DeskDceOut:
    return svc.standing(db, tender_id, datetime.now(UTC))


@router.post("/{tender_id}/uploads", status_code=201)
def start_upload(
    tender_id: uuid.UUID,
    data: LibraryUploadIn,
    request: Request,
    admin: DeskAdmin,
    db: AdminDb,
    storage: Storage,
) -> DceUploadStartOut:
    files = [f.announced() for f in data.files]
    upload = dce_upload.for_notice(db, admin, tender_id, files, storage, client_ip(request))
    return DceUploadStartOut(id=upload.id, part_bytes=upload.part_bytes, received=upload.received)


@router.put("/uploads/{upload_id}/parts/{number}", status_code=204)
def upload_part(
    upload_id: uuid.UUID,
    number: int,
    _: DeskAdmin,
    db: AdminDb,
    storage: Storage,
    data: Annotated[bytes, Body(media_type="application/octet-stream")],
) -> Response:
    dce_upload.receive(db, upload_id, None, number, io.BytesIO(data), len(data), storage)
    return Response(status_code=204)


@router.post("/uploads/{upload_id}/complete", status_code=202)
def complete_upload(
    upload_id: uuid.UUID, _: DeskAdmin, db: AdminDb, storage: Storage, queue: Queue
) -> Response:
    dce_upload.complete(db, upload_id, None, storage, queue)
    return Response(status_code=202)


@router.delete("/uploads/{upload_id}", status_code=204)
def cancel_upload(upload_id: uuid.UUID, _: DeskAdmin, db: AdminDb, storage: Storage) -> Response:
    dce_upload.cancel(db, upload_id, None, storage)
    return Response(status_code=204)


@router.post("/{tender_id}/finish", status_code=204)
def finish(
    tender_id: uuid.UUID, request: Request, admin: DeskAdmin, db: AdminDb, queue: Queue
) -> Response:
    """« DCE complet »: available to every company from now on (ADR-064)."""
    dce_library.finish(db, admin, tender_id, queue, client_ip(request))
    return Response(status_code=204)


@router.post("/{tender_id}/skip", status_code=204)
def skip(tender_id: uuid.UUID, request: Request, admin: DeskAdmin, db: AdminDb) -> Response:
    dce_library.skip(db, admin, tender_id, client_ip(request))
    return Response(status_code=204)
