"""« Remplir sans taper » (ADR-101): a photo or a file fills a line of the profile."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Response, UploadFile, status

from app.core.deps import CurrentAuth, ScopedDb, require_any_module
from app.core.errors import ApiError
from app.routers.files import Storage, _scanner
from app.schemas.profile_read import (
    ProfileReadOut,
    ProfileReadSavedOut,
    ProfileReadSaveIn,
    ReadKind,
)
from app.services import profile_reads as svc
from app.storage.antivirus import VirusScanner
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(
    prefix="/profile/reads",
    tags=["profile"],
    dependencies=[Depends(require_any_module("reponse", "crm"))],
)
Queue = Annotated[JobQueue, Depends(get_job_queue)]


@router.get("")
def list_reads(_: CurrentAuth, db: ScopedDb, kind: ReadKind | None = None) -> list[ProfileReadOut]:
    """The files read, or being read, not saved yet."""
    return svc.waiting(db, kind)


@router.post("", status_code=status.HTTP_201_CREATED)
def start_read(
    kind: Annotated[ReadKind, Form()],
    files: list[UploadFile],
    ctx: CurrentAuth,
    db: ScopedDb,
    storage: Storage,
    queue: Queue,
    scanner: Annotated[VirusScanner, Depends(_scanner)],
) -> ProfileReadOut:
    """One machine, one product or one person: a file, or the photos of its pages."""
    if not files:
        raise ApiError(422, "no_file", "Déposez un fichier.")
    deposited = [(f.file, f.filename) for f in files]
    item = svc.start(db, ctx.org, ctx.user, kind, deposited, storage, scanner, queue)
    return svc.read_out(db, item)


@router.get("/{read_id}")
def get_read(read_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> ProfileReadOut:
    return svc.read_out(db, svc.get(db, read_id))


@router.post("/{read_id}/read")
def read_again(read_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, queue: Queue) -> ProfileReadOut:
    return svc.read_again(db, ctx.user, read_id, queue)


@router.post("/{read_id}/save", status_code=status.HTTP_201_CREATED)
def save_read(
    read_id: uuid.UUID, data: ProfileReadSaveIn, ctx: CurrentAuth, db: ScopedDb, storage: Storage
) -> ProfileReadSavedOut:
    return svc.save(db, ctx.org, ctx.user, read_id, data, storage)


@router.delete("/{read_id}", status_code=status.HTTP_204_NO_CONTENT)
def drop_read(read_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, storage: Storage) -> Response:
    svc.drop(db, ctx.user, read_id, storage)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
