"""What the assistant says and understands, without any AI (ADR-069).

The model never gets raw cents or dates: it is bad at both. Pilao gives it figures ready to say
(« 936,00 € », « mardi 22 décembre 2026 »), the days that people name (« cette semaine »), and
checks that an answer holds no figure Pilao did not give.
"""

import re
import uuid
from calendar import monthrange
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Any
from urllib.parse import parse_qs, urlsplit

from app.domain.crm import normalize_name
from app.domain.speech import said_forms

DAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MONTHS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)


# ---------- ready to say -------------------------------------------------------------------


def euros(cents: int | None) -> str | None:
    if cents is None:
        return None
    text = f"{abs(cents) / 100:,.2f}".replace(",", " ").replace(".", ",")
    return f"{'-' if cents < 0 else ''}{text} €"


def percent(bp: int | None) -> str | None:
    if bp is None:
        return None
    return f"{bp / 100:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " %"


def written_day(day: date) -> str:
    """« 12 mars 2025 »."""
    return f"{'1er' if day.day == 1 else day.day} {MONTHS[day.month - 1]} {day.year}"


def long_day(day: date | None) -> str | None:
    return None if day is None else f"{DAYS[day.weekday()]} {written_day(day)}"


def long_month(month: str) -> str:
    """« 2026-12 » as « décembre 2026 »."""
    year, number = month.split("-")
    return f"{MONTHS[int(number) - 1]} {year}"


def duration(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h {rest:02d}" if rest else f"{hours} h"


def storable(value: Any) -> Any:
    """What a person or a model typed, without the characters no database keeps (NUL, half of
    an emoji): a call must not fail on them."""
    if isinstance(value, str):
        return value.encode("utf-8", "ignore").decode().replace("\x00", "")
    if isinstance(value, dict):
        return {storable(k): storable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [storable(v) for v in value]
    return value


# ---------- the days people name -----------------------------------------------------------


def _month(year: int, month: int) -> tuple[date, date]:
    year, month = (year + (month - 1) // 12, (month - 1) % 12 + 1)
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def days_named(today: date) -> dict[str, tuple[str, str]]:
    """The first and last day of each period a person names, for the model to copy."""
    monday = today - timedelta(days=today.weekday())
    week = timedelta(days=7)
    spans = {
        "aujourd'hui": (today, today),
        "hier": (today - timedelta(days=1),) * 2,
        "demain": (today + timedelta(days=1),) * 2,
        "cette semaine": (monday, monday + timedelta(days=6)),
        "la semaine dernière": (monday - week, monday - timedelta(days=1)),
        "la semaine prochaine": (monday + week, monday + week + timedelta(days=6)),
        "ce mois": _month(today.year, today.month),
        "le mois dernier": _month(today.year, today.month - 1),
        "le mois prochain": _month(today.year, today.month + 1),
        "cette année": (date(today.year, 1, 1), date(today.year, 12, 31)),
    }
    for n, name in enumerate(DAYS):  # the coming one, today included
        day = today + timedelta(days=(n - today.weekday()) % 7)
        spans[name] = (day, day)
    return {k: (a.isoformat(), b.isoformat()) for k, (a, b) in spans.items()}


# ---------- which record -------------------------------------------------------------------

_FILLER = frozenset(
    [
        "annonce",
        "annonces",
        "le",
        "la",
        "les",
        "l",
        "un",
        "une",
        "de",
        "du",
        "des",
        "d",
        "et",
        "a",
        "au",
        "aux",
        "en",
        "chez",
        "pour",
        "sur",
        "mon",
        "ma",
        "mes",
        "notre",
        "nos",
        "ce",
        "cet",
        "cette",
        "chantier",
        "chantiers",
        "devis",
        "facture",
        "factures",
        "client",
        "cliente",
        "clients",
        "contrat",
        "contrats",
        "commande",
        "commandes",
        "fournisseur",
        "fournisseurs",
        "dossier",
        "dossiers",
        "consultation",
        "marche",
        "appel",
        "offres",
        "offre",
        "numero",
        "n",
        "no",
    ]
)


_HERE = frozenset(
    [
        "ci",
        "ici",
        "celui",
        "celle",
        "ouvert",
        "ouverte",
        "ecran",
        "page",
        "fiche",
        "analyse",
        "actuel",
        "actuelle",
        "courant",
        "affiche",
        "affichee",
    ]
)


def this_one(text: str) -> bool:
    """« ce dossier », « le devis », « cette analyse » : no name, the one being looked at."""
    words = normalize_name(text).split()
    return bool(words) and all(w in _FILLER or w in _HERE for w in words)


def said_words(text: str) -> str:
    """The words that name a record: « le chantier Dupont » is « dupont ». When nothing else is
    said, the words as they are."""
    words = normalize_name(text).split()
    return " ".join(w for w in words if w not in _FILLER) or " ".join(words)


_SIGN = r"sign[éèe](?:es|e|s)?"
_SIGNED = re.compile(rf"\b{_SIGN}\b", re.IGNORECASE)
_NOT_SIGNED = re.compile(rf"\b(?:non|pas(?:\s+encore)?)\s+{_SIGN}\b", re.IGNORECASE)
_SIGNATURE = re.compile(
    rf"(?:\b(?:l[ae]\s+)?(?:copie|version|exemplaire)\s+)?\b{_SIGN}\b"
    r"(?:\s+par(?:\s+l[ea]\s+cliente?)?\b)?",
    re.IGNORECASE,
)


def signed_said(text: str) -> bool:
    """« le devis signé »: the copy its client signed."""
    return bool(_SIGNED.search(text)) and not _NOT_SIGNED.search(text)


def unsigned(text: str) -> str:
    """The same words without the signature: they name the record."""
    return " ".join(_SIGNATURE.sub(" ", text).split())


# how each kind of record is called; « marché » and « offre » alone are said of anything
_KINDS = {
    "quote": ("devis",),
    "invoice": ("facture", "factures", "avoir"),
    "contract": ("contrat", "contrats"),
    "project": ("chantier", "chantiers"),
    "order": ("commande", "commandes"),
    "client": ("client", "cliente", "clients"),
    "bid": ("dossier", "dossiers", "consultation", "appel d offres", "appel d offre"),
    "agent": ("agent", "agents", "salarie"),
    "product": ("article", "articles", "produit", "produits"),
    "supplier": ("fournisseur", "fournisseurs"),
}


def kind_said(text: str) -> str | None:
    """The kind of record the words name (« le devis Dupont »); None for none, or for two."""
    said = f" {normalize_name(text)} "
    kinds = [k for k, words in _KINDS.items() if any(f" {w} " in said for w in words)]
    return kinds[0] if len(kinds) == 1 else None


def holds_words(words: str, texts: Iterable[str | None]) -> bool:
    """These words, whole and side by side: « Dupont » is in « Dupont SA », not « Duponteau »."""
    return f" {words} " in f" {normalize_name(' '.join(t for t in texts if t))} "


_UNITS = {
    "m2": "m²",
    "metre carre": "m²",
    "metres carres": "m²",
    "m3": "m³",
    "metre cube": "m³",
    "metres cubes": "m³",
    "ml": "ml",
    "metre lineaire": "ml",
    "metres lineaires": "ml",
    "heure": "heure",
    "heures": "heure",
    "h": "heure",
    "jour": "jour",
    "jours": "jour",
    "forfait": "forfait",
    "forfaits": "forfait",
    "u": "u",
    "unite": "u",
    "unites": "u",
    "piece": "u",
    "pieces": "u",
    "passage": "passage",
    "passages": "passage",
    "mois": "mois",
}


def unit_of(said: str | None) -> str | None:
    """The unit of a quote line as people say it (« m2 », « heures »); None when unknown."""
    text = (said or "").strip()
    if text in ("m²", "m³"):
        return text
    return _UNITS.get(normalize_name(text))


@lru_cache(maxsize=20_000)  # the same words come back from a record to the next
def _near(word: str, other: str) -> bool:
    """The two quick ratios are never under the real one: most words stop there."""
    m = SequenceMatcher(None, word, other)
    return m.real_quick_ratio() >= 0.75 and m.quick_ratio() >= 0.75 and m.ratio() >= 0.75


def close_enough(said: str, texts: Iterable[str | None]) -> bool:
    """Every word said is nearly a word of the texts: a name heard or typed a little wrong."""
    words = said_words(said).split()
    known = normalize_name(" ".join(t for t in texts if t)).split()
    return bool(words) and all(any(_near(word, other) for other in known) for word in words)


def ref_of(row_id: uuid.UUID) -> str:
    """The short reference of a record, that the model gives back to say which one."""
    return f"r-{row_id.hex[:8]}"


def ref_in(text: str) -> str | None:
    found = re.fullmatch(r"\s*r-([0-9a-f]{8})\s*", text, re.IGNORECASE)
    return found.group(1).lower() if found else None


_SCREENS = {
    "crm/clients": "client",
    "crm/devis": "quote",
    "crm/contrats": "contract",
    "crm/chantiers": "project",
    "crm/commandes": "order",
    "crm/factures": "invoice",
    "dossiers": "bid",
}
_SCREEN = re.compile(rf"/({'|'.join(_SCREENS)})/([0-9a-f-]{{36}})(?:[?#].*)?")
_FILE = re.compile(r"/fichier/([0-9a-f-]{36})(?:[?#].*)?")


def screen_for(kind: str, row_id: uuid.UUID) -> str:
    """The page of a record: ``screen_of`` the other way."""
    return f"/{next(path for path, k in _SCREENS.items() if k == kind)}/{row_id}"


def file_of(page: str | None) -> uuid.UUID | None:
    """The file someone is looking at (ADR-082)."""
    found = _FILE.fullmatch(page or "")
    try:
        return uuid.UUID(found.group(1)) if found else None
    except ValueError:
        return None


def chapter_in(page: str | None) -> uuid.UUID | None:
    """The chapter of the memoir open on the screen (ADR-106)."""
    try:
        return uuid.UUID(parse_qs(urlsplit(page or "").query)["chapitre"][0])
    except (KeyError, ValueError):
        return None


def screen_of(page: str | None) -> tuple[str, str] | None:
    """The record of the screen someone is on: « ce chantier »."""
    found = _SCREEN.fullmatch(page or "")
    if found is None:
        return None
    try:
        return _SCREENS[found.group(1)], str(uuid.UUID(found.group(2)))
    except ValueError:
        return None


# ---------- no figure of its own -----------------------------------------------------------

_FIGURE = re.compile(r"(\d+(?:[\s\u00a0\u202f.]\d{3})*(?:[.,]\d+)?)\s*(€|euros?\b|%|pour ?cent\b)")


def _figures(text: str) -> list[tuple[str, str]]:
    """The amounts and rates of a text: as written, and as a number with its kind."""
    out = []
    for number, unit in _FIGURE.findall(text):
        plain = re.sub(r"[\s\u00a0\u202f]", "", number)
        plain = re.sub(r"\.(?=\d{3}(?:\D|$))", "", plain).replace(",", ".")
        kind = "%" if unit in ("%",) or unit.startswith("pour") else "€"
        out.append((f"{number} {unit}", f"{float(plain):.2f}{kind}"))
    return out


def unknown_figures(answer: str, given: Iterable[str]) -> list[str]:
    """The amounts and rates of an answer that are in nothing Pilao gave nor the person said."""
    known = {value for text in given for form in said_forms(text) for _, value in _figures(form)}
    return [shown for shown, value in _figures(answer) if value not in known]


_PHONE = re.compile(r"(?<!\d)(?:\+33\s?|0)[1-9](?:[\s.\-\u00a0\u202f]?\d{2}){4}(?!\d)")


def unknown_phones(answer: str, given: Iterable[str]) -> list[str]:
    """The same for the phone numbers: one wrong digit is someone else's."""
    known = [re.sub(r"\D", "", form) for text in given for form in said_forms(text)]
    return [
        phone
        for phone in _PHONE.findall(answer)
        if not any(re.sub(r"\D", "", phone)[-9:] in digits for digits in known)
    ]


_NUMBER_SAID = re.compile(r"\d+(?:[\s\u00a0\u202f.]\d{3})*(?:[.,]\d+)?")


def digits_said(answer: str, texts: Iterable[str]) -> bool:
    """Every number of the answer is in the person's words, however it is spaced (« 04 78 » for
    « 0478 », « 850 000 » for « 850 mille »)."""
    heard = [re.sub(r"\D", "", form) for said in texts for form in said_forms(said)]
    return all(any(n in digits for digits in heard) for n in re.findall(r"\d+", answer))


def number_said(value: Decimal, texts: Iterable[str]) -> bool:
    """The person gave this number, whatever its spaces and its comma, in digits or in words."""
    for text in (form for said in texts for form in said_forms(said)):
        for number in _NUMBER_SAID.findall(text):
            plain = re.sub(r"[\s\u00a0\u202f]", "", number)
            plain = re.sub(r"\.(?=\d{3}(?:\D|$))", "", plain).replace(",", ".")
            if Decimal(plain) == value:
                return True
    return False


_CLOCK = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(?:heures?|hrs?|h)(?![a-zà-ÿ])\s*(?:et\s+(demie?|quart)|(\d{1,2})(?!\d|[.,]\d))?"
)
_PARTS = {"demi": 30, "demie": 30, "quart": 15}
_MINUTES = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:minutes?|mins?|mn)\b")
_LESS_THAN_ONE = (
    (re.compile(r"\b(?:3|trois)\s+quarts?\s+d.heure"), 45),
    (re.compile(r"\b(?:demi[\s-]*heure|1/2\s*h)"), 30),
    (re.compile(r"(?<!3 )(?<!trois )\bquart\s+d.heure"), 15),
)


def _minutes_said(text: str) -> list[Decimal]:
    out = []
    for hours, part, minutes in _CLOCK.findall(text):
        whole = Decimal(hours.replace(",", ".")) * 60
        out.append(whole + (_PARTS[part] if part else int(minutes or 0)))
    rest = _CLOCK.sub(" ", text)
    out += [Decimal(m.replace(",", ".")) for m in _MINUTES.findall(rest)]
    out += [Decimal(minutes) for said, minutes in _LESS_THAN_ONE if said.search(text)]
    return out


def hours_said(value: Decimal, texts: Iterable[str]) -> bool:
    """The person gave this time, as people say it: « 2 h 30 », « deux heures et demie », « 45
    minutes », « 2,5 h ». Half a minute apart is the same (20 minutes: 0,33 h)."""
    for text in (form.lower() for said in texts for form in said_forms(said)):
        times = _minutes_said(re.sub(r"\bune\s+heure", "1 heure", text))
        if any(abs(time - value * 60) <= Decimal("0.5") for time in times):
            return True
    return False
