"""« Tous les DCE » (administration, ADR-063): pure rules.

Which trade a notice belongs to, where its DCE stands (robot, by hand, kept, set aside), which
ones to work first (ADR-064) and the name of its folder in « Tout télécharger ».
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Literal, get_args
from zoneinfo import ZoneInfo

from app.domain.pricing import fold

Trade = Literal["cleaning", "works", "others"]
TRADES: tuple[Trade, ...] = get_args(Trade)
State = Literal["manual", "robot", "done", "skipped"]
Rank = Literal["urgent", "asked", "proposed", "later", "late"]  # the first to work first
RANKS: tuple[Rank, ...] = get_args(Rank)

PARIS = ZoneInfo("Europe/Paris")
MAX_ATTEMPTS = 3  # evenings, when the platform does not answer
NIGHT_END = time(5, 0, tzinfo=UTC)
TOO_LATE = timedelta(days=3)  # before the deadline: nobody answers any more
_NO_DEADLINE = datetime.max.replace(tzinfo=UTC)
_CLEANING = ("909", "9061", "9069")
_WORKS = ("45",)
_CLEANING_WORDS = re.compile(r"nettoyage|proprete|entretien des locaux|vitrerie")
_BAD_CHARS = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')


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
