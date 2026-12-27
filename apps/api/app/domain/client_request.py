"""What a client asks for on the marketplace (ADR-095). Pure rules.

The AI reads the text; the server keeps a number only when it is written there, the client
corrects, and the lines every company prices are made from what is left: all the quotes of a
request can then be compared. A regular work is priced over twelve months.
"""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.domain import towns
from app.domain.quote_import import Written, number_of
from app.domain.surface_hours import passes_per_year
from app.domain.trades import TRADES

Per = Literal["week", "month", "year", "once"]
MAX_SERVICES = 12
MAX_PER = {"week": 21, "month": 31, "year": 366, "once": 1}
MAX_SURFACE = 1_000_000
FAR_AHEAD = timedelta(days=730)
_TIMES = {"week": "semaine", "month": "mois", "year": "an"}


def _one_line(value: Any) -> Any:
    return " ".join(value.split()) if isinstance(value, str) else value


# ---------- the answer of the model ---------------------------------------------------------


class ServiceRead(BaseModel):
    label: str = Field(max_length=1000)
    times: float | None = None
    per: str | None = None


class QuestionRead(BaseModel):
    text: str = Field(max_length=1000)
    choices: list[str] = Field(default_factory=list, max_length=20)


class RequestReadOut(BaseModel):
    """The answer of the prompt ``lecture_demande``."""

    covered: bool = True
    trade: str | None = None
    title: str | None = None
    postal_code: str | None = None
    city: str | None = None
    surface: str | None = None  # as written: « 1 200 »
    details: list[str] = Field(default_factory=list, max_length=50)
    schedule: str | None = None
    starts_on: str | None = None
    services: list[ServiceRead] = Field(default_factory=list, max_length=60)
    question: QuestionRead | None = None

    @field_validator("postal_code", "surface", mode="before")
    @classmethod
    def _text(cls, value: Any) -> Any:
        return str(value) if isinstance(value, int | float) else value


# ---------- what is kept, then corrected by the client ---------------------------------------


class Service(BaseModel):
    label: str = Field(min_length=1, max_length=150)
    times: int = Field(default=1, ge=1)
    per: Per = "once"

    _label = field_validator("label", mode="before")(_one_line)

    @field_validator("per")
    @classmethod
    def _within(cls, value: Per, info: Any) -> Per:
        if info.data.get("times", 1) > MAX_PER[value]:
            raise ValueError("trop de passages")
        return value


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=200)
    choices: list[str] = Field(default_factory=list, max_length=4)


class Need(BaseModel):
    trade: str | None = None  # None: a work no company of Pilao does yet
    title: str = Field(min_length=1, max_length=150)
    postal_code: str | None = Field(default=None, max_length=5)
    city: str | None = Field(default=None, max_length=100)
    surface_m2: int | None = Field(default=None, ge=1, le=MAX_SURFACE)
    details: list[str] = Field(default_factory=list, max_length=12)
    schedule: str | None = Field(default=None, max_length=200)
    starts_on: date | None = None
    services: list[Service] = Field(min_length=1, max_length=MAX_SERVICES)
    question: Question | None = None
    answer: str | None = Field(default=None, max_length=200)

    _lines = field_validator("title", "city", "schedule", "answer", mode="before")(_one_line)

    @field_validator("trade")
    @classmethod
    def _trade(cls, value: str | None) -> str | None:
        return value if value in TRADES else None

    @field_validator("details")
    @classmethod
    def _details(cls, value: list[str]) -> list[str]:
        return [d[:100] for d in (_one_line(v) for v in value) if d]


def _numbers_written(value: str, written: Written) -> bool:
    return all(
        (n := number_of(token)) is not None and written.number(n)
        for token in re.findall(r"\d+(?:[.,]\d+)*", value)
    )


def _place(read: RequestReadOut, written: Written) -> tuple[str | None, str | None]:
    """The postal code and town it says; the code comes with the town when it has only one."""
    code = re.sub(r"\s", "", read.postal_code or "") or None
    name = _one_line(read.city) or None
    if code is not None and (not written.digits(code) or not towns.at(code)):
        code = None
    if name is not None and not written.words(name) and code is None:
        name = None
    town = towns.find(code, name) if code else None
    if town is not None:
        return town.postal_code, town.name
    if name is None:
        return code, None
    same = [t for t in towns.search(name, 100) if towns.find(t.postal_code, name) == t]
    if len(same) == 1:
        return same[0].postal_code, same[0].name
    return None, same[0].name if same else name[:100]


def _starts_on(text: str | None, today: date) -> date | None:
    try:
        day = date.fromisoformat((text or "").strip())
    except ValueError:
        return None
    return day if today <= day <= today + FAR_AHEAD else None


def _service(read: ServiceRead) -> Service | None:
    label = _one_line(read.label)[:150]
    if not label:
        return None
    per, times = read.per, read.times
    if per == "day" and times:
        per, times = "week", times * 7
    if per not in _TIMES or times is None or not 1 <= times <= MAX_PER[per] or times % 1:
        return Service(label=label)
    return Service.model_validate({"label": label, "times": int(times), "per": per})


def check(read: RequestReadOut, text: str, today: date) -> Need:
    """What the server keeps of the reading: ``text`` is all the client wrote and gave."""
    written = Written(text)
    title = _one_line(read.title or "")[:150] or "Votre demande"
    surface = number_of(read.surface)
    if surface is not None and not (1 <= surface <= MAX_SURFACE and written.number(surface)):
        surface = None
    code, city = _place(read, written)
    services = [s for s in map(_service, read.services) if s is not None][:MAX_SERVICES]
    asked = read.question
    question = None
    if asked is not None and _one_line(asked.text):
        choices = [c[:60] for c in map(_one_line, asked.choices) if c]
        question = Question(text=_one_line(asked.text)[:200], choices=choices[:4])
    return Need(
        trade=read.trade if read.covered else None,
        title=title,
        postal_code=code,
        city=city,
        surface_m2=None if surface is None else int(surface.to_integral_value()),
        details=[d for d in read.details if _numbers_written(d, written)][:12],
        schedule=(_one_line(read.schedule or "")[:200]) or None,
        starts_on=_starts_on(read.starts_on, today),
        services=services or [Service(label=title)],
        question=question,
    )


# ---------- the lines every company prices ---------------------------------------------------


@dataclass(frozen=True)
class RequestLine:
    id: str
    label: str
    unit: str
    quantity: Decimal
    passes: Decimal | None  # a year; None: done once
    surface_m2: int | None  # only on the main work, the surface is the whole place's


def rhythm(times: int, per: Per) -> str:
    if per == "once":
        return ""
    if per == "week" and times == 7:
        return "tous les jours"
    return f"{times} fois par {_TIMES[per]}"


def recurring(need: Need) -> bool:
    return any(s.per != "once" for s in need.services)


def lines_of(need: Need) -> list[RequestLine]:
    """A work done at least once a month is priced by the month, twelve of them; a rarer one by
    the visit; one done once by its surface, or as a whole. The surface given is that of the
    place: it goes to its main work, the first and most frequent, or to a work done alone."""
    out: list[RequestLine] = []
    often = [
        passes_per_year(s.times, s.per, None) if s.per != "once" else None for s in need.services
    ]
    main = max(range(len(often)), key=lambda i: (often[i] or Decimal(0), -i))
    for i, (service, passes) in enumerate(zip(need.services, often, strict=True)):
        surface = need.surface_m2 if i == main else None
        said = rhythm(service.times, service.per)
        label = f"{service.label} ({said})" if said else service.label
        if passes is None:
            unit, quantity = ("m²", Decimal(surface)) if surface else ("forfait", Decimal(1))
        elif passes >= 12:
            unit, quantity = "mois", Decimal(12)
        else:
            unit, quantity = "passage", passes
        out.append(RequestLine(str(i + 1), label, unit, quantity, passes, surface))
    return out


# ---------- the kind of place, and the client's contacts -------------------------------------

_PLACES: Sequence[tuple[str, str, str]] = (
    (
        "school",
        "école",
        r"(?<!auto )(?<!auto-)\b(ecoles?|groupes? scolaires?|colleges?|lycees?|creches?|maternelles?|universites?|periscolaires?)\b",
    ),
    (
        "housing",
        "copropriété",
        r"\b(coproprietes?|parties communes|syndics?|cages? d escalier|residences?|halls? d immeuble|immeubles?)\b",
    ),
    (
        "health",
        "local de santé",
        r"\b(cabinets? (medica\w+|dentaires?|infirmiers?|veterinaires?)|cliniques?|ehpad|hopita(l|ux)|pharmacies?|maisons? de sante|laboratoires?)\b",
    ),
    (
        "food",
        "restaurant ou hôtel",
        r"\b(restaurants?|hotels?|cuisines? professionnelles?|boulangeries?|brasseries?|cantines?)\b",
    ),
    (
        "shop",
        "commerce",
        r"\b(magasins?|boutiques?|commerces?|supermarches?|salons? de coiffure|centres? commercia(l|ux))\b",
    ),
    (
        "industry",
        "entrepôt ou atelier",
        r"\b(entrepots?|ateliers?|usines?|hangars?|locaux industriels|plateformes? logistiques?)\b",
    ),
    (
        "civic",
        "bâtiment public",
        r"\b(mairies?|gymnases?|salles? des fetes|mediatheques?|bibliotheques?|musees?|theatres?|centres? sociau?x?)\b",
    ),
    ("office", "bureaux", r"\b(bureaux?|open spaces?|coworking|sieges? socia(l|ux)|agences?)\b"),
    ("home", "logement", r"\b(maisons?|appartements?|logements?|studios?|villas?)\b"),
)
PLACE_LABELS = {code: label for code, label, _ in _PLACES}
_MANY = {
    "school": "écoles",
    "housing": "copropriétés",
    "health": "locaux de santé",
    "food": "restaurants ou hôtels",
    "shop": "commerces",
    "industry": "entrepôts ou ateliers",
    "civic": "bâtiments publics",
    "office": "bureaux",
    "home": "logements",
}


def works_done(count: int, place: str | None) -> str:
    """« 7 écoles déjà faites », « 1 commerce déjà fait »."""
    if place not in PLACE_LABELS:
        return f"{count} travaux déjà faits" if count > 1 else "1 travail déjà fait"
    ending = "e" if place in ("school", "housing") else ""
    if count > 1:
        return f"{count} {_MANY[place]} déjà fait{ending}s"
    if place == "office":
        return "des bureaux déjà faits"
    return f"1 {PLACE_LABELS[place]} déjà fait{ending}"


def _plain(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text)
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch)).casefold()
    return re.sub(r"[^a-z0-9-]+", " ", folded)


def place_kind(text: str) -> str | None:
    """« Nettoyage de l'école Jules-Ferry » → school: what makes two works alike."""
    plain = _plain(text)
    return next((code for code, _, pattern in _PLACES if re.search(pattern, plain)), None)


HIDDEN = "[masqué]"
_EMAIL = re.compile(r"[\w.+-]+\s?@\s?[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(
    r"(?<![\d.,])(?:(?:\+|00)33[\s.\-]?(?:\(0\)[\s.\-]?)?|0)[1-9](?:[\s.\-]?\d{2}){4}(?!\d)"
)


def mask_contacts(text: str) -> str:
    """The request as the companies read it: the client's phone and e-mail are given only to the
    one whose quote is accepted."""
    return _PHONE.sub(HIDDEN, _EMAIL.sub(HIDDEN, text))


def for_companies(need: Need) -> Need:
    """The same request without any contact, wherever the client wrote it."""
    said = {
        key: mask_contacts(value) if value else value
        for key, value in (("schedule", need.schedule), ("answer", need.answer))
    }
    return need.model_copy(
        update={
            **said,
            "title": mask_contacts(need.title),
            "details": [mask_contacts(d) for d in need.details],
            "services": [
                s.model_copy(update={"label": mask_contacts(s.label)}) for s in need.services
            ],
        }
    )
