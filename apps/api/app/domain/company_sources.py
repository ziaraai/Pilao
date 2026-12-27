"""What the CRM gives the profile (US-1.8, ADR-099): the words and the values, pure rules."""

from collections import Counter
from collections.abc import Iterable
from datetime import date

from app.domain.crm import normalize_name

# The fields an article of the stock and a line of the profile share.
MACHINE_FIELDS = ("name", "category", "brand", "model", "noise_db", "last_check_on", "ownership")
PRODUCT_FIELDS = ("name", "brand", "model", "usage", "standard", "sheet_date")

_CONTRACT_TYPES = {
    "cdi": ("CDI", "CDI"),
    "cdd": ("CDD", "CDD"),
    "temp": ("intérimaire", "intérimaires"),
    "apprentice": ("apprenti", "apprentis"),
}
_MONTHS = (
    "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
    "octobre", "novembre", "décembre",
)  # fmt: skip


def same_thing(name: str) -> str:
    """Two spellings of one thing: « Agents de propreté » and « agent de propreté »."""
    return " ".join(
        w[:-1] if len(w) > 3 and w[-1] == "s" else w for w in normalize_name(name).split()
    )


def contracts_text(types: Iterable[str | None]) -> str | None:
    """« 5 CDI, 1 CDD »; an agent whose contract is not said is left out."""
    counted = Counter(types)
    parts = [f"{n} {names[n > 1]}" for key, names in _CONTRACT_TYPES.items() if (n := counted[key])]
    return ", ".join(parts) or None


def _month(day: date) -> str:
    return f"{_MONTHS[day.month - 1]} {day.year}"


def contract_period(starts_on: date, ends_on: date | None, running: bool) -> str:
    """The sentence a reference says of a contract."""
    if running:
        return f"Contrat en cours depuis {_month(starts_on)}."
    if ends_on is None:
        return f"Contrat commencé en {_month(starts_on)}."
    return f"Contrat de {_month(starts_on)} à {_month(ends_on)}."


def months_between(first: date, last: date) -> int:
    """The months of a contract, both days included (1 January → 31 December: 12)."""
    months = (last.year - first.year) * 12 + last.month - first.month
    return max(1, months + (1 if last.day >= first.day else 0))
