"""The lots of a market and the ones the company answers (ADR-107): no opinion is given on a
market of several lots before the company says which are its own."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.domain.dce import normalize

ALL = "Tous les lots"
_NUMBER = r"\d+[a-z]?\b"
_LIST = rf"{_NUMBER}(?:\s+(?:(?:et|ou)\s+)?(?:no?\s*|lots?\s+)?{_NUMBER})*"
_NAMED = re.compile(rf"\blots?\s*(?:no?\s*|numeros?\s+)?({_LIST})")
_SPAN = re.compile(r"\blots\s+(?:no?\s*)?(\d{1,3})\s+(?:a|au)\s+(?:no?\s*)?(\d{1,3})\b")
_ANSWERS = re.compile(r"\brepon\w+\b[a-z ]{0,30}?\b(?:au|aux|le|les)\s+(lots?\b.*)")
_REFUSES = re.compile(r"\b(?:ne|n)\b[a-z ]{0,20}\brepon\w+|\brepon\w+\s+(?:pas|jamais|ni)\b")


@dataclass(frozen=True)
class Lot:
    number: str | None
    title: str
    amount_cents: int | None

    @property
    def label(self) -> str:
        return f"Lot {self.number} : {self.title}" if self.number else self.title


def _bare(number: object) -> str | None:
    """« 01 » and « 1 » are one number."""
    text = normalize(str(number)) if number is not None else ""
    return (re.sub(r"^0+(?=\d)", "", text) or None) if text else None


def lots_of(data: dict[str, Any] | None) -> list[Lot]:
    found = ((data or {}).get("key_info") or {}).get("lots") or []
    lots = []
    for lot in found:
        if not isinstance(lot, dict) or not lot.get("title"):
            continue
        amount = lot.get("estimated_amount_eur_ht")
        cents = round(amount * 100) if isinstance(amount, int | float) and amount else None
        number = _bare(lot.get("number"))
        lots.append(Lot(number.upper() if number else None, str(lot["title"]).strip(), cents))
    return lots


def written(lots: Sequence[Lot], every: Sequence[Lot] | None = None) -> str:
    """How the choice is kept with the dossier (``bids.lot_label``)."""
    if every is not None and len(lots) == len(every):
        return ALL
    return " ; ".join(lot.label for lot in lots)


def _every(span: re.Match[str]) -> str:
    """« lots 1 à 4 » names four of them."""
    return "lots " + " ".join(str(n) for n in range(int(span[1]), int(span[2]) + 1))


def _numbers(text: str) -> set[str]:
    """The numbers after « lot » in a normalised text."""
    text = _SPAN.sub(_every, text)
    found: set[str] = set()
    for match in _NAMED.finditer(text):
        found |= {str(_bare(n)) for n in re.findall(_NUMBER, match[1])}
    return found


def _titled(lots: Sequence[Lot], text: str) -> list[Lot]:
    return [lot for lot in lots if normalize(lot.title) and normalize(lot.title) in text]


def chosen(lots: Sequence[Lot], label: str | None) -> list[Lot] | None:
    """The lots a label means, in the order of the market; [] when it names none of them, None
    when nothing was said."""
    if not (label or "").strip():
        return None
    text = normalize(label or "")
    if text == normalize(ALL):
        return list(lots)
    exact = {normalize(part) for part in (label or "").split(";")}
    if same := [lot for lot in lots if normalize(lot.label) in exact]:
        return same
    lead = re.match(_NUMBER, text)
    numbers = _numbers(text) or ({str(_bare(lead[0]))} if lead else set())
    if numbers:
        return [lot for lot in lots if lot.number and lot.number.lower() in numbers]
    return _titled(lots, text)


def said_in(lots: Sequence[Lot], comment: str) -> list[Lot] | None:
    """« Nous répondons seulement au lot 15 »: the lots a comment chooses, None when it does not
    choose."""
    text = normalize(comment)
    found = _ANSWERS.search(text)
    if found is None or _REFUSES.search(text):
        return None
    numbers = _numbers(found[1])
    picked = [lot for lot in lots if lot.number and lot.number.lower() in numbers]
    return picked or _titled(lots, found[1]) or None


def only_for_others(lots: Sequence[Lot], own: Sequence[Lot], text: str) -> bool:
    """True when the text names lots of this market and none of the company's."""
    if not own or len(own) == len(lots):
        return False
    known = {lot.number.lower() for lot in lots if lot.number}
    mine = {lot.number.lower() for lot in own if lot.number}
    named = _numbers(normalize(text))
    return bool(named) and named <= known and not named & mine


def names_only_others(label: str | None, name: str) -> bool:
    """« CCTP LOT 3.pdf » for a company that answers the lot 15; False on any doubt."""
    mine, named = _numbers(normalize(label or "")), _numbers(normalize(name))
    return bool(mine and named) and not mine & named
