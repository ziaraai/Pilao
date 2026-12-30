"""The zones of a site in time and in surface: what Pilao counts, never the AI (ADR-108)."""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from app.domain.crm_schedule import french_holidays

TITLE = "### Planning par zone"
HEAD = ("Zone", "Début", "Fin", "Jours ouvrés", "Surface")
_COMMITMENTS = re.compile(r"^### +Nos engagements\b", re.MULTILINE | re.IGNORECASE)
_OWN = re.compile(rf"^{re.escape(TITLE)}\n.*?(?=^#{{1,3}} |\Z)", re.MULTILINE | re.DOTALL)


def day(iso: object) -> date | None:
    try:
        return date.fromisoformat(str(iso)[:10]) if iso else None
    except ValueError:
        return None


def square_metres(surface: float) -> str:
    text = f"{surface:,.2f}".rstrip("0").rstrip(".")
    return text.replace(",", " ").replace(".", ",") + " m²"


def working_days(start: date, end: date) -> int:
    """From Monday to Friday, public holidays left out, both days counted."""
    days = (start + timedelta(days=n) for n in range((end - start).days + 1))
    return sum(d.weekday() < 5 and d not in french_holidays(d.year) for d in days)


@dataclass(frozen=True)
class Planned:
    name: str
    start: date
    end: date
    surface: float | None = None


def dated(zones: Iterable[Mapping[str, Any]]) -> list[Planned]:
    """The zones whose two days are written, in the order of the works."""
    found = []
    for zone in zones:
        start, end = day(zone.get("start")), day(zone.get("end"))
        if start and end and start <= end:
            found.append(Planned(str(zone.get("name")), start, end, zone.get("surface_m2")))
    return sorted(found, key=lambda z: (z.start, z.end))


def zone_figures(zones: Sequence[Mapping[str, Any]]) -> str:
    """The sums an AI gets wrong: the total of the surfaces, the working days of each zone and
    what they make a day."""
    if not zones:
        return ""
    known = [z["surface_m2"] for z in zones if z.get("surface_m2")]
    lines = []
    if known:
        count = f"{len(known)} zone{'s' if len(known) > 1 else ''}"
        lines.append(f"Total des surfaces des zones : {square_metres(sum(known))} ({count})")
        missing = [str(z.get("name")) for z in zones if not z.get("surface_m2")]
        if missing:
            lines.append(f"Sans surface écrite : {', '.join(missing)}")
    for zone in dated(zones):
        days = working_days(zone.start, zone.end)
        rhythm = (
            f", soit {square_metres(round(zone.surface / days))} par jour"
            if days and zone.surface
            else ""
        )
        lines.append(f"{zone.name} : {days} jours ouvrés{rhythm}")
    return "\n".join(lines)


def _cell(text: str) -> str:
    return " ".join(text.replace("|", "/").split())


def _table(zones: Sequence[Mapping[str, Any]]) -> str:
    rows = [
        (
            _cell(z.name),
            f"{z.start:%d/%m/%Y}",
            f"{z.end:%d/%m/%Y}",
            str(working_days(z.start, z.end)),
            square_metres(z.surface) if z.surface else "non précisée",
        )
        for z in dated(zones)
    ]
    if len(rows) < 2:
        return ""
    lines = [TITLE, "", "| " + " | ".join(HEAD) + " |", "|" + "---|" * len(HEAD)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    undated = [
        f"- {_cell(str(z.get('name')))} : {_cell(str(z['when']))}"
        for z in zones
        if z.get("when") and not (day(z.get("start")) and day(z.get("end")))
    ]
    return "\n".join(lines + (["", *undated] if undated else []))


def with_planning(markdown: str, zones: Sequence[Mapping[str, Any]]) -> str:
    """The chapter with the table of its dated zones, once, before « Nos engagements »."""
    table = _table(zones)
    if not table:
        return markdown
    body = _OWN.sub("", markdown).rstrip()
    end = _COMMITMENTS.search(body)
    if end is None:
        return f"{body}\n\n{table}"
    return f"{body[: end.start()].rstrip()}\n\n{table}\n\n{body[end.start() :]}"


def _written_day(text: str) -> date | None:
    try:
        return datetime.strptime(text.strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def planned_zones(head: Sequence[str], rows: Sequence[Sequence[str]]) -> list[Planned] | None:
    """The table read back from the text, where the company may have corrected it; None when it
    is another table, or when a day can no longer be read."""
    if tuple(h.strip() for h in head[:3]) != HEAD[:3]:
        return None
    found = []
    for row in rows:
        start, end = (_written_day(cell) for cell in (*row[1:3], "", "")[:2])
        if start is None or end is None or start > end:
            return None
        found.append(Planned(row[0].strip(), start, end))
    return found or None
