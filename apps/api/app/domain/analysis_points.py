"""The points of a DCE analysis that a company can comment (ADR-068), without any AI.

A point is a rubric of the sheet (« Visite ») or one item of a list (one requirement, one
document, one watch point). It is read, replaced, set aside and put back here; the sheet given
is never touched, and what a change replaced is kept so that « Annuler » gives it back.
"""

import copy
import re
from dataclasses import dataclass
from typing import Any

from app.domain.dce import normalize
from app.domain.page_search import stems


class Moved(Exception):
    """The point changed again since: undoing would erase the later correction."""


@dataclass(frozen=True)
class Point:
    label: str
    fields: tuple[str, ...] = ()  # of ``key_info``; empty: a rubric of its own
    item_key: str | None = None  # the items of this list are commented one by one
    aside: bool = False  # « ne nous concerne pas » makes sense
    words: str = ""  # what a page about it says


POINTS: dict[str, Point] = {
    "title": Point("Objet", ("title",), words="objet consultation marché"),
    "buyer_name": Point("Acheteur", ("buyer_name",), words="acheteur pouvoir adjudicateur"),
    "procedure": Point("Procédure", ("procedure",), words="procédure adaptée appel offres"),
    "amount": Point(
        "Montant",
        ("estimated_amount_eur_ht", "framework_amounts"),
        words="montant estimé maximum minimum accord-cadre",
    ),
    "duration": Point("Durée", ("duration",), words="durée reconduction période mois"),
    "submission_deadline": Point(
        "Date limite", ("submission_deadline",), words="date limite remise réception offres heure"
    ),
    "submission_platform": Point(
        "Plateforme de dépôt",
        ("submission_platform",),
        words="plateforme dématérialisée profil acheteur dépôt",
    ),
    "lots": Point("Lots", ("lots",), words="lots allotissement désignation"),
    "questions_deadline": Point(
        "Questions", words="questions renseignements complémentaires date limite"
    ),
    "site_visit": Point("Visite", aside=True, words="visite sites obligatoire attestation"),
    "award_criteria": Point(
        "Critères de notation", words="critères jugement pondération notation valeur technique"
    ),
    "memoir_requirements": Point(
        "Mémoire attendu", words="mémoire technique cadre réponse pages plan"
    ),
    "required_documents": Point(
        "Pièces à fournir",
        item_key="name",
        aside=True,
        words="pièces candidature offre attestation justificatifs certificat",
    ),
    "requirements": Point("Exigence du CCTP", item_key="ref", aside=True),
    "watch_points": Point("Point de vigilance", item_key="text", aside=True),
}
ALL = "all"  # the whole analysis: it runs again with the comment
ALL_LABEL = "Toute l'analyse"
FORGOTTEN = "Point oublié"  # a watch point without its item: something the analysis missed
NO_VISIT: dict[str, Any] = {"mandatory": None, "dates": [], "details": None, "source": None}


def _place(data: dict[str, Any], point: str, item: str) -> int:
    key = POINTS[point].item_key
    for n, row in enumerate(data.get(point) or []):
        if key is not None and row.get(key) == item:
            return n
    raise KeyError(item)


def read(data: dict[str, Any], point: str, item: str | None) -> Any:
    """The point as the sheet says it; KeyError for an unknown point or an item gone since."""
    p = POINTS[point]
    if p.fields:
        info = data.get("key_info") or {}
        return info.get(p.fields[0]) if len(p.fields) == 1 else {f: info.get(f) for f in p.fields}
    if item is not None:
        return data[point][_place(data, point, item)]
    return None if point == "watch_points" else data.get(point)


def _put(data: dict[str, Any], point: str, value: Any) -> None:
    p = POINTS[point]
    if not p.fields:
        data[point] = value
        return
    info = data.setdefault("key_info", {})
    if len(p.fields) == 1:
        info[p.fields[0]] = value
    else:
        info.update({f: (value or {}).get(f) for f in p.fields})


def apply(
    data: dict[str, Any], point: str, item: str | None, value: Any
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The sheet with the point replaced (``None``: set aside), and what « Annuler » needs."""
    new = copy.deepcopy(data)
    value = copy.deepcopy(value)
    if item is None and point != "watch_points":
        if value is None and point == "site_visit":
            value = dict(NO_VISIT)  # the rubric stays: nothing to say about it
        before = read(data, point, None)
        _put(new, point, value)
        return new, {"before": copy.deepcopy(before), "after": value, "place": None}
    if item is None:  # something the analysis missed
        return add(data, point, value)
    rows = new.setdefault(point, [])
    place = _place(data, point, item)
    before = rows[place]
    if value is None:
        del rows[place]
    else:
        rows[place] = value
    return new, {"before": before, "after": copy.deepcopy(value), "place": place}


def add(data: dict[str, Any], point: str, value: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """The sheet with one more line in a list, and what « Annuler » needs."""
    new = copy.deepcopy(data)
    rows = new.setdefault(point, [])
    rows.append(copy.deepcopy(value))
    return new, {"before": None, "after": copy.deepcopy(value), "place": len(rows) - 1}


def undo(data: dict[str, Any], point: str, change: dict[str, Any]) -> dict[str, Any]:
    """The sheet as before the change; ``Moved`` when a later one touched the same point."""
    new = copy.deepcopy(data)
    before, after, place = copy.deepcopy(change["before"]), change["after"], change["place"]
    if place is None:
        if read(data, point, None) != after:
            raise Moved
        _put(new, point, before)
        return new
    rows = new.setdefault(point, [])
    if after is None:
        rows.insert(min(place, len(rows)), before)
        return new
    if after not in rows:
        raise Moved
    at = rows.index(after)
    if before is None:
        del rows[at]
    else:
        rows[at] = before
    return new


def wrap(point: str, item: str | None, value: Any) -> dict[str, Any]:
    """The value of one point as a whole (partial) sheet: the analysis schema checks it."""
    p = POINTS[point]
    if p.fields:
        return {"key_info": value if len(p.fields) > 1 else {p.fields[0]: value}}
    one = item is not None or point == "watch_points"
    return {point: [value] if one else value}


def unwrap(data: dict[str, Any], point: str, item: str | None) -> Any:
    """The checked value back from ``wrap``; None when nothing of it could be kept."""
    if item is None and point != "watch_points":
        return read(data, point, None)
    rows = data.get(point) or []
    return rows[0] if rows else None


def label_of(data: dict[str, Any], point: str, item: str | None) -> str:
    if point == ALL:
        return ALL_LABEL
    if item is None:
        return FORGOTTEN if point == "watch_points" else POINTS[point].label
    row = read(data, point, item)
    if point == "requirements":
        return numbered(str(row["ref"]), str(row["text"]))
    if point == "watch_points":
        return _cut(row.get("title") or row["text"])
    return _cut(str(row["name"]))


def numbered(ref: str, text: str) -> str:
    return _cut(f"{ref} · {text}")


def bare_label(label: str) -> str:
    """A requirement without its number: it changes at each analysis."""
    return re.sub(r"^CCTP-\d+ · ", "", label)


# ---------- an element named by words (the assistant) ---------------------------------------

_ITEMS = ("requirements", "required_documents", "watch_points")
# « (CCTP.pdf, page 2) », added to what the assistant reads
_CITED = re.compile(r"\s*\([^()]*(?:\.\w{2,5}|page \d+)\)\s*$")
_SEVERITY = re.compile(r"^\s*bloquant\s*:\s*", re.IGNORECASE)
_REF = re.compile(r"\bCCTP[-\s]?(\d+)\b", re.IGNORECASE)
_ENOUGH = 0.6  # of the words said
_KIND = frozenset(  # what the element is, not which one
    ["l", "certificat", "commentaire", "element", "exigence", "piece", "point", "vigilance"]
)


def _row_text(row: dict[str, Any]) -> str:
    return " ".join(str(row[k]) for k in ("title", "name", "text") if row.get(k))


def _held(wanted: list[str], text: str) -> float:
    """The share of these words that the text holds, a plural or an ending aside."""
    own = normalize(text).split()
    return sum(any(w.startswith(s) for w in own) for s in wanted) / len(wanted) if wanted else 0.0


def holds(words: str, text: str) -> bool:
    """These words speak of this text."""
    wanted = [w for w in stems(words) if w not in _KIND] if normalize(words) else []
    return _held(wanted, text) >= _ENOUGH


def named(
    data: dict[str, Any], words: str, point: str | None = None
) -> list[tuple[str, str | None]]:
    """The points of the sheet these words name: its own text when they repeat it, else the one
    that holds the most of them; several when nothing tells them apart, none on too few words."""
    clean = _SEVERITY.sub("", _CITED.sub("", words)).strip()
    wanted = [w for w in stems(clean) if w not in _KIND] if normalize(clean) else []
    if not wanted:
        return []
    keys = [k for k in _ITEMS if point in (None, k)]
    number = _REF.search(clean)
    if number and "requirements" in keys:
        ref = f"CCTP-{number[1]}"
        if any(r.get("ref") == ref for r in data.get("requirements") or []):
            return [("requirements", ref)]
    rows: list[tuple[str, str, str]] = []
    for key in keys:
        item_key = POINTS[key].item_key or ""
        rows += [(key, str(r.get(item_key)), _row_text(r)) for r in data.get(key) or []]
    said = normalize(clean)
    whole: list[tuple[str, str | None]] = [
        (key, item)
        for key, item, text in rows
        if normalize(text) in (said, normalize(item)) and said in (normalize(text), normalize(item))
    ]
    repeated = whole or [
        (key, item)
        for key, item, text in rows
        if len(normalize(text)) >= 12 and normalize(text) in said
    ]
    if len(repeated) == 1:
        return repeated
    rubric = next(
        (
            k
            for k, p in POINTS.items()
            if point in (None, k)
            and k not in ("requirements", "watch_points")
            and all(any(w.startswith(s) for w in normalize(p.label).split()) for s in wanted)
        ),
        None,
    )
    if rubric is not None:
        return [(rubric, None)]
    scored = [(_held(wanted, text), key, item) for key, item, text in rows]
    best = max((s for s, _, _ in scored), default=0.0)
    return [(key, item) for s, key, item in scored if s == best] if best >= _ENOUGH else []


def _cut(text: str, size: int = 120) -> str:
    return text if len(text) <= size else text[: size - 1].rstrip() + "…"


_COMMON = frozenset(
    [
        "avec",
        "dans",
        "pour",
        "sans",
        "sous",
        "elle",
        "elles",
        "nous",
        "vous",
        "leur",
        "leurs",
        "notre",
        "votre",
        "cette",
        "cela",
        "mais",
        "donc",
        "tout",
        "tous",
        "toute",
        "toutes",
        "plus",
        "moins",
        "aussi",
        "concerne",
        "concernent",
        "seulement",
        "etre",
        "sont",
        "faut",
        "document",
        "documents",
        "marche",
        "marches",
        "point",
    ]
)


def words_of(point: str, comment: str, value: Any) -> set[str]:
    """The words that a page about this point holds: its rubric's, the comment's, its own."""
    own = ""
    if isinstance(value, dict):
        own = " ".join(str(v) for k, v in value.items() if isinstance(v, str) and k != "phase")
    text = normalize(f"{POINTS[point].words} {comment} {own}")
    return {w for w in re.findall(r"[a-z0-9]{4,}", text) if w not in _COMMON}
