"""« Qui a gagné avant » (US-2.6, ADR-096): among the contracts a public buyer signed, the
one that came before a notice, and the others.

Nothing is guessed: two titles are compared by what they speak of (offices, windows,
streets, drains…), and a contract that speaks of something else is only listed among the
buyer's others. The rules were set on one hundred real notices (docs/07 §4).
"""

import calendar
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from functools import lru_cache
from typing import Literal

from app.domain.tender_filter import plain

Source = Literal["decp", "boamp"]
CAMPAIGN = timedelta(days=120)  # the lots of one consultation are signed over some weeks
SAME_SIGNING = timedelta(days=200)  # one contract: awarded, signed, then published
AROUND = timedelta(days=400)  # the next contract is prepared while this one ends
MAX_BEFORE, MAX_OTHERS = 10, 10


@dataclass(frozen=True)
class Winner:
    name: str | None
    siret: str | None = None


@dataclass(frozen=True)
class Award:
    """One contract (one lot), as its source publishes it."""

    source: Source
    reference: str
    title: str
    signed_on: date | None = None
    months: int | None = None
    amount_cents: int | None = None
    # a framework agreement: the amount is the most the buyer may order, not what was paid
    ceiling: bool = False
    offers: int | None = None
    winners: tuple[Winner, ...] = ()
    cpv: str | None = None
    lot: str | None = None
    url: str | None = None
    note: str | None = None  # an award written in words, shown as written
    by_notice: bool = False  # only the day the award was published is known


@dataclass(frozen=True)
class Subject:
    """The notice (or the dossier) the question is about."""

    title: str
    buyer_name: str | None = None
    buyer_siret: str | None = None
    department: str | None = None
    cpv_codes: tuple[str, ...] = ()
    published_on: date | None = None


# ---------- what a title speaks of --------------------------------------------------------

_WORD = re.compile(r"[a-z]+")
# Words any title may hold: they do not tell one need from another
_EMPTY = frozenset(
    [
        "des",
        "les",
        "une",
        "aux",
        "dans",
        "sur",
        "pour",
        "par",
        "avec",
        "sans",
        "son",
        "ses",
        "leur",
        "leurs",
        "cette",
        "ces",
        "est",
        "sont",
        "dont",
        "ainsi",
        "que",
        "qui",
        "entre",
        "hors",
        "sous",
        "vers",
        "chez",
        "tout",
        "tous",
        "toute",
        "toutes",
        "divers",
        "diverses",
        "autre",
        "autres",
        "marche",
        "marches",
        "public",
        "publics",
        "publique",
        "publiques",
        "accord",
        "cadre",
        "lot",
        "lots",
        "contrat",
        "objet",
        "prestation",
        "prestations",
        "service",
        "services",
        "realisation",
        "execution",
        "mise",
        "oeuvre",
        "presente",
        "present",
        "consultation",
        "concerne",
        "concernant",
        "relatif",
        "relative",
        "porte",
        "commande",
        "commandes",
        "groupement",
        "procedure",
        "adaptee",
        "appel",
        "offres",
        "mono",
        "multi",
        "attributaire",
        "attributaires",
        "subsequent",
        "bons",
        "travaux",
        "mission",
        "fourniture",
        "fournitures",
        "acquisition",
        "livraison",
        "location",
        "ville",
        "commune",
        "mairie",
        "communal",
        "communale",
        "communaux",
        "communales",
        "municipal",
        "municipale",
        "municipaux",
        "municipales",
        "communaute",
        "agglomeration",
        "metropole",
        "departement",
        "departemental",
        "departementale",
        "departementaux",
        "departementales",
        "region",
        "regional",
        "conseil",
        "syndicat",
        "mixte",
        "territoire",
        "territoires",
        "collectivite",
        "centre",
        "site",
        "sites",
        "besoin",
        "besoins",
        "compte",
        "ensemble",
        "partie",
        "parties",
        "situe",
        "situes",
        "situees",
        "nord",
        "sud",
        "est",
        "ouest",
        "secteur",
        "secteurs",
        "zone",
        "zones",
        "annee",
        "annees",
        "ans",
        "mois",
        "duree",
        "renouvelable",
        "relance",
        "entretien",
        "maintenance",
        "hygiene",
        "courant",
        "courants",
        "regulier",
        "reguliers",
        "regulieres",
        "specifique",
        "specifiques",
        "lancement",
        "type",
        "types",
        "nouveau",
        "nouvelle",
    ]
)
_CLEANING = re.compile(
    r"^(?:bio|de)?net+oy(?:age|ages|er)$|^net+oiement$|^proprete$|^menag(?:e|er|ers|ere|eres)$"
)
# What cleaning is done to. The first one named in a title is what the contract is about
# (« nettoyage des toitures des bâtiments »: roofs); see ``same_contract``.
_BUILDINGS = {
    "local": r"loca(?:l|ux)|bats?|bat[ei]ments?|bureaux?|etablissements?|patrimoine|equipements?",
    "ecole": r"ecoles?|scolaires?|classes?|maternelles?|elementaires?|colleges?|lycees?|creches?",
    "sport": r"gymnases?|sporti(?:f|fs|ve|ves)|stades?|piscines?",
    "culture": r"culturels?|mediatheques?|bibliotheques?|musees?|theatres?",
    "soin": r"hopita(?:l|ux)|hospitaliers?|ehpad|cliniques?",
    "logement": r"immeubles?|residences?|logements?",
}
_SUBJECTS = {
    **_BUILDINGS,
    "vitre": r"vitres?|vitreries?|vitrees?",
    "voirie": r"voiries?|rues?|trottoirs?|balayage|chaussees?|urbaine?|urbains",
    "vert": r"verts?|jardins?|parcs?|debroussaillage|tonte|taille",
    "reseau": r"reseaux?|curage|assainissement|canalisations?|egouts?",
    "reservoir": r"reservoirs?|chateaux",
    "toiture": r"toitures?|toits?|terrasses|cheneaux|facades?",
    "plage": r"plages?",
    "cimetiere": r"cimetieres?",
    "parking": r"parkings?|stationnement",
    "sanitaire": r"sanitaires?|toilettes?|urinoirs?|uritrottoirs?",
    "nuisible": r"deratisation|desinsectisation|nuisibles?",
    "linge": r"linge|textiles?|blanchissage|vetements?",
    "produit": r"produits?|consommables?|materiels?",
    "dechet": r"dechets?|ordures|encombrants?|depots",
    "hotte": r"hottes?|extracteurs?|graisses?|ventilation|gaines",
    "industriel": r"industriels?|industrielle",
    "vehicule": r"vehicules?|bus|rames?",
    "neige": r"deneigement|hivernale",
    "tag": r"tags?|graffitis?",
    "voyage": r"voyage",
}
_SUBJECT_OF = [(name, re.compile(rf"^(?:{words})$")) for name, words in _SUBJECTS.items()]
_PHRASES = (
    # « nettoyage et vitrerie »: the buildings and their windows
    (
        re.compile(r"\b(nettoyage|proprete|menage|entretien) et (?:de )?(?:la )?vitrerie\b"),
        r"\1 locaux vitrerie",
    ),
    (re.compile(r"\bespaces? publi(?:c|cs|que|ques)\b"), " voirie "),
    (re.compile(r"\bvoies publiques\b"), " voirie "),
    (re.compile(r"\bparc (?:des? )?(vehicules?|automobiles?)\b"), r" \1 "),
    (re.compile(r"\bfontaines? de nettoyage\b"), " fontaine "),  # a machine
    (re.compile(r"\baires? d.accueil\b"), " voyage "),
    (re.compile(r"\bespaces? (?:verts?|naturels?)\b"), " verts "),
    (re.compile(r"\bnon ([a-z]+)"), r"non\1"),  # « non surveillés » is the opposite
    (re.compile(r"\bparties communes\b"), " immeubles "),
)


# Building works: never the cleaning of what they build
_WORKS = frozenset(
    ["demolition", "construction", "reconstruction", "refection", "renovation", "rehabilitation"]
)
_ANYWHERE = re.compile(r"\bsites?\b|\bbio")
_EXCEPT = re.compile(r"\bhors(?: les?| la| des?| du)? ([a-z]+)")


@dataclass(frozen=True)
class _Said:
    cleaning: bool
    subjects: tuple[str, ...]  # in the order they are said
    words: frozenset[str]  # the other words, singular
    excluded: frozenset[str] = frozenset()  # « hors collèges »


def _singular(word: str) -> str:
    return word[:-1] if len(word) > 4 and word[-1] in "sx" else word


def _subject(word: str) -> str | None:
    return next((name for name, known in _SUBJECT_OF if known.match(word)), None)


@lru_cache(maxsize=4096)
def _read(title: str, buyer: str | None) -> _Said:
    text = plain(title)
    for pattern, said in _PHRASES:
        text = pattern.sub(said, text)
    excluded = {s for w in _EXCEPT.findall(text) if (s := _subject(w))}
    text = _EXCEPT.sub(" ", text)
    own = set(_WORD.findall(plain(buyer or "")))
    cleaning, upkeep, after_building = False, False, False
    subjects: list[str] = []
    words: set[str] = set()
    for word in _WORD.findall(text):
        subject = _subject(word)
        # « équipements sportifs », « bâtiments scolaires »: the second word says which ones
        if after_building and subject in _BUILDINGS and subject != "local":
            subjects.remove("local")
        after_building = subject == "local" and subject not in subjects
        if _CLEANING.match(word):
            cleaning = True
        elif subject is not None:
            if subject not in subjects:
                subjects.append(subject)
        elif word == "entretien":
            upkeep = True
        elif len(word) > 2 and word not in _EMPTY and word not in own:
            words.add(_singular(word))
    if upkeep and subjects and subjects[0] in _BUILDINGS:
        cleaning = True  # « entretien des locaux »
    if cleaning and not subjects and (not words or _ANYWHERE.search(text)):
        subjects = ["local"]  # « nettoyage des sites », « bionettoyage »
    left_out = frozenset(excluded - set(subjects))
    return _Said(cleaning, tuple(subjects), frozenset(words), left_out)


def _overlap(a: frozenset[str], b: frozenset[str]) -> float:
    return len(a & b) / min(len(a), len(b)) if a and b else 0.0


def same_contract(subject: Subject, title: str, cpv: str | None = None) -> bool:
    """Whether a contract of the same buyer answers the same need as the notice."""
    wanted = _read(subject.title, subject.buyer_name)
    past = _read(title, subject.buyer_name)
    if (cpv or "").startswith("9091") and "desinfection" not in past.words:
        past = replace(past, cleaning=True)  # the code of the cleaning of buildings
    if not (wanted.cleaning or past.cleaning):
        return _overlap(wanted.words, past.words) >= 0.5
    if not wanted.subjects or not past.subjects:
        return False
    about, was_about = wanted.subjects[0], past.subjects[0]
    if was_about in wanted.excluded or (past.words - wanted.words) & _WORKS:
        return False
    if (about == "produit") != (was_about == "produit"):
        return False  # supplies on one side, a service on the other
    if wanted.cleaning != past.cleaning:
        # « balayage de la voirie » is not said to be cleaning; « désinfection » is no cleaning
        return about == was_about and about not in _BUILDINGS
    covered = was_about in wanted.subjects or (
        "local" in wanted.subjects and was_about in _BUILDINGS
    )
    # a notice about streets or roofs needs a contract that speaks of them; one about
    # buildings is also answered by the lot of their windows
    plainly = about in _BUILDINGS or about == "vitre" or about in past.subjects
    return covered and plainly


def _closeness(subject: Subject, title: str) -> float:
    """From 0 to 1, how near two titles are, to choose among the same needs."""
    wanted = _read(subject.title, subject.buyer_name)
    past = _read(title, subject.buyer_name)
    a, b = set(wanted.subjects), set(past.subjects)
    subjects = len(a & b) / len(a | b) if a | b else 1.0
    if wanted.words and past.words:
        words = _overlap(wanted.words, past.words)
    else:
        words = max(0.3, 1 - 0.15 * len(wanted.words | past.words))
    return (subjects + words) / 2


def search_words(title: str, buyer: str | None) -> tuple[str, ...]:
    """The words asked to the sources: the trade for cleaning, else the longest ones."""
    said = _read(title, buyer)
    if said.cleaning:
        return ("nettoyage", "proprete", "menage")
    return tuple(sorted(said.words, key=lambda w: (-len(w), w))[:2])


def cpv_groups(codes: Iterable[str]) -> tuple[str, ...]:
    """« 90911200 » → « 909 »: the family, as buyers do not pick the finest code the same
    way twice."""
    return tuple(dict.fromkeys(c[:3] for c in codes if re.match(r"\d{8}", c)))[:4]


# ---------- dates, order ------------------------------------------------------------------


def ends_on(signed: date | None, months: int | None) -> date | None:
    if signed is None or not months:
        return None
    index = signed.month - 1 + months
    year, month = signed.year + index // 12, index % 12 + 1
    return date(year, month, min(signed.day, calendar.monthrange(year, month)[1]))


def sort_awards(subject: Subject, awards: Sequence[Award]) -> tuple[list[Award], list[Award]]:
    """The contract before this notice (every lot of it), then the buyer's others: the same
    need first, then the most recent."""
    today = subject.published_on or date.max
    past = [a for a in awards if a.signed_on is not None and a.signed_on <= today]
    same = [a for a in past if same_contract(subject, a.title, a.cpv)]

    def signed(a: Award) -> date:
        return a.signed_on or date.min

    def rank(a: Award) -> tuple[float, date]:
        value, end = _closeness(subject, a.title), ends_on(a.signed_on, a.months)
        if end is not None and subject.published_on is not None:
            left = end - subject.published_on
            value += 0.3 * (left >= -AROUND) + 0.2 * (abs(left) <= AROUND)
        return round(value, 1), signed(a)

    before: list[Award] = []
    if same:
        last = max(same, key=rank)
        before = [a for a in same if abs(signed(a) - signed(last)) <= CAMPAIGN]
    kept = {id(a) for a in before}
    others = [a for a in past if id(a) not in kept]
    likes = {id(a) for a in same}
    others.sort(key=lambda a: (id(a) in likes, signed(a)), reverse=True)
    before.sort(key=_lot_order)
    return before[:MAX_BEFORE], others[:MAX_OTHERS]


def _lot_order(a: Award) -> tuple[date, int]:
    number = re.search(r"\d+", a.lot or "") or re.search(r"(?i)\blot\W{0,4}n?\W{0,3}(\d+)", a.title)
    digits = re.search(r"\d+", number.group()) if number else None
    return (a.signed_on or date.min, int(digits.group()) if digits else 0)


def _same_winner(a: Award, b: Award) -> bool:
    def names(x: Award) -> set[str]:
        return {re.sub(r"[^a-z0-9]", "", plain(w.name)) for w in x.winners if w.name}

    def numbers(x: Award) -> set[str]:
        return {w.siret[:9] for w in x.winners if w.siret}

    return bool(names(a) & names(b)) or bool(numbers(a) & numbers(b))


def _same_amount(a: Award, b: Award) -> bool:
    if a.amount_cents is None or b.amount_cents is None:
        return False
    return abs(a.amount_cents - b.amount_cents) <= max(100, a.amount_cents // 200)


def _numbers(title: str) -> frozenset[str]:
    return frozenset(re.findall(r"\d+", title))


def _twice(a: Award, b: Award) -> bool:
    """The same line published twice, a letter or a date apart. Two lots won by the same
    company for the same amount have other numbers in their titles."""
    if a.signed_on is None or b.signed_on is None or not _same_winner(a, b):
        return False
    if not _same_amount(a, b) or abs(a.signed_on - b.signed_on) > timedelta(days=30):
        return False
    numbers = _numbers(a.title), _numbers(b.title)
    if all(numbers) and numbers[0] != numbers[1]:
        return False
    texts = [re.sub(r"[^a-z0-9]", "", plain(x.title)) for x in (a, b)]
    return (
        texts[0] == texts[1]
        or _overlap(_read(a.title, None).words, _read(b.title, None).words) >= 0.6
    )


def tidy(awards: Iterable[Award]) -> list[Award]:
    kept: list[Award] = []
    for award in awards:
        if not any(_twice(known, award) for known in kept):
            kept.append(award)
    return kept


def clean_title(raw: str) -> str:
    text = re.sub(r"<[^>]{1,20}>|\\n", " ", raw).replace("\ufffd", "?")
    return " ".join(re.sub(r"^\s*INX\s+", "", text).split())


def merge(first: Sequence[Award], second: Sequence[Award]) -> list[Award]:
    """Both lists, a contract found in both kept once, with what the other one adds."""
    merged = list(first)
    for award in second:
        for i, known in enumerate(merged[: len(first)]):
            near = (
                known.signed_on is not None
                and award.signed_on is not None
                and abs(known.signed_on - award.signed_on) <= SAME_SIGNING
            )
            unknown = known.amount_cents is None or award.amount_cents is None
            if near and (_same_amount(known, award) or (unknown and _same_winner(known, award))):
                merged[i] = replace(
                    known,
                    months=known.months or award.months,
                    offers=known.offers or award.offers,
                    amount_cents=known.amount_cents or award.amount_cents,
                    winners=known.winners or award.winners,
                )
                break
        else:
            merged.append(award)
    return merged
