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


def measures(text: str) -> set[tuple[str, str]]:
    """« sous 24 heures » and « 24 h »: the same figure, in the same unit."""
    lowered = _THOUSANDS.sub("", text.lower())
    return {(number.replace(",", "."), unit[:1]) for number, unit in _MEASURE.findall(lowered)}


def _stems(text: str) -> list[str]:
    words = [w for w in marker_key(text).split() if len(w) > 4 and w not in _COMMON]
    return [w[: max(3, min(4, len(w) - 2))] for w in words if not w.isdigit()]


# the units, and the words every promise uses: they say nothing of what is promised
_PROMISING = frozenset(["heur", "minu", "jour", "sema", "mois", "enga", "gara", "assu"])


def _subject(text: str) -> set[str]:
    return {stem for stem in _stems(text) if stem not in _PROMISING}


def same_promise(one: str, other: str) -> bool:
    """The same figures about the same thing, in other words."""
    if not measures(one) or measures(one) != measures(other):
        return False
    a, b = _subject(one), _subject(other)
    return 2 * len(a & b) >= max(1, min(len(a), len(b)))


def _all_of(text: str) -> str:
    """A pattern met by a sentence that holds every word of ``text``, in any order."""
    return "".join(rf"(?=.*\b{re.escape(stem)})" for stem in _stems(text))


@dataclass(frozen=True)
class Promise:
    value: str
    about: str  # the pattern of what it is about, on lower-case text without accents
    sentence: bool = False  # ``value`` is a sentence of a memoir: its other wordings too

    @classmethod
    def of(cls, label: str, value: str) -> "Promise":
        """One the company wrote itself: every word of its label must be there."""
        return cls(value, _all_of(label) or r"(?!)")

    @classmethod
    def said(cls, sentence: str) -> "Promise":
        """One the memoir made and the company accepted, whatever its words in a chapter."""
        return cls(sentence, re.escape(marker_key(sentence)), sentence=True)

    def kept_in(self, plain: str, figures: set[tuple[str, str]]) -> bool:
        if self.sentence and same_promise(self.value, plain):
            return True
        if not re.search(self.about, plain):
            return False
        own = measures(self.value)
        return own <= figures if own else bool(re.search(_all_of(self.value) or r"(?!)", plain))


def already_promised(sentence: str, promises: Iterable[Promise]) -> bool:
    plain, figures = marker_key(sentence), measures(sentence)
    kept = [p for p in promises if p.kept_in(plain, figures)]
    return bool(kept) and figures <= {m for p in kept for m in measures(p.value)}
