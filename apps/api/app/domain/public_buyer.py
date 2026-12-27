"""The names of public buyers, as notices write them and as the registry does (ADR-096).

Strict on purpose: a wrong buyer would show another town's contracts. On one hundred real
notices, the rules recognised the right body or none (docs/07 §4)."""

import html
import re
from collections.abc import Iterable

from app.domain.tender_filter import plain

_TOWN = re.compile(r"^(?:la )?(?:ville|commune|mairie)(?: de| du| des| d)? ")
_SMALL = frozenset(["de", "du", "des", "la", "le", "les", "l", "d", "et", "en", "a", "au", "aux"])
TOWN_NATURE = "7210"  # the registry's code of a town


def _plain_name(name: str) -> str:
    text = plain(html.unescape(name)).replace("œ", "oe")
    text = re.split(r" - | – |\(|/", text)[0]
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    text = re.sub(r"\bst\b", "saint", text)
    text = re.sub(r"\bste\b", "sainte", text)
    text = re.sub(r"^sdis\b", "service departemental d incendie et de secours", text)
    text = re.sub(r"^conseil (?:departemental|general)\b", "departement", text)
    return re.sub(r"^ca\b|\bcommunaute d agglomeration\b", "communaute agglomeration", text)


def _town(text: str) -> str | None:
    found = _TOWN.match(f"{text} ")
    return text[found.end() :].strip() or None if found else None


def _body(name: str) -> tuple[bool, frozenset[str]]:
    text = _plain_name(name)
    town = _town(text)
    return town is not None, frozenset((town or text).split()) - _SMALL


def spoken(name: str) -> str:
    """What to ask the registry: « Mairie de Wingles » is « commune de wingles » there."""
    text = _plain_name(name)
    town = _town(text)
    return f"commune de {town}" if town else text


def same_body(a: str, b: str) -> bool:
    first, second = _body(a), _body(b)
    return bool(first[1]) and first == second


def is_the_body(name: str, registered: Iterable[str], nature: str) -> bool:
    """Whether a line of the registry is the body a notice names."""
    town, words = _body(name)
    if not words or not any(_body(r)[1] == words for r in registered):
        return False
    if town:
        return nature == TOWN_NATURE
    if nature.startswith("7"):  # public law
        return True
    # a public housing company, a health insurance fund…: never on one word, never a club
    return nature[:1] in ("4", "5", "6", "8") and len(words) > 1
