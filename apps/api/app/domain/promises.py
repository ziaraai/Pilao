"""The promises a company accepted once in its profile (US-1.8, ADR-099): a sentence of the
memoir that only repeats them is not to be validated again. Strict on purpose: another figure,
another unit or another subject, and the sentence is shown to the company as before."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.domain.memoir_checks import marker_key

_MEASURE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(%|[a-z]+)?")
_THOUSANDS = re.compile(r"(?<=\d)[ \u00a0\u202f](?=\d{3}\b)")
_COMMON = frozenset(
    ["delai", "temps", "niveau", "duree", "nombre", "notre", "votre", "toute", "toutes", "tous"]
)


def _measures(text: str) -> set[tuple[str, str]]:
    """« sous 24 heures » and « 24 h »: the same figure, in the same unit."""
    lowered = _THOUSANDS.sub("", text.lower())
    return {(number.replace(",", "."), unit[:1]) for number, unit in _MEASURE.findall(lowered)}


def _stems(text: str) -> list[str]:
    words = [w for w in marker_key(text).split() if len(w) > 4 and w not in _COMMON]
    return [w[: max(3, min(4, len(w) - 2))] for w in words if not w.isdigit()]


def _all_of(text: str) -> str:
    """A pattern met by a sentence that holds every word of ``text``, in any order."""
    return "".join(rf"(?=.*\b{re.escape(stem)})" for stem in _stems(text))


@dataclass(frozen=True)
class Promise:
    value: str
    about: str  # the pattern of what it is about, on lower-case text without accents

    @classmethod
    def of(cls, label: str, value: str) -> "Promise":
        """One the company wrote itself: every word of its label must be there."""
        return cls(value, _all_of(label) or r"(?!)")

    def kept_in(self, plain: str, figures: set[tuple[str, str]]) -> bool:
        if not re.search(self.about, plain):
            return False
        own = _measures(self.value)
        return own <= figures if own else bool(re.search(_all_of(self.value) or r"(?!)", plain))


def already_promised(sentence: str, promises: Iterable[Promise]) -> bool:
    plain, figures = marker_key(sentence), _measures(sentence)
    kept = [p for p in promises if p.kept_in(plain, figures)]
    return bool(kept) and figures <= {m for p in kept for m in _measures(p.value)}
