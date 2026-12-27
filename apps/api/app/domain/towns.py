"""The towns of France, their postal codes and their centre (marketplace, ADR-095): how far a
request is from a company, without asking any outside service.

``app/data/towns.csv``: names and postal codes of the « découpage administratif » (Etalab), the
centre of the outlines of Admin Express (IGN), both under the Licence Ouverte. The Paris, Lyon
and Marseille districts share their city's centre; a few towns overseas have none.
"""

import csv
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "towns.csv"
EARTH_KM = 6371.0
SHOWN = 8


@dataclass(frozen=True)
class Town:
    postal_code: str
    name: str
    lat: float | None
    lon: float | None


def _fold(name: str) -> str:
    """« ST ETIENNE », « saint-étienne » → « saint etienne »; the article is left out."""
    plain = unicodedata.normalize("NFKD", name)
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch)).casefold()
    words = re.sub(r"[^a-z0-9]+", " ", plain.replace("œ", "oe")).split()
    words = [{"st": "saint", "ste": "sainte"}.get(w, w) for w in words]
    if len(words) > 1 and words[0] in ("l", "le", "la", "les"):
        words = words[1:]
    return " ".join(words)


@lru_cache(maxsize=1)
def _all() -> tuple[tuple[Town, str], ...]:
    with DATA.open(encoding="utf-8", newline="") as source:
        return tuple(
            (
                Town(
                    row["postal_code"],
                    row["name"],
                    float(row["lat"]) if row["lat"] else None,
                    float(row["lon"]) if row["lon"] else None,
                ),
                _fold(row["name"]),
            )
            for row in csv.DictReader(source)
        )


@lru_cache(maxsize=1)
def _by_code() -> dict[str, list[tuple[Town, str]]]:
    out: dict[str, list[tuple[Town, str]]] = {}
    for town, folded in _all():
        out.setdefault(town.postal_code, []).append((town, folded))
    return out


def _code(postal_code: str | None) -> str:
    return re.sub(r"\s", "", postal_code or "")


def at(postal_code: str | None) -> list[Town]:
    return [town for town, _ in _by_code().get(_code(postal_code), [])]


def find(postal_code: str | None, name: str | None) -> Town | None:
    """The town of an address; without a name, the only one of its postal code."""
    there = _by_code().get(_code(postal_code), [])
    if not name or not name.strip():
        return there[0][0] if len(there) == 1 else None
    wanted = _fold(re.sub(r"\bcedex\b.*", "", name, flags=re.IGNORECASE))
    return next((town for town, folded in there if folded == wanted), None)


def search(typed: str, limit: int = SHOWN) -> list[Town]:
    """What is proposed while someone types a postal code or a name."""
    text = typed.strip()
    if re.fullmatch(r"[\d\s]+", text):
        code = _code(text)
        if len(code) < 2:
            return []
        return [town for town, _ in _all() if town.postal_code.startswith(code)][:limit]
    wanted = _fold(text)
    if len(wanted) < 2:
        return []
    found = [(town, folded) for town, folded in _all() if folded.startswith(wanted)]
    found.sort(key=lambda f: (f[1] != wanted, len(f[1]), f[0].postal_code))
    return [town for town, _ in found[:limit]]


def km_between(one: Town, other: Town) -> float | None:
    """As the crow flies, from centre to centre; None when one of them is not known."""
    if one.lat is None or one.lon is None or other.lat is None or other.lon is None:
        return None
    lat1, lat2 = radians(one.lat), radians(other.lat)
    a = sin((lat2 - lat1) / 2) ** 2 + (
        cos(lat1) * cos(lat2) * sin(radians(other.lon - one.lon) / 2) ** 2
    )
    return round(2 * EARTH_KM * asin(sqrt(a)), 1)
