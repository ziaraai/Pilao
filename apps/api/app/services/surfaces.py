"""The surfaces of a dossier (ADR-062): read in its DCE (paid, in the background).

One model call reads the pages with a surface or a frequency and lists the zones to clean, each
tied to a line of the price file; the server keeps what the cited page has
(``domain.surface_hours.check_zones``). The hours come from the company's own cadences.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.prompts import load_prompt
from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.models import (
    AuditLog,
    Bid,
    DceFile,
    DcePage,
    Job,
    Organization,
    SurfaceRead,
    User,
)
from app.domain.surface_hours import SurfaceReadOut, Zone, check_zones, clean, useful_pages
from app.schemas.surfaces import ZonesIn
from app.services import credits
from app.services import surface_estimates as estimates
from app.services.assistant import follow
from app.services.jobs import set_job_status
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.surfaces")

JOB_READ = "read_surfaces"
TASK = "surface_read"
ACTION = "surface_read"
PROMPT = "lecture_surfaces"
STALE_AFTER = timedelta(minutes=15)  # past the queue's timeout (600 s): the reading is dead
MAX_CHARS = 120_000  # one call: the model sees the annex's surfaces with the CCTP's frequencies
MAX_OUTPUT_TOKENS = 32_000

QUEUE_DOWN = "File d'attente indisponible : relancez la lecture."
PROVIDER_DOWN = "Service d'IA indisponible : relancez la lecture."
FAILED = "La lecture des surfaces n'a pas abouti : relancez-la ou ajoutez les zones à la main."
INTERRUPTED = "La lecture des surfaces a été interrompue : relancez-la."
NO_ZONE = "Pilao n'a trouvé aucune zone à nettoyer avec sa surface : ajoutez-les à la main."
NO_SURFACE = "Pilao n'a trouvé aucune surface écrite dans ce DCE : ajoutez les zones à la main."
READING = "Lecture des surfaces en cours : attendez sa fin pour corriger le tableau."
NOTHING_TO_FILL = "Aucune ligne vide n'a de proposition : rien n'a été rempli."
PRICES_FIRST = "Lisez d'abord le fichier de prix : chaque zone est rattachée à une de ses lignes."
TOO_LONG = (
    "DCE très long : une partie n'a pas été lue. Vérifiez qu'aucune zone ne manque dans le "
    "tableau."
)


def _pages(db: Session, files: list[DceFile]) -> list[tuple[str, int, str]]:
    """Every page with text of the documents that may hold surfaces, the CCTP first."""
    by_file: dict[uuid.UUID, list[DcePage]] = {f.id: [] for f in files}
    for page in db.scalars(
        select(DcePage)
        .where(DcePage.dce_file_id.in_(list(by_file)))
        .order_by(DcePage.dce_file_id, DcePage.page)
    ):
        by_file[page.dce_file_id].append(page)
    return [(f.path.replace("<", "‹"), p.page, p.text or "") for f in files for p in by_file[f.id]]


def _to_read(db: Session, bid: Bid) -> tuple[list[DceFile], dict[tuple[str, int], str], bool]:
    """The documents, their pages to send, and whether some were left out. A small DCE may be
    one document (« RC valant CCAP et CCTP »): every document counts when the usual ones have
    no surface."""
    for every in (False, True):
        files = estimates.surface_files(db, bid, every)
        sent, cut = useful_pages(_pages(db, files), MAX_CHARS)
        if sent:
            return files, sent, cut
    return [], {}, False


def close_stale(db: Session, read: SurfaceRead) -> None:
    """A reading left for dead: failed, its credit given back (caller commits)."""
    read.status, read.error = "error", INTERRUPTED
    set_job_status(db, JOB_READ, read.id, "error", INTERRUPTED)
    follow.tell(db, read.id, INTERRUPTED)  # asked to the assistant (ADR-084)


def _fail(db: Session, read: SurfaceRead, message: str) -> None:
    read.status, read.error = "error", message
    set_job_status(db, JOB_READ, read.id, "error", message)  # gives the credit back
    db.commit()


def start_read(db: Session, user: User, bid: Bid, queue: JobQueue) -> SurfaceRead:
    credits.lock_org(db, bid.org_id)  # a second click waits here, then finds the first one
    read = estimates.read_of(db, bid.id)
    if read is not None and read.status == "reading":
        if read.updated_at >= datetime.now(UTC) - STALE_AFTER:
            return read  # already on its way: never charged twice
        close_stale(db, read)
    if not estimates.lines_to_estimate(db, bid):
        raise ApiError(409, "prices_first", PRICES_FIRST)
    if not _to_read(db, bid)[1]:
        raise ApiError(422, "no_surface", NO_SURFACE)
    if read is None:
        read = SurfaceRead(org_id=bid.org_id, bid_id=bid.id)
        db.add(read)
    read.status, read.error, read.created_by = "reading", None, user.id
    read.updated_at = datetime.now(UTC)
    db.flush()
    db.add(Job(kind=JOB_READ, ref_id=read.id, org_id=bid.org_id, status="pending"))
    db.add(
        AuditLog(
            user_id=user.id,
            action="read_surfaces",
            entity="bid",
            entity_id=bid.id,
            meta={},
        )
    )
    credits.charge(
        db,
        db.get_one(Organization, bid.org_id),
        ACTION,
        user_id=user.id,
        bid_id=bid.id,
        ref_id=read.id,
    )
    db.commit()
    try:
        queue.enqueue_read_surfaces(read.id)
    except Exception:
        logger.exception("could not enqueue surface reading %s", read.id)
        _fail(db, read, QUEUE_DOWN)
    return read


def run_read_surfaces(db: Session, read_id: uuid.UUID) -> None:
    read = db.get(SurfaceRead, read_id)
    if read is None or read.status != "reading":
        return
    scope_session(db, read.org_id)
    set_job_status(db, JOB_READ, read.id, "running")
    read.updated_at = datetime.now(UTC)
    db.commit()
    bid = db.get_one(Bid, read.bid_id)
    try:
        files, sent, cut = _to_read(db, bid)
        lines = estimates.lines_to_estimate(db, bid)
        if not sent:  # the DCE changed since the click
            _fail(db, read, NO_SURFACE)
            return
        refs = {f"L{i}": line.ref for i, line in enumerate(lines, start=1)}
        prompt = load_prompt(PROMPT)
        names = [c.name for c in estimates.cadences_of(db, read.org_id)]
        listed = "\n".join(f"- {name}" for name in names) or "(aucun pour l'instant)"
        rows = "\n".join(
            f"{short} · {line.section} · {line.label} · {line.unit}"
            for short, line in zip(refs, lines, strict=True)
        )
        text = "\n".join(f"[{path} p.{page}]\n{body}" for (path, page), body in sent.items())
        system, user_msg = prompt.render(
            cadences=listed.replace("</cadences", "‹/cadences"),
            lines=rows.replace("</lignes", "‹/lignes"),
            pages=text.replace("</pages", "‹/pages"),
        )
        result = llm.complete(
            db,
            org_id=read.org_id,
            task=TASK,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_msg},
            ],
            response_model=SurfaceReadOut,
            prompt_version=prompt.version,
            bid_id=bid.id,
            max_tokens=MAX_OUTPUT_TOKENS,
        )
        zones, warnings = check_zones(result.data.zones, sent, refs)
        if not zones:
            _fail(db, read, NO_ZONE)
            return
        by_hand = [row for row in read.rows if not row.get("file")]
        read.rows = [*(z.to_dict() for z in zones), *by_hand]
        read.warnings = [*warnings, *([TOO_LONG] if cut else [])]
        read.read_files = [str(f.id) for f in files]
        read.status, read.error = "ready", None
        set_job_status(db, JOB_READ, read.id, "done")
        logger.info("surfaces of %s read: %d zones", bid.id, len(zones))
        db.commit()
    except llm.LlmProviderError:
        db.rollback()
        _fail(db, read, PROVIDER_DOWN)
    except llm.LlmError:
        db.rollback()
        _fail(db, read, FAILED)
    except Exception:
        logger.exception("surface reading %s failed", read_id)
        db.rollback()
        _fail(db, read, FAILED)


# ---------- the company's corrections --------------------------------------------------------


def update_zones(db: Session, user: User, bid: Bid, data: ZonesIn) -> None:
    """The whole table is replaced: what the screen shows is what is saved. Works without any
    reading: every zone is then added by hand."""
    credits.lock_org(db, bid.org_id)  # two screens at once, or a reading that starts
    read = estimates.read_of(db, bid.id)
    if read is not None:
        db.refresh(read)
        if read.status == "reading":
            raise ApiError(409, "surfaces_reading", READING)
    stored = {row["id"]: row for row in read.rows} if read is not None else {}
    offered = {line.ref for line in estimates.lines_to_estimate(db, bid)}
    if len({z.id for z in data.zones}) != len(data.zones):
        raise ApiError(422, "duplicate_zone", "Deux zones ont le même identifiant : rechargez.")
    rows = []
    for z in data.zones:
        known = stored.get(z.id, {})
        # a line set aside or gone since keeps its zones: only a new tie must be offered
        if z.line is not None and z.line not in offered and z.line != known.get("line"):
            raise ApiError(422, "unknown_line", "Cette ligne n'existe plus : rechargez la page.")
        rows.append(
            Zone(
                id=z.id,
                site=clean(z.site, 200),
                room=clean(z.room, 200),
                kind=clean(z.kind, 80),
                area=z.area,
                frequency=clean(z.frequency, 200),
                passes=z.passes,
                line=z.line,
                file=known.get("file"),
                page=known.get("page"),
            ).to_dict()
        )
    if read is None:
        read = SurfaceRead(org_id=bid.org_id, bid_id=bid.id, status="ready", created_by=user.id)
        db.add(read)
    read.rows = rows
    read.status, read.error = "ready", None  # going on by hand after a failed reading
    db.add(
        AuditLog(
            user_id=user.id,
            action="update_surfaces",
            entity="bid",
            entity_id=bid.id,
            meta={"zones": len(rows)},
        )
    )
    db.commit()


def take_all_hours(db: Session, user: User, bid: Bid) -> None:
    """« Reprendre toutes les heures »: the proposals go to the empty lines, nowhere else."""
    zones = estimates.zones_of(estimates.read_of(db, bid.id))
    cadences = estimates.cadence_map(db, bid.org_id)
    filled = 0
    for sheet in estimates.ready_sheets(db, bid, lock=True):
        found = estimates.sheet_estimates(sheet, zones, cadences)
        taken = estimates.empty_lines(sheet, found)
        if taken:
            hours = {
                line_id: (sheet.entries.get(line_id) or {}) | {"hours": value}
                for line_id, value in taken.items()
            }
            sheet.entries = {**sheet.entries, **hours}
            filled += len(taken)
    if not filled:
        raise ApiError(409, "nothing_to_fill", NOTHING_TO_FILL)
    db.add(
        AuditLog(
            user_id=user.id,
            action="take_estimated_hours",
            entity="bid",
            entity_id=bid.id,
            meta={"lines": filled},
        )
    )
    db.commit()
