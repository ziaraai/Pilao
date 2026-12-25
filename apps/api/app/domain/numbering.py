"""How a company numbers its quotes, invoices, credit notes, orders and contracts (ADR-090): a
prefix for each series, one way of writing the year and the counter for all, a first number to start from.

The counter starts again each year when the year is written in the number, and goes on forever
when it is not. A number never goes back, and is never given twice."""

import re
from dataclasses import dataclass
from typing import Literal

YearStyle = Literal["yyyy", "yy", "none"]
Series = Literal["quote", "invoice", "credit", "order", "contract"]
SERIES: tuple[Series, ...] = ("quote", "invoice", "credit", "order", "contract")
_PREFIX = re.compile(r"^[A-Z0-9.\-]{0,10}$")


@dataclass(frozen=True)
class NumberFormat:
    year: YearStyle = "yyyy"
    digits: int = 4  # at least so many, zeros before
    separator: str = "-"

    @property
    def yearly(self) -> bool:
        return self.year != "none"

    def write(self, prefix: str, year: int, seq: int) -> str:
        shown = {"yyyy": str(year), "yy": f"{year % 100:02d}", "none": ""}[self.year]
        parts = [prefix, shown, str(seq).zfill(self.digits)]
        return self.separator.join(part for part in parts if part)


def following(last: int | None, start: int | None) -> int:
    """The counter after ``last``, or the first number asked for when it is higher."""
    return max((last or 0) + 1, start or 1)


def prefix_problem(prefix: str, form: NumberFormat) -> str | None:
    """Why this prefix cannot be used, in French; None when it can."""
    if not _PREFIX.match(prefix):
        return "Préfixe : 10 lettres ou chiffres au plus (le point et le tiret sont acceptés)."
    if not prefix and not form.yearly:
        return "Sans préfixe, gardez l'année dans le numéro."
    if not form.separator and prefix[-1:].isdigit():
        return "Sans tiret, le préfixe ne peut pas finir par un chiffre."
    return None
