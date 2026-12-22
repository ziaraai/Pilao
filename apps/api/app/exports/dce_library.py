"""« Tout télécharger » of « Tous les DCE » (ADR-063): one ZIP, a folder per notice, and
``liste.xlsx`` with every notice, its DCE there or not. Written as it is sent."""

import io
import logging
import uuid
import zipfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from app.domain.dce_library import PARIS, State, folder_name
from app.schemas.admin import DceLibraryRowOut
from app.storage.objects import ObjectStorage

logger = logging.getLogger("pilao.dce_library")

CHUNK = 1024 * 1024
STATES: dict[State, str] = {
    "done": "Récupéré",
    "manual": "À prendre à la main",
    "robot": "En attente du robot",
    "skipped": "Passée",
}
COLUMNS = (
    ("État", 22),
    ("Objet", 60),
    ("Acheteur", 34),
    ("Référence", 20),
    ("Date limite", 17),
    ("Publiée le", 12),
    ("Site du DCE", 26),
    ("Page du DCE", 40),
    ("Annonce", 40),
    ("Dossier dans ce ZIP", 50),
    ("Remarque", 40),
)
DATE_FORMATS = {5: "dd/mm/yyyy hh:mm", 6: "dd/mm/yyyy"}
LOST = "Fichier introuvable"
ALREADY = "Déjà téléchargé"


@dataclass(frozen=True)
class Entry:
    row: DceLibraryRowOut
    state: State
    line_id: uuid.UUID | None
    storage_key: str | None  # to put in this ZIP


class _Sink(io.RawIOBase):
    """What ``zipfile`` writes, handed over piece by piece."""

    def __init__(self) -> None:
        self._parts: list[bytes] = []

    def writable(self) -> bool:
        return True

    def write(self, data: object) -> int:
        part = bytes(data)  # type: ignore[call-overload]
        self._parts.append(part)
        return len(part)

    def take(self) -> bytes:
        parts, self._parts = self._parts, []
        return b"".join(parts)


def _local(value: datetime | None) -> datetime | None:
    return value.astimezone(PARIS).replace(tzinfo=None) if value else None


def workbook(lines: Sequence[tuple[DceLibraryRowOut, State, str | None, str | None]]) -> bytes:
    """``liste.xlsx``: (notice, state, folder in the ZIP, remark) per line."""
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Annonces"
    for n, (title, width) in enumerate(COLUMNS, start=1):
        heading = sheet.cell(1, n, title)
        heading.font = Font(bold=True)
        sheet.column_dimensions[get_column_letter(n)].width = width
    for r, (row, state, folder, remark) in enumerate(lines, start=2):
        values = (
            STATES[state],
            row.title,
            row.buyer_name,
            row.reference,
            _local(row.deadline_at),
            _local(row.published_at),
            row.site,
            row.page_url,
            row.notice_url,
            folder,
            remark,
        )
        for n, value in enumerate(values, start=1):
            cell = sheet.cell(r, n)
            cell.value = _printable(value) if isinstance(value, str) else value
            if isinstance(value, str):
                cell.data_type = "s"  # a buyer's title is text, whatever it starts with
            if n in DATE_FORMATS:
                cell.number_format = DATE_FORMATS[n]
            cell.alignment = Alignment(vertical="top", wrap_text=n in (2, 11))
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{max(len(lines) + 1, 1)}"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _printable(text: str) -> str:
    return "".join(c for c in text if c >= " " or c in "\n\t")[:32_000]


def stream(
    entries: Sequence[Entry], storage: ObjectStorage, written: list[uuid.UUID]
) -> Iterator[bytes]:
    """The ZIP, already compressed files stored as they are. ``written`` receives the DCE put
    in it; one whose file is lost is only said in the list."""
    sink, used = _Sink(), set[str]()
    lines: list[tuple[DceLibraryRowOut, State, str | None, str | None]] = []
    with zipfile.ZipFile(sink, "w", zipfile.ZIP_STORED) as zf:
        for entry in entries:
            row, folder, remark = entry.row, None, entry.row.message
            if entry.storage_key is not None and entry.line_id is not None:
                try:
                    source = storage.get(entry.storage_key)
                except Exception:
                    logger.exception("DCE of notice %s not in the storage", row.id)
                    remark = LOST
                else:
                    folder = folder_name(row.deadline_at, row.buyer_name, row.title, used)
                    with source, zf.open(f"{folder}/{row.filename}", "w", force_zip64=True) as out:
                        while chunk := source.read(CHUNK):
                            out.write(chunk)
                            yield sink.take()
                    written.append(entry.line_id)
            elif entry.state == "done":
                remark = ALREADY
            lines.append((row, entry.state, folder, remark))
        zf.writestr("liste.xlsx", workbook(lines))
    yield sink.take()
