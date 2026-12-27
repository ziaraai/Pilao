"""Which companies a client's request goes to, and the price each one's own figures give for it
(marketplace, ADR-095). Pure rules.

The AI only says which of the company's cadences, prices or past lines speak of the same work;
every price is counted here, with where it comes from. Nothing of its own: the price is left to
the company.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from pydantic import BaseModel, Field

from app.domain.client_request import RequestLine
from app.domain.places import department_of
from app.domain.surface_hours import fr
from app.domain.towns import Town, km_between

MAX_OFFERS = 5  # quotes a client gets
MAX_INVITED = 15  # companies asked for one request, those who said no included
KM_PER_SIMILAR, MAX_SIMILAR = 8, 3  # three schools done are worth 24 km
KM_PER_RECENT, MAX_RECENT = 2, 5  # those asked often leave their turn


# ---------- who ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Candidate:
    key: Any
    town: Town | None
    department: str | None
    radius_km: int
    trades: frozenset[str]
    similar: int  # works of the same kind already done
    recent: int  # requests received these last weeks


@dataclass(frozen=True)
class Fit:
    key: Any
    km: float | None
    similar: int


def _fit(company: Candidate, trade: str, place: Town) -> Fit | None:
    if trade not in company.trades:
        return None
    km = km_between(company.town, place) if company.town is not None else None
    if km is None and company.department != department_of(place.postal_code):
        return None
    if km is not None and km > company.radius_km:
        return None
    return Fit(company.key, km, company.similar)


def choose(companies: Sequence[Candidate], trade: str, place: Town, limit: int) -> list[Fit]:
    """The nearest and those who already did this kind of work; a company asked often lately
    lets the others pass. Never what it pays for Pilao."""
    recent = {c.key: c.recent for c in companies}
    radius = {c.key: c.radius_km for c in companies}
    fits = [f for f in (_fit(c, trade, place) for c in companies) if f is not None]

    def rank(fit: Fit) -> tuple[float, int]:
        km = fit.km if fit.km is not None else radius[fit.key]
        near = km - KM_PER_SIMILAR * min(fit.similar, MAX_SIMILAR)
        return near + KM_PER_RECENT * min(recent[fit.key], MAX_RECENT), -fit.similar

    return sorted(fits, key=rank)[:limit]


# ---------- the price ------------------------------------------------------------------------


class MatchLineIn(BaseModel):
    id: str = Field(max_length=20)
    cadence: str | None = Field(default=None, max_length=20)
    service: str | None = Field(default=None, max_length=20)
    past: str | None = Field(default=None, max_length=20)


class MatchOut(BaseModel):
    """The answer of the prompt ``rapprochement_demande``."""

    lines: list[MatchLineIn] = Field(default_factory=list, max_length=100)


@dataclass(frozen=True)
class Cadence:
    name: str
    m2_per_hour: Decimal


@dataclass(frozen=True)
class KnownService:
    """A line of « Ma liste de prix »."""

    name: str
    unit: str
    price_cents: int


@dataclass(frozen=True)
class PastLine:
    label: str
    unit: str
    price_cents: int
    quote: str  # its number
    accepted: bool


@dataclass(frozen=True)
class Catalogue:
    """What a company has, each under the reference the model answers with."""

    hourly_rate_cents: int | None
    cadences: Mapping[str, Cadence] = field(default_factory=dict)
    services: Mapping[str, KnownService] = field(default_factory=dict)
    past: Mapping[str, PastLine] = field(default_factory=dict)

    @property
    def empty(self) -> bool:
        return not (self.services or self.past or (self.cadences and self.hourly_rate_cents))


@dataclass(frozen=True)
class Proposal:
    price_cents: int | None = None
    source: str | None = None
    to_check: bool = False


def picks_of(
    read: MatchOut, lines: Sequence[RequestLine], known: Catalogue
) -> dict[str, MatchLineIn]:
    """The references that exist, for the lines that exist."""
    ids = {line.id for line in lines}
    return {
        pick.id: MatchLineIn(
            id=pick.id,
            cadence=pick.cadence if pick.cadence in known.cadences else None,
            service=pick.service if pick.service in known.services else None,
            past=pick.past if pick.past in known.past else None,
        )
        for pick in read.lines
        if pick.id in ids
    }


_THE_UNIT = {
    "m²": "le m²",
    "ml": "le mètre",
    "m³": "le m³",
    "heure": "de l'heure",
    "jour": "la journée",
    "forfait": "au forfait",
    "u": "l'unité",
    "passage": "le passage",
    "mois": "le mois",
}
_WHOLE = ("mois", "passage", "forfait")  # a price that depends on the place


def euros(cents: int) -> str:
    whole, rest = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}{whole:,}".replace(",", " ") + f",{rest:02d} €"


def _cents(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _times(line: RequestLine) -> Decimal:
    """How many visits one unit of the line holds: a month of 260 a year, 21,67."""
    if line.unit == "mois" and line.passes is not None:
        return line.passes / 12
    return Decimal(1)


def _by_the_hour(line: RequestLine, rate: int, cadence: Cadence | None) -> int | None:
    if cadence is None or line.surface_m2 is None:
        return None
    if line.unit == "m²":
        return _cents(rate / cadence.m2_per_hour)
    return _cents(rate * line.surface_m2 / cadence.m2_per_hour * _times(line))


def _priced(line: RequestLine, unit: str, price: int, cadence: Cadence | None) -> int | None:
    """One unit of the line, from a price given in ``unit``; None when nothing links them."""
    if unit == "heure":
        return _by_the_hour(line, price, cadence)
    if unit == line.unit:
        return price
    if unit == "m²" and line.surface_m2 is not None:
        return _cents(price * line.surface_m2 * _times(line))
    if unit == "passage" and line.unit in ("mois", "forfait"):
        return _cents(price * _times(line))
    if unit == "forfait" and line.unit == "passage":
        return price
    return None


def _said(line: RequestLine, unit: str, cadence: Cadence | None) -> str:
    """How the price of the line was counted, after the price it starts from."""
    parts = []
    if unit == "heure" and cadence is not None:
        parts.append(_hours(line, cadence))
    elif unit == "m²" and line.unit != "m²":
        parts.append(f"pour {fr(Decimal(line.surface_m2 or 0))} m²")
    if unit in ("m²", "passage") and line.unit == "mois" and line.passes is not None:
        parts.append(f"{fr(line.passes)} passages par an")
    return "".join(f", {p}" for p in parts)


def _hours(line: RequestLine, cadence: Cadence) -> str:
    surface = Decimal(line.surface_m2 or 0)
    text = f"{fr(surface)} m² à {fr(cadence.m2_per_hour)} m² par heure"
    if line.unit == "m²":
        return text
    text += f", {fr(surface / cadence.m2_per_hour)} h par passage"
    if line.unit == "mois" and line.passes is not None:
        text += f", {fr(line.passes)} passages par an"
    return text


def propose(line: RequestLine, pick: MatchLineIn | None, known: Catalogue) -> Proposal:
    """The company's price list first, then its cadence at its hourly rate, then what it asked
    in a past quote (to be checked when the price was for a whole place)."""
    if pick is None:
        return Proposal()
    cadence = known.cadences.get(pick.cadence or "")
    service = known.services.get(pick.service or "")
    if service is not None:
        price = _priced(line, service.unit, service.price_cents, cadence)
        if price:
            start = f"Votre liste de prix : « {service.name} », {euros(service.price_cents)}"
            how = _said(line, service.unit, cadence)
            return Proposal(price, f"{start} {_THE_UNIT[service.unit]}{how}")
    if cadence is not None and known.hourly_rate_cents:
        price = _by_the_hour(line, known.hourly_rate_cents, cadence)
        if price:
            rate = euros(known.hourly_rate_cents)
            text = f"Votre cadence « {cadence.name} » : {_hours(line, cadence)}"
            return Proposal(price, f"{text}, à {rate} de l'heure")
    past = known.past.get(pick.past or "")
    if past is not None:
        price = _priced(line, past.unit, past.price_cents, cadence)
        if price:
            whole = past.unit in _WHOLE
            text = f"Votre devis {past.quote}{', accepté' if past.accepted else ''}"
            text += f" : « {past.label} », {euros(past.price_cents)} {_THE_UNIT[past.unit]}"
            text += _said(line, past.unit, cadence)
            if whole:
                text += ". À vérifier : ce n'était pas le même lieu"
            return Proposal(price, text, whole)
    return Proposal()
