"""« Tous les DCE » (administration, ADR-063): every open notice and where its DCE stands.

Notices are public and global. Of the companies' data, only numbers are read, to know which DCE
to work first (``dce_interest.py``). A DCE kept here is available to every company
(``services/dce_share.py``, ADR-064). The robot's side is in ``services/dce_collect.py``.
"""

import logging
import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import BinaryIO, Literal, cast

from sqlalchemy import ColumnElement, Select, and_, func, or_, select, update
from sqlalchemy.orm import Session, load_only

from app.core import runtime
from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import (
    DceUpload,
    PlatformAdmin,
    PlatformSetting,
    Tender,
    TenderDce,
    TenderDceFile,
)
from app.domain.dce_library import (
    RANKS,
    TRADES,
    Interest,
    PieceKind,
    Rank,
    State,
    Trade,
    rank_key,
    rank_of,
    state_of,
    trades_of,
)
from app.domain.dce_sources import (
    DceSource,
    guide,
    platform_group,
    recognize,
    search_url,
    search_word,
)
from app.exports.dce_library import Entry, stream
from app.integrations.robot_net import url_allowed
from app.platform_settings import BY_NAME, DCE_LIBRARY
from app.schemas.admin import (
    DceContentsOut,
    DceLibraryFileOut,
    DceLibraryOut,
    DceLibraryRowOut,
    DceLibraryUploadOut,
    DceTradeOut,
)
from app.schemas.files import DownloadUrlOut
from app.services import dce_share
from app.services.admin import audit, dce_pieces
from app.services.admin.dce_interest import interests
from app.services.admin.dce_pieces import NOT_FOUND, attach, discard, locked_line
from app.services.dce_retrieval import robot_enabled, robot_ready
from app.services.dce_upload_parts import sent_bytes
from app.services.tenders import OPEN_WINDOW
from app.storage.antivirus import VirusScanner
from app.storage.objects import ObjectStorage
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.dce_library")

MAX_ROWS = 200  # per list on the page; the counts and the ZIP have them all
STILL = timedelta(minutes=2)  # a file that no part has reached for so long: left halfway
TRADE_LABELS: dict[Trade, str] = {
    "cleaning": "Nettoyage",
    "works": "BTP",
    "others": "Autres métiers",
}
FULL = "Plus assez de place pour les DCE sur le serveur : le robot attend."
REMOVED = "Déjà téléchargé, puis effacé du serveur."
NO_FILE = "Déposez d'abord les fichiers du DCE."
STARTED = "Cette annonce a déjà des fichiers : terminez-la, ou supprimez-les."
FILE_NOT_FOUND = "Ce fichier n'est plus dans le DCE."
NAME_ONLY = "Pilao n'a pas reçu ce fichier : il n'en connaît que le nom."
_NOBODY = Interest()
_LAST = datetime.max.replace(tzinfo=UTC)


type Found = tuple[Tender, TenderDce | None, set[Trade]]


@dataclass(frozen=True)
class Notice:
    tender: Tender
    line: TenderDce | None
    src: DceSource | None
    reference: str | None
    state: State
    trade: Trade  # the first list it is in
    interest: Interest
    rank: Rank
    files: int  # in its DCE, whole or begun


# ---------- reading -------------------------------------------------------------------------


def trade_enabled(trade: Trade) -> bool:
    return bool(runtime.effective(f"{DCE_LIBRARY}{trade}"))


def _can_search(src: DceSource | None, reference: str | None) -> bool:
    """The robot may look for the consultation by its reference: a known Atexo platform whose
    link only gives the home page."""
    private = get_settings().dce_robot_allow_private_hosts
    return bool(
        src is not None
        and src.searchable
        and (src.known or private)
        and search_word(reference)
        and url_allowed(src.url, private, resolve=False)
    )


def _best(sources: Iterable[DceSource | None], reference: str | None) -> DceSource | None:
    """The notice's own link, unless the same contract's other notice leads the robot there."""
    found = [s for s in sources if s is not None]
    ways = [s for s in found if robot_ready(s)] or [s for s in found if _can_search(s, reference)]
    return next(iter(ways or found), None)


def _lines() -> Select[Tender, TenderDce]:
    return (
        select(Tender, TenderDce)
        .outerjoin(TenderDce, TenderDce.tender_id == Tender.id)
        .options(
            load_only(
                Tender.id,
                Tender.title,
                Tender.buyer_name,
                Tender.buyer_reference,
                Tender.cpv_codes,
                Tender.published_at,
                Tender.deadline_at,
                Tender.notice_url,
                Tender.documents_url,
            )
        )
    )


def open_notices(
    db: Session,
    trades: set[Trade],
    now: datetime,
    days: int | None,
    *,
    awaited: bool = False,
) -> list[Notice]:
    """The notices still open of these trades, and the ones whose DCE is kept, in the order to
    work them (ADR-064). ``days``: published since (None: any date), or in a dossier that waits.
    ``awaited``: these last ones only."""
    cared = interests(db, now)
    in_dossiers = [notice_id for notice_id, i in cared.items() if i.dossiers]
    query = (
        _lines()
        .where(
            Tender.notice_type == "contract_notice",
            Tender.duplicate_of.is_(None),
            or_(
                Tender.deadline_at > now,
                Tender.deadline_at.is_(None) & (Tender.published_at > now - OPEN_WINDOW),
                TenderDce.status == "done",
            ),
        )
        .order_by(Tender.deadline_at.asc().nulls_last(), Tender.published_at, Tender.id)
    )
    if days is not None:
        query = query.where(
            or_(
                func.coalesce(Tender.published_at, Tender.created_at) >= now - timedelta(days=days),
                Tender.id.in_(in_dossiers),
            )
        )
    if awaited:
        query = query.where(Tender.id.in_(in_dossiers))
    found = [
        (tender, line, mine)
        for tender, line in db.execute(query).all()
        if (mine := trades_of(tender.cpv_codes, tender.title) & trades)
    ]
    notices = _notices(db, found, cared, now)
    return sorted(notices, key=lambda n: rank_key(n.rank, n.interest, n.tender.deadline_at))


def _notices(
    db: Session,
    found: Sequence[Found],
    cared: dict[uuid.UUID, Interest],
    now: datetime,
    only: uuid.UUID | None = None,
) -> list[Notice]:
    """Where the DCE of each notice stands. ``only``: this one is read, not the whole list."""
    twins: dict[uuid.UUID, list[tuple[str | None, str | None]]] = defaultdict(list)
    others = select(Tender.duplicate_of, Tender.documents_url, Tender.buyer_reference).where(
        Tender.duplicate_of.is_not(None) if only is None else Tender.duplicate_of == only
    )
    for main, url, reference in db.execute(others):
        if main is not None:
            twins[main].append((url, reference))
    counts = dce_pieces.count_files(db, (line.id for _, line, _ in found if line is not None))
    on = {t for t in TRADES if trade_enabled(t)} if robot_enabled() else set()
    notices = []
    for tender, line, mine in found:
        same = twins.get(tender.id, [])
        reference = tender.buyer_reference or next((r for _, r in same if r), None)
        links = [tender.documents_url, *(url for url, _ in same)]
        src = _best((recognize(url) for url in links), reference)
        robot_can = bool(mine & on) and (robot_ready(src) or _can_search(src, reference))
        state = (
            state_of(line.status, line.outcome, line.attempts, robot_can)
            if line is not None
            else state_of(None, None, 0, robot_can)
        )
        interest = cared.get(tender.id, _NOBODY)
        if (
            state == "skipped"
            and line is not None
            and interest.latest is not None
            and interest.latest > line.updated_at
        ):
            state = "manual"  # a company took it since: it waits for its DCE
        trade = next(t for t in TRADES if t in mine)
        rank = rank_of(interest, tender.deadline_at, now)
        files = counts.get(line.id, 0) if line is not None else 0
        notices.append(
            Notice(tender, line, src, reference or None, state, trade, interest, rank, files)
        )
    return notices


def without_reference(db: Session, trades: set[Trade], now: datetime) -> list[Tender]:
    """The open BOAMP notices stored before Pilao kept the buyer's reference. A notice that
    gives none has « "" »: it is not asked again."""
    rows = db.scalars(
        select(Tender)
        .options(load_only(Tender.id, Tender.source_id, Tender.title, Tender.cpv_codes))
        .where(
            Tender.source == "boamp",
            Tender.notice_type == "contract_notice",
            Tender.buyer_reference.is_(None),
            or_(
                Tender.deadline_at > now,
                Tender.deadline_at.is_(None) & (Tender.published_at > now - OPEN_WINDOW),
            ),
        )
        .order_by(Tender.deadline_at.asc().nulls_last(), Tender.id)
    )
    return [t for t in rows if trades_of(t.cpv_codes, t.title) & trades]


def shown(n: Notice) -> DceLibraryRowOut:
    line, tender = n.line, n.tender
    done = line is not None and line.status == "done"
    page = n.src.url if n.src else None
    if n.src and n.src.home_only:  # to the consultation the robot found, else to the search
        opened = recognize(line.source_url) if line is not None else None
        found = opened.url if opened is not None and opened.automatic else None
        page = found or search_url(n.src, n.reference) or page
    return DceLibraryRowOut(
        id=tender.id,
        title=tender.title,
        buyer_name=tender.buyer_name,
        reference=n.reference,
        published_at=tender.published_at,
        deadline_at=tender.deadline_at,
        site=platform_group(n.src)[0],
        page_url=page,
        notice_url=tender.notice_url,
        guide=list(
            guide(n.src.platform, n.reference, n.src.home_only)
            if n.src
            else guide("other", n.reference)
        ),
        message=line.message if line is not None and not done else None,
        origin=line.origin if line is not None and done else None,
        filename=line.filename if line is not None and done else None,
        size_bytes=line.size_bytes if line is not None and done else None,
        fetched_at=line.fetched_at if line is not None and done else None,
        downloaded=bool(line is not None and done and line.exported_at),
        started=line is not None and line.status == "draft",
        files=n.files,
        rank=n.rank,
        dossiers=n.interest.dossiers,
        viewers=n.interest.viewers,
        proposed=n.interest.proposed,
    )


def full(db: Session, storage: ObjectStorage) -> bool:
    """No room for another DCE: the library's own limit, or the server's disk (shared with the
    database) almost full. Deposits by hand go on: they are few."""
    s = get_settings()
    used = (
        db.scalar(
            select(func.sum(TenderDceFile.size_bytes)).where(TenderDceFile.storage_key.is_not(None))
        )
        or 0
    )
    free = storage.free_bytes()
    return used >= s.dce_library_max_bytes or (
        free is not None and free < s.dce_library_min_free_bytes
    )


def _downloaded() -> ColumnElement[bool]:
    return and_(TenderDce.status == "done", TenderDce.exported_at.is_not(None))


def library(
    db: Session,
    trade: Trade,
    days: int,
    now: datetime,
    collecting: bool,
    storage: ObjectStorage,
    rank: Rank | None = None,
) -> DceLibraryOut:
    lists: dict[State, list[Notice]] = {"manual": [], "robot": [], "done": [], "skipped": []}
    for notice in open_notices(db, {trade}, now, days):
        lists[notice.state].append(notice)
    kept = [n.line for n in lists["done"] if n.line is not None]
    lists["done"].sort(key=_fetched, reverse=True)  # the latest first
    counts = {state: len(found) for state, found in lists.items()}
    ranks = Counter(n.rank for n in lists["manual"])
    if rank is not None:
        lists["manual"] = [n for n in lists["manual"] if n.rank == rank]
    rows = {state: [shown(n) for n in found[:MAX_ROWS]] for state, found in lists.items()}
    return DceLibraryOut(
        trade=trade,
        days=days,
        trades=[
            DceTradeOut(trade=t, label=TRADE_LABELS[t], enabled=trade_enabled(t)) for t in TRADES
        ],
        robot_enabled=robot_enabled(),
        collecting=collecting,
        full=full(db, storage),
        removable=db.scalar(select(func.count(TenderDce.id)).where(_downloaded())) or 0,
        counts=counts,
        ranks={r: ranks[r] for r in RANKS},
        done_bytes=sum(line.size_bytes or 0 for line in kept),
        new=sum(1 for line in kept if line.exported_at is None),
        uploads=_uploads(db),
        **rows,
    )


def _uploads(db: Session, tender_id: uuid.UUID | None = None) -> list[DceLibraryUploadOut]:
    """What is being checked, was refused, or was left halfway (for one notice, what is on its way
    too: its page knows which ones it sends)."""
    still = datetime.now(UTC) - STILL
    found = db.execute(
        select(DceUpload, Tender.title)
        .join(Tender, Tender.id == DceUpload.tender_id)
        .where(
            DceUpload.org_id.is_(None),
            (
                or_(DceUpload.status != "receiving", DceUpload.updated_at < still)
                if tender_id is None
                else Tender.id == tender_id
            ),
        )
        .order_by(DceUpload.created_at)
    )
    return [
        DceLibraryUploadOut.model_validate(
            {
                "id": upload.id,
                "tender_id": upload.tender_id,
                "title": title,
                "filename": (
                    upload.files[0]["name"]
                    if len(upload.files) == 1
                    else f"{len(upload.files)} fichiers"
                ),
                "status": upload.status,
                "error": upload.error,
                "size_bytes": sum(f["size"] for f in upload.files),
                "sent_bytes": sent_bytes(upload),
            }
        )
        for upload, title in found
    ]


def _fetched(n: Notice) -> datetime:
    at = n.line.fetched_at if n.line is not None else None
    return at or datetime.min.replace(tzinfo=UTC)


# ---------- one notice, its files -------------------------------------------------------------


def contents(db: Session, tender_id: uuid.UUID, now: datetime) -> DceContentsOut:
    """The notice opened: every file of its DCE, by type (ADR-067)."""
    row = db.execute(_lines().where(Tender.id == tender_id)).one_or_none()
    if row is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    tender, line = row
    trades = trades_of(tender.cpv_codes, tender.title)
    found: list[Found] = [(tender, line, trades)]
    [notice] = _notices(db, found, interests(db, now), now, only=tender_id)
    status = line.status if line is not None else None
    given: Literal["none", "draft", "done"] = (
        "done" if status == "done" else "draft" if status == "draft" else "none"
    )
    return DceContentsOut(
        notice=shown(notice),
        trade=notice.trade,
        state=notice.state,
        status=given,
        files=[
            DceLibraryFileOut(
                id=f.id,
                kind=cast(PieceKind, f.kind),
                path=f.path,
                size_bytes=f.size_bytes,
                note=dce_pieces.TO_OPEN if f.to_open else f.note,
                received=f.storage_key is not None,
            )
            for f in dce_pieces.files_of(db, line)
        ],
        uploads=_uploads(db, tender_id),
    )


def keep(db: Session, line: TenderDce, pieces: list[dce_pieces.Piece], now: datetime) -> list[str]:
    """The robot's DCE; returns the objects that are of no use."""
    line.status, line.outcome, line.message = "done", "ok", None
    line.fetched_at, line.exported_at = now, None
    return attach(db, line, pieces)


# ---------- what the administrator does -----------------------------------------------------


def _notice(db: Session, tender_id: uuid.UUID) -> Tender:
    tender = db.get(Tender, tender_id)
    if tender is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    return tender


def add(
    db: Session,
    admin: PlatformAdmin,
    tender_id: uuid.UUID,
    files: list[tuple[BinaryIO, str | None]],
    storage: ObjectStorage,
    scanner: VirusScanner,
    queue: JobQueue,
    ip: str | None,
) -> None:
    """Files taken by hand (ADR-067): gathered on the notice until « DCE complet »; on a DCE
    already given, they complete it, in the companies' dossiers too."""
    title = _notice(db, tender_id).title[:200]
    admin_id = admin.id
    db.commit()  # no transaction held during the antivirus
    pieces = dce_pieces.unpack(files, storage, scanner)
    try:
        line = locked_line(db, tender_id)
        if line is None:
            line = TenderDce(id=uuid.uuid4(), tender_id=tender_id, attempts=0, status="draft")
            db.add(line)
        given = line.status == "done"
        if not given:  # the robot at work on it drops what it brings back
            line.status, line.outcome, line.message = "draft", None, None
            line.origin, line.deposited_by = "manual", admin_id
        db.flush()
        spare = attach(db, line, pieces)
        if given and len(spare) < len(pieces):
            line.fetched_at, line.exported_at = datetime.now(UTC), None
            for _, filename in files:
                audit.record(
                    db,
                    "dce_library_completed",
                    admin=db.get_one(PlatformAdmin, admin_id),
                    ip=ip,
                    meta={"notice": title, "filename": (filename or "")[:200]},
                )
        db.commit()
    except Exception:
        db.rollback()
        discard(storage, (p.key for p in pieces))
        raise
    discard(storage, spare)
    if given:
        dce_share.to_dossiers(db, tender_id, queue)


def finish(
    db: Session, admin: PlatformAdmin, tender_id: uuid.UUID, queue: JobQueue, ip: str | None
) -> None:
    """« DCE complet »: available to every company, and to the dossiers that wait (ADR-064)."""
    title = _notice(db, tender_id).title[:200]
    line = locked_line(db, tender_id)
    if line is not None and line.status == "done":  # clicked twice
        db.rollback()
        return
    there = dce_pieces.received(db, line)
    if line is None or line.status != "draft" or not there:
        db.rollback()
        raise ApiError(409, "no_file", NO_FILE)
    line.status, line.outcome, line.message = "done", "ok", None
    line.fetched_at, line.exported_at = datetime.now(UTC), None
    line.deposited_by = admin.id
    meta = {"notice": title, "files": len(there)}
    audit.record(db, "dce_library_deposited", admin=admin, ip=ip, meta=meta)
    db.commit()
    dce_share.to_dossiers(db, tender_id, queue)


def _file(db: Session, tender_id: uuid.UUID, file_id: uuid.UUID) -> TenderDceFile:
    found = db.scalar(
        select(TenderDceFile)
        .join(TenderDce, TenderDce.id == TenderDceFile.tender_dce_id)
        .where(TenderDceFile.id == file_id, TenderDce.tender_id == tender_id)
    )
    if found is None:
        raise ApiError(404, "not_found", FILE_NOT_FOUND)
    return found


def file_url(
    db: Session, tender_id: uuid.UUID, file_id: uuid.UUID, storage: ObjectStorage
) -> DownloadUrlOut:
    found = _file(db, tender_id, file_id)
    if found.storage_key is None:
        raise ApiError(404, "not_found", NAME_ONLY)
    return dce_share.file_link(found, storage)


def remove_file(
    db: Session,
    admin: PlatformAdmin,
    tender_id: uuid.UUID,
    file_id: uuid.UUID,
    storage: ObjectStorage,
    ip: str | None,
) -> None:
    """Out of the DCE; a dossier that already has it keeps its own copy. Without any file left,
    the notice is as if nothing had been done."""
    title = _notice(db, tender_id).title[:200]
    line = locked_line(db, tender_id)
    found = _file(db, tender_id, file_id)
    key, path = found.storage_key, found.path
    db.delete(found)
    db.flush()
    if line is not None:
        left = dce_pieces.files_of(db, line)
        if not left or (line.status == "done" and not dce_pieces.received(db, line)):
            db.delete(line)
        else:
            dce_pieces.sum_up(db, line)
    meta = {"notice": title, "filename": path[-200:]}
    audit.record(db, "dce_library_file_removed", admin=admin, ip=ip, meta=meta)
    db.commit()
    discard(storage, [key])


def skip(db: Session, admin: PlatformAdmin, tender_id: uuid.UUID, ip: str | None) -> None:
    title = _notice(db, tender_id).title[:200]
    line = locked_line(db, tender_id)
    if line is not None and line.status == "done":
        raise ApiError(409, "already_there", "Le DCE de cette annonce est déjà récupéré.")
    if line is not None and line.status == "draft":
        raise ApiError(409, "already_started", STARTED)
    if line is None:
        line = TenderDce(tender_id=tender_id, attempts=0)
        db.add(line)
    line.status, line.updated_at = "skipped", datetime.now(UTC)  # until a company takes it
    audit.record(db, "dce_library_skipped", admin=admin, ip=ip, meta={"notice": title})
    db.commit()


def reset(
    db: Session, admin: PlatformAdmin, tender_id: uuid.UUID, storage: ObjectStorage, ip: str | None
) -> None:
    """The notice as if nothing had been done: its files removed, or no longer set aside."""
    title = _notice(db, tender_id).title[:200]
    line = locked_line(db, tender_id)
    if line is None:
        db.rollback()
        return
    keys = [f.storage_key for f in dce_pieces.received(db, line)]
    db.delete(line)
    audit.record(db, "dce_library_reset", admin=admin, ip=ip, meta={"notice": title})
    db.commit()
    discard(storage, keys)


def make_room(db: Session, admin: PlatformAdmin, storage: ObjectStorage, ip: str | None) -> None:
    """« Libérer la place »: the files already in a « Tout télécharger » leave the server, and
    their notices are set aside (otherwise the robot would take them again)."""
    keys, cleared = list[str | None](), 0
    for line in db.scalars(select(TenderDce).where(_downloaded()).with_for_update()).all():
        for file in dce_pieces.files_of(db, line):
            keys.append(file.storage_key)
            db.delete(file)
        line.status, line.message, line.size_bytes = "skipped", REMOVED, None
        line.storage_key = line.sha256 = None
        line.updated_at, cleared = datetime.now(UTC), cleared + 1
    if cleared:
        audit.record(db, "dce_library_cleared", admin=admin, ip=ip, meta={"files": cleared})
    db.commit()
    discard(storage, keys)


def download_url(
    db: Session, tender_id: uuid.UUID, storage: ObjectStorage, api: str
) -> DownloadUrlOut:
    """Everything there is, whole or not."""
    line = db.scalars(select(TenderDce).where(TenderDce.tender_id == tender_id)).one_or_none()
    return dce_share.download_url(db, line, storage, api)


def set_trade(
    db: Session, admin: PlatformAdmin, trade: Trade, enabled: bool, ip: str | None
) -> None:
    name = f"{DCE_LIBRARY}{trade}"
    before = trade_enabled(trade)
    row = db.get(PlatformSetting, name)
    if row is None:
        row = PlatformSetting(key=name)
        db.add(row)
    row.value, row.updated_at, row.updated_by = enabled, datetime.now(UTC), admin.id
    meta = {"setting": name, "label": BY_NAME[name].label, "from": before, "to": enabled}
    audit.record(db, "setting_changed", admin=admin, ip=ip, meta=meta)
    db.commit()
    runtime.invalidate()


# ---------- « Tout télécharger » --------------------------------------------------------------


def archive(
    db: Session, storage: ObjectStorage, trade: Trade, days: int, only_new: bool, now: datetime
) -> tuple[str, Iterator[bytes]]:
    """The file's name, and the ZIP as it is written: nothing big in memory or on the disk.
    The DCE are marked downloaded once the last byte is given, never on an interruption."""
    entries = []
    notices = open_notices(db, {trade}, now, days)
    for n in sorted(notices, key=lambda n: n.tender.deadline_at or _LAST):  # as in a calendar
        line = n.line if n.state == "done" else None
        wanted = line is not None and not (only_new and line.exported_at)
        entries.append(
            Entry(
                row=shown(n),
                state=n.state,
                line_id=line.id if line is not None else None,
                files=dce_pieces.entries(dce_pieces.received(db, line)) if wanted else [],
            )
        )
    db.commit()  # no transaction held while the browser downloads

    def chunks() -> Iterator[bytes]:
        written: list[uuid.UUID] = []
        yield from stream(entries, storage, written)
        if written:
            db.execute(
                update(TenderDce)
                .where(TenderDce.id.in_(written), TenderDce.fetched_at <= now)
                .values(exported_at=datetime.now(UTC))
            )
            db.commit()

    return f"DCE {TRADE_LABELS[trade].lower()} {now:%Y-%m-%d}.zip", chunks()
