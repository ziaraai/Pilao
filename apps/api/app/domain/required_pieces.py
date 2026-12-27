"""The pieces a RC asks for, and what each one is for Pilao (ADR-098).

The list comes from the analysis of the DCE, in the words of the buyer: « Formulaires DC1 et DC2
ou DUME », « Mémoire technique décrivant… ». Rules read what each one is; a piece they do not know
is one the company joins itself, never one Pilao says is ready.
"""

import re
from collections.abc import Iterable
from typing import Literal

from app.domain.dce import normalize
from app.domain.go_no_go import compliance_kind_for

Part = Literal[
    "dc1",
    "dc2",
    "commitment",
    "bpu",
    "dpgf",
    "dqe",
    "prices",
    "memoir",
    "staff_list",
    "equipment_list",
    "references_list",
    "planning",
    "cv",
    "trainings",
    "sheets",
    "vault",
    "dume",
    "dc4",
    "visit",
    "bank",
    "power",
    "receivership",
    "rules",
    "other",
]
# from the first to look at to the one with nothing left to do
State = Literal["check", "fill", "complete", "hand", "join", "wait", "sign", "maybe", "ready"]
_ORDER: tuple[State, ...] = (
    "check",  # expired, or its amount is not the one of the price file
    "fill",  # Pilao can write it now
    "complete",  # written, answers are missing
    "hand",  # a form of the buyer Pilao does not fill
    "join",  # a paper of the company
    "wait",  # being written
    "sign",  # to read again, date and sign
    "maybe",  # asked in some cases only
    "ready",
)

_MEMOIR = re.compile(
    r"\bmemoire\b|\bnote (technique|methodologique)|\boffre technique\b"
    r"|\bcadre (de )?(la )?(reponse|memoire)"
)
# The forms themselves: their name wins over what else the line says
_FORMS: tuple[tuple[Part, str], ...] = (
    (
        "dc1",
        (
            r"\bdc ?1\b|\blettre de candidature\b|\b(declaration|attestation) sur l honneur\b"
            r"|\b(interdit|interdictions?) de soumissionner\b"
        ),
    ),
    (
        "dc2",
        (
            r"\bdc ?2\b|\bdeclaration du candidat\b|\bchiffres? d affaires\b"
            r"|\bcapacites? (economiques?|financieres?)\b"
        ),
    ),
    ("commitment", r"\bactes? d engagement\b|\bae\b|\battri ?1\b"),
    ("bpu", r"\bbp[um]\b|\bbordereau (de |des )?prix\b"),
    ("dpgf", r"\bdpgf\b|\bdecomposition du prix\b"),
    ("dqe", r"\bdqe\b|\bdetail (quantitatif|estimatif)\b"),
)
_LISTS: tuple[tuple[Part, str], ...] = (
    ("prices", r"\boffre (financiere|de prix)\b|\bannexe financiere\b"),
    ("dume", r"\bdume\b|\bdocument unique de marche\b"),
    ("dc4", r"\bdc ?4\b|\bsous trait\w+\b"),
    ("visit", r"\bvisite\b"),
    ("bank", r"\brib\b|\bidentite bancaire\b|\biban\b"),
    ("receivership", r"\bredressement\b"),
    ("power", r"\bpouvoirs?\b|\bdelegation de signature\b|\bpersonnes? habilitees?\b"),
    ("cv", r"\bcv\b|\bcurriculum\b"),
    (
        "trainings",
        (
            r"\bsst\b|\bsecouristes?\b|\bcaces\b|\btravail en hauteur\b"
            r"|\bhabilitations? (du personnel|des agents|electriques?)\b"
            r"|\bhabilitations des\b|\b(attestations?|certificats?) de formations?\b"
        ),
    ),
    ("sheets", r"\bfiches? (techniques?|de donnees)\b|\bfds\b"),
    ("staff_list", r"\beffectifs?\b|\bmoyens humains\b|\bliste (du|des) personnels?\b"),
    (
        "equipment_list",
        r"\boutillage\b|\bmateriels?\b|\bmoyens techniques\b|\bequipements? techniques?\b",
    ),
    (
        "references_list",
        (
            r"\breferences\b|\bprincipa(ux|les) (services|prestations|fournitures|travaux)\b"
            r"|\bliste des (services|prestations|travaux)\b"
        ),
    ),
    ("planning", r"\bplanning\b|\bcalendrier\b"),
    ("rules", r"\bccap\b|\bcctp\b|\breglement (de )?(la )?consultation\b|\bcahiers? des clauses\b"),
)
_ONE_ONLY = frozenset({"dume", "dc4", "visit", "bank", "receivership", "power"})


def parts_of(name: str, declared: str | None) -> tuple[Part, ...]:
    """What Pilao knows of this piece; several when the line asks for several."""
    said = normalize(name)
    forms = tuple(part for part, pattern in _FORMS if re.search(pattern, said))
    if _MEMOIR.search(said) and "commitment" not in forms:
        return ("memoir",)
    if forms:
        return forms
    if compliance_kind_for(name, declared) is not None:
        return ("vault",)
    lists = tuple(part for part, pattern in _LISTS if re.search(pattern, said))
    alone = next((part for part in lists if part in _ONE_ONLY), None)
    return (alone,) if alone else lists or ("other",)


_COMMON = re.compile(  # said of any paper of a DCE
    r"annexes?|pieces?|documents?|lots?|marche|consultation|modele|formulaire|fichier|version"
    r"|signee?|completee?|remplir"
)


def _significant(text: str) -> set[str]:
    return {w for w in normalize(text).split() if len(w) > 3 and not _COMMON.fullmatch(w)}


def buyer_file(name: str, paths: Iterable[str]) -> str | None:
    """The document of the DCE this piece is made on: every word of its title is in the name of
    the piece (two at least)."""
    asked = _significant(name)
    for path in paths:
        title = _significant(path.rsplit("/", 1)[-1].rpartition(".")[0])
        if len(title) >= 2 and title <= asked:
            return path
    return None


def worst(states: Iterable[State]) -> State:
    return min(states, key=_ORDER.index)
