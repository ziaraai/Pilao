"""« Tous les DCE » (administration, ADR-063): pure rules.

Which trade a notice belongs to, where its DCE stands (robot, by hand, kept, set aside), which
ones to work first (ADR-064), the name of its folder in « Tout télécharger », and the name and
the type of each file of a DCE (ADR-067).
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from pathlib import PurePosixPath
from typing import Literal, get_args
from zoneinfo import ZoneInfo

from app.domain.dce import kind_from_content, kind_from_filename, normalize
from app.domain.pricing import fold

Trade = Literal["cleaning", "works", "others"]
TRADES: tuple[Trade, ...] = get_args(Trade)
State = Literal["manual", "robot", "done", "skipped"]
Rank = Literal["urgent", "asked", "proposed", "later", "late"]  # the first to work first
RANKS: tuple[Rank, ...] = get_args(Rank)
PieceKind = Literal["rc", "cctp", "ccap", "ae", "bpu", "dpgf", "dqe", "annex", "plan", "other"]
PIECE_KINDS: tuple[PieceKind, ...] = get_args(PieceKind)  # as they are read

PARIS = ZoneInfo("Europe/Paris")
MAX_ATTEMPTS = 3  # evenings, when the platform does not answer
NIGHT_END = time(5, 0, tzinfo=UTC)
TOO_LATE = timedelta(days=3)  # before the deadline: nobody answers any more
_NO_DEADLINE = datetime.max.replace(tzinfo=UTC)
_CLEANING = ("909", "9061", "9069")
_WORKS = ("45",)
_CLEANING_WORDS = re.compile(r"nettoyage|proprete|entretien des locaux|vitrerie")
_BAD_CHARS = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_DRAWINGS = (".dwg", ".dxf", ".dwf", ".rvt", ".ifc", ".skp")
_ANNEX = re.compile(r"\bannexes?\b")
# « plan de prévention », « plan d'assurance qualité »…: documents, not drawings
_PLAN = re.compile(
    r"\bplans?\b(?! (?:de |d |du )?(?:action|assurance|charge|communication|continuite|controle"
    r"|financement|formation|general|gestion|maitrise|management|nettoyage|particulier|prevention"
    r"|progres|qualite)\b)"
)
# The same document under another extension than the one its content gives
_SAME_TYPE = {
    "jpg": ("jpg", "jpeg", "jpe"),
    "docx": ("docx", "docm", "dotx", "dotm"),
    "xlsx": ("xlsx", "xlsm", "xltx", "xltm"),
    "doc": ("doc", "dot", "rtf"),
    "xls": ("xls", "xlt", "xla"),
}


def trades_of(cpv_codes: list[str], title: str) -> set[Trade]:
    """By CPV code; the title only decides for a notice without any code."""
    if not cpv_codes:
        return {"cleaning"} if _CLEANING_WORDS.search(fold(title)) else {"others"}
    found: set[Trade] = set()
    if any(code.startswith(_CLEANING) for code in cpv_codes):
        found.add("cleaning")
    if any(code.startswith(_WORKS) for code in cpv_codes):
        found.add("works")
    return found or {"others"}


def state_of(status: str | None, outcome: str | None, attempts: int, robot_can: bool) -> State:
    if status == "done":
        return "done"
    if status == "skipped":
        return "skipped"
    if status == "draft":  # its files are being gathered by hand
        return "manual"
    if status == "error" and (outcome != "unavailable" or attempts >= MAX_ATTEMPTS):
        return "manual"
    return "robot" if robot_can else "manual"


@dataclass(frozen=True)
class Interest:
    """What Pilao's companies do with a notice, in numbers only."""

    dossiers: int = 0  # open dossiers still without a DCE
    viewers: int = 0  # companies that opened or followed the notice
    proposed: int = 0  # companies it was proposed to, not opened yet
    since: datetime | None = None  # the oldest of these dossiers
    latest: datetime | None = None  # the newest one


def rank_of(interest: Interest, deadline: datetime | None, now: datetime) -> Rank:
    if interest.dossiers:
        return "urgent"
    if deadline is not None and deadline < now + TOO_LATE:
        return "late"
    if interest.viewers:
        return "asked"
    return "proposed" if interest.proposed else "later"


def rank_key(
    rank: Rank, interest: Interest, deadline: datetime | None
) -> tuple[int, int, datetime]:
    """Rank by rank; the most asked for first, then the nearest deadline."""
    asked = interest.viewers if rank == "asked" else 0
    return RANKS.index(rank), -asked, deadline or _NO_DEADLINE


def night_end(now: datetime) -> datetime:
    """The next 5:00 UTC: the evening's collection never runs into the working day."""
    end = datetime.combine(now.astimezone(UTC).date(), NIGHT_END)
    return end if end > now else end + timedelta(days=1)


def _part(text: str, size: int) -> str:
    """A piece of a folder name every system accepts."""
    clean = re.sub(r"\s+", " ", _BAD_CHARS.sub(" ", text))
    return clean.strip(" .")[:size].strip(" .")


def folder_name(deadline: datetime | None, buyer: str | None, title: str, used: set[str]) -> str:
    """« 2027-01-21 - Ville de Lyon - Nettoyage des locaux », once each (``used`` is filled)."""
    day = deadline.astimezone(PARIS).strftime("%Y-%m-%d") if deadline else "sans date"
    who = _part(buyer or "", 45) or "acheteur inconnu"
    what = _part(title, 60) or "annonce"
    base = name = f"{day} - {who} - {what}"
    n = 1
    while name.casefold() in used:
        n += 1
        name = f"{base} ({n})"
    used.add(name.casefold())
    return name


# ---------- the files of a DCE (ADR-067) ------------------------------------------------------


def piece_kind(path: str, first_pages: str = "") -> PieceKind:
    """The type a file is listed under: its name, the folder of the plans, its first
    page, then the folder of the annexes."""
    if path.lower().endswith(_DRAWINGS):
        return "plan"
    typing = kind_from_filename(path)
    if typing.kind not in ("annex", "other"):
        return _KIND_OF[typing.kind]
    *folders, _ = path.split("/")
    stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    if any(_PLAN.search(normalize(part)) for part in (*folders, stem)):
        return "plan"
    if typing.source == "none" and first_pages:
        typing = kind_from_content(first_pages)
    if typing.kind == "other" and any(_ANNEX.search(normalize(part)) for part in folders):
        return "annex"
    return _KIND_OF[typing.kind]


_KIND_OF: dict[str, PieceKind] = {kind: kind for kind in PIECE_KINDS}


def piece_name(name: str | None, extension: str | None) -> str:
    """The name shown for a file sent alone: no path, no control characters, nothing invisible
    (a U+202E makes a name read backwards). ``extension``: what its content is, if known."""
    raw = _clean((name or "").replace("\\", "/").rsplit("/", 1)[-1]) or "fichier"
    if extension is None:
        return raw
    same = _SAME_TYPE.get(extension, (extension,))
    return raw if raw.lower().endswith(tuple(f".{e}" for e in same)) else f"{raw}.{extension}"


def piece_path(path: str) -> str:
    """The place of a file inside its ZIP, folders kept, never above the ZIP."""
    parts = (_clean(part) for part in path.split("/"))
    return "/".join(p for p in parts if p not in ("", ".", "..")) or "fichier"


def piece_folder(name: str | None) -> str:
    """The folders of a file dropped with its folder: « Lot 1/ », or nothing."""
    above = (name or "").replace("\\", "/").rpartition("/")[0]
    return f"{piece_path(above)}/" if above.strip("./ ") else ""


def same_place(one: str, other: str) -> bool:
    """Whether two paths may be one file: « RC.pdf » alone and « Pièces/RC.pdf » in the ZIP; not
    « Lot 1/DPGF.xlsx » and « Lot 2/DPGF.xlsx »."""
    a, b = f"/{one.casefold()}", f"/{other.casefold()}"
    return a.endswith(b) or b.endswith(a)


def _clean(part: str) -> str:
    visible = "".join(c for c in part if unicodedata.category(c) != "Cf")
    clean = _CONTROL.sub("_", visible).strip(" ")
    if len(clean) <= 200:
        return clean
    suffix = PurePosixPath(clean).suffix[:20]
    return clean[: 200 - len(suffix)] + suffix


def unique_path(path: str, used: set[str]) -> str:
    """« RC (2).pdf » when the DCE has another « RC.pdf » (``used``, in lower case, is filled)."""
    place = PurePosixPath(path)
    found, n = path, 1
    while found.casefold() in used:
        n += 1
        found = str(place.with_name(f"{place.stem} ({n}){place.suffix}"))
    used.add(found.casefold())
    return found
