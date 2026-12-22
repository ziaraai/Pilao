"""« Tous les DCE » (administration, ADR-063): every open notice and where its DCE stands.

Notices are public and global. Of the companies' data, only numbers are read, to know which DCE
to work first (``dce_interest.py``). A DCE kept here is available to every company
(``services/dce_share.py``, ADR-064). The robot's side is in ``services/dce_collect.py``.
"""

import logging
import tempfile
import uuid
import zipfile
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath
from typing import BinaryIO

from sqlalchemy import ColumnElement, and_, func, or_, select, update
from sqlalchemy.orm import Session, load_only

from app.core import runtime
from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import DceUpload, PlatformAdmin, PlatformSetting, Tender, TenderDce
from app.domain.dce_library import (
    RANKS,
    TRADES,
    Interest,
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
from app.domain.filetypes import ALLOWED, RAR, SEVEN_ZIP, detect, detect_archive, label
from app.exports.dce_library import Entry, stream
from app.integrations.robot_net import url_allowed
from app.platform_settings import BY_NAME, DCE_LIBRARY
from app.schemas.admin import (
    DceLibraryOut,
    DceLibraryRowOut,
    DceLibraryUploadOut,
    DceTradeOut,
)
from app.schemas.files import DownloadUrlOut
from app.services import dce_share
from app.services.admin import audit
from app.services.admin.dce_interest import interests
from app.services.dce_retrieval import robot_enabled, robot_ready
from app.services.files import clean_filename, infected, measure, scan
from app.services.tenders import OPEN_WINDOW
from app.storage.antivirus import VirusScanner
from app.storage.objects import ObjectStorage
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.dce_library")

PREFIX = "library/dce/"
MAX_ROWS = 200  # per list on the page; the counts and the ZIP have them all
MAX_FILES = 100  # in one deposit
TRADE_LABELS: dict[Trade, str] = {
    "cleaning": "Nettoyage",
    "works": "BTP",
    "others": "Autres métiers",
}
NOT_FOUND = "Annonce introuvable."
FULL = "Plus assez de place pour les DCE sur le serveur : le robot attend."
REMOVED = "Déjà téléchargé, puis effacé du serveur."
_NOBODY = Interest()
_LAST = datetime.max.replace(tzinfo=UTC)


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


@dataclass(frozen=True)
class Stored:
    key: str
    filename: str
    size: int
    sha256: str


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
    twins: dict[uuid.UUID, list[tuple[str | None, str | None]]] = defaultdict(list)
    for main, url, reference in db.execute(
        select(Tender.duplicate_of, Tender.documents_url, Tender.buyer_reference).where(
            Tender.duplicate_of.is_not(None)
        )
    ):
        if main is not None:
            twins[main].append((url, reference))
    on = {t for t in TRADES if trade_enabled(t)} if robot_enabled() else set()
    notices = []
    for tender, line, mine in found:
        others = twins.get(tender.id, [])
        reference = tender.buyer_reference or next((r for _, r in others if r), None)
        links = [tender.documents_url, *(url for url, _ in others)]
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
        notices.append(Notice(tender, line, src, reference or None, state, trade, interest, rank))
    return sorted(notices, key=lambda n: rank_key(n.rank, n.interest, n.tender.deadline_at))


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


def _row(n: Notice) -> DceLibraryRowOut:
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
        rank=n.rank,
        dossiers=n.interest.dossiers,
        viewers=n.interest.viewers,
        proposed=n.interest.proposed,
    )


def full(db: Session, storage: ObjectStorage) -> bool:
    """No room for another DCE: the library's own limit, or the server's disk (shared with the
    database) almost full. Deposits by hand go on: they are few."""
    s = get_settings()
    used = db.scalar(select(func.sum(TenderDce.size_bytes)).where(TenderDce.status == "done")) or 0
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
    rows = {state: [_row(n) for n in found[:MAX_ROWS]] for state, found in lists.items()}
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


def _uploads(db: Session) -> list[DceLibraryUploadOut]:
    found = db.execute(
        select(DceUpload, Tender.title)
        .join(Tender, Tender.id == DceUpload.tender_id)
        .where(DceUpload.org_id.is_(None), DceUpload.status != "receiving")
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
            }
        )
        for upload, title in found
    ]


def _fetched(n: Notice) -> datetime:
    at = n.line.fetched_at if n.line is not None else None
    return at or datetime.min.replace(tzinfo=UTC)


# ---------- files ---------------------------------------------------------------------------


def store(
    fileobj: BinaryIO, filename: str | None, storage: ObjectStorage, scanner: VirusScanner
) -> Stored:
    """Check, scan and store one DCE, never opened nor unpacked."""
    size, sha256 = measure(fileobj, get_settings().max_dce_upload_bytes)
    if size == 0:
        raise ApiError(422, "empty_file", "Le fichier est vide.")
    kind = detect(fileobj) or detect_archive(fileobj)
    if kind is None:  # most often the web page saved instead of the file
        accepted = label([*ALLOWED, SEVEN_ZIP, RAR])
        raise ApiError(
            415, "unsupported_type", f"Ce fichier n'est pas un DCE. Formats : {accepted}."
        )
    if scan(fileobj, scanner) is not None:
        raise infected()
    key = f"{PREFIX}{uuid.uuid4()}"
    storage.put(key, fileobj, kind.mime)
    return Stored(key, clean_filename(filename, kind.extension), size, sha256)


def discard(storage: ObjectStorage, key: str | None) -> None:
    if key is None:
        return
    try:
        storage.delete(key)
    except Exception:  # a file left behind is only disk space
        logger.exception("could not delete %s", key)


def locked_line(db: Session, tender_id: uuid.UUID) -> TenderDce | None:
    """The notice's line as it is now, its notice locked until the commit: a deposit and the
    robot never write over each other."""
    found = db.scalar(select(Tender.id).where(Tender.id == tender_id).with_for_update())
    if found is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    return db.scalars(
        select(TenderDce)
        .where(TenderDce.tender_id == tender_id)
        .execution_options(populate_existing=True)
    ).one_or_none()


def keep(line: TenderDce, stored: Stored, now: datetime) -> None:
    line.status, line.outcome, line.message = "done", "ok", None
    line.storage_key, line.filename = stored.key, stored.filename
    line.size_bytes, line.sha256 = stored.size, stored.sha256
    line.fetched_at, line.exported_at = now, None


def _together(files: list[tuple[BinaryIO, str | None]]) -> BinaryIO:
    """The pieces a site gives one by one, in one ZIP."""
    bundle = tempfile.TemporaryFile()  # noqa: SIM115 (closed by the caller)
    limit, total, used = get_settings().max_dce_upload_bytes, 0, set[str]()
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as zf:
        for fileobj, filename in files:
            size, _ = measure(fileobj, limit)
            total += size
            if total > limit:
                raise ApiError(
                    413, "file_too_large", f"Dépôt trop volumineux ({limit // 2**20} Mo maximum)."
                )
            kind = detect(fileobj) or detect_archive(fileobj)
            name = clean_filename(filename, kind.extension) if kind else _raw_name(filename)
            path, n = PurePosixPath(name), 1
            while name.casefold() in used:
                n += 1
                name = f"{path.stem} ({n}){path.suffix}"
            used.add(name.casefold())
            with zf.open(name, "w") as out:
                while chunk := fileobj.read(1024 * 1024):
                    out.write(chunk)
    return bundle


def _raw_name(filename: str | None) -> str:
    """The name of a piece Pilao does not know (a .dwg plan…): kept as it is."""
    suffix = PurePosixPath((filename or "").replace("\\", "/")).suffix.lstrip(".")
    return clean_filename(filename, suffix or "bin")


# ---------- what the administrator does -----------------------------------------------------


def _notice(db: Session, tender_id: uuid.UUID) -> Tender:
    tender = db.get(Tender, tender_id)
    if tender is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    return tender


def deposit(
    db: Session,
    admin: PlatformAdmin,
    tender_id: uuid.UUID,
    files: list[tuple[BinaryIO, str | None]],
    storage: ObjectStorage,
    scanner: VirusScanner,
    queue: JobQueue,
    ip: str | None,
) -> None:
    """The DCE taken by hand, then given to the dossiers that wait for it (ADR-064)."""
    title = _notice(db, tender_id).title[:200]
    admin_id = admin.id
    if not files:
        raise ApiError(422, "no_file", "Déposez au moins un fichier.")
    if len(files) > MAX_FILES:
        raise ApiError(422, "too_many_files", f"{MAX_FILES} fichiers maximum par dépôt.")
    if len(files) == 1:
        stored = store(files[0][0], files[0][1], storage, scanner)
    else:
        with _together(files) as bundle:
            stored = store(bundle, "DCE.zip", storage, scanner)
    replaced = None
    try:
        line = locked_line(db, tender_id)
        if line is None:
            line = TenderDce(tender_id=tender_id, attempts=0)
            db.add(line)
        replaced = line.storage_key
        keep(line, stored, datetime.now(UTC))
        line.origin, line.deposited_by = "manual", admin_id
        audit.record(
            db,
            "dce_library_deposited",
            admin=admin,
            ip=ip,
            meta={"notice": title, "filename": stored.filename},
        )
        db.commit()
    except Exception:
        db.rollback()
        discard(storage, stored.key)
        raise
    discard(storage, replaced)
    dce_share.to_waiting(db, tender_id, queue)


def skip(db: Session, admin: PlatformAdmin, tender_id: uuid.UUID, ip: str | None) -> None:
    title = _notice(db, tender_id).title[:200]
    line = locked_line(db, tender_id)
    if line is not None and line.status == "done":
        raise ApiError(409, "already_there", "Le DCE de cette annonce est déjà récupéré.")
    if line is None:
        line = TenderDce(tender_id=tender_id, attempts=0)
        db.add(line)
    line.status, line.updated_at = "skipped", datetime.now(UTC)  # until a company takes it
    audit.record(db, "dce_library_skipped", admin=admin, ip=ip, meta={"notice": title})
    db.commit()


def reset(
    db: Session, admin: PlatformAdmin, tender_id: uuid.UUID, storage: ObjectStorage, ip: str | None
) -> None:
    """The notice as if nothing had been done: its file removed, or no longer set aside."""
    title = _notice(db, tender_id).title[:200]
    line = locked_line(db, tender_id)
    if line is None:
        db.rollback()
        return
    key = line.storage_key
    db.delete(line)
    audit.record(db, "dce_library_reset", admin=admin, ip=ip, meta={"notice": title})
    db.commit()
    discard(storage, key)


def make_room(db: Session, admin: PlatformAdmin, storage: ObjectStorage, ip: str | None) -> None:
    """« Libérer la place »: the files already in a « Tout télécharger » leave the server, and
    their notices are set aside (otherwise the robot would take them again)."""
    keys = []
    for line in db.scalars(select(TenderDce).where(_downloaded()).with_for_update()):
        keys.append(line.storage_key)
        line.status, line.message, line.storage_key = "skipped", REMOVED, None
        line.size_bytes, line.updated_at = None, datetime.now(UTC)
    if keys:
        audit.record(db, "dce_library_cleared", admin=admin, ip=ip, meta={"files": len(keys)})
    db.commit()
    for key in keys:
        discard(storage, key)


def download_url(db: Session, tender_id: uuid.UUID, storage: ObjectStorage) -> DownloadUrlOut:
    line = db.scalars(select(TenderDce).where(TenderDce.tender_id == tender_id)).one_or_none()
    return dce_share.download_url(line, storage)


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
                row=_row(n),
                state=n.state,
                line_id=line.id if line is not None else None,
                storage_key=line.storage_key if line is not None and wanted else None,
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
