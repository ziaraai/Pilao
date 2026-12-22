"""« Tous les DCE » (administration, ADR-063): pure rules.

Which trade a notice belongs to, where its DCE stands (robot, by hand, kept, set aside) and the
name of its folder in « Tout télécharger ».
"""

import re
from datetime import UTC, datetime, time, timedelta
from typing import Literal, get_args
from zoneinfo import ZoneInfo

from app.domain.pricing import fold

Trade = Literal["cleaning", "works", "others"]
TRADES: tuple[Trade, ...] = get_args(Trade)
State = Literal["manual", "robot", "done", "skipped"]

PARIS = ZoneInfo("Europe/Paris")
MAX_ATTEMPTS = 3  # evenings, when the platform does not answer
NIGHT_END = time(5, 0, tzinfo=UTC)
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
