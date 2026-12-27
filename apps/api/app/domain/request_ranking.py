"""The quotes received for a request, in the order that matters to its client (marketplace,
ADR-095). Pure rules: a note counted on real figures, and the reason of each place in words. What
a company pays for Pilao is not a figure of this file.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.domain.client_request import works_done

CRITERIA = {
    "price": "Le prix",
    "experience": "Les travaux similaires",
    "date": "La date de début",
    "distance": "La distance",
    "papers": "Assurance et attestations",
}
WEIGHTS = (4.0, 2.0, 1.0)  # the first choice, the second, the third
REST = 0.15  # what the client did not choose only settles near ties
PAPERS = 3  # insurance, URSSAF, company registration
FAR_KM, LATE_DAYS = 50.0, 45.0
MANY_SIMILAR = 5
NEW, OTHER_WORKS = 0.5, 0.4  # nobody is put aside for being new


def over_a_year(lines: Sequence[dict[str, Any]], total_cents: int, regular: bool) -> int:
    """The price every quote of a regular work is compared on: twelve months of what is priced by
    the month, whatever number of months a company wrote."""
    if not regular:
        return total_cents
    missing = sum(
        (Decimal(12) - Decimal(str(line["quantity"]))) * int(line["price_cents"])
        for line in lines
        if line.get("unit") == "mois" and Decimal(str(line["quantity"])) < 12
    )
    return total_cents + int(Decimal(missing).to_integral_value(ROUND_HALF_UP))


@dataclass(frozen=True)
class Facts:
    key: Any
    price_cents: int  # HT, over the same period for everyone
    similar: int  # works of the same kind already done
    works: int  # all its works in Pilao
    place: str | None
    starts_on: date | None
    km: float | None
    papers: int  # up to date, out of PAPERS
    order: int  # who sent first


@dataclass(frozen=True)
class Ranked:
    key: Any
    scores: dict[str, int]  # out of 100, for each criterion
    reason: str


def _scores(quote: Facts, lowest: int, reference: date | None) -> dict[str, float]:
    late = max((quote.starts_on - reference).days, 0) if quote.starts_on and reference else None
    if quote.similar:
        experience = NEW + (1 - NEW) * min(quote.similar, MANY_SIMILAR) / MANY_SIMILAR
    else:
        experience = OTHER_WORKS if quote.works else NEW
    return {
        "price": lowest / quote.price_cents if quote.price_cents > 0 else 1.0,
        "experience": experience,
        "date": 0.0 if late is None else max(1 - late / LATE_DAYS, 0.0),
        "distance": 0.0 if quote.km is None else max(1 - quote.km / FAR_KM, 0.0),
        "papers": min(quote.papers, PAPERS) / PAPERS,
    }


def _all_scores(quotes: Sequence[Facts], wanted: date | None) -> dict[Any, dict[str, float]]:
    prices = [q.price_cents for q in quotes if q.price_cents > 0]
    lowest = min(prices, default=0)
    # without a date asked for, the soonest one is the best
    reference = wanted or min((q.starts_on for q in quotes if q.starts_on), default=None)
    return {q.key: _scores(q, lowest, reference) for q in quotes}


def _price_words(quote: Facts, lowest: int) -> str:
    if quote.price_cents <= lowest or lowest <= 0:
        return "le prix le plus bas"
    more = round((quote.price_cents / lowest - 1) * 100)
    return f"{more} % de plus que le moins cher" if more else "presque le prix le plus bas"


def _experience_words(quote: Facts) -> str:
    if quote.similar:
        return works_done(quote.similar, quote.place)
    return "d'autres travaux déjà faits" if quote.works else "nouvelle sur Pilao"


def _date_words(quote: Facts, wanted: date | None) -> str:
    if quote.starts_on is None:
        return "date de début à demander"
    if wanted is None:
        return f"commence le {quote.starts_on:%d/%m/%Y}"
    late = (quote.starts_on - wanted).days
    if late <= 0:
        return "commence à la date voulue"
    return f"commence {late} jour{'s' if late > 1 else ''} après la date voulue"


def _distance_words(quote: Facts) -> str:
    if quote.km is None:
        return "dans votre département"
    return "dans votre ville" if quote.km < 1 else f"à {round(quote.km)} km"


def _papers_words(quote: Facts) -> str:
    if quote.papers >= PAPERS:
        return "assurance et attestations à jour"
    if quote.papers == 0:
        return "attestations à demander"
    return f"{quote.papers} attestation{'s' if quote.papers > 1 else ''} sur {PAPERS} à jour"


def _reason(quote: Facts, wanted: Sequence[str], lowest: int, day: date | None) -> str:
    words: dict[str, Callable[[], str]] = {
        "price": lambda: _price_words(quote, lowest),
        "experience": lambda: _experience_words(quote),
        "date": lambda: _date_words(quote, day),
        "distance": lambda: _distance_words(quote),
        "papers": lambda: _papers_words(quote),
    }
    said = ", ".join(words[c]() for c in (wanted or ("price", "experience", "distance")))
    return said[:1].upper() + said[1:]


def rank(quotes: Sequence[Facts], wanted: Sequence[str], day: date | None) -> list[Ranked]:
    """``wanted``: what matters to the client, the most important first; ``day``: when they want
    it to begin."""
    asked = [c for c in dict.fromkeys(wanted) if c in CRITERIA][: len(WEIGHTS)]
    weights = dict.fromkeys(CRITERIA, REST if asked else 1.0)
    weights.update(zip(asked, WEIGHTS, strict=False))
    scores = _all_scores(quotes, day)
    lowest = min((q.price_cents for q in quotes if q.price_cents > 0), default=0)

    def note(quote: Facts) -> float:
        return sum(weights[c] * score for c, score in scores[quote.key].items())

    return [
        Ranked(
            q.key,
            {c: round(score * 100) for c, score in scores[q.key].items()},
            _reason(q, asked, lowest, day),
        )
        for q in sorted(quotes, key=lambda q: (-round(note(q), 6), q.order))
    ]


def places_of(quotes: Sequence[Facts], key: Any, day: date | None) -> list[dict[str, Any]]:
    """Where a company stood on each criterion, once the client chose: never who the others
    were, nor what they asked."""
    scores = _all_scores(quotes, day)
    return [
        {
            "key": criterion,
            "label": label,
            "place": 1 + sum(s[criterion] > scores[key][criterion] for s in scores.values()),
            "among": len(quotes),
        }
        for criterion, label in CRITERIA.items()
    ]
