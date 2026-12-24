"""The lines of a quote or an invoice in draft, changed by what a person says (ADR-083): which
line they name, and one discount, counted by Pilao and never by the model.

A line is the stored one (``label``, ``unit``, ``quantity``, ``price_cents``, and ``option`` or
``vat_bp`` / ``origin``). A discount is a line below zero (ADR-080), one per VAT rate; what an
advance already billed takes off (``origin`` « deduction ») is not one.
"""

import re
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from app.domain.assistant import close_enough, percent, said_words
from app.domain.crm import matches, normalize_name
from app.domain.crm_billing import line_total_cents, round_cents

Line = Mapping[str, Any]
DISCOUNT = "Remise"
_PLACES = {"premiere": 1, "deuxieme": 2, "seconde": 2, "troisieme": 3, "derniere": 0}
_NTH = re.compile(r"(\d+)(?:e|eme|ere|er)?")
_ALL = frozenset({"tout", "tous", "toute", "toutes"})
_ANY_LINE = frozenset({"ligne", "lignes", "prix", "prestation", "prestations", "les", "la", "le"})
_RATE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")


class TooHigh(ValueError):
    """A discount above the amount, or a total wanted above the one without any discount."""


def is_discount(line: Line) -> bool:
    return int(line["price_cents"]) < 0 and line.get("origin") != "deduction"


def discounts(lines: Sequence[Line]) -> list[int]:
    return [n for n, x in enumerate(lines) if is_discount(x)]


def _plain(lines: Sequence[Line]) -> list[int]:
    """The services: neither a discount nor an advance taken off."""
    return [n for n, x in enumerate(lines) if int(x["price_cents"]) >= 0]


def amount(line: Line) -> int:
    return line_total_cents(line["quantity"], int(line["price_cents"]))


def total(lines: Sequence[Line]) -> int:
    """HT, the options left out."""
    return sum(amount(x) for x in lines if not x.get("option"))


# ---------- which line ---------------------------------------------------------------------


def every(said: str) -> bool:
    """« toutes les lignes », « tous les prix »."""
    words = set(normalize_name(said).split())
    return bool(words & _ALL) and not words - _ALL - _ANY_LINE


def named(said: str, lines: Sequence[Line]) -> list[int]:
    """The lines a person names: « ligne 2 », « la dernière », « toutes », the words of one.
    Several: they say which."""
    if every(said):
        return _plain(lines)
    words = normalize_name(said).split()
    alone = [w for w in words if w not in _ANY_LINE]
    if len(alone) == 1:
        [word] = alone
        nth = _NTH.fullmatch(word)
        place = int(nth[1]) or -1 if nth else _PLACES.get(word)
        if place is not None:  # the last one is the one before the first
            at = (place or len(lines)) - 1
            return [at] if 0 <= at < len(lines) else []
        if word == "remise" and discounts(lines):
            return discounts(lines)
    labels = [str(x["label"]) for x in lines]
    asked = normalize_name(said)
    exact = [n for n, label in enumerate(labels) if normalize_name(label) == asked]
    if exact:
        return exact
    looked = said_words(said) or asked
    found = [n for n, label in enumerate(labels) if matches(looked, [label])]
    return found or [n for n, label in enumerate(labels) if close_enough(looked, [label])]


# ---------- the discount -------------------------------------------------------------------


def _bases(lines: Sequence[Line]) -> dict[Any, int]:
    """What a discount is counted on, for each VAT rate: the services, without the options."""
    bases: dict[Any, int] = {}
    for n in _plain(lines):
        if not lines[n].get("option"):
            rate = lines[n].get("vat_bp")
            bases[rate] = bases.get(rate, 0) + amount(lines[n])
    return {rate: base for rate, base in bases.items() if base > 0}


def _line(label: str, cents: int, vat_bp: Any) -> dict[str, Any]:
    made = {"label": label, "unit": "forfait", "quantity": "1", "price_cents": -cents}
    return made if vat_bp is None else {**made, "vat_bp": vat_bp}


def _shared(cents: int, bases: Mapping[Any, int]) -> dict[Any, int]:
    """An amount in euros over the VAT rates, in proportion, to the cent."""
    whole, left, out = sum(bases.values()), cents, {}
    for n, (rate, base) in enumerate(bases.items(), start=1):
        part = left if n == len(bases) else round_cents(Decimal(cents) * base / whole)
        out[rate], left = part, left - part
    return out


def discounted(
    lines: Sequence[Line],
    *,
    percent: Decimal | None = None,
    cents: int | None = None,
    total: int | None = None,
) -> list[dict[str, Any]]:
    """The lines with this discount alone, in percent, in euros HT, or what is needed to reach a
    total HT; zero: without any."""
    kept = [dict(x) for x in lines if not is_discount(x)]
    bases = _bases(kept)
    if percent is not None:
        label = f"{DISCOUNT} {_written(percent)}"
        parts = {rate: round_cents(Decimal(base) * percent / 100) for rate, base in bases.items()}
    else:
        wanted = _whole(kept) - total if total is not None else (cents or 0)
        if wanted < 0 or wanted > sum(bases.values()):
            raise TooHigh
        label, parts = DISCOUNT, _shared(wanted, bases) if bases else {}
    return kept + [_line(label, part, rate) for rate, part in parts.items() if part > 0]


_whole = total  # the argument of the same name hides it


def _written(rate: Decimal) -> str:
    return percent(int((rate * 100).to_integral_value())) or ""


def _rate(label: str) -> Decimal | None:
    found = _RATE.search(label)
    return Decimal(found[1].replace(",", ".")) if found else None


def followed(before: Sequence[Line], after: Sequence[Line]) -> list[dict[str, Any]]:
    """« Remise 5 % » counted again on the lines as they are now, when it was 5 % of them
    before; an amount the person chose stays."""
    old = [before[n] for n in discounts(before)]
    now = [after[n] for n in discounts(after)]
    rate = _rate(str(old[0]["label"])) if old else None
    if rate is None or old != now:
        return [dict(x) for x in after]
    made = discounted(before, percent=rate)
    if [amount(made[n]) for n in discounts(made)] != [amount(x) for x in old]:
        return [dict(x) for x in after]
    label = old[0]["label"]  # as it is written: « Remise fidélité 5 % »
    again = discounted(after, percent=rate)
    return [{**x, "label": label} if is_discount(x) else x for x in again]


# ---------- a price ------------------------------------------------------------------------


def ht_of(ttc_cents: int, vat_bp: int) -> int:
    """The amount HT whose total with the VAT is this one, or the nearest."""
    return round_cents(Decimal(ttc_cents) * 10_000 / (10_000 + vat_bp))


def raised(price_cents: int, by: Decimal) -> int:
    """A price 10 % higher, or lower with a rate below zero."""
    return round_cents(Decimal(price_cents) * (100 + by) / 100)
