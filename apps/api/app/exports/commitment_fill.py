"""The buyer's « acte d'engagement » filled for a company answering alone (ADR-098).

Pure functions: the act (Word), what Pilao knows (:class:`Facts`: the profile, the price file)
and what the company answered for this dossier give back the act filled, and its lines, as DC1 and
DC2 have (ADR-078). What is missing is written ``[À COMPLÉTER : …]`` in yellow and asked; the bank
details, the place, the date and the signature are only told (``FilledAct.left``).
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise

from app.domain.commitment import (
    ADVANCE,
    ADVANCE_OPTIONS,
    ALONE,
    ALONE_OPTIONS,
    LOT,
    SME,
    SME_OPTIONS,
    BoxPlace,
    Piece,
    Place,
    Plan,
    place,
    words,
)
from app.domain.euros_in_words import euros_in_words
from app.domain.form_lines import (
    ADDRESS,
    AMOUNT,
    CAPITAL,
    EMAIL,
    FIRST_NAME,
    LAST_NAME,
    LEGAL_FORM,
    NAF,
    PHONE,
    REGISTRY,
    ROLE,
    SIGNATORY,
    VAT_RATE,
    euro_cents,
    profile_change,
    rate_bp,
)
from app.domain.memoir_checks import marker_key
from app.exports.commitment_docx import ActReader
from app.exports.commitment_pdf import PdfActReader
from app.exports.commitment_read import NothingToFill, PieceReader, fill_act
from app.exports.docx_builder import Line, todo

NBSP = "\u00a0"
VAT_SOURCE = "Réglages > Devis et factures"
_QUESTIONS = {
    ALONE: ("Seul ou en groupement", ALONE_OPTIONS),
    ADVANCE: ("Avance", ADVANCE_OPTIONS),
    SME: ("Petite ou moyenne entreprise (PME)", SME_OPTIONS),
}
_SIMPLE = {  # field → (what is asked, its label)
    "name": ("dénomination sociale", "Dénomination sociale"),
    "legal_form": (LEGAL_FORM, "Forme juridique"),
    "capital": (CAPITAL, "Capital social"),
    "phone": (PHONE, "Téléphone"),
    "email": (EMAIL, "Adresse électronique"),
    "siret": ("numéro SIRET", "SIRET"),
    "siren": ("numéro SIREN", "SIREN"),
    "naf": (NAF, "Code NAF"),
    "vat": ("TVA", "N° de TVA intracommunautaire"),
    "registry": (REGISTRY, "Registre du commerce (RCS)"),
    "lot": (LOT, "Lot visé"),
}
_AMOUNTS = {"ht", "vat_rate", "vat_amount", "vat_words", "ttc", "ht_words", "ttc_words"}
_ADDRESS_PARTS = {
    "street": ("address_line", "rue du siège social", "Rue du siège"),
    "postal_code": ("postal_code", "code postal du siège social", "Code postal du siège"),
    "city": ("city", "ville du siège social", "Ville du siège"),
}


@dataclass(frozen=True)
class Price:
    ht_cents: int
    source: str  # the price file it comes from


@dataclass(frozen=True)
class Facts:
    """What Pilao knows; None: missing. ``answers``: said for this dossier, by marker_key."""

    name: str
    siret: str
    siren: str
    legal_form: str | None = None
    address_line: str | None = None
    postal_code: str | None = None
    city: str | None = None
    phone: str | None = None
    email: str | None = None
    naf: str | None = None
    vat_number: str | None = None
    capital: str | None = None
    registry: str | None = None
    signatory_name: str | None = None
    signatory_role: str | None = None
    vat_bp: int | None = None
    lot: str | None = None
    lots: frozenset[str] = frozenset()  # the numbers of the lots answered; « * »: all of them
    price: Price | None = None
    individual: bool = False
    answers: Mapping[str, str] = field(default_factory=dict)


@dataclass
class FilledAct:
    content: bytes
    lines: list[Line]
    asks_amount: bool = False
    ht_cents: int | None = None  # the amount written in the act
    vat_bp: int | None = None
    left: list[str] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    by_hand: list[str] = field(default_factory=list)  # boxes Pilao does not understand
    yearly: bool = False
    group: bool = False  # the company answers in a group: its act is not filled

    @property
    def to_complete(self) -> list[str]:
        return [line.text for line in self.lines if line.value is None]


# ---------- words ---------------------------------------------------------------------------


def money(cents: int) -> str:
    euros, rest = divmod(cents, 100)
    return f"{euros:,}".replace(",", NBSP) + f",{rest:02d} €"


def percent(bp: int) -> str:
    return f"{bp / 100:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " %"


_TITLE = re.compile(r"^(?:M\.?|Mme\.?|Mr\.?|Monsieur|Madame)\s+", re.IGNORECASE)


def split_name(name: str) -> tuple[str, str] | None:
    """The family name and the first name, when the capitals tell them apart."""
    parts = _TITLE.sub("", name.strip()).split()
    upper = [len(p) > 1 and p == p.upper() for p in parts]
    family = [p for p, up in zip(parts, upper, strict=True) if up]
    first = [p for p, up in zip(parts, upper, strict=True) if not up]
    changes = sum(a != b for a, b in pairwise(upper))
    return (" ".join(family), " ".join(first)) if changes == 1 else None


_ENDS_IN_LOT = re.compile(r"\blots?( n| no| numero)?$")
_LOT_WORD = re.compile(r"^lots?\s*(?:n\s*[°o]\s*)?", re.IGNORECASE)
_RCS_WORD = re.compile(r"^r\.?\s*c\.?\s*s\.?\s*(?:de\s+|d['’])?", re.IGNORECASE)


def fit(value: str, piece: Piece) -> str:
    """The value without the words the buyer already wrote around the blank: « ……… € »."""
    after = piece.right.strip().lower()
    if after.startswith(("€", "euro")):
        value = re.sub(r"\s*(€|\beuros?)$", "", value)
    if after.startswith("%"):
        value = re.sub(r"\s*%$", "", value)
    label = words(piece.text)
    if _ENDS_IN_LOT.search(label):
        value = _LOT_WORD.sub("", value)
    if label.endswith((" rcs de", " rcs", "registre du commerce de", "des societes de")):
        value = _RCS_WORD.sub("", value)
    return value


# ---------- the act -------------------------------------------------------------------------


class _Filler:
    def __init__(self, reader: PieceReader, plan: Plan, facts: Facts) -> None:
        self.reader, self.plan, self.facts = reader, plan, facts
        self.lines: dict[str, Line] = {}
        self.labels = {p.blank: p for p in reader.pieces if p.blank is not None}
        self.texts: dict[int, tuple[str, bool]] = {}
        self.ticks: list[int] = []
        self.ht: int | None = None
        self.vat: int | None = None

    def line(
        self,
        asked: str,
        label: str,
        known: str | None = None,
        source: str | None = None,
        options: Sequence[str] = (),
    ) -> str | None:
        """What the act says of ``asked``: the company's answer first. Asked twice, one line."""
        key = marker_key(asked)
        if key not in self.lines:
            said = self.facts.answers.get(key) or None
            if options and said not in options:
                said = None
            value = said or known or None
            self.lines[key] = Line(
                key, asked, label, value, None if said else source, bool(said), tuple(options)
            )
        return self.lines[key].value

    # the values of the fields, each a text or what is missing

    def _signatory(self, wanted: str) -> tuple[str | None, str]:
        f = self.facts
        both = ", ".join(x for x in (f.signatory_name, f.signatory_role) if x) or None
        said = self.line(SIGNATORY, "Nom et qualité du signataire", both)
        if said is None:
            return None, SIGNATORY
        name, _, role = (part.strip() for part in said.partition(","))
        if wanted == "signer":
            return name, SIGNATORY
        if wanted == "role":
            return role or self.line(ROLE, "Qualité du signataire"), ROLE
        parts = split_name(name) or (None, None)
        if wanted == "last_name":
            return parts[0] or self.line(LAST_NAME, "Nom de famille du signataire"), LAST_NAME
        return parts[1] or self.line(FIRST_NAME, "Prénom du signataire"), FIRST_NAME

    def _address(self, wanted: str) -> tuple[str | None, str]:
        f = self.facts
        known = " ".join(x for x in (f.address_line, f.postal_code, f.city) if x) or None
        said = self.line(ADDRESS, "Adresse du siège", known)
        if said is None:
            return None, ADDRESS
        street, code, city = f.address_line, f.postal_code, f.city
        if self.lines[marker_key(ADDRESS)].answered:
            parts = profile_change(marker_key(ADDRESS), said) or {}
            street = str(parts.get("address_line") or said)
            code, city = (str(parts[k]) if k in parts else None for k in ("postal_code", "city"))
        if wanted == "address":
            return ", ".join(x for x in (street, " ".join(y for y in (code, city) if y)) if x), ""
        _, asked, label = _ADDRESS_PARTS[wanted]
        value = {"street": street, "postal_code": code, "city": city}[wanted]
        return value or self.line(asked, label), asked

    def _amount(self, wanted: str) -> tuple[str | None, str]:
        price = self.facts.price
        said = self.line(
            AMOUNT,
            "Montant HT de l'offre",
            money(price.ht_cents) if price else None,
            price.source if price else None,
        )
        self.ht = euro_cents(said) if said else None
        if wanted in ("ht", "ht_words"):
            if self.ht is None:
                return None, AMOUNT
            return money(self.ht) if wanted == "ht" else euros_in_words(self.ht), AMOUNT
        bp = self.facts.vat_bp
        rate = self.line(VAT_RATE, "Taux de TVA", None if bp is None else percent(bp), VAT_SOURCE)
        self.vat = rate_bp(rate) if rate else None
        if wanted == "vat_rate" or self.vat is None:
            return None if self.vat is None else percent(self.vat), VAT_RATE
        if self.ht is None:
            return None, AMOUNT
        tax = int((Decimal(self.ht * self.vat) / 10_000).quantize(Decimal(1), ROUND_HALF_UP))
        if wanted in ("vat_amount", "vat_words"):
            return money(tax) if wanted == "vat_amount" else euros_in_words(tax), AMOUNT
        total = self.ht + tax
        return money(total) if wanted == "ttc" else euros_in_words(total), AMOUNT

    def _value(self, name: str) -> tuple[str | None, str]:
        if name in ("signer", "role", "last_name", "first_name"):
            return self._signatory(name)
        if name == "address" or name in _ADDRESS_PARTS:
            return self._address(name)
        if name in _AMOUNTS:
            return self._amount(name)
        if name == "sme":
            label, options = _QUESTIONS[SME]
            return self.line(SME, label, options=options), SME
        asked, label = _SIMPLE[name]
        known = self.facts.vat_number if name == "vat" else getattr(self.facts, name)
        return self.line(asked, label, known), asked

    # the places

    def _write(self, spot: Place) -> None:
        if spot.ask is not None:
            value = self.line(spot.ask, spot.ask[:1].upper() + spot.ask[1:])
            self.texts[spot.spot] = (value or "[À COMPLÉTER]", value is None)  # its label is there
            return
        found = [self._value(name) for name in spot.fields]
        missing = list(dict.fromkeys(asked for value, asked in found if value is None))
        if missing:
            self.texts[spot.spot] = (" ".join(map(todo, missing)), True)
            return
        text = ", ".join(value for value, _ in found if value)
        self.texts[spot.spot] = (fit(text, self.labels[spot.spot]), False)

    def _tick(self, box: BoxPlace) -> None:
        if box.question == LOT:
            self.line(LOT, "Lot visé", self.facts.lot)
            ticked = bool({box.option, "*"} & self.facts.lots)
        else:
            label, options = _QUESTIONS[box.question]
            ticked = self.line(box.question, label, options=options) == box.option
        if ticked:
            self.ticks.append(box.spot)

    def fill(self) -> FilledAct:
        # in the order of the document, so the questions come as the company reads them
        spots: list[Place | BoxPlace] = [*self.plan.places, *self.plan.boxes]
        for spot in sorted(spots, key=lambda p: p.spot):
            if isinstance(spot, Place):
                self._write(spot)
            else:
                self._tick(spot)
        return FilledAct(
            content=fill_act(self.reader, self.texts, self.ticks),
            lines=list(self.lines.values()),
            asks_amount=marker_key(AMOUNT) in self.lines,
            ht_cents=self.ht,
            vat_bp=self.vat,
            left=list(self.plan.left),
            tables=list(self.plan.tables),
            by_hand=list(self.plan.other_boxes),
            yearly=self.plan.yearly,
        )


def is_pdf(data: bytes) -> bool:
    return data.lstrip()[:5] == b"%PDF-"


def fill(data: bytes, facts: Facts) -> FilledAct:
    """``data``: the act, in Word or in PDF, given back in the same format. In a group, the act is given back as it is: Pilao does not fill
    the part of its leader and of its members."""
    alone = facts.answers.get(marker_key(ALONE))
    if alone == ALONE_OPTIONS[1]:
        label, options = _QUESTIONS[ALONE]
        said = Line(marker_key(ALONE), ALONE, label, alone, None, True, options)
        return FilledAct(content=data, lines=[said], group=True)
    reader = PdfActReader(data) if is_pdf(data) else ActReader(data)
    plan = place(reader.pieces, facts.individual)
    if not any(p.fields for p in plan.places):
        raise NothingToFill
    return _Filler(reader, plan, facts).fill()


# ---------- what is left to the company -----------------------------------------------------

_LEFT = {
    "bank": "Écrivez vous-même vos coordonnées bancaires (IBAN, BIC), ou joignez votre RIB.",
    "sign": "Le lieu, la date et la signature restent à vous, sur le document final.",
    "amounts": (
        "Cet acte demande plusieurs montants : reportez-les vous-même depuis votre fichier de prix."
    ),
}
_YEARLY = (
    "Cet acte demande le montant d'une année : vérifiez que votre fichier de prix est bien à "
    "l'année."
)
_GROUP = (
    "Vous répondez en groupement : Pilao rend l'acte de l'acheteur tel quel, remplissez-le à la "
    "main."
)
MAX_BY_HAND = 8


def notes(act: FilledAct) -> list[str]:
    """What the company does itself in this act, in words."""
    if act.group:
        return [_GROUP]
    out = [_YEARLY] if act.yearly else []
    out += [f"Tableau à remplir à la main : « {_short(t)} »." for t in act.tables if t]
    if act.by_hand:
        shown = " ; ".join(f"« {_short(b)} »" for b in act.by_hand[:MAX_BY_HAND])
        more = len(act.by_hand) - MAX_BY_HAND
        out.append(
            f"Cases à cocher à la main, si elles vous concernent : {shown}"
            + (f" et {more} autre{'s' if more > 1 else ''}." if more > 0 else ".")
        )
    return out + [_LEFT[what] for what in ("amounts", "bank", "sign") if what in act.left]


def _short(text: str) -> str:
    return text if len(text) <= 80 else text[:80].rsplit(" ", 1)[0] + "…"
