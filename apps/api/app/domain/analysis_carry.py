"""A comment follows its point into the next analysis (ADR-074), without any AI here.

A new analysis reads everything again: its lines are written in other words and numbered
otherwise. The line a comment is about is found by what the analysis says itself, else by its
text; when no line is surely the one, none is taken: better a correction added than another line
of the buyer lost.
"""

import copy
import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.analysis_points import NO_VISIT, POINTS
from app.domain.dce import normalize

SURE = 0.9  # the same line, but for a word here and there
FULLER = 0.6  # every word of the commented line is there, among a few others
PLAUSIBLE = 0.2  # the line the analysis names must have something of the commented one
_PARIS = ZoneInfo("Europe/Paris")
_SMALL = frozenset(
    [
        "le",
        "la",
        "les",
        "un",
        "une",
        "de",
        "du",
        "des",
        "et",
        "ou",
        "en",
        "au",
        "aux",
        "par",
        "sur",
        "l",
        "d",
        "a",
    ]
)
# what does not make two readings different: where it is written, its number, how it is sorted
_ASIDE = frozenset(["source", "ref", "category", "compliance_kind", "severity"])


def _words(text: str) -> set[str]:
    """The words of a line, cut to their first letters (« nettoyage », « nettoyés »); « 8 h »,
    « 8h00 » and « 8 heures » are one."""
    plain = re.sub(r"\b(\d+) ?h(?:eures?)?(?: ?00)?\b", r"\1h", normalize(text))
    return {w[:5] for w in plain.split() if w not in _SMALL}


def likeness(a: str, b: str) -> float:
    """0: nothing in common; 1: the same words."""
    left, right = _words(a), _words(b)
    if not left or not right:
        return 0.0
    return 2 * len(left & right) / (len(left) + len(right))


def _score(text: str, commented: str) -> float:
    """How surely ``text`` is the commented line; 0 when it may be another one."""
    score = likeness(text, commented)
    fuller = score >= FULLER and _words(commented) <= _words(text)
    return score if score >= SURE or fuller else 0.0


def text_of(point: str, row: dict[str, Any]) -> str:
    return str(row.get("name" if point == "required_documents" else "text") or "")


def find(
    rows: list[dict[str, Any]],
    point: str,
    about: list[dict[str, Any]],
    others: list[dict[str, Any]],
    named: str | None = None,
) -> int | None:
    """The line of the new sheet that a comment is about.

    ``about``: the line as it was, and as it was corrected. ``others``: the other lines of the
    sheet it was written on (a line closer to one of them is that one, not ours). ``named``: the
    text of the line, as the new analysis says it; empty when it says there is none; None when
    it did not answer."""
    mine = [text_of(point, row) for row in about]
    if not mine:
        return None
    rivals = [text_of(point, row) for row in others]
    if named:
        for n, row in enumerate(rows):
            if normalize(text_of(point, row)) == normalize(named):
                close = max(likeness(text, named) for text in mine)
                if close >= PLAUSIBLE or not any(likeness(r, named) >= SURE for r in rivals):
                    return n
    best: tuple[float, int] | None = None
    for n, row in enumerate(rows):
        text = text_of(point, row)
        score = max(_score(text, m) for m in mine)
        if score == 0 or any(likeness(text, rival) > score for rival in rivals):
            continue
        if named == "" and score < 1:
            continue  # it says the line is not in its sheet: only the very same words belie it
        if best is None or score > best[0]:
            best = (score, n)
    return best[1] if best else None


def _plain(value: Any) -> Any:
    if isinstance(value, dict):
        short = {"title"} if "severity" in value else set()  # of a watch point: not of a lot
        return {k: _plain(v) for k, v in value.items() if k not in _ASIDE | short}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if not isinstance(value, str):
        return value
    try:
        at = datetime.fromisoformat(value)
    except ValueError:
        return normalize(value)
    return (at if at.tzinfo else at.replace(tzinfo=_PARIS)).timestamp()


def same(a: Any, b: Any) -> bool:
    """The two readings say the same thing, wherever they read it."""
    return bool(_plain(a) == _plain(b))


def says_nothing(point: str, value: Any) -> bool:
    if point == "site_visit":
        return same(value, NO_VISIT)
    return value in (None, [], {}) or same(value, None)


def sources_of(value: Any) -> list[dict[str, Any]]:
    """Every page a value cites."""
    if isinstance(value, list):
        return [s for v in value for s in sources_of(v)]
    if not isinstance(value, dict):
        return []
    if isinstance(value.get("file"), str):
        return [value]
    return [s for v in value.values() for s in sources_of(v)]


def recite(value: Any, where: dict[int, dict[str, Any] | None]) -> Any:
    """The value citing the pages of the DCE of today: ``where`` gives, for each source by its
    ``id()``, the same page now; None when that page is no longer in the DCE."""
    if isinstance(value, list):
        return [recite(v, where) for v in value]
    if not isinstance(value, dict):
        return value
    if isinstance(value.get("file"), str):
        return copy.deepcopy(where.get(id(value)))
    return {k: recite(v, where) for k, v in value.items()}


def unsourced(value: Any) -> Any:
    """The company's word: it cites no page."""
    if isinstance(value, list):
        return [unsourced(v) for v in value]
    if not isinstance(value, dict):
        return value
    return {k: None if k == "source" else unsourced(v) for k, v in value.items()}


def next_ref(rows: list[dict[str, Any]], taken: set[str]) -> str:
    """A number no requirement of the sheet has, nor one set aside that may come back."""
    numbers = [
        int(m.group(1))
        for ref in {str(r.get("ref")) for r in rows} | taken
        if (m := re.fullmatch(r"CCTP-(\d+)", ref))
    ]
    return f"CCTP-{max(numbers, default=0) + 1}"


def is_item(point: str, item: str | None) -> bool:
    """The comment is about one line of a list (or one the analysis forgot)."""
    return item is not None or point == "watch_points"


def key_of(point: str, row: dict[str, Any]) -> str:
    return str(row[POINTS[point].item_key or "text"])
