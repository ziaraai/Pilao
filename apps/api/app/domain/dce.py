"""DCE vocabulary and file typing (US-3.1 CA2). See docs/02-glossaire-metier.md.

Typing is deterministic: first the file name, then (delivery 2) the first page's text. The
user can always correct it; a model is only considered later for the remaining doubts.
"""

import re
import unicodedata
from dataclasses import dataclass

KINDS = ("rc", "ccap", "cctp", "ae", "bpu", "dpgf", "dqe", "annex", "other")
KIND_LABELS = {
    "rc": "Règlement de la consultation (RC)",
    "ccap": "Cahier des clauses administratives particulières (CCAP)",
    "cctp": "Cahier des clauses techniques particulières (CCTP)",
    "ae": "Acte d'engagement (AE)",
    "bpu": "Bordereau des prix unitaires ou mixtes (BPU, BPM)",
    "dpgf": "Décomposition du prix global et forfaitaire (DPGF)",
    "dqe": "Détail quantitatif estimatif (DQE)",
    "annex": "Annexe",
    "other": "Autre",
}
BID_STATUSES = ("to_review", "in_progress", "submitted", "won", "lost", "dropped")

# (kind, patterns) in priority order; patterns run on a normalized, accent-free name.
_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("rc", (r"\brc\b", r"reglement (de )?(la )?consultation")),
    ("ccap", (r"\bccap\b", r"clauses administratives particulieres")),
    ("cctp", (r"\bcctp\b", r"clauses techniques particulieres")),
    ("ae", (r"\bae\b", r"acte (d )?engagement", r"\battri ?1\b")),
    ("bpu", (r"\bbpu\b", r"\bbpm\b", r"bordereau (des )?prix")),  # BPM: prix mixtes
    ("dpgf", (r"\bdpgf\b", r"decomposition (du )?prix global")),
    ("dqe", (r"\bdqe\b", r"detail quantitatif")),
)
PRICE_KINDS = ("bpu", "dpgf", "dqe")  # priced in the « Prix » step (ADR-049), not analysed
_SHEETS = ("xlsx", "xlsm", "xls", "ods")
_IS_ANNEX = re.compile(r"\b(annexe?s?|anx ?\d*)\b")
_OF_PRICES = re.compile(r"\b(au|aux|du|des) (bpu|bpm|dpgf|dqe|bordereau)\b")


_AMENDS_NAME = re.compile(
    r"\b(additif|rectificati\w*|modificati\w*|report\w*|prorog\w*|erratum"
    r"|q ?r|questions? (et )?reponses?|reponses? aux questions)\b"  # the answers to the bidders
)
_AMENDS_TEXT = re.compile(
    r"\b(date limite|remise des (offres|plis)|reception des (offres|plis)|depot des (offres|plis))"
    r"\b.{0,120}\b(report\w*|repouss\w*|prolong\w*|prorog\w*|modifi\w*)\b"
    r"|\b(report|prorogation|prolongation|modification) (de|du) (la )?(date|delai)\b"
)
AMENDS_MAX = 20_000  # characters: a letter or a notice, never a whole CCTP


def amends(path: str, text: str) -> bool:
    """A piece that changes the others (postponement letter, corrective notice, « additif »,
    answers to the questions): it is read first, whatever the size of the DCE."""
    if len(text) > AMENDS_MAX:
        return False
    name = normalize(path.rsplit("/", 1)[-1])
    return bool(_AMENDS_NAME.search(name) or _AMENDS_TEXT.search(normalize(text)))


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


@dataclass(frozen=True)
class Typing:
    kind: str
    source: str  # "filename" | "content" | "none"


def _price_kind(name: str, extension: str) -> str | None:
    """A workbook, or an annex of the act, that says it holds the prices: « AE_Anx1_DPGF.xlsx »
    is the price file, not the act (ADR-098)."""
    if extension not in _SHEETS and (not _IS_ANNEX.search(name) or _OF_PRICES.search(name)):
        return None
    return next(
        (
            k
            for k, patterns in _RULES
            if k in PRICE_KINDS and any(re.search(p, name) for p in patterns)
        ),
        None,
    )


def kind_from_filename(path: str) -> Typing:
    stem, _, extension = path.rsplit("/", 1)[-1].rpartition(".")
    name = normalize(stem or extension)
    if prices := _price_kind(name, extension.lower()):
        return Typing(prices, "filename")
    if name.startswith("annexe"):  # "Annexe 2 au CCTP - liste des locaux" is an annex
        return Typing("annex", "filename")
    for kind, patterns in _RULES:
        if any(re.search(p, name) for p in patterns):
            return Typing(kind, "filename")
    if re.search(r"\bannexe?s?\b|\bplans?\b|cadre (de )?(reponse|memoire)", name):
        return Typing("annex", "filename")
    return Typing("other", "none")


# Titles printed on the first page of each piece (normalized, accent-free).
_CONTENT_RULES: tuple[tuple[str, str], ...] = (
    ("rc", r"reglement (de )?(la )?consultation"),
    ("ccap", r"cahier des clauses administratives particulieres"),
    ("cctp", r"cahier des clauses techniques particulieres"),
    ("ae", r"acte (d )?engagement"),
    ("bpu", r"bordereau (des )?prix (unitaires|mixtes)"),
    ("dpgf", r"decomposition (du )?prix global (et )?forfaitaire"),
    ("dqe", r"detail quantitatif (et )?estimatif"),
)


def kind_from_content(first_pages: str) -> Typing:
    """Typing from the beginning of the document, used when the name says nothing.

    Only the start is read: a CCTP often *mentions* the RC later on.
    """
    head = normalize(first_pages[:1500])
    best: tuple[int, str] | None = None
    for kind, pattern in _CONTENT_RULES:
        match = re.search(pattern, head)
        if match and (best is None or match.start() < best[0]):
            best = (match.start(), kind)
    return Typing(best[1], "content") if best else Typing("other", "none")
