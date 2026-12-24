"""Estimated hours (ADR-062): surfaces of the DCE ÷ the company's cadences = hours of a line.

The AI lists the zones (a room or a group of rooms, for one work at one frequency); the server
keeps what the cited page has, then computes. A line gets a proposal only when all its zones
have a surface, a cadence and, where it matters, a number of passes: a partial sum would make a
price too low. The cadences come from the company only: none is ever suggested.
"""

import re
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from app.domain.pricing import PriceLine, fold, line_key

MAX_ZONES = 400
MAX_PASSES = Decimal(3660)  # ten a day, every day
MAX_AREA = Decimal(10_000_000)
MAX_HOURS = Decimal(10_000)
_WEEKS = Decimal(52)
_PER_YEAR = {"month": 12, "quarter": 4, "half": 2, "year": 1, "once": 1}


class ZoneIn(BaseModel):
    """One zone as the model reads it (prompt ``lecture_surfaces``)."""

    site: str = Field(default="", max_length=1000)
    room: str = Field(default="", max_length=1000)
    kind: str = Field(default="", max_length=1000)
    surface: str | None = Field(default=None, max_length=100)  # as written: « 1 250,50 »
    frequency: str = Field(default="", max_length=1000)  # as written
    times: float | None = None
    per: str | None = Field(default=None, max_length=50)
    weeks: float | None = None  # weeks a year, only when written
    line: str | None = Field(default=None, max_length=50)
    file: str = Field(default="", max_length=1000)
    page: int = 0


class SurfaceReadOut(BaseModel):
    zones: list[ZoneIn] = Field(default_factory=list)


@dataclass(frozen=True)
class Zone:
    id: str
    site: str
    room: str
    kind: str
    area: Decimal | None
    frequency: str
    passes: Decimal | None  # a year
    line: str | None  # the reference of its price line (``line_refs``)
    file: str | None  # None: added by hand
    page: int | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "site": self.site,
            "room": self.room,
            "kind": self.kind,
            "area": None if self.area is None else plain(self.area),
            "frequency": self.frequency,
            "passes": None if self.passes is None else plain(self.passes),
            "line": self.line,
            "file": self.file,
            "page": self.page,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Zone":
        area, passes = d.get("area"), d.get("passes")
        return cls(
            id=d["id"],
            site=d.get("site") or "",
            room=d.get("room") or "",
            kind=d.get("kind") or "",
            area=None if area is None else Decimal(area),
            frequency=d.get("frequency") or "",
            passes=None if passes is None else Decimal(passes),
            line=d.get("line"),
            file=d.get("file"),
            page=d.get("page"),
        )


def plain(value: Decimal) -> str:
    """« 900 », « 80.5 »: never « 9E+2 »."""
    return format(value.normalize(), "f")


def fr(value: Decimal, digits: str = "0.01") -> str:
    """« 1 250,5 » for the screen."""
    text = format(value.quantize(Decimal(digits), rounding=ROUND_HALF_UP), ",f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(",", " ").replace(".", ",")


def clean(text: str, size: int) -> str:
    return re.sub(r"\s+", " ", text).strip()[:size]


def same(text: str) -> str:
    """What two spellings of a name share: no accent, no case, single spaces."""
    return re.sub(r"\s+", " ", fold(text)).strip()


class Named(Protocol):
    """A price line, as read or as shown."""

    @property
    def id(self) -> str: ...
    @property
    def section(self) -> str: ...
    @property
    def label(self) -> str: ...


def line_refs(lines: Sequence[Named]) -> dict[str, str]:
    """Line id → its reference, the same in the twin files of a dossier (BPU and DQE): its
    rubrique and label, and « #2 », « #3 » for the repeats inside one file."""
    seen: Counter[str] = Counter()
    refs: dict[str, str] = {}
    for ln in lines:
        key = line_key(ln.section, ln.label)
        seen[key] += 1
        refs[ln.id] = key if seen[key] == 1 else f"{key}#{seen[key]}"
    return refs


def passes_per_year(times: float | None, per: str | None, weeks: float | None) -> Decimal | None:
    """« 5 fois par semaine » → 260. None when a number or the period is not written."""
    if times is None or times <= 0:
        return None
    count = Decimal(str(times))
    if per == "week":
        year = _WEEKS if weeks is None else Decimal(str(weeks))
        if not 0 < year <= _WEEKS:
            return None
        passes = count * year
    elif per in _PER_YEAR:
        passes = count * _PER_YEAR[per]
    else:
        return None
    passes = passes.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return passes.normalize() + 0 if 0 < passes <= MAX_PASSES else None


# ---------- the pages sent to the model -----------------------------------------------------

_HAS_SURFACE = re.compile(r"(?<![a-z])m\s?2(?![0-9])|\bsurfaces?\b|\bsuperficies?\b")
_HAS_FREQUENCY = re.compile(
    r"\bfois\b|\bpassages?\b|quotidien|journalier|hebdomadaire|mensuel|trimestriel|semestriel"
    r"|annuel|\btous les\b|\bpar (jour|semaine|mois|trimestre|semestre|an)\b"
)


def useful_pages(
    pages: list[tuple[str, int, str]], budget: int
) -> tuple[dict[tuple[str, int], str], bool]:
    """(file, page, text) in the reading order → the pages to send, in the same order: those
    with a surface, the page after each (a table goes on), those with a frequency, up to
    ``budget`` characters in this priority. The flag says some were left out. Nothing at all
    when no surface is written."""
    ranks: dict[int, int] = {}
    for i, (path, _, text) in enumerate(pages):
        words = fold(text)
        if _HAS_SURFACE.search(words):
            ranks[i] = 0
            if i + 1 < len(pages) and pages[i + 1][0] == path:
                ranks.setdefault(i + 1, 1)
        elif _HAS_FREQUENCY.search(words):
            ranks.setdefault(i, 2)
    if 0 not in ranks.values():
        return {}, False
    kept: set[int] = set()
    size, cut = 0, False
    for i in sorted(ranks, key=lambda i: (ranks[i], i)):
        path, _, text = pages[i]
        if not text.strip():
            continue
        block = len(text) + len(path) + 12
        if size + block > budget:
            cut = True
            continue  # a shorter page further on may still fit
        size += block
        kept.add(i)
    return {(pages[i][0], pages[i][1]): pages[i][2] for i in sorted(kept)}, cut


# ---------- what the model read, checked ----------------------------------------------------

_GROUPED = re.compile(r"\d{1,3}(?:[ \u00a0\u202f|.]{1,4}\d{3}){1,3}(?:,\d+)?")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_TOTAL = re.compile(r"^\W*(sous\W*totaux|sous\W*total|s\W*total|totaux|total|cumul)\b")
_WORD = re.compile(r"[a-z0-9]{3,}")


def _numbers(text: str) -> set[Decimal]:
    """Every number a page may hold: « 12 450 » is 12, 450 and 12 450 (one cell or two)."""
    found = {Decimal(n.replace(",", ".")) for n in _NUMBER.findall(text)}
    for start in (m.start() for m in re.finditer(r"(?<!\d)\d", text)):
        match = _GROUPED.match(text, start)
        while match:
            digits, _, decimals = match.group().partition(",")
            whole = re.sub(r"\D", "", digits)
            found.add(Decimal(f"{whole}.{decimals or 0}"))
            found.add(Decimal(whole))
            shorter = re.sub(r"[ \u00a0\u202f|.]+\d{3}(?:,\d+)?$", "", match.group())
            match = _GROUPED.fullmatch(text[start : start + len(shorter)])
    return found


def _surface(text: str | None) -> Decimal | None:
    """« 1 250,50 m² » → 1250.50."""
    if not text:
        return None
    bare = re.sub(r"(?i)m\s*(2|²)|[\s\u00a0\u202f]", "", text)
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", bare):  # « 1.250,50 »
        bare = bare.replace(".", "")
    match = _NUMBER.fullmatch(bare)
    if match is None:
        return None
    value = Decimal(bare.replace(",", "."))
    return value if Decimal("0.01") <= value <= MAX_AREA else None


def _on_page(room: str, page_words: set[str]) -> bool:
    words = set(_WORD.findall(fold(room)))
    if not words:
        return True  # « WC », « S1 »: too short to look for, its surface was checked
    return len(words & page_words) >= max(1, round(0.7 * len(words)))


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def check_zones(
    proposed: list[ZoneIn], pages: dict[tuple[str, int], str], refs: dict[str, str]
) -> tuple[list[Zone], list[str]]:
    """The zones the cited pages confirm. ``refs``: the short id given to the model (« L3 »)
    → the reference of the price line."""
    words = {k: set(_WORD.findall(fold(text))) for k, text in pages.items()}
    numbers = {k: _numbers(text) for k, text in pages.items()}
    zones: list[Zone] = []
    seen: dict[tuple[Any, ...], str] = {}  # the same zone → the first file that has it
    lost = twice = blank = 0
    for item in proposed:
        room, site = clean(item.room, 200), clean(item.site, 200)
        if _TOTAL.match(fold(room)):
            continue
        source = (item.file, item.page)
        area = _surface(item.surface)
        written = bool(item.surface and item.surface.strip())
        if (
            source not in pages
            or not room
            or not _on_page(room, words[source])
            or (written and (area is None or area not in numbers[source]))
        ):
            lost += 1
            continue
        frequency, kind = clean(item.frequency, 200), clean(item.kind, 80)
        passes = passes_per_year(item.times, (item.per or "").strip().lower(), item.weeks)
        key = (same(site), same(room), same(kind), area, same(frequency), passes)
        if seen.setdefault(key, item.file) != item.file:
            twice += 1
            continue
        if area is None:
            blank += 1
        zones.append(
            Zone(
                id=uuid.uuid4().hex[:12],
                site=site,
                room=room,
                kind=kind,
                area=None if area is None else area.quantize(Decimal("0.01"), ROUND_HALF_UP),
                frequency=frequency,
                passes=passes,
                line=refs.get((item.line or "").strip()),
                file=item.file,
                page=item.page,
            )
        )
    warnings = []
    if lost:
        warnings.append(
            _count(lost, "zone proposée", "zones proposées")
            + " par la lecture n'"
            + ("a" if lost == 1 else "ont")
            + " pas été retrouvée"
            + ("" if lost == 1 else "s")
            + " dans le DCE : vérifiez qu'aucune ne manque."
        )
    if twice:
        warnings.append(
            _count(twice, "zone écrite", "zones écrites")
            + " dans deux documents : "
            + ("comptée" if twice == 1 else "comptées")
            + " une seule fois."
        )
    if len(zones) > MAX_ZONES:
        zones = zones[:MAX_ZONES]
        warnings.append(
            f"Plus de {MAX_ZONES} zones : les suivantes ne sont pas dans le tableau, ajoutez "
            "leurs heures à la main."
        )
    elif blank:
        warnings.append(
            _count(blank, "zone", "zones")
            + " sans surface écrite : "
            + ("saisissez-la" if blank == 1 else "saisissez-les")
            + " dans le tableau."
        )
    return zones, warnings


# ---------- the hours of a line -------------------------------------------------------------


@dataclass(frozen=True)
class Estimate:
    hours: str | None  # for one unit of the line, « 2.5 »
    basis: str  # « par jour », « par mois »…
    detail: list[str] = field(default_factory=list)  # the calculation, a zone a line
    missing: list[str] = field(default_factory=list)  # what prevents a proposal


@dataclass(frozen=True)
class _Unit:
    per: Literal["pass", "period", "unknown"]
    parts: int  # periods in a year
    text: str
    area: bool


_AREA = re.compile(r"^m\s*2\b|^m(?:etres?|\.)?\s*carres?\b")
_PASS = re.compile(r"\b(jours?|journees?|j|nuits?|passages?|interventions?|visites?|vacations?)\b")
_PERIODS = (
    (re.compile(r"\b(semaines?|hebdo\w*)\b"), 52, "par semaine"),
    (re.compile(r"\b(mois|mensuel\w*)\b"), 12, "par mois"),
    (re.compile(r"\btrimestr\w*\b"), 4, "par trimestre"),
    (re.compile(r"\bsemestr\w*\b"), 2, "par semestre"),
    (re.compile(r"\b(ans?|annees?|annuel\w*)\b"), 1, "par an"),
)
_LUMP = re.compile(r"\b(forfait\w*|ff|fft|ft|ens|ensemble|global\w*)\b")


def _unit(unit: str, quantity: Decimal | None) -> _Unit:
    """What one unit of the line covers: a pass, a part of the year, or nobody knows."""
    text = same(unit)
    area = bool(_AREA.match(text))
    prefix = "par m² et " if area else ""
    match = _PASS.search(text)
    if match:
        word = {"j": "jour", "journee": "jour"}.get(match.group(1).rstrip("s"))
        word = word or match.group(1).rstrip("s")
        return _Unit("pass", 1, f"{prefix}par {word}", area)
    for pattern, parts, label in _PERIODS:
        if pattern.search(text):
            return _Unit("period", parts, prefix + label, area)
    if area:
        return _Unit("pass", 1, "par m² et par passage", True)
    if _LUMP.search(text):
        if quantity is None or quantity == 1:
            return _Unit("period", 1, "par an", False)
        if quantity == 12:
            return _Unit("period", 12, "par mois", False)
    return _Unit("unknown", 1, "", False)


def _round(hours: Decimal, area: bool) -> Decimal:
    digits = "0.0001" if area or hours < Decimal("0.05") else "0.01"
    return hours.quantize(Decimal(digits), rounding=ROUND_HALF_UP)


def _pass_factors(zones: list[Zone]) -> list[tuple[Decimal, Decimal]] | None:
    """For a line priced by the pass: each zone's passes over those of the most frequent one
    (a monthly work on a daily line counts 12/260). None when they cannot be compared."""
    known = [z.passes for z in zones if z.passes is not None]
    if len(known) == len(zones):
        top = max(known)
        return [(p, top) for p in known]
    words = {same(z.frequency) for z in zones}
    if len(zones) == 1 or (not known and len(words) == 1 and "" not in words):
        return [(Decimal(1), Decimal(1))] * len(zones)
    return None


def estimate(line: PriceLine, zones: list[Zone], cadences: dict[str, Decimal]) -> Estimate | None:
    """The hours of one unit of ``line``. ``cadences``: ``same(name)`` → m² per hour. None:
    nothing to say (no zone, or a price per hour)."""
    if line.hourly or not zones:
        return None
    unit = _unit(line.unit, line.quantity)
    factors = _pass_factors(zones)
    missing: list[str] = []
    for z in zones:
        if z.area is None:
            missing.append(f"surface « {z.room} » à saisir")
        if not z.kind:
            missing.append(f"type de local « {z.room} » à choisir")
        elif same(z.kind) not in cadences:
            missing.append(f"cadence « {z.kind} » à saisir")
        if z.passes is None and (unit.per == "period" or (unit.per == "pass" and not factors)):
            missing.append(f"nombre de passages « {z.room} » à saisir")
    if missing:
        return Estimate(None, unit.text, [], list(dict.fromkeys(missing)))
    per_pass: list[Decimal] = []
    detail: list[str] = []
    for z in zones:
        cadence = cadences[same(z.kind)]
        assert z.area is not None
        hours = z.area / cadence
        per_pass.append(hours)
        detail.append(
            f"{z.room} : {fr(z.area)} m² ÷ {fr(cadence)} m²/h = {fr(_round(hours, False), '0.0001')} h"
        )
    a_pass = (
        sum((h * p / top for h, (p, top) in zip(per_pass, factors, strict=True)), Decimal(0))
        if factors
        else None
    )
    a_year = (
        sum((h * z.passes for h, z in zip(per_pass, zones, strict=True) if z.passes), Decimal(0))
        if all(z.passes is not None for z in zones)
        else None
    )
    if unit.per == "unknown":
        both = [
            f"{fr(_round(value, False), '0.0001')} h {label}"
            for value, label in ((a_pass, "par passage"), (a_year, "par an"))
            if value is not None
        ]
        said = f"unité « {line.unit.strip()} » non reconnue" if line.unit.strip() else "sans unité"
        figures = f" ({', '.join(both)})" if both else ""
        return Estimate(None, "", detail, [f"{said}{figures} : saisissez vos heures"])
    if unit.per == "pass":
        assert a_pass is not None and factors is not None
        total = a_pass
        detail = [
            text if p == top else f"{text} × {fr(p)}/{fr(top)} passages"
            for text, (p, top) in zip(detail, factors, strict=True)
        ]
    else:
        assert a_year is not None
        total = a_year / unit.parts
        over = "" if unit.parts == 1 else f" ÷ {unit.parts}"
        detail = [
            f"{text} × {fr(z.passes)} {'passages' if z.passes > 1 else 'passage'} par an{over}"
            for text, z in zip(detail, zones, strict=True)
            if z.passes is not None
        ]
    if unit.area:
        surface = sum((z.area for z in zones if z.area is not None), Decimal(0))
        total = total / surface
        detail.append(f"Le tout ÷ {fr(surface)} m²")
    value = _round(total, unit.area)
    if not 0 < value <= MAX_HOURS:
        why = "trop petit pour une unité" if value <= 0 else "au-delà de 10 000 h"
        return Estimate(None, unit.text, detail, [f"résultat {why} : saisissez vos heures"])
    return Estimate(plain(value), unit.text, detail, [])


def year_hours(zones: list[Zone], cadences: dict[str, Decimal]) -> tuple[Decimal, int]:
    """The hours a year of the complete zones, and how many zones are not complete."""
    total, incomplete = Decimal(0), 0
    for z in zones:
        cadence = cadences.get(same(z.kind)) if z.kind else None
        if z.area is None or cadence is None or z.passes is None:
            incomplete += 1
        else:
            total += z.area / cadence * z.passes
    return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP).normalize() + 0, incomplete
