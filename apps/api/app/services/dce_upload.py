"""A DCE sent in small parts and checked by the worker (ADR-065).

Most DCE carry plans: one request of 300 MB is cut by nginx, and the antivirus takes minutes. The
page announces its files, sends them part by part, then the worker puts them together and follows
the path of any deposit: « Tous les DCE » (``admin/dce_library.py``) for the administration, a
version of the dossier's DCE or forgotten pieces (``dce.py``) for a company. Until then nothing of
the deposit exists elsewhere than here; its line and its parts go once it is in its place.

A connection cut loses at most one part (ADR-067): the same files announced again go on where they
stopped, for a day. In « Tous les DCE » each file is sent apart: one refused never stops the others.
"""

import logging
import shutil
import tempfile
import uuid
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from typing import Any, BinaryIO, Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.tenancy import scope_session, unscope_session
from app.db.models import Bid, DceUpload, Organization, PlatformAdmin, Tender, User
from app.domain.uploads import size_label
from app.services import dce as dce_svc
from app.services import dce_share
from app.services.admin import dce_library, dce_pieces
from app.services.dce_upload_parts import delete_parts, part_key, parts
from app.services.files import refuse_over_quota
from app.storage.antivirus import VirusScanner
from app.storage.objects import ObjectStorage
from app.workers.queue import UPLOAD_JOB_TIMEOUT_SECONDS, JobQueue, will_retry

logger = logging.getLogger("pilao.dce_upload")

Mode = Literal["new", "add"]
MAX_FILES = dce_svc.MAX_FILES_PER_DEPOSIT
ABANDONED = timedelta(hours=24)  # without a new part
DEAD = timedelta(seconds=2 * UPLOAD_JOB_TIMEOUT_SECONDS)  # the check never ended
REFUSAL_KEPT = timedelta(days=7)
ROOM = 4  # the parts, the files put together, the copy kept, and what a ZIP gives
MARGIN = 1024**3  # left free for the rest of the server; the robot stops well before (5 Go)

BUSY = "Un dépôt est déjà en cours de traitement."
BUSY_FILE = "Ce fichier est déjà en cours de vérification."
GONE = "Cet envoi n'existe plus : recommencez le dépôt."
NO_ROOM = (
    "Il n'y a plus assez de place sur le serveur pour ce dépôt. "
    "Laissez des plans de côté, ou réessayez plus tard."
)
STOPPED = "La vérification s'est interrompue. Recommencez le dépôt."


# ---------- the parts -----------------------------------------------------------------------


def _check_size(files: list[dict[str, Any]], storage: ObjectStorage) -> None:
    """Said before anything is sent."""
    if not files:
        raise ApiError(422, "no_file", "Déposez au moins un fichier.")
    if len(files) > MAX_FILES:
        raise ApiError(422, "too_many_files", f"{MAX_FILES} fichiers maximum par dépôt.")
    empty = next((f["name"] for f in files if f["size"] == 0), None)
    if empty is not None:
        raise ApiError(422, "empty_file", f"« {empty} » est vide.")
    s, total = get_settings(), sum(f["size"] for f in files)
    if total > s.max_dce_upload_bytes:
        several = f" ({len(files)} fichiers)" if len(files) > 1 else ""
        raise ApiError(
            413,
            "file_too_large",
            f"Ce dépôt fait {size_label(total)}{several} : "
            f"{size_label(s.max_dce_upload_bytes)} maximum. Laissez des plans de côté.",
        )
    free = storage.free_bytes()
    if free is not None and free < MARGIN + ROOM * total:
        raise ApiError(409, "storage_full", NO_ROOM)


def _begin(db: Session, upload: DceUpload) -> DceUpload:
    upload.part_bytes = get_settings().dce_upload_part_bytes
    upload.received, upload.status = [], "receiving"
    db.add(upload)
    try:
        db.commit()
    except IntegrityError:  # two pages started at the same moment
        db.rollback()
        raise ApiError(409, "dce_processing", BUSY) from None
    return upload


def _checking(upload: DceUpload) -> bool:
    return upload.status == "checking" and upload.updated_at > datetime.now(UTC) - DEAD


def for_notice(
    db: Session,
    admin: PlatformAdmin,
    tender_id: uuid.UUID,
    files: list[dict[str, Any]],
    storage: ObjectStorage,
    ip: str | None,
) -> DceUpload:
    if db.get(Tender, tender_id) is None:
        raise ApiError(404, "not_found", dce_pieces.NOT_FOUND)
    _check_size(files, storage)
    names = [f["name"] for f in files]
    for before in db.scalars(
        select(DceUpload)
        .where(DceUpload.org_id.is_(None), DceUpload.tender_id == tender_id)
        .with_for_update()
    ).all():
        if before.files == files:
            if _checking(before):
                db.rollback()
                raise ApiError(409, "dce_processing", BUSY_FILE)
            if before.status == "receiving":  # cut: it goes on
                before.updated_at = datetime.now(UTC)
                db.commit()
                return before
        elif before.status != "error" or [f["name"] for f in before.files] != names:
            continue  # another file, on its way or refused: it stays
        delete_parts(before, storage)
        db.delete(before)
    db.flush()
    upload = DceUpload(tender_id=tender_id, mode="library", files=files, admin_id=admin.id, ip=ip)
    return _begin(db, upload)


def for_dossier(
    db: Session,
    user: User,
    bid: Bid,
    files: list[dict[str, Any]],
    storage: ObjectStorage,
    mode: Mode,
    auto_analysis: bool,
) -> DceUpload:
    _check_size(files, storage)
    refuse_over_quota(db, sum(f["size"] for f in files), get_settings().org_storage_quota_bytes)
    dce_svc.check_ready_for(db, bid, mode)
    upload = DceUpload(
        org_id=bid.org_id,
        bid_id=bid.id,
        mode=mode,
        auto_analysis=auto_analysis,
        files=files,
        user_id=user.id,
    )
    before = db.scalar(select(DceUpload).where(DceUpload.bid_id == bid.id).with_for_update())
    if before is not None:
        if _checking(before):
            db.rollback()
            raise ApiError(409, "dce_processing", BUSY)
        if before.status == "receiving" and (before.files, before.mode) == (files, mode):
            before.auto_analysis, before.user_id = auto_analysis, user.id
            before.updated_at = datetime.now(UTC)
            db.commit()
            return before
        delete_parts(before, storage)  # another deposit left halfway, or refused
        db.delete(before)
        db.flush()
    return _begin(db, upload)


def _locked(db: Session, upload_id: uuid.UUID, bid: Bid | None) -> DceUpload:
    """The upload as it is now, seen from its own place only: the dossier, or (``bid`` None) the
    administration."""
    place = DceUpload.org_id.is_(None) if bid is None else DceUpload.bid_id == bid.id
    upload = db.scalar(
        select(DceUpload)
        .where(DceUpload.id == upload_id, place)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if upload is None:
        raise ApiError(404, "not_found", GONE)
    return upload


def receive(
    db: Session,
    upload_id: uuid.UUID,
    bid: Bid | None,
    number: int,
    data: BinaryIO,
    size: int,
    storage: ObjectStorage,
) -> None:
    """One part; sent again after a cut, it replaces itself."""
    upload = _locked(db, upload_id, bid)
    if upload.status != "receiving":
        raise ApiError(409, "already_sent", "Cet envoi est déjà terminé.")
    expected = parts(upload)
    if not 0 <= number < len(expected) or size != expected[number][1]:
        raise ApiError(422, "invalid_part", "Envoi incomplet : recommencez le dépôt.")
    storage.put(part_key(upload.id, number), data, "application/octet-stream")
    upload.received = sorted({*upload.received, number})
    upload.updated_at = datetime.now(UTC)
    db.commit()


def complete(
    db: Session, upload_id: uuid.UUID, bid: Bid | None, storage: ObjectStorage, queue: JobQueue
) -> None:
    """Everything is sent: the worker takes over. Asked twice (an answer lost), done once."""
    upload = _locked(db, upload_id, bid)
    if upload.status != "receiving":
        db.rollback()
        return
    if len(upload.received) != len(parts(upload)):
        raise ApiError(409, "missing_parts", "Envoi incomplet : recommencez le dépôt.")
    upload.status = "checking"
    db.commit()
    try:
        queue.enqueue_check_upload(upload.id, library=upload.org_id is None)
    except Exception:
        logger.exception("could not enqueue the upload %s", upload.id)
        _drop(db, upload, storage)
        raise ApiError(
            503, "queue_unavailable", "File d'attente indisponible. Réessayez plus tard."
        ) from None


def cancel(db: Session, upload_id: uuid.UUID, bid: Bid | None, storage: ObjectStorage) -> None:
    """« Fermer » on a refusal, or an upload given up. Not while it is checked."""
    upload = _locked(db, upload_id, bid)
    if upload.status == "checking":
        raise ApiError(409, "dce_processing", BUSY)
    _drop(db, upload, storage)


def _drop(db: Session, upload: DceUpload, storage: ObjectStorage) -> None:
    delete_parts(upload, storage)
    db.delete(upload)
    db.commit()


# ---------- what the pages show -------------------------------------------------------------


def of_dossier(db: Session, bid: Bid) -> DceUpload | None:
    """The deposit being checked, or refused; nothing while it is sent (the page knows)."""
    return db.scalar(
        select(DceUpload).where(DceUpload.bid_id == bid.id, DceUpload.status != "receiving")
    )


# ---------- the worker ----------------------------------------------------------------------


def _assemble(
    upload: DceUpload, storage: ObjectStorage, opened: ExitStack
) -> list[tuple[BinaryIO, str | None]]:
    files: list[tuple[BinaryIO, str | None]] = [
        (opened.enter_context(tempfile.TemporaryFile()), f["name"])  # noqa: SIM115
        for f in upload.files
    ]
    for number, (n, _) in enumerate(parts(upload)):
        with storage.get(part_key(upload.id, number)) as part:
            shutil.copyfileobj(part, files[n][0], 1024 * 1024)
    return files


def _keep(
    db: Session,
    upload: DceUpload,
    files: list[tuple[BinaryIO, str | None]],
    storage: ObjectStorage,
    scanner: VirusScanner,
    queue: JobQueue,
) -> None:
    if upload.bid_id is None or upload.org_id is None:
        admin = db.get(PlatformAdmin, upload.admin_id) if upload.admin_id else None
        if upload.tender_id is None or admin is None:
            raise ApiError(404, "not_found", dce_pieces.NOT_FOUND)
        dce_library.add(db, admin, upload.tender_id, files, storage, scanner, queue, upload.ip)
        return
    bid, org = db.get_one(Bid, upload.bid_id), db.get_one(Organization, upload.org_id)
    user = db.get(User, upload.user_id) if upload.user_id else dce_share.depositor(db, bid)
    if user is None:
        raise ApiError(404, "not_found", GONE)
    if upload.mode == "add":
        dce_svc.add_files(db, org, user, bid, files, storage, scanner, queue)
    else:
        dce_svc.create_version(
            db,
            org,
            user,
            bid,
            files,
            storage,
            scanner,
            queue,
            auto_analysis=upload.auto_analysis,
        )


def _refuse(db: Session, upload_id: uuid.UUID, message: str, storage: ObjectStorage) -> None:
    upload = db.get(DceUpload, upload_id)
    if upload is None:  # its dossier was deleted meanwhile
        return
    delete_parts(upload, storage)
    upload.status, upload.error = "error", message
    db.commit()


def run_check(
    db: Session,
    upload_id: uuid.UUID,
    storage: ObjectStorage,
    scanner: VirusScanner,
    queue: JobQueue,
) -> None:
    upload = db.get(DceUpload, upload_id)
    if upload is None or upload.status != "checking":
        return  # its dossier was deleted, or a second delivery of the job
    if upload.org_id is not None:
        scope_session(db, upload.org_id)  # the worker's session: this company's rows only
    try:
        with ExitStack() as opened:
            _keep(db, upload, _assemble(upload, storage, opened), storage, scanner, queue)
    except ApiError as exc:
        db.rollback()
        if exc.code == "scan_unavailable" and will_retry():
            raise
        _refuse(db, upload_id, exc.message, storage)
        return
    except Exception:
        db.rollback()
        if not will_retry():
            _refuse(db, upload_id, STOPPED, storage)
        raise
    kept = db.get(DceUpload, upload_id)
    if kept is not None:
        _drop(db, kept, storage)


# ---------- cleaning ------------------------------------------------------------------------


def purge(db: Session, storage: ObjectStorage, now: datetime | None = None) -> int:
    """Every hour (unscoped session): an upload left halfway for a day goes with its parts, a
    check that never ended says so, an old refusal is forgotten."""
    now, done = now or datetime.now(UTC), 0
    unscope_session(db)
    old = db.scalars(select(DceUpload).where(DceUpload.updated_at < now - min(ABANDONED, DEAD)))
    for upload in old.all():
        age = now - upload.updated_at
        if upload.status == "checking" and age > DEAD:
            _refuse(db, upload.id, STOPPED, storage)
        elif (upload.status == "receiving" and age > ABANDONED) or age > REFUSAL_KEPT:
            _drop(db, upload, storage)
        else:
            continue
        done += 1
    return done
