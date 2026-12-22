"""The DCE of « Tous les DCE », available to every company (ADR-064).

A DCE kept for a notice (``tender_dces``) goes by itself into the open dossiers on that notice
that have none, and into the new ones; it downloads from the notice too. Each dossier has its own
copy, taken in the worker by the path of a deposit (type, antivirus, quota); the analysis waits
for « Lancer l'analyse », because it takes credits.
"""

import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath

from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.models import Bid, DceVersion, Job, Organization, Tender, TenderDce, User
from app.schemas.files import DownloadUrlOut
from app.services import dce as dce_svc
from app.services.jobs import set_job_status
from app.storage.antivirus import VirusScanner
from app.storage.objects import ObjectStorage
from app.workers.queue import SHARE_JOB_TIMEOUT_SECONDS, JobQueue, will_retry

logger = logging.getLogger("pilao.dce_share")

JOB_KIND = "share_dce"
OPEN_STATUSES = ("to_review", "in_progress")
ALIVE = timedelta(seconds=3 * SHARE_JOB_TIMEOUT_SECONDS)  # after that: left for dead
QUEUE_DOWN = "File d'attente indisponible. Réessayez."
NOT_READ = (
    "Pilao ne lit pas ce format ({}) : téléchargez le DCE, puis déposez ses fichiers ci-dessous."
)
NOT_THERE = "Pilao n'a pas le DCE de ce marché."


def main_notice() -> ColumnElement[uuid.UUID]:
    """The same contract at TED and BOAMP is one notice."""
    return func.coalesce(Tender.duplicate_of, Tender.id)


# ---------- what there is, who waits --------------------------------------------------------


def available(db: Session, tender_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, TenderDce]:
    """The DCE Pilao has for these notices (or for the same contract's other notice)."""
    main = main_notice()
    asked = {
        tender_id: found
        for tender_id, found in db.execute(
            select(Tender.id, main).where(Tender.id.in_(list(tender_ids)))
        )
    }
    if not asked:
        return {}
    kept = {
        found: line
        for line, found in db.execute(
            select(TenderDce, main)
            .join(Tender, Tender.id == TenderDce.tender_id)
            .where(TenderDce.status == "done", main.in_(set(asked.values())))
            .order_by(TenderDce.fetched_at)  # the latest one stays
        )
    }
    return {tender_id: kept[found] for tender_id, found in asked.items() if found in kept}


def waiting() -> Select[uuid.UUID, uuid.UUID, datetime]:
    """The open dossiers without any DCE of the active companies: their id, their notice and
    since when (unscoped session: every company's)."""
    return (
        select(Bid.id, main_notice(), Bid.created_at)
        .join(Tender, Tender.id == Bid.tender_id)
        .join(Organization, Organization.id == Bid.org_id)
        .where(
            Bid.kind == "tender",
            Bid.status.in_(OPEN_STATUSES),
            Organization.suspended_at.is_(None),
            Organization.modules.contains(["reponse"]),
            ~select(DceVersion.id).where(DceVersion.bid_id == Bid.id).exists(),
        )
    )


def _has_dce(db: Session, bid: Bid) -> bool:
    found = db.scalar(select(DceVersion.id).where(DceVersion.bid_id == bid.id).limit(1))
    return found is not None


def _line(db: Session, bid: Bid) -> TenderDce | None:
    if bid.kind != "tender" or bid.tender_id is None:
        return None
    return available(db, [bid.tender_id]).get(bid.tender_id)


def _last_job(db: Session, bid_id: uuid.UUID) -> Job | None:
    return db.scalars(
        select(Job)
        .where(Job.kind == JOB_KIND, Job.ref_id == bid_id)
        .order_by(Job.created_at.desc())
        .limit(1)
    ).first()


def _coming(job: Job | None, now: datetime) -> bool:
    return job is not None and job.status in ("pending", "running") and job.created_at > now - ALIVE


@dataclass(frozen=True)
class Offer:
    line: TenderDce
    coming: bool  # the copy is on its way
    error: str | None  # why the last copy did not go through


def offer(db: Session, bid: Bid) -> Offer | None:
    """What the dossier's DCE step says: nothing once the dossier has a DCE."""
    if _has_dce(db, bid) or (line := _line(db, bid)) is None:
        return None
    job, now = _last_job(db, bid.id), datetime.now(UTC)
    error = job.error if job is not None and job.status == "error" else None
    return Offer(line, _coming(job, now), error)


def download_url(line: TenderDce | None, storage: ObjectStorage) -> DownloadUrlOut:
    if line is None or line.storage_key is None or line.filename is None:
        raise ApiError(404, "not_found", NOT_THERE)
    ttl = get_settings().signed_url_ttl_seconds
    return DownloadUrlOut(
        url=storage.signed_download_url(line.storage_key, line.filename, ttl), expires_in=ttl
    )


def bid_download_url(db: Session, bid: Bid, storage: ObjectStorage) -> DownloadUrlOut:
    return download_url(_line(db, bid), storage)


# ---------- asking for the copies -----------------------------------------------------------


def _ask(db: Session, bid_id: uuid.UUID, org_id: uuid.UUID, queue: JobQueue) -> None:
    """One job per dossier (none while one is on its way). Never raises: a DCE is kept, a
    dossier opened, whatever happens to the copy."""
    if _coming(_last_job(db, bid_id), datetime.now(UTC)):
        return
    db.add(Job(kind=JOB_KIND, ref_id=bid_id, org_id=org_id, status="pending"))
    db.commit()
    try:
        queue.enqueue_share_dce(bid_id)
    except Exception:
        logger.exception("could not enqueue the DCE of dossier %s", bid_id)
        set_job_status(db, JOB_KIND, bid_id, "error", QUEUE_DOWN)
        db.commit()


def to_dossier(db: Session, bid: Bid, queue: JobQueue) -> None:
    """A new dossier: with its DCE when Pilao has it."""
    if not _has_dce(db, bid) and _line(db, bid) is not None:
        _ask(db, bid.id, bid.org_id, queue)


def to_waiting(db: Session, tender_id: uuid.UUID, queue: JobQueue) -> None:
    """A DCE has just been kept: to every dossier that waits for it (unscoped session)."""
    main = select(main_notice()).where(Tender.id == tender_id).scalar_subquery()
    dossiers = db.execute(
        waiting().add_columns(Bid.org_id).where(main_notice() == main).order_by(Bid.created_at)
    ).all()
    for bid_id, _, _, org_id in dossiers:
        _ask(db, bid_id, org_id, queue)


def catch_up(db: Session, queue: JobQueue) -> int:
    """The dossiers no event served: a DCE kept before the sharing existed, a company back from a
    suspension, the other source's notice paired later. Once per DCE: a copy refused is not asked
    again and again. Unscoped session; returns how many copies were asked."""
    dossiers = db.execute(waiting().add_columns(Bid.org_id, Bid.tender_id)).all()
    kept = available(db, [tender_id for *_, tender_id in dossiers if tender_id is not None])
    asked = 0
    for bid_id, _, _, org_id, tender_id in dossiers:
        line = kept.get(tender_id) if tender_id is not None else None
        if line is None or line.fetched_at is None:
            continue
        job = _last_job(db, bid_id)
        if job is None or job.created_at < line.fetched_at:
            _ask(db, bid_id, org_id, queue)
            asked += 1
    return asked


def by_hand(db: Session, bid: Bid, queue: JobQueue) -> None:
    """« Mettre dans le dossier », when the copy did not go through."""
    if _has_dce(db, bid):
        raise ApiError(409, "already_there", "Ce dossier a déjà un DCE.")
    if _line(db, bid) is None:
        raise ApiError(404, "not_found", NOT_THERE)
    _ask(db, bid.id, bid.org_id, queue)


# ---------- the copy (worker) ---------------------------------------------------------------


def depositor(db: Session, bid: Bid) -> User | None:
    """The dossier's owner, else someone of the company: a version has a depositor."""
    owner = db.get(User, bid.owner_user_id) if bid.owner_user_id is not None else None
    if owner is not None:
        return owner
    return db.scalars(
        select(User).where(User.org_id == bid.org_id).order_by(User.created_at)
    ).first()


def run_share(
    db: Session,
    bid_id: uuid.UUID,
    storage: ObjectStorage,
    scanner: VirusScanner,
    queue: JobQueue,
) -> None:
    bid = db.get(Bid, bid_id)
    if bid is None:
        return  # the dossier was deleted
    scope_session(db, bid.org_id)  # the worker's session: this company's rows only
    line, user = _line(db, bid), depositor(db, bid)
    if line is None or line.storage_key is None or user is None or _has_dce(db, bid):
        # removed from the library, or the company deposited its own meanwhile
        set_job_status(db, JOB_KIND, bid_id, "done")
        db.commit()
        return
    set_job_status(db, JOB_KIND, bid_id, "running")
    db.commit()
    org, filename = db.get_one(Organization, bid.org_id), line.filename or "DCE.zip"
    try:
        with storage.get(line.storage_key) as fileobj:
            dce_svc.create_version(
                db,
                org,
                user,
                bid,
                [(fileobj, filename)],
                storage,
                scanner,
                queue,
                origin="library",
                source_url=line.source_url,
                auto_analysis=False,
            )
    except ApiError as exc:
        db.rollback()
        if exc.code == "scan_unavailable" and will_retry():
            raise
        if exc.code in ("dce_processing", "already_there"):  # the company's own deposit
            set_job_status(db, JOB_KIND, bid_id, "done")
        else:
            suffix = PurePosixPath(filename).suffix.lower()
            unread = exc.code == "unsupported_type"
            message = NOT_READ.format(suffix) if unread else exc.message
            set_job_status(db, JOB_KIND, bid_id, "error", message)
        db.commit()
        return
    except Exception:
        db.rollback()
        if not will_retry():
            set_job_status(db, JOB_KIND, bid_id, "error", "Le DCE n'a pas pu être copié.")
            db.commit()
        raise
    set_job_status(db, JOB_KIND, bid_id, "done")
    db.commit()
