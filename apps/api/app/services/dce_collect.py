"""« Tous les DCE » (ADR-063): the robot's collection, one DCE per job, then the next.

The server has one worker: a job takes a single DCE and puts the chain back at the end of the
queue, so a company's analysis waits for one download at most. Always anonymous, and by the
robot's own rules (``integrations/atexo.py``): known platforms, robots.txt, 10 seconds between
two pages, never a captcha.
"""

import logging
import tempfile
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import Job, Tender, TenderDce
from app.domain.dce_library import TRADES, night_end
from app.integrations.atexo import MESSAGES, DceRobot, RobotError, RobotUnavailable
from app.integrations.boamp import BoampUnavailable
from app.services import dce_share
from app.services.admin.dce_library import (
    Notice,
    full,
    keep,
    open_notices,
    trade_enabled,
    without_reference,
)
from app.services.admin.dce_pieces import Piece, discard, locked_line, received, unpack
from app.services.dce_retrieval import ROBOT_OFF, robot_enabled
from app.storage.antivirus import VirusScanner
from app.storage.objects import ObjectStorage
from app.workers.host_gate import HostGate
from app.workers.queue import FETCH_JOB_TIMEOUT_SECONDS, JobQueue

logger = logging.getLogger("pilao.dce_collect")

JOB_KIND = "collect_dce"
BY_HAND = timedelta(hours=2)  # « Lancer le robot maintenant »
ALIVE = timedelta(seconds=2 * FETCH_JOB_TIMEOUT_SECONDS)  # without a step since: dead
AGAIN_AFTER = timedelta(hours=6)  # a platform that did not answer: another evening
BUSY_RETRY_SECONDS = 60
SITE_FAILURES = 3  # in a row within SITE_REST: the platform is down, the others go on
SITE_REST = timedelta(hours=1)
KEPT_AFTER_DEADLINE = timedelta(days=30)
KEPT_WITHOUT_DEADLINE = timedelta(days=90)
REFERENCES = 1000  # asked to BOAMP at the start of a collection, the nearest deadlines first
REFERENCES_AT_ONCE = 100
_LOCK = 0x5049_4C44  # one start at a time

References = Callable[[list[str]], dict[str, str | None]]  # BOAMP number -> buyer's reference


# ---------- the chain -----------------------------------------------------------------------


def running(db: Session, now: datetime) -> Job | None:
    return db.scalars(
        select(Job).where(
            Job.kind == JOB_KIND,
            Job.status.in_(("pending", "running")),
            func.coalesce(Job.started_at, Job.created_at) > now - ALIVE,
        )
    ).first()


def start(db: Session, until: datetime, queue: JobQueue, now: datetime) -> uuid.UUID:
    """A chain that ends at ``until`` at the latest. Commits (with what the caller added)."""
    if not robot_enabled():
        db.rollback()
        raise ApiError(409, "robot_disabled", ROBOT_OFF)
    db.execute(text("select pg_advisory_xact_lock(:key)"), {"key": _LOCK})
    if running(db, now) is not None:
        db.rollback()
        raise ApiError(409, "collect_running", "Le robot est déjà en train de travailler.")
    for dead in db.scalars(
        select(Job).where(Job.kind == JOB_KIND, Job.status.in_(("pending", "running")))
    ):
        dead.status, dead.finished_at = "done", now  # killed with its worker
    chain = uuid.uuid4()
    db.add(Job(kind=JOB_KIND, ref_id=chain, status="running", started_at=now))
    db.commit()
    try:
        queue.enqueue_collect_dce(chain, until.isoformat())
    except Exception:
        logger.exception("could not start the DCE collection")
        finish(db, chain)
        raise ApiError(503, "queue_unavailable", "File d'attente indisponible.") from None
    return chain


def start_evening(db: Session, queue: JobQueue) -> None:
    now = datetime.now(UTC)
    try:
        start(db, night_end(now), queue, now)
    except ApiError as exc:  # switched off, or started by hand a moment ago
        logger.info("no DCE collection this evening: %s", exc.code)


def _job(db: Session, chain: uuid.UUID) -> Job | None:
    return db.scalars(
        select(Job).where(Job.kind == JOB_KIND, Job.ref_id == chain, Job.status == "running")
    ).first()


def finish(db: Session, chain: uuid.UUID) -> None:
    job = _job(db, chain)
    if job is not None:
        job.status, job.finished_at, job.progress = "done", datetime.now(UTC), 100
        db.commit()


def _fill_references(db: Session, todo: list[Tender], references: References) -> None:
    """The buyer's reference finds the consultation when the notice only gives the platform's
    home page. New notices are stored with it, the older ones are asked here, once."""
    for start in range(0, len(todo), REFERENCES_AT_ONCE):
        batch = todo[start : start + REFERENCES_AT_ONCE]
        try:
            found = references([t.source_id for t in batch])
        except BoampUnavailable as exc:
            logger.warning("references not read, BOAMP does not answer: %s", exc)
            return
        for tender in batch:
            tender.buyer_reference = found.get(tender.source_id) or ""
        db.commit()


def _candidates(db: Session, now: datetime) -> list[Notice]:
    """What the robot may take now, in the order to work them (ADR-064)."""
    trades = {t for t in TRADES if trade_enabled(t)}
    if not trades:
        return []
    rows = select(TenderDce.site).where(
        TenderDce.status == "error",
        TenderDce.outcome == "unavailable",
        TenderDce.tried_at > now - SITE_REST,
    )
    failures = list(db.scalars(rows))
    down = {site for site in failures if failures.count(site) >= SITE_FAILURES}
    todo = []
    for n in open_notices(db, trades, now, None):
        if n.state != "robot" or n.src is None or n.src.site in down:
            continue
        if n.line is not None and n.line.tried_at is not None:
            rest = ALIVE if n.line.status == "running" else AGAIN_AFTER
            if n.line.tried_at > now - rest:
                continue
        todo.append(n)
    return todo


def run_step(
    db: Session,
    chain: uuid.UUID,
    until: str,
    robot: DceRobot,
    storage: ObjectStorage,
    scanner: VirusScanner,
    queue: JobQueue,
    gate: HostGate,
    references: References,
) -> None:
    """One DCE at most, then the chain queues itself again; it ends when nothing is left, at
    ``until``, when the robot is switched off, or when there is no room left."""
    job, now = _job(db, chain), datetime.now(UTC)
    if job is None:
        return
    going = robot_enabled() and now < datetime.fromisoformat(until) and not full(db, storage)
    if going and job.progress == 0:  # the chain's first step
        job.started_at, job.progress = now, 1
        older = without_reference(db, {t for t in TRADES if trade_enabled(t)}, now)
        db.commit()
        if older:  # queued first: BOAMP too slow, or this job killed, never ends the night
            queue.enqueue_collect_dce(chain, until)
            _fill_references(db, older[:REFERENCES], references)
            return
    todo = _candidates(db, now) if going else []
    if not todo:
        finish(db, chain)
        return
    job.started_at = now  # still alive
    db.commit()
    chosen, tried = None, set[str]()
    for n in todo:
        host = n.src.host if n.src is not None else ""
        if host in tried:
            continue
        tried.add(host)
        if gate.acquire(host):
            chosen = n
            break
    if chosen is None or chosen.src is None:  # a company's dossier is on every site left
        queue.enqueue_collect_dce(chain, until, delay_seconds=BUSY_RETRY_SECONDS)
        return
    try:
        gate.wait_gap(chosen.src.host)
        kept = _take(db, chosen, robot, storage, scanner)
    finally:
        gate.release(chosen.src.host)
    if kept:  # to the companies' dossiers that wait for it (ADR-064)
        dce_share.to_dossiers(db, chosen.tender.id, queue)
    queue.enqueue_collect_dce(chain, until)


# ---------- one DCE -------------------------------------------------------------------------


def _claim(db: Session, n: Notice, now: datetime) -> bool:
    """The notice is the robot's, unless someone took care of it since the list was read."""
    assert n.src is not None
    line = locked_line(db, n.tender.id)
    if line is None:
        line = TenderDce(tender_id=n.tender.id, attempts=0)
        db.add(line)
    elif line.status in ("done", "draft", "skipped") or (
        line.status == "running" and line.tried_at is not None and line.tried_at > now - ALIVE
    ):
        db.rollback()
        return False
    line.status, line.origin, line.outcome, line.message = "running", "robot", None, None
    line.site, line.source_url = n.src.site, n.src.url  # the consultation, once found
    line.attempts, line.tried_at = line.attempts + 1, now
    db.commit()
    return True


def _take(
    db: Session, n: Notice, robot: DceRobot, storage: ObjectStorage, scanner: VirusScanner
) -> bool:
    """True once the DCE is kept."""
    now = datetime.now(UTC)
    tender_id, src = n.tender.id, n.src
    if src is None or not _claim(db, n, now):
        return False
    pieces: list[Piece] | None = None
    outcome, message = "ok", None
    page = src.url
    try:
        if src.searchable:
            src = robot.find(src, n.reference or "", n.tender.title)
            page = src.url
        with tempfile.TemporaryDirectory(prefix="pilao-dce-") as tmp:
            fetched = robot.fetch(src, None, Path(tmp), get_settings().max_dce_upload_bytes)
            with fetched.path.open("rb") as fileobj:
                found = unpack([(fileobj, fetched.filename)], storage, scanner)
        if any(p.key for p in found):
            pieces = found
        else:  # a ZIP whose files all ask for a password
            outcome, message = "unreadable", MESSAGES["unreadable"]
    except RobotError as exc:
        outcome, message = exc.outcome, exc.message
    except RobotUnavailable:
        outcome, message = "unavailable", MESSAGES["unavailable"]
    except ApiError as exc:  # refused like a deposit; the antivirus down is not its fault
        if exc.code == "scan_unavailable":
            outcome, message = "unavailable", exc.message
        elif exc.code == "unsupported_type":
            outcome, message = "unreadable", MESSAGES["unreadable"]
        else:
            outcome, message = "unreadable", exc.message
    except Exception:  # one notice never stops the night
        logger.exception("DCE of notice %s not collected", tender_id)
        db.rollback()
        outcome, message = "unreadable", MESSAGES["unreadable"]
    return _record(db, tender_id, now, page, pieces, outcome, message, storage)


def _record(
    db: Session,
    tender_id: uuid.UUID,
    claimed_at: datetime,
    page: str,
    pieces: list[Piece] | None,
    outcome: str,
    message: str | None,
    storage: ObjectStorage,
) -> bool:
    line = locked_line(db, tender_id)
    if line is None or line.status != "running" or line.tried_at != claimed_at:
        db.rollback()  # begun by hand, set aside or removed meanwhile: that stays
        discard(storage, (p.key for p in pieces or []))
        return False
    line.source_url = page
    if pieces is None:
        line.status, line.outcome, line.message = "error", outcome, message
        db.commit()
        return False
    try:
        spare = keep(db, line, pieces, datetime.now(UTC))
        db.commit()
    except Exception:
        db.rollback()
        discard(storage, (p.key for p in pieces))
        raise
    discard(storage, spare)
    return True


# ---------- cleaning ------------------------------------------------------------------------


def purge(db: Session, storage: ObjectStorage, now: datetime | None = None) -> int:
    """Files no longer useful: 30 days after the deadline, 90 days after their retrieval for a
    notice without one; a DCE begun by hand and never finished too."""
    now = now or datetime.now(UTC)
    old = db.scalars(
        select(TenderDce)
        .join(Tender, Tender.id == TenderDce.tender_id)
        .where(
            TenderDce.status.in_(("done", "draft")),
            or_(
                Tender.deadline_at < now - KEPT_AFTER_DEADLINE,
                and_(
                    Tender.deadline_at.is_(None),
                    func.coalesce(TenderDce.fetched_at, TenderDce.updated_at)
                    < now - KEPT_WITHOUT_DEADLINE,
                ),
            ),
        )
    ).all()
    for line in old:
        keys = [f.storage_key for f in received(db, line)]
        db.delete(line)
        db.commit()
        discard(storage, keys)
    return len(old)
