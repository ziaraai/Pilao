"""What a DCE says, to check a chapter against (ADR-108): a figure or a name written in the
buyer's own pieces is not an invention.

A figure alone proves nothing, a DCE holds hundreds of them: « 36 mois » in the DCE makes
« 36 mois » known, never « 36 autolaveuses ». The number of people is the company's own: it is
never proven by the DCE."""

import re
import unicodedata
from functools import cached_property

NUMBER = re.compile(r"(?<![\w.,-])(\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)|\d+(?:[.,]\d+)?)(?!\d)")
WORD = re.compile(r"[^\W\d_][\w'’-]*")
ELISION = re.compile(r"^[a-zA-Z][’']")  # d'Ecolab, l'Oréal
# « 36 mois », « trente-six (36) mois », « 36 (trente-six) mois », « 36 nouvelles chambres »
_NEXT = re.compile(
    r"\)?\s*(?:\([^()\n]{1,40}\)\s*)?(%|€|[^\W\d_][\w'’-]*)(?:\s+([^\W\d_][\w'’-]*))?"
)
_BEFORE = re.compile(r"([^\W\d_][\w'’-]*|n°)\s*$")
_HEAD = re.compile(r"([^\n:;.]*):\s*$")  # « Nombre de chambres : 36 »
_MONTHS = [
    "janvier",
    "fevrier",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "aout",
    "septembre",
    "octobre",
    "novembre",
    "decembre",
]
_DATE = re.compile(r"(?<!\d)(\d{1,2})[/.](\d{1,2})[/.](\d{4}|\d{2})(?!\d)")
_WRITTEN = re.compile(r"(?<!\d)(\d{1,2})(?:er)?\s+([^\W\d_]{3,9})(?:\s+(\d{4}))?(?!\d)")
_YEAR = re.compile(r"(?:19|20)\d\d")
_SAME = {
    "j": "jour",
    "h": "heur",
    "min": "minu",
    "mn": "minu",
    "ans": "an",
    "anne": "an",
    "sem": "sema",
    "eur": "euro",
    "€": "euro",
}
_NOTHING = frozenset(
    [
        "a",
        "au",
        "aux",
        "avec",
        "ce",
        "ces",
        "dans",
        "de",
        "des",
        "du",
        "en",
        "et",
        "la",
        "le",
        "les",
        "ou",
        "par",
        "pour",
        "sur",
        "un",
        "une",
    ]
)
# « lot 15 », « article 7.3 »: the word before says what the figure is
_LABELS = frozenset(
    [
        "annexe",
        "article",
        "batiment",
        "bloc",
        "chapitre",
        "etage",
        "lot",
        "niveau",
        "numero",
        "page",
        "phase",
        "salle",
        "section",
        "secteur",
        "tranche",
        "zone",
        "n",
    ]
)
# agents, personnes, salariés, employés, collaborateurs, chefs, laveurs, effectif, encadrants,
# intervenants, équipes
_STAFF = frozenset(
    ["agen", "pers", "sala", "empl", "coll", "chef", "lave", "effe", "enca", "inte", "equi"]
)


def norm_number(raw: str) -> str:
    bare = re.sub(r"[ \u00a0\u202f]", "", raw).replace(",", ".")
    return bare.rstrip("0").rstrip(".") if "." in bare else bare


def _plain(word: str) -> str:
    text = unicodedata.normalize("NFKD", ELISION.sub("", word))
    return "".join(c for c in text if not unicodedata.combining(c)).lower().strip("°'’-")


def _stem(word: str) -> str:
    plain = _plain(word)
    return _SAME.get(plain[:4], plain[:4])


_DOTTED = re.compile(r"(?<![\w.])(?:[^\W\d_]\.){2,}[^\W\d_]?(?![^\W\d_])")
_PIECES = re.compile(r"[^\W\d_]{2,}")


def words_of(text: str) -> set[str]:
    return {ELISION.sub("", w).lower() for w in WORD.findall(text)}


def _all_words(text: str) -> set[str]:
    """And the words inside: « P.U.I. » says PUI, « SUD-OUEST » says Ouest, « 2WC » says WC."""
    dotted = {m.group().replace(".", "").lower() for m in _DOTTED.finditer(text)}
    return words_of(text) | dotted | {p.lower() for p in _PIECES.findall(text)}


def _measures(text: str, number: re.Match[str]) -> set[str]:
    """What the figure counts (the words after) or numbers (« lot », « article » before)."""
    found = set()
    after = _NEXT.match(text, number.end())
    if after and _plain(after[1]) not in _NOTHING:
        words = [after[1], *([after[2]] if after[2] and _plain(after[2]) not in _NOTHING else [])]
        found |= {f">{_stem(w)}" for w in words}
    before = _BEFORE.search(text, max(0, number.start() - 30), number.start())
    if before and _plain(before[1]) in _LABELS:
        found.add(f"<{_plain(before[1])}")
    return found


def measures_of(sentence: str, raw: str) -> set[str]:
    """What this figure counts in its sentence: « >mois » in « Sur 36 mois, la même équipe »."""
    found: set[str] = set()
    for m in NUMBER.finditer(sentence):
        if norm_number(m[1]) == norm_number(raw):
            found |= _measures(sentence, m)
    return found


def _dates(text: str) -> list[tuple[re.Match[str], tuple[int, int, int | None]]]:
    found: list[tuple[re.Match[str], tuple[int, int, int | None]]] = []
    for m in _DATE.finditer(text):
        year = int(m[3])
        found.append((m, (int(m[1]), int(m[2]), year + 2000 if year < 100 else year)))
    for m in _WRITTEN.finditer(text):
        if (month := _plain(m[2])) in _MONTHS:
            year_said = int(m[3]) if m[3] else None
            found.append((m, (int(m[1]), _MONTHS.index(month) + 1, year_said)))
    return found


class TenderWords:
    """The DCE's words, its dates, and each of its figures with what it counts."""

    def __init__(self, text: str) -> None:
        self._text = text

    @cached_property
    def words(self) -> set[str]:
        return _all_words(self._text)

    @cached_property
    def _figures(self) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for m in NUMBER.finditer(self._text):
            said = out.setdefault(norm_number(m[1]), set())
            said |= _measures(self._text, m)
            if head := _HEAD.search(self._text, max(0, m.start() - 60), m.start()):
                said |= {f">{_stem(w)}" for w in WORD.findall(head[1])}
        return out

    @cached_property
    def _known_dates(self) -> set[tuple[int, int, int | None]]:
        said = {d for _, d in _dates(self._text)}
        return said | {(day, month, None) for day, month, _ in said}

    def without_dates(self, sentence: str) -> str:
        """The sentence without the dates of the DCE, whichever way they are written."""
        for m, date in sorted(_dates(sentence), key=lambda d: -d[0].start()):
            if date in self._known_dates:
                sentence = f"{sentence[: m.start()]} … {sentence[m.end() :]}"
        return sentence

    def says(self, sentence: str, number: re.Match[str]) -> bool:
        figure = norm_number(number[1])
        if figure not in self._figures:
            return False
        if _YEAR.fullmatch(figure):
            return True
        said = _measures(sentence, number)
        if any(s[0] == ">" and s[1:] in _STAFF for s in said):
            return False
        return bool(said & self._figures[figure])
