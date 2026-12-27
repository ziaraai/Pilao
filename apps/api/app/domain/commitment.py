"""The buyer's « acte d'engagement »: which blank asks for what (ADR-098).

The same words (« Raison sociale », « SIRET »…) come back for the sole trader, the company, the
leader of a group and each of its members: a blank is only understood with the part of the act it
is in. The act is read in order, as a list of :class:`Piece`; its headings open the parts, and only
those of a company answering alone are filled. Rules, never a model: nothing can be invented, and
a label unknown here becomes a question to the company.

The bank details, the place, the date and the signature stay with the company: they are neither
written nor asked, only told (``Plan.left``).
"""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from app.domain.dce import normalize

Region = Literal[
    "start",  # the cover, before any heading
    "alone",  # a candidate answering alone: signatory, identity
    "person",
    "company",
    "group",
    "buyer",
    "bank",
    "subcontract",
    "contact",
    "sign",
    "price",
    "advance",
    "terms",
]

# Boxes the company ticks. The first question is the one of DC1: one answer for both.
ALONE = "candidat seul ou groupement (case à cocher)"
ALONE_OPTIONS = ("Le candidat se présente seul", "Le candidat est un groupement d'entreprises")
ADVANCE = "avance : la recevoir ou y renoncer (case à cocher)"
ADVANCE_OPTIONS = ("Recevoir l'avance", "Renoncer à l'avance")
LOT = "lot(s) visé(s), le cas échéant"  # as DC1 asks it
SME = "PME, oui ou non (case à cocher)"
SME_OPTIONS = ("Oui", "Non")

HEADING_MAX = 140  # a longer passage is a clause, not a title
ASK_MAX = 160


@dataclass(frozen=True)
class Piece:
    """One thing met while reading the act: a passage, a blank with its label, or a box with the
    words that follow it. ``blank`` and ``box`` number the places of the document."""

    text: str = ""
    blank: int | None = None
    box: int | None = None
    column: str = ""  # the title of its column, in a table
    right: str = ""  # what follows the blank on its line
    weak: bool = False  # nothing shows the blank but the « : », or the box but an empty cell
    cell: bool = False  # a passage of a row of several cells: a label or a title of column
    table: int | None = None
    row: int | None = None


@dataclass(frozen=True)
class Place:
    spot: int
    fields: tuple[str, ...] = ()
    ask: str | None = None  # the question, for a label unknown here


@dataclass(frozen=True)
class BoxPlace:
    spot: int
    question: str  # ALONE, ADVANCE, SME, LOT
    option: str  # the answer that ticks it (for a lot: its number)


@dataclass
class Plan:
    places: list[Place] = field(default_factory=list)
    boxes: list[BoxPlace] = field(default_factory=list)
    other_boxes: list[str] = field(default_factory=list)  # ticked by hand: not understood here
    tables: list[str] = field(default_factory=list)  # filled by hand, several blanks a line
    left: list[str] = field(default_factory=list)  # "bank", "sign", "amounts"
    yearly: bool = False  # the act asks the amount of one year


# ---------- words ---------------------------------------------------------------------------

_INITIALS = re.compile(
    r"\b(?:(?:[A-Za-z]\.[ \u00a0]?){2,}(?:[A-Za-z]\b\.?)?|[A-Za-z]\.[A-Za-z]\b\.?)"
)
_ENDINGS = re.compile(r"(?<=\w)[ \u00a0]?\((?:e|s|es|nt|x)\)", re.IGNORECASE)
_NOTE = re.compile(r"\(\s*[\d*]{1,2}\s*\)")


def words(text: str) -> str:
    """Folded for comparison: no accent, no punctuation, « S.I.R.E.T. » → « siret »."""
    plain = _ENDINGS.sub("", _NOTE.sub(" ", text.replace("’", "'")))
    return normalize(_INITIALS.sub(lambda m: re.sub(r"[.\s]", "", m[0]) + " ", plain))


_REGIONS: tuple[tuple[Region, re.Pattern[str]], ...] = tuple(
    (region, re.compile(pattern))  # type: ignore[misc]
    for region, pattern in (
        (
            "alone",
            (
                r"\b(titulaire|candidat|prestataire|contractant|operateur|soumissionnaire)s? "
                r"(economiques? )?(individuel|unique|seul)\b|\bpresent(e|ant) seul\b"
            ),
        ),
        (
            "group",
            (
                r"\bgroupements?\b|\bgroupees?\b|\b(candidat|contractant)s? groupes?\b|\bgroupes? (solidaires?|conjoints?)|\bco ?traitant"
                r"|\bmandataire|\bnous soussignes|\bcontractants suivants"
                r"|\b[2-9] ?(e|eme|nd|nde)? contractant|\bmembres? du"
            ),
        ),
        (
            "person",
            (
                r"\bentreprises? individuelles?|\bentrepreneurs? individuels?|\bpersonnes? physiques?(?! affecte)"
                r"|\bnom personnel|\bpropre compte"
            ),
        ),
        (
            "company",
            (
                r"\bengage la societe|\bpour les societes|\bpersonnes? morales?"
                r"|\b(nom|compte) (de la|d une) societe|\b(contractant|candidat) est une societe"
            ),
        ),
        ("subcontract", r"\bsous ?trait"),
        (
            "bank",
            (
                r"\bcomptes? s? ?a crediter|\bcoordonnees bancaires|\breleve d identite"
                r"|\bau credit d|\bse liberera|\bpaiements?\b"
            ),
        ),
        (
            "buyer",
            (
                r"\bacheteurs?\b|\bpouvoir adjudicateur|\bentite adjudicatrice|\bpersonne publique"
                r"|\bmaitre d ouvrage|\bordonnateur|\bcomptable|\bacceptation de l offre"
                r"|\bdecision du|\best accepte|\boffre est acceptee|\bnantissement"
                r"|\bcessions? de creances?|\bnotification|\bnotifie le|\breserve a l"
                r"|\bnom de l organisme"
            ),
        ),
        (
            "contact",
            (
                r"\brepresentant du titulaire|\binterlocuteur|\bpersonnes? a contacter"
                r"|\bcas d urgence|\baffectee?s?\b|\bcorrespondants?\b"
            ),
        ),
        ("advance", r"\bavance\b"),
        ("sign", r"\bsignature|\bsignataire|\bfait (en|a)\b"),
        ("price", r"\bprix\b|\bmontants?\b|\bremuner"),
        ("terms", r"\bdelais?\b|\bdurees?\b"),
        (
            "alone",
            (
                r"\bco ?contractants?\b|\bcontractants?\b|\btitulaire\b|\bcandidat\b|\bprestataire\b"
                r"|\bsoumissionnaire\b"
            ),
        ),
    )
)
# Inside the part of a group, only a clear title opens the part of a company again
_WEAK_IN_GROUP = frozenset({"person", "company"})
_CLEAR = re.compile(r"\bpour les (societes|entreprises individuelles)")
# After these, the rest of the act belongs to the buyer
_CLOSED = re.compile(
    r"^nantissement|^acceptation de l offre|^decision du pouvoir|\best acceptee la presente offre"
    r"|\bpresente offre est acceptee|\bexemplaire unique|\bunique exemplaire|\bpar l acheteur$"
)
_WEAK_ALONE = re.compile(r"^(l |le )?(titulaire|candidat|prestataire|contractant)$")
_CELL_OPENS: frozenset[Region] = frozenset({"alone", "group", "person", "company"})


_NUMBERED = re.compile(r"^(?:article |chapitre |titre |partie )?(?:\d{1,2} )+")  # « ARTICLE 2. »


def region_of(text: str) -> Region | None:
    """The part of the act a title opens; None for a clause, or a title that says nothing."""
    if len(text) > HEADING_MAX:
        return None
    said = _NUMBERED.sub("", words(text).replace("groupement d interet economique", ""))
    for region, pattern in _REGIONS:
        if pattern.search(said):
            return region
    return None


# ---------- labels --------------------------------------------------------------------------

_BANK = re.compile(
    r"\biban\b|\bbic\b|\brib\b|\bbban\b|\bbanque\b|\bbancaire\b|\bcompte\b(?! de)"
    r"|\bguichet\b|\bdomiciliation\b|^au nom de$|^sous le numero$|^cle\b"
)
_SIGN = re.compile(r"^(a|le|a \w+ le|fait .*|lieu( et date.*)?|date( .*)?|cachet.*|signature.*)$")
_SKIP = re.compile(r"\bsi differente?\b|^sous le n$|\breconductions?\b|\brepertoire des metiers\b")
_FAX = re.compile(r"\btelecopie\b|\bfax\b")
_PEOPLE = r"m mme|mme|monsieur|madame|m"
_FIELDS: tuple[tuple[str, str], ...] = (
    ("first_name", r"^prenoms?$"),
    ("last_name", r"^nom( de famille)?( du signataire)?$"),
    (
        "signer",
        (
            rf"\brepresentant legal\b|\bnoms? (et )?prenoms?\b|^({_PEOPLE})( |$)|\bsoussignee?\b"
            r"|^signataire\b|\brepresentee? par\b"
        ),
    ),
    ("role", r"\bqualite\b|\bfonction\b|(?<=representee )par\b|(?<=represente )par\b"),
    ("sme", r"\bpme\b"),
    (
        "name",
        (
            r"\bdenomination\b|\braison sociale\b|\bnom commercial\b|\bnom d(e l|u) ?"
            r"(entreprise|candidat|soumissionnaire|titulaire)\b|\bnom de la societe\b"
            r"|\bengage la societe$|\bpour le compte de$|\b(nom|compte) de la societe\b"
            r"|^(l )?(entreprise|societe)$"
        ),
    ),
    ("legal_form", r"\bforme juridique\b"),
    ("capital", r"\bcapital\b"),
    ("email", r"\b(adresse|courrier) electronique\b|\bcourriel\b|\be ?mail\b|\bmel\b"),
    ("address", r"\badresses?\b(?! electronique)|\bsiege\b|\bdomiciliee? a\b|\bdemeurant\b"),
    ("postal_code", r"\bcode postal\b"),
    ("city", r"^ville$|^commune$|\bbureau distributeur\b|^localite$"),
    ("phone", r"\btelephone\b|^tel\b|\bportable\b"),
    ("siret", r"\bsiret\b"),
    ("siren", r"\bsiren\b|\binsee\b"),
    ("naf", r"\bnaf\b|\bape\b"),
    ("vat", r"\bintracommunautaire\b|\b(n|no|numero)( de)? tva\b"),
    ("registry", r"\bregistre du commerce\b|\brcs\b"),
    ("lot", r"\blots?( n)?$|\blots? soumissionnes?$"),
)
_COMPILED = tuple((name, re.compile(pattern)) for name, pattern in _FIELDS)


def fields_of(label: str) -> tuple[str, ...]:
    """What a label asks: fields of the company, ``("bank",)`` or ``("sign",)`` for what stays with
    it, ``("skip",)`` for what is only said when it exists, ``()`` when unknown."""
    said = re.sub(r" \d$", "", words(label))
    if _SIGN.match(said):
        return ("sign",)
    if _BANK.search(said) and not re.search(r"\bpour le compte\b|\ble compte de la\b", said):
        return ("bank",)
    if _SKIP.search(said):
        return ("skip",)
    places = {name: at.start() for name, pattern in _COMPILED if (at := pattern.search(said))}
    found = sorted(places, key=lambda name: places[name])  # in the order of the label
    if "signer" in found and "name" in found:  # « … pour le compte de la Société » after « M. »
        found.remove("signer")
    if "siret" in found and "siren" in found:
        found.remove("siren")
    if "address" in found and "email" in found and not re.search(r"adresses? .*adresse", said):
        found.remove("address")
    return tuple(found) or (("skip",) if _FAX.search(said) else ())


_TELLS = re.compile(r"^(remplissez|cochez|completez|joindre|nota|nb)\b")
_WORDS = re.compile(r"\blettres\b")
_VAT_NUMBER = re.compile(r"\bintracommunautaire\b|\b(n|no|numero)( de)? tva\b")
_AFTER = re.compile(
    r"^\s*(?:%|(?:€|euros?)?\s*(?:h\.?\s?t\b|t\.?\s?t\.?\s?c\b|hors tax\w+|toutes taxes)?)",
    re.IGNORECASE,
)


def unit_after(right: str) -> str:
    """« % », « € HT », « € TTC » just after a blank: what the blank holds."""
    found = _AFTER.match(right)
    return found[0].strip() if found else ""


def amount_field(label: str, column: str = "") -> str | None:
    """HT, rate, tax, TTC, in figures or in words: the part of the price a blank asks.
    ``column``: the title of its column, or the unit after it."""
    own, said = words(label), words(f"{label} {column}")
    if _VAT_NUMBER.search(said) or not re.search(
        r"\b(montant|prix|total|offre|tva|ttc|ht|taxe)\b", said
    ):
        return None
    ttc = re.search(r"\bttc\b|\btoutes taxes\b|\btva (comprise|incluse)\b", said)
    ht = re.search(r"\bht\b|\bhors (tva|taxes?)\b", said)
    if _WORDS.search(said):
        tax = "vat_words" if re.search(r"\btva\b", said) else None
        return "ht_words" if ht and not ttc else "ttc_words" if ttc else tax
    if "tva" in said and (column.strip() == "%" or re.search(r"\btaux\b", said)):
        return "vat_rate"
    if ttc and not (ht and ht[0] in own):
        return "ttc"
    if ht:
        return "ht"
    return "vat_amount" if re.search(r"\btva\b", said) else None


# ---------- boxes ---------------------------------------------------------------------------


def _receives(said: str) -> bool | None:
    refuses = re.search(r"\b(renon|refus)", said)
    if not refuses and not re.search(r"\b(benefici|accept|demand|souhait|percev|recev)", said):
        return None
    receives = not refuses
    return not receives if re.search(r"\bne? .*\b(pas|point)\b", said) else receives


def wants_advance(question: str, option: str) -> bool | None:
    """Whether ticking this box means receiving the advance; None when it is not about it."""
    said = words(option)
    if said in ("oui", "non"):
        asked = _receives(words(question))
        return None if asked is None else asked is (said == "oui")
    return _receives(said)


_LOT = re.compile(r"\blots? ?(?:n|no|numero)? ?0*(\d{1,3})\b")


def lot_number(text: str) -> str | None:
    """« AE Lot 3.docx », « Lot n° 04 - … » → « 3 », « 4 »."""
    found = _LOT.search(words(text.replace("°", " ").replace("_", " ")))
    return found[1] if found else None


# ---------- the plan ------------------------------------------------------------------------

_OPEN: frozenset[Region] = frozenset({"start", "alone", "sign"})  # + person or company
_ASKS: frozenset[Region] = frozenset({"alone", "sign", "price", "advance", "terms", "contact"})
_OTHERS = re.compile(r"\bgroupee?s?\b|\bgroupement|\bmandataire|\bsous ?trait|\bco ?traitant")
_SPLIT = re.compile(r"\b(tranche|option\w*|pse|variante?s?|phase)\b")
_YEARLY = re.compile(r"\bannuels?\b|\bannuelle\b|\bpar an\b|\bmensuels?\b|\bpar mois\b")


def _amount_of(piece: Piece) -> str | None:
    return amount_field(piece.text, piece.column or unit_after(piece.right))


def _question(label: str, right: str, title: str | None) -> str | None:
    asked = " ".join(label.split()).strip(" :")
    after = " ".join(right.split()).strip(" ;,")
    if len(re.findall(r"[^\W\d_]", asked)) < 3:
        return None
    if len(asked) > ASK_MAX:
        asked = "… " + asked[-ASK_MAX:].split(" ", 1)[-1]
    if len(after) > 80:
        after = after[:80].rsplit(" ", 1)[0] + "…"
    if title:
        asked = f"{title.strip(' :')} : {asked}"
    return f"{asked} … {after}" if re.search(r"\w", after) else asked


class _Reader:
    def __init__(self, pieces: Sequence[Piece], individual: bool) -> None:
        self.pieces, self.plan = pieces, Plan()
        self.region: Region = "start"
        self.mine: Region = "person" if individual else "company"
        self.formulas: dict[str, Region] = {}
        self.seen: set[tuple[str, str]] = set()
        self.asked: set[str] = set()
        self.recent: list[str] = []  # the last passages: a box is asked by one of them
        self.contact: str | None = None
        self.heading = ""  # the last passage out of a table
        self.wide: Counter[tuple[int | None, int | None]] = Counter(
            (p.table, p.row) for p in pieces if p.table and p.blank is not None
        )
        self.amounts: list[tuple[Piece, str]] = []
        self.closed = False
        self.options: set[str] = set()  # the words of the boxes met, met again as passages

    def _enter(self, text: str, cell: bool = False, box: bool = False) -> None:
        said = words(text)
        if _CLOSED.search(said) and any(zone == "act" for zone, _ in self.seen):
            self.closed = True
            return
        if found := re.fullmatch(r"formule ([a-z])", said):
            self.region = self.formulas.get(found[1], self.region)
            return
        region = region_of(text)
        if region is None or (cell and (region not in _CELL_OPENS or _WEAK_ALONE.search(said))):
            return
        if found := re.search(r"utiliser la formule ([a-z])\b", said):
            self.formulas[found[1]] = region
            return
        if self.region == "group" and region in _WEAK_IN_GROUP and not _CLEAR.search(said):
            if box and ("act", "name") not in self.seen:
                self.region = region  # « ☐ Agissant pour le compte de la société »
            return
        self.contact = text if region == "contact" else self.contact
        self.region = region

    def _left(self, what: str) -> None:
        if what not in self.plan.left:
            self.plan.left.append(what)

    def _next_labels(self, index: int) -> list[str]:
        after = [p.text for p in self.pieces[index + 1 : index + 6] if p.blank is not None]
        return after[:3]

    def _resolve(self, index: int, fields: tuple[str, ...]) -> tuple[str, ...]:
        """« Nom : » is the family name before « Prénom : », else the name of the company;
        « Adresse : » is the street alone before « Code postal : »."""
        after = [f for label in self._next_labels(index) for f in fields_of(label)]
        if fields == ("last_name",):
            if after[:1] == ["first_name"]:
                return fields
            return ("signer",) if after[:1] == ["role"] or self.region == "sign" else ("name",)
        if fields == ("address",) and "postal_code" in after[:2]:
            return ("street",)
        return fields

    def _blank(self, index: int, piece: Piece) -> None:
        said = words(f"{piece.text} {piece.right}")
        if self.region == "group" or _OTHERS.search(said):
            return
        label_region = region_of(piece.text)
        if label_region in ("person", "company"):
            self.region = label_region
        amount = _amount_of(piece)
        if amount and self.region not in ("buyer", "bank", "subcontract", "contact"):
            if not piece.weak or amount == "vat_rate":
                self.amounts.append((piece, amount))
            return
        fields = fields_of(piece.text)
        if fields == ("bank",) or self.region == "bank":
            if fields != ("sign",):
                self._left("bank")
            return
        if self.region in ("buyer", "subcontract"):
            return
        if fields == ("sign",):
            self._left("sign")
            return
        if fields == ("skip",):
            return
        if fields and self.region != "contact":
            self._known(index, piece, self._resolve(index, fields))
            return
        if piece.right[:1].isdigit():
            return  # « le délai est de …… 22 mois »: the buyer wrote it
        if piece.weak or self.region not in _ASKS | {self.mine}:
            return
        self._ask(piece)

    def _known(self, index: int, piece: Piece, fields: tuple[str, ...]) -> None:
        if self.region not in _OPEN | {self.mine} or (piece.weak and self.region == "start"):
            return
        after = self._next_labels(index)[:1]
        if piece.weak and after and set(fields) & set(fields_of(after[0])):
            return  # « … de la société : », then « Nom de la société | »
        zone = self.region if self.region in ("start", "sign") else "act"
        if not piece.right.strip() or fields != ("name",):  # not the name inside a sentence
            if fields[0] == "name" and (zone, "name") in self.seen:
                self.region = "group"  # the block of another company
                return
            fields = tuple(f for f in fields if (zone, f) not in self.seen)
            self.seen.update((zone, f) for f in fields)
        if fields:
            self.plan.places.append(Place(piece.blank or 0, fields))

    def _ask(self, piece: Piece) -> None:
        if self.wide[piece.table, piece.row] > 1:
            name = self.heading.strip(" :")
            if name not in self.plan.tables:
                self.plan.tables.append(name)
            return
        title = self.contact if self.region == "contact" else None
        question = _question(piece.text, piece.right, title)
        if question is None or question in self.asked:
            return
        self.asked.add(question)
        self.plan.places.append(Place(piece.blank or 0, (), question))

    def _box(self, piece: Piece) -> None:
        option, before = piece.text, self.region
        opens = region_of(option) in _CELL_OPENS
        if before in ("buyer", "subcontract") and not opens:
            return
        if piece.weak and (len(option) > HEADING_MAX or _TELLS.search(words(option))):
            return
        self.options.add(option)
        if opens:
            self._enter(option, box=not piece.weak)
        known = self._choice(piece.box or 0, option, before)
        if known is not None:
            if known.question != ADVANCE or known.option not in {b.option for b in self.plan.boxes}:
                self.plan.boxes.append(known)
        elif self._by_hand(piece):
            self.plan.other_boxes.append(option)
        if before == "bank" or (known is not None and known.question == ADVANCE):
            self.region = before  # the box answers there, it opens nothing

    def _choice(self, spot: int, option: str, before: Region) -> BoxPlace | None:
        """The answer that ticks a box, for the questions Pilao knows."""
        said, opened = words(option), region_of(option)
        asked = words(" ".join(self.recent))
        if (self.region != "group" or opened == "advance") and "avance" in f"{asked} {said}":
            question = next((r for r in reversed(self.recent) if "avance" in words(r)), "")
            wants = wants_advance(question, option)
            if wants is not None:
                return BoxPlace(spot, ADVANCE, ADVANCE_OPTIONS[0 if wants else 1])
        if said in ("oui", "non"):
            mine = re.search(r"\bpme\b", asked) and before in _OPEN | {self.mine}
            return BoxPlace(spot, SME, said.capitalize()) if mine else None
        if (number := lot_number(option)) and before in ("start", "alone"):
            return BoxPlace(spot, LOT, number)
        if opened == "alone" or (opened == self.mine and self.region != "group"):
            return BoxPlace(spot, ALONE, ALONE_OPTIONS[0])
        return None

    def _by_hand(self, piece: Piece) -> bool:
        """A box of the company's parts that no known question ticks: the company ticks it."""
        return (
            not piece.weak
            and len(piece.text) > 3
            and piece.text not in self.plan.other_boxes
            and region_of(piece.text) is None
            and amount_field(piece.text) is None
            and self.region in _ASKS | {self.mine}
        )

    def _place_amounts(self) -> None:
        """One amount of each kind, or none: an act that splits its price (phases, options) is
        filled by the company, from its price file."""
        kinds = [kind for _, kind in self.amounts]
        split = any(_SPLIT.search(words(piece.text)) for piece, _ in self.amounts)
        if split or len(set(kinds)) != len(kinds):
            self._left("amounts")
            return
        for piece, kind in self.amounts:
            self.plan.places.append(Place(piece.blank or 0, (kind,)))

    def read(self) -> Plan:
        yearly = False
        for index, piece in enumerate(self.pieces):
            if self.closed:
                break
            if piece.box is not None:
                self._box(piece)
            elif piece.blank is not None:
                self._blank(index, piece)
                yearly = yearly or bool(
                    _amount_of(piece)
                    and _YEARLY.search(words(" ".join([*self.recent, piece.text, piece.column])))
                )
            elif piece.text not in self.options:
                self._enter(piece.text, piece.cell)
                self.recent = [*self.recent[-2:], piece.text]
                self.heading = self.heading if piece.cell else piece.text
        self._place_amounts()
        self.plan.yearly = yearly and any(p.fields[:1] == ("ht",) for p in self.plan.places)
        return self.plan


def place(pieces: Sequence[Piece], individual: bool) -> Plan:
    """What goes in each blank of the act. ``individual``: a sole trader, whose own part is the
    one of a person."""
    return _Reader(pieces, individual).read()


# ---------- the file ------------------------------------------------------------------------

EXTENSIONS = ("docx", "doc", "odt", "rtf", "pdf")
_ACT = re.compile(r"\bae\b|\bacte (d )?engagement\b|\battri ?1\b")
_NOT_ACT = re.compile(r"\bannexe?s?\b|\banx ?\d*\b|\bdpgf\b|\bbpu\b|\bdqe\b|\bcctp\b|\bmodele\b")


_LOTS = re.compile(
    r"\blots?\s*(?:n\s*[°o]\s*s?\s*|num[ée]ros?\s*)?(\d{1,3}(?:\s*(?:,|et|ou|&)\s*\d{1,3})*)\b",
    re.IGNORECASE,
)


def lots_in(text: str) -> frozenset[str]:
    """The numbers of the lots a text names: « Lot 2 : vitrerie », « lots 2 et 5 », « 15 »."""
    named = " ".join(_LOTS.findall(text)) or (re.match(r"\s*\d{1,3}\b", text) or [""])[0]
    return frozenset(str(int(n)) for n in re.findall(r"\d+", named))


def act_lot(path: str) -> str | None:
    """The lot of a file: its name says it, or else its folders."""
    return next((n for part in reversed(path.split("/")) if (n := lot_number(part))), None)


def is_act(path: str, kind: str, source: str, confirmed: bool) -> bool:
    """An act Pilao may fill; the type chosen by a person comes first."""
    extension = path.rsplit(".", 1)[-1].lower()
    if confirmed:
        return kind == "ae" and extension in EXTENSIONS
    titled = kind == "ae" and source == "content" and extension in EXTENSIONS
    return names_act(path) or (titled and not _NOT_ACT.search(normalize(path.rsplit("/", 1)[-1])))


def names_act(path: str) -> bool:
    """A file named as the act itself: its annexes (prices, staff to take over) are not."""
    name, _, extension = path.rsplit("/", 1)[-1].rpartition(".")
    said = normalize(name)
    return extension.lower() in EXTENSIONS and bool(_ACT.search(said)) and not _NOT_ACT.search(said)
