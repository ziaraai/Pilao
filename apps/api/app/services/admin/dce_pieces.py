"""The files of a DCE of « Tous les DCE » (ADR-067).

What is sent by hand or brought back by the robot is unpacked: every piece has its place, its type
and its own object, so that the administrator sees whether everything is there, adds what is
missing and removes what should not be. A ZIP is remade when somebody downloads the whole DCE.
"""

import logging
import re
import tempfile
import time
import uuid
from collections.abc import Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import BinaryIO

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import Tender, TenderDce, TenderDceFile
from app.documents.archive import (
    ONE_DOCUMENT,
    ArchiveError,
    ArchiveLimits,
    Member,
    expand,
)
from app.documents.pages import first_text
from app.domain.dce_library import (
    PIECE_KINDS,
    piece_folder,
    piece_kind,
    piece_name,
    piece_path,
    same_place,
    unique_path,
)
from app.domain.filetypes import ZIP, detect, detect_archive
from app.exports.dce_library import package
from app.services.files import measure, scan
from app.storage.antivirus import VirusScanner
from app.storage.objects import ObjectStorage

logger = logging.getLogger("pilao.dce_library")

PREFIX = "library/dce/"
LIMITS = ArchiveLimits()
OPEN_SECONDS = 120  # a pass over the DCE kept closed until ADR-067; the rest at the next one
WHOLE = "DCE.zip"
NOT_FOUND = "Annonce introuvable."
CLOSED = (
    "Pilao n'ouvre pas les archives .{} : ouvrez-la sur votre ordinateur, "
    "puis déposez ses fichiers."
)
TO_OPEN = "Ce ZIP n'est pas encore ouvert : la liste de ses fichiers arrive dans quelques minutes."
NOT_OPENED = "Pilao n'a pas pu l'ouvrir : {}"
EMPTY = "Ce fichier est vide."
WEB_PAGE = (
    "« {} » est une page du site, pas un fichier du DCE. Retournez sur le site et téléchargez "
    "le fichier lui-même."
)
DAMAGED = "« {} » est abîmé ou incomplet. Téléchargez-le à nouveau sur le site, puis redéposez-le."
_WEB_PAGE = re.compile(
    rb"^(?:\xef\xbb\xbf)?\s*(?:<!--.*?-->\s*)?<(?:!doctype\s+html|html)[\s>]", re.IGNORECASE
)


@dataclass(frozen=True)
class Piece:
    """A file stored, not yet in its DCE."""

    path: str
    size: int
    kind: str
    key: str | None = None
    sha256: str | None = None
    note: str | None = None
    zip_name: str | None = None  # the ZIP it comes from, without its extension


def _base(path: str) -> str:
    return path.rsplit("/", 1)[-1]


# ---------- what is sent, unpacked ------------------------------------------------------------


def unpack(
    files: Iterable[tuple[BinaryIO, str | None]], storage: ObjectStorage, scanner: VirusScanner
) -> list[Piece]:
    """Check, unpack, scan and store. Refused: nothing is left in the storage."""
    kept: list[Piece] = []
    try:
        for fileobj, filename in files:
            for piece in _read(fileobj, filename, storage, scanner):
                kept.append(piece)  # noqa: PERF402 (one by one: a refusal removes them)
    except BaseException:  # the worker's time is up included
        discard(storage, (p.key for p in kept))
        raise
    return kept


def _read(
    fileobj: BinaryIO, filename: str | None, storage: ObjectStorage, scanner: VirusScanner
) -> Iterator[Piece]:
    size, _ = measure(fileobj, get_settings().max_dce_upload_bytes)
    if size == 0:
        raise ApiError(422, "empty_file", "Le fichier est vide.")
    found = detect(fileobj) or detect_archive(fileobj)
    folder = piece_folder(filename)
    one_document = (filename or "").lower().endswith(ONE_DOCUMENT)
    if found is not ZIP or one_document:
        name = piece_name(filename, found.extension if found and not one_document else None)
        if found is None:
            _refuse_unusable(fileobj, name)
        yield _keep(Member(folder + name, fileobj, size), storage, scanner)
        return
    name, received = piece_name(filename, ZIP.extension), 0
    try:
        members, skipped = expand(fileobj, "", LIMITS)
        for member in members:
            with closing(member.data):
                yield _keep(member, storage, scanner, folder, PurePosixPath(name).stem)
            received += 1
    except ArchiveError as exc:
        raise ApiError(422, "archive_refused", str(exc)) from exc
    for entry in skipped:  # a password, a damaged entry: known by its name only
        path = folder + piece_path(entry.path)
        yield Piece(path, 0, piece_kind(path), note=entry.reason)
    if not received and not skipped:
        raise ApiError(422, "empty_archive", f"« {name} » ne contient aucun fichier.")


def _refuse_unusable(fileobj: BinaryIO, name: str) -> None:
    """A type Pilao does not know is kept (a drawing, a text); not the site's page saved in the
    place of the file, nor a download cut halfway."""
    fileobj.seek(0)
    head = fileobj.read(1024)
    fileobj.seek(0)
    if _WEB_PAGE.match(head):
        raise ApiError(415, "unsupported_type", WEB_PAGE.format(name))
    suffix = PurePosixPath(name).suffix.lower()
    if (
        (suffix == ".pdf" and b"%PDF-" not in head)
        or suffix == ".zip"
        or (suffix in (".docx", ".xlsx") and head.startswith(b"PK"))
    ):
        raise ApiError(415, "unsupported_type", DAMAGED.format(name))


def _keep(
    member: Member,
    storage: ObjectStorage,
    scanner: VirusScanner,
    folder: str = "",
    zip_name: str | None = None,
) -> Piece:
    path, data = folder + piece_path(member.path), member.data
    size, sha256 = measure(data, LIMITS.max_member_bytes)
    if scan(data, scanner) is not None:
        raise ApiError(
            422,
            "infected_file",
            f"Fichier refusé : un virus a été détecté dans « {_base(path)} ».",
        )
    found, archive = detect(data), detect_archive(data)
    kind = piece_kind(path)
    if kind == "other" and found is not None:
        kind = piece_kind(path, first_text(data, found.mime))
    note = CLOSED.format(archive.extension) if archive else EMPTY if size == 0 else None
    key = f"{PREFIX}{uuid.uuid4()}"
    mime = found or archive
    storage.put(key, data, mime.mime if mime else "application/octet-stream")
    return Piece(path, size, kind, key, sha256, note, zip_name)


def discard(storage: ObjectStorage, keys: Iterable[str | None]) -> None:
    for key in keys:
        if key is None:
            continue
        try:
            storage.delete(key)
        except Exception:  # a file left behind is only disk space
            logger.exception("could not delete %s", key)


# ---------- the DCE of a notice -----------------------------------------------------------------


def locked_line(db: Session, tender_id: uuid.UUID) -> TenderDce | None:
    """The notice's line as it is now, its notice locked until the commit: a deposit, another one
    and the robot never write over each other."""
    found = db.scalar(select(Tender.id).where(Tender.id == tender_id).with_for_update())
    if found is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    return db.scalars(
        select(TenderDce)
        .where(TenderDce.tender_id == tender_id)
        .execution_options(populate_existing=True)
    ).one_or_none()


def files_of(db: Session, line: TenderDce | None) -> list[TenderDceFile]:
    """In the order they are read: the RC first, the plans near the end."""
    if line is None:
        return []
    order: dict[str, int] = {kind: n for n, kind in enumerate(PIECE_KINDS)}
    found = db.scalars(select(TenderDceFile).where(TenderDceFile.tender_dce_id == line.id))
    return sorted(found, key=lambda f: (order.get(f.kind, len(order)), f.path.casefold()))


def received(db: Session, line: TenderDce | None) -> list[TenderDceFile]:
    """Only the ones Pilao has, not the ones it knows by name."""
    return [f for f in files_of(db, line) if f.storage_key is not None]


def attach(db: Session, line: TenderDce, pieces: Iterable[Piece]) -> list[str]:
    """The pieces in the DCE (its notice locked). Sent again, a file is there once; another one of
    the same name is kept beside it. Returns the objects that are of no use."""
    before = files_of(db, line)
    have = [f for f in before if f.storage_key]
    used = {f.path.casefold() for f in before}
    known = {_base(f.path).casefold(): f for f in before if f.storage_key is None}
    spare: list[str] = []
    for piece in pieces:
        name = _base(piece.path).casefold()
        if piece.key is None:
            if piece.path.casefold() in used:
                continue
        elif any(f.sha256 == piece.sha256 and same_place(f.path, piece.path) for f in have):
            spare.append(piece.key)
            continue
        elif (told := known.pop(name, None)) is not None:  # the file itself, at last
            used.discard(told.path.casefold())
            db.delete(told)
        path = piece.path
        if path.casefold() in used and piece.zip_name:  # « Lot 2.zip » has its own RC.pdf
            path = f"{piece.zip_name}/{path}"
        db.add(
            TenderDceFile(
                tender_dce_id=line.id,
                path=unique_path(path, used),
                size_bytes=piece.size,
                kind=piece.kind,
                storage_key=piece.key,
                sha256=piece.sha256,
                note=piece.note,
            )
        )
    db.flush()
    sum_up(db, line)
    return spare


def sum_up(db: Session, line: TenderDce) -> None:
    there = received(db, line)
    line.filename = _base(there[0].path) if len(there) == 1 else WHOLE if there else None
    line.size_bytes = sum(f.size_bytes for f in there)
    line.storage_key = line.sha256 = None


def count_files(db: Session, line_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, int]:
    rows = db.execute(
        select(TenderDceFile.tender_dce_id, func.count())
        .where(TenderDceFile.tender_dce_id.in_(list(line_ids)))
        .group_by(TenderDceFile.tender_dce_id)
    )
    return {line_id: n for line_id, n in rows}


def together(files: list[TenderDceFile], storage: ObjectStorage) -> BinaryIO:
    """One file of the DCE, or its files in one ZIP: what goes into a company's dossier."""
    if len(files) == 1 and files[0].storage_key is not None:
        return storage.get(files[0].storage_key)
    return zipped(files, storage)


def zipped(files: list[TenderDceFile], storage: ObjectStorage) -> BinaryIO:
    bundle = tempfile.TemporaryFile()  # noqa: SIM115 (closed by the caller)
    try:
        for chunk in package(entries(files), storage, whole=True):
            bundle.write(chunk)
    except BaseException:
        bundle.close()
        raise
    bundle.seek(0)
    return bundle


def entries(files: Iterable[TenderDceFile]) -> list[tuple[str, str]]:
    return [(f.path, f.storage_key) for f in files if f.storage_key is not None]


# ---------- the DCE kept closed until ADR-067 (worker) ---------------------------------------------


def _take_over(db: Session) -> None:
    """A DCE the previous version kept while this one was being installed."""
    db.execute(text("""
            insert into tender_dce_files
                (tender_dce_id, path, size_bytes, sha256, kind, storage_key, to_open, created_at)
            select d.id, coalesce(d.filename, 'DCE.zip'), coalesce(d.size_bytes, 0), d.sha256,
                   'other', d.storage_key, true, coalesce(d.fetched_at, now())
            from tender_dces d
            where d.status = 'done' and d.storage_key is not null
              and not exists (select 1 from tender_dce_files f where f.tender_dce_id = d.id)
            """))
    db.commit()


def open_waiting(
    db: Session, storage: ObjectStorage, scanner: VirusScanner, seconds: float = OPEN_SECONDS
) -> int:
    """Every five minutes, until none is left closed."""
    _take_over(db)
    done, until = 0, time.monotonic() + seconds
    waiting = db.execute(
        select(TenderDceFile.id, TenderDce.tender_id)
        .join(TenderDce, TenderDce.id == TenderDceFile.tender_dce_id)
        .where(TenderDceFile.to_open)
        .order_by(TenderDceFile.updated_at, TenderDceFile.created_at.desc())
    ).all()
    for file_id, tender_id in waiting:
        if time.monotonic() > until:
            break
        try:
            _open(db, file_id, tender_id, storage, scanner)
            done += 1
        except ApiError as exc:  # the antivirus is down: at the next pass
            db.rollback()
            logger.warning("DCE of notice %s not opened yet: %s", tender_id, exc.message)
        except Exception:  # one lost file never stops the others: it is the last one next time
            db.rollback()
            logger.exception("DCE of notice %s not opened", tender_id)
            db.execute(
                update(TenderDceFile)
                .where(TenderDceFile.id == file_id)
                .values(updated_at=datetime.now(UTC))
            )
            db.commit()
    return done


def _open(
    db: Session,
    file_id: uuid.UUID,
    tender_id: uuid.UUID,
    storage: ObjectStorage,
    scanner: VirusScanner,
) -> None:
    closed = db.get(TenderDceFile, file_id)
    if closed is None or closed.storage_key is None:
        return
    key, name, pieces, why = closed.storage_key, closed.path, list[Piece](), ""
    db.commit()  # no transaction held during the antivirus
    try:
        with storage.get(key) as fileobj:
            pieces = unpack([(fileobj, name)], storage, scanner)
    except ApiError as exc:
        if exc.code == "scan_unavailable":
            raise
        why = exc.message
    try:
        line = locked_line(db, tender_id)
        still = db.get(TenderDceFile, file_id, populate_existing=True)
        if line is None or still is None:  # removed meanwhile
            db.rollback()
            discard(storage, (p.key for p in pieces))
            return
        if why:
            still.to_open, still.note = False, NOT_OPENED.format(why)
            db.commit()
            return
        db.delete(still)
        db.flush()
        spare = attach(db, line, pieces)
        db.commit()
    except Exception:
        db.rollback()
        discard(storage, (p.key for p in pieces))
        raise
    discard(storage, [*spare, key])
