"""A plate, a label, a safety sheet or a CV, read to fill one line of the profile (ADR-101).

The model says what it read; the server keeps what the file really says. A name, a type or a use
may be deduced (« autolaveuse », on a plate that only has a model) and is then to check; a brand,
a model, a noise, a standard, a date, a name of person never are. Of a CV, only what a buyer asks:
an address, a phone, an e-mail or a birth date read by mistake is thrown away.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_CEILING, Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.domain.company_names import bare
from app.domain.company_sources import same_thing
from app.domain.crm import normalize_name
from app.domain.quote_import import Written, _as_text, _day, _fold, _words, number_of

Kind = Literal["equipment", "product", "person"]
KINDS: tuple[Kind, ...] = ("equipment", "product", "person")
QUIETEST, LOUDEST = 30, 130  # dB(A) of a cleaning machine: outside, another figure of the sheet
MAX_WORKSITES = 3

CHECK_PHOTO = "Lu sur une photo : vérifiez chaque case."
NOTHING = "Pilao n'a rien trouvé dans ce fichier : remplissez les cases à la main."
DEDUCED = "Pas écrit tel quel dans le fichier : à vérifier."
COUNTED = "Compté depuis {}, la première année écrite dans le CV : à vérifier."
COUNTED_HERE = "Compté depuis {}, son arrivée chez vous d'après le CV : à vérifier."
FILE_SAYS = "Le fichier dit : {}."
PRIVATE = (
    "Ce CV montre une adresse, un téléphone ou une date de naissance : gardez plutôt une version "
    "sans, un acheteur n'en a pas besoin."
)
_ABOUT = {
    "equipment": "Ce fichier parle plutôt d'une machine : vérifiez tout.",
    "product": "Ce fichier parle plutôt d'un produit : vérifiez tout.",
    "person": "Ce fichier parle plutôt d'une personne : vérifiez tout.",
}


class SheetRead(BaseModel):
    """The answer of the prompt ``lecture_fiche``: everything as it is written."""

    kind: Literal["equipment", "product", "person", "other"] = "other"
    name: str | None = None
    category: str | None = None
    brand: str | None = None
    model: str | None = None
    noise_db: str | None = None
    usage: str | None = None
    standard: str | None = None
    sheet_date: str | None = None
    job_title: str | None = None
    experience_years: int | None = None
    first_year: int | None = None
    company_year: int | None = None
    diplomas: list[str] = Field(default_factory=list, max_length=60)
    worksites: list[str] = Field(default_factory=list, max_length=60)
    shows_private: bool = False

    @field_validator(
        "name", "category", "brand", "model", "noise_db", "usage", "standard", "sheet_date",
        "job_title", mode="before",
    )  # fmt: skip
    @classmethod
    def _text(cls, value: Any) -> Any:
        return _as_text(value)

    @field_validator("kind", mode="before")
    @classmethod
    def _kind(cls, value: Any) -> Any:
        return value if value in KINDS else "other"

    @field_validator("diplomas", "worksites", mode="before")
    @classmethod
    def _list(cls, value: Any) -> Any:
        if value is None:
            return []
        items = value if isinstance(value, list) else [value]
        return [text for v in items if (text := _as_text(v)) and isinstance(text, str)]

    @field_validator("shows_private", mode="before")
    @classmethod
    def _flag(cls, value: Any) -> Any:
        return bool(value)


@dataclass(frozen=True)
class Note:
    """Something to check, shown in yellow beside its field (« file »: the whole reading)."""

    on: str
    text: str


@dataclass
class Found:
    values: dict[str, Any] = field(default_factory=dict)  # by field of the profile's form
    notes: list[Note] = field(default_factory=list)

    def tell(self, on: str, text: str) -> None:
        self.notes.append(Note(on, text))


# ---------- what the file says ------------------------------------------------------------------


class _Source(Written):
    def says(self, value: str) -> bool:
        """Every word, or the same letters side by side (« SC 351 » for « SC351 »)."""
        wanted = _words(value)
        if self.text is None or not wanted:
            return bool(value.strip()) and self.text is None
        return self.exact(value) or wanted <= self._words


def checked(read: SheetRead, kind: Kind, text: str | None, company: str, today: date) -> Found:
    """What is kept of a reading, and what to check. ``text`` is None for a photo: there is
    nothing to compare with, everything is to check."""
    found, source = Found(), _Source(text)
    if kind == "person":
        _person(found, read, source, company, today)
    else:
        _article(found, read, source, kind, today)
    if not found.values:
        found.notes = [Note("file", NOTHING)]
    elif read.kind not in (kind, "other"):
        found.tell("file", _ABOUT[read.kind])
    elif text is None:
        found.tell("file", CHECK_PHOTO)
    return found


def _article(found: Found, read: SheetRead, source: _Source, kind: Kind, today: date) -> None:
    machine = kind == "equipment"
    for name in ("name", "category" if machine else "usage"):
        value = getattr(read, name)
        if not value:
            continue
        found.values[name] = value[:300]
        if not source.words(value):
            found.tell(name, DEDUCED)
    for name in ("brand", "model") if machine else ("brand", "model", "standard"):
        value = getattr(read, name)
        if value and source.says(value):
            found.values[name] = value[:300]
    if machine:
        noise = number_of(read.noise_db)
        if noise is not None and QUIETEST <= noise <= LOUDEST and source.number(noise):
            found.values["noise_db"] = int(noise.to_integral_value(ROUND_CEILING))
        return
    day = _day(read.sheet_date)
    if day and date(1990, 1, 1) <= day <= today and source.day(day):
        found.values["sheet_date"] = day


# ---------- a person -----------------------------------------------------------------------------

_PRIVATE = re.compile(
    r"\S@\S"
    r"|(?:\+33\s?|\b0)[1-9](?:[ .\-]?\d{2}){4}\b"
    r"|\bnee?\s+le\b|\bne\(e\)|date de naissance|situation (?:de famille|familiale)|nationalite"
    r"|\b\d{1,4}\s*(?:bis|ter)?,?\s+(?:rue|avenue|boulevard|bd|chemin|impasse|allees?|place|route"
    r"|quai|cours|square|lotissement)\b"
)


def is_private(text: str) -> bool:
    return bool(_PRIVATE.search(_fold(text)))


def _person(found: Found, read: SheetRead, source: _Source, company: str, today: date) -> None:
    if read.name and source.says(read.name) and not is_private(read.name):
        found.values["name"] = read.name[:300]
    if read.job_title and source.words(read.job_title) and not is_private(read.job_title):
        found.values["job_title"] = read.job_title[:300]
    _years(found, read, source, company, today)
    for name, joint, most in (("diplomas", ", ", 60), ("worksites", " ; ", MAX_WORKSITES)):
        said = [t for t in getattr(read, name) if source.words(t) and not is_private(t)][:most]
        if said:
            found.values[name] = joint.join(said)[:2000]
    if read.shows_private or is_private(source.text or ""):
        found.tell("cv_file_id", PRIVATE)


def _years(found: Found, read: SheetRead, source: _Source, company: str, today: date) -> None:
    """The experience the CV says, or the years since the first one it writes."""

    def since(year: int | None) -> int | None:
        known = year is not None and 1950 <= year < today.year and source.number(Decimal(year))
        return today.year - year if known and year is not None else None

    said = read.experience_years
    counted = since(read.first_year)
    if said is not None and 0 < said <= 70 and source.number(Decimal(said)):
        found.values["years_total"] = said
    elif counted is not None and counted <= 70:
        found.values["years_total"] = counted
        found.tell("years_total", COUNTED.format(read.first_year))
    here = since(read.company_year)
    ours = _words(bare(company))
    if here is None or not ours or not (source.text is None or ours <= _words(source.text)):
        return
    if here <= found.values.get("years_total", 70):
        found.values["years_company"] = here
        found.tell("years_company", COUNTED_HERE.format(read.company_year))


# ---------- the line that is already there --------------------------------------------------------


@dataclass(frozen=True)
class Known:
    """A line of the profile, or an article of the stock."""

    id: Any
    name: str
    brand: str | None = None
    model: str | None = None


def _tight(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", _fold(text or ""))


def same_line(kind: Kind, values: Mapping[str, Any], lines: Sequence[Known]) -> Any | None:
    """The line that is about the same machine, product or person."""
    name = str(values.get("name") or "")
    if kind == "person":
        wanted = sorted(normalize_name(name).split())
        same = (k.id for k in lines if wanted and sorted(normalize_name(k.name).split()) == wanted)
        return next(same, None)
    brand, model = _tight(values.get("brand")), _tight(values.get("model"))
    free = [k for k in lines if not (brand and k.brand and _tight(k.brand) != brand)]
    if model:
        for k in free:
            if _tight(k.model) == model:
                return k.id
        for k in free:
            if not k.model and len(model) > 2 and _named(model, k.name):
                return k.id
    wanted_name = same_thing(name)
    for k in free:
        if wanted_name and not (model and k.model) and same_thing(k.name) == wanted_name:
            return k.id
    return None


def _named(model: str, name: str) -> bool:
    """« Autolaveuse Nilfisk SC351 », « Nilfisk SC 351 »: the model, whole, in the name."""
    words = [w for w in re.split(r"[^a-z0-9]+", _fold(name)) if w]
    joined = ("".join(words[i:j]) for i in range(len(words)) for j in range(i + 1, i + 4))
    return model in joined


def completed(
    before: Mapping[str, Any], values: Mapping[str, Any], told: Iterable[Note] = ()
) -> tuple[dict[str, Any], list[Note]]:
    """The line with its holes filled. What the company wrote stays; when the file says something
    else, it is told. A sheet brings its own date. ``told``: the notes of the reading, kept but
    for what the line already had."""
    out = dict(before)
    notes = [n for n in told if n.on not in values or before.get(n.on) in (None, "")]
    for name, value in values.items():
        kept = out.get(name)
        if kept in (None, "") or name == "sheet_date":
            out[name] = value
        elif name not in ("name", "category", "usage") and _tight(str(kept)) != _tight(str(value)):
            notes.append(Note(name, FILE_SAYS.format(value)))
    return out, notes
