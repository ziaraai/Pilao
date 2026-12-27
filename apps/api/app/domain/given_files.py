"""What a file given to the assistant looks like (ADR-085): its name, else the title it begins
with. A guess that saves a question; the person's words always come first."""

import re
from dataclasses import dataclass
from typing import Literal

from app.domain.dce import normalize
from app.domain.dce_library import piece_kind

Place = Literal["quote", "vault", "tender", "library", "profile", "form"]
TITLE_CHARS = 400  # further down, a letter mentions the papers it asks for

# (kind of the coffre-fort, how it is called, what its name or its title says)
_PAPERS = (
    ("kbis", "extrait Kbis", r"\bk ?bis\b|extrait d immatriculation principale"),
    ("rne_certificate", "attestation RNE", r"registre national des entreprises|\brne\b"),
    (
        "urssaf_vigilance",
        "attestation de vigilance URSSAF",
        r"attestation (de )?vigilance|vigilance urssaf|attestation urssaf",
    ),
    (
        "tax_compliance",
        "attestation de régularité fiscale",
        r"regularite fiscale|attestation fiscale",
    ),
    ("cibtp_certificate", "certificat CIBTP", r"\bcibtp\b|certificat (de )?conges payes"),
    (
        "insurance_decennale",
        "attestation d'assurance décennale",
        r"(assurance|attestation|garantie).*decennale|^decennale",
    ),
    (
        "insurance_rc_pro",
        "attestation d'assurance responsabilité civile",
        r"(assurance|attestation).*(responsabilite civile|\brc\b)|\brc pro\b",
    ),
    (
        "qualification",
        "certificat de qualification",
        r"qualipropre|qualibat|certificat de qualification|certificat iso|\biso \d{4,5}\b",
    ),
    (
        "person_certificate",
        "attestation d'une personne (SST, CACES…)",
        (
            r"\bsst\b|sauveteur secouriste|\bcaces\b|habilitation electrique|travail en hauteur"
            r"|(attestation|certificat) (individuel(le)? )?de formation"
        ),
    ),
)
_DOCUMENTS = (
    ("past_memoir", "ancien mémoire technique", r"\bmemoire technique\b|^memoire\b"),
    (
        "technical_sheet",
        "fiche technique",
        r"fiches? techniques?",
    ),
    ("qse_policy", "politique qualité", r"politique (qse|qualite|environnement|securite)"),
)
# read to fill a line of the profile (ADR-101)
_LINES = (
    ("product", "fiche de sécurité d'un produit", r"fiches? de donnees de securite|\bfds\b"),
    ("person", "CV", r"\bcv\b|curriculum vitae"),
)
# two of them on the same photo: the plate of a machine
_PLATE = (
    r"\b(serial|serie|s n)\b",
    r"\b\d{2,3} ?(v|volts?)\b",
    r"\b\d{2} ?hz\b",
    r"\b\d+ ?(k?w|watts?)\b",
    r"\bdb( a)?\b",
)
FILLED = "grace a elles que pilao range vos reponses"  # written in the Word with yellow boxes
_PIECES = {
    "rc": "règlement de la consultation (RC)",
    "cctp": "CCTP",
    "ccap": "CCAP",
    "ae": "acte d'engagement",
    "bpu": "bordereau des prix (BPU)",
    "dpgf": "DPGF",
    "dqe": "DQE",
}
_QUOTE = re.compile(r"\bdevis\b(?! quantitatif)")
_NAMED_AFTER = re.compile(r"\bdce\b|dossier de consultation")


@dataclass(frozen=True)
class Seen:
    place: Place | None = None
    kind: str | None = None  # of the coffre-fort, of the piece, of the library, of the line
    label: str = ""  # said to the person and to the model


def _of(words: str) -> Seen:
    for kind, label, pattern in _PAPERS:
        if re.search(pattern, words):
            return Seen("vault", kind, label)
    return Seen()


def seen(name: str, text: str = "") -> Seen:
    """``text``: the beginning of the file, empty when it was not read."""
    if FILLED in normalize(text):
        return Seen("form", None, "Word de Pilao rempli")
    stem = normalize(name.rsplit("/", 1)[-1].rsplit(".", 1)[0])
    kind = piece_kind(name)
    if kind in _PIECES and not re.search(_RC_PRO, stem):
        return Seen("tender", kind, _PIECES[kind])
    if _NAMED_AFTER.search(stem) or name.lower().endswith(".zip"):
        return Seen("tender", None, "DCE")
    for found in (_of(stem), _line(stem), _document(stem)):
        if found.place is not None:
            return found
    if _QUOTE.search(stem):
        return Seen("quote", None, "devis")
    kind = piece_kind(name, text) if text else "other"
    if kind in _PIECES:
        return Seen("tender", kind, _PIECES[kind])
    title = normalize(text[:TITLE_CHARS])
    paper = _of(title)
    if paper.place is None:
        paper = _line(title)
    if paper.place is not None:
        return paper
    if _QUOTE.search(title):
        return Seen("quote", None, "devis")
    if sum(bool(re.search(mark, title)) for mark in _PLATE) > 1:
        return Seen("profile", "equipment", "plaque d'une machine")
    return _document(title)


_RC_PRO = r"\brc pro\b|assurance|attestation"  # « attestation RC »: not a règlement


def _line(words: str) -> Seen:
    for kind, label, pattern in _LINES:
        if re.search(pattern, words):
            return Seen("profile", kind, label)
    return Seen()


def _document(words: str) -> Seen:
    for kind, label, pattern in _DOCUMENTS:
        if re.search(pattern, words):
            return Seen("library", kind, label)
    return Seen()
