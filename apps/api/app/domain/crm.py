"""The rules of the CRM (module CRM, lot 1, ADR-058): the margin of a quote, the follow-ups
and the terms of the maintenance contracts. Pure functions: no database, no clock."""

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from typing import Any

FOLLOW_UP_DAYS = 7  # a quote sent this many days ago without an answer: « À relancer »
EXPIRING_DAYS = 7  # a quote valid for at most this many more days: « Expire bientôt »
RENEWAL_WINDOW_DAYS = 90  # a contract whose term is this near: « à renouveler »
NOTICE_ALERT_DAYS = 30  # the last day to give notice is this near: the dashboard says so


@lru_cache(maxsize=20_000)  # each search and each import compares every client
def normalize_name(name: str) -> str:
    """A name to compare: no case, no accents, no punctuation, single spaces."""
    plain = unicodedata.normalize("NFKD", name)
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch)).casefold()
    return " ".join(re.sub(r"[^0-9a-z]+", " ", plain).split())


def matches(q: str | None, texts: Iterable[str | None]) -> bool:
    """Every word of the search is in the texts, in any order (« vitres dupont » finds
    « Dupont SA, Nettoyage des vitres »). Nothing asked: everything matches."""
    words = normalize_name(q or "").split()
    if not words:
        return True
    text = normalize_name(" ".join(t for t in texts if t))
    return all(word in text for word in words)


def within(day: date | None, start: date | None, end: date | None) -> bool:
    """The day is in the period, both ends included; without a period, always."""
    if start is None and end is None:
        return True
    return day is not None and (start is None or day >= start) and (end is None or day <= end)


def line_cost_cents(line: Mapping[str, Any], labour_cost_cents: int | None) -> int | None:
    """The unit cost of a line: its own, else the labour cost for an hour, else unknown."""
    own = line.get("cost_cents")
    if own is not None:
        return int(own)
    if line.get("unit") == "heure":
        return labour_cost_cents
    return None


def _times(quantity: Any, cents: int) -> int:
    amount = Decimal(str(quantity or "1")) * cents
    return int(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def quote_margin_bp(
    lines: Sequence[Mapping[str, Any]], labour_cost_cents: int | None
) -> int | None:
    """The margin of a quote in basis points (2667 = 26,67 %), the options left out. None when
    one line has no cost: a margin is never guessed."""
    total = cost = 0
    counted = False
    for line in lines:
        if line.get("option"):
            continue
        unit_cost = line_cost_cents(line, labour_cost_cents)
        if unit_cost is None:
            return None
        quantity = line.get("quantity")
        total += _times(quantity, int(line["price_cents"]))
        cost += _times(quantity, unit_cost)
        counted = True
    if not counted or total == 0:
        return None
    return int((Decimal(total - cost) * 10000 / total).quantize(Decimal(1), ROUND_HALF_UP))


def planned_cost_cents(
    lines: Sequence[Mapping[str, Any]], labour_cost_cents: int | None
) -> int | None:
    """What a quote should cost: Σ quantity × unit cost of its lines, the options left out. None
    when one line has no cost, or without any line: never guessed."""
    cost = 0
    counted = False
    for line in lines:
        if line.get("option"):
            continue
        unit_cost = line_cost_cents(line, labour_cost_cents)
        if unit_cost is None:
            return None
        cost += _times(line.get("quantity"), unit_cost)
        counted = True
    return cost if counted else None


def budget_bp(cost_cents: int | None, planned_cents: int | None) -> int | None:
    """The budget used in basis points (5000 = 50 %): the real cost over the planned one."""
    if cost_cents is None or not planned_cents:
        return None
    return int((Decimal(cost_cents) * 10000 / planned_cents).quantize(Decimal(1), ROUND_HALF_UP))


def valid_until(issued_on: date | None, validity_days: int) -> date | None:
    return issued_on + timedelta(days=validity_days) if issued_on is not None else None


def quote_flags(stage: str, sent_at: datetime | None, until: date | None, today: date) -> list[str]:
    """What a sent quote calls for: « follow_up », « expiring », or « expired » (which replaces
    both). Only a quote waiting for its answer has any."""
    if stage != "sent":
        return []
    if until is not None and until < today:
        return ["expired"]
    flags: list[str] = []
    if sent_at is not None and sent_at.date() <= today - timedelta(days=FOLLOW_UP_DAYS):
        flags.append("follow_up")
    if until is not None and until <= today + timedelta(days=EXPIRING_DAYS):
        flags.append("expiring")
    return flags


def _plus_one_year(day: date) -> date:
    try:
        return day.replace(year=day.year + 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year + 1, day=28)


def term_end(ends_on: date | None, tacit_renewal: bool, today: date) -> date | None:
    """The end of the current term: a tacitly renewed contract goes on year after year."""
    if ends_on is None:
        return None
    end = ends_on
    while tacit_renewal and end < today:
        end = _plus_one_year(end)
    return end


def notice_deadline(end: date | None, notice_days: int) -> date | None:
    """The last day to give notice before the term (the end minus the notice)."""
    return end - timedelta(days=notice_days) if end is not None else None


def contract_flags(status: str, end: date | None, deadline: date | None, today: date) -> list[str]:
    """« notice_soon »: the last day to give notice is within 30 days; « renewal_soon »: the
    term is within 90 days. Only an active contract has any."""
    if status != "active":
        return []
    flags: list[str] = []
    if deadline is not None and today <= deadline <= today + timedelta(days=NOTICE_ALERT_DAYS):
        flags.append("notice_soon")
    if end is not None and today <= end <= today + timedelta(days=RENEWAL_WINDOW_DAYS):
        flags.append("renewal_soon")
    return flags


def success_rate_bp(accepted: int, lost: int) -> int | None:
    """The share of the quotes decided that were accepted (6667 = 66,67 %)."""
    decided = accepted + lost
    if decided == 0:
        return None
    return int((Decimal(accepted) * 10000 / decided).quantize(Decimal(1), ROUND_HALF_UP))


def weighted_margin_bp(pairs: Sequence[tuple[int | None, int | None]]) -> int | None:
    """The average margin of (margin, amount) pairs, weighted by the amounts: a big quote counts
    more than a small one. Pairs without a margin or an amount are left out; None without any."""
    kept = [(m, a) for m, a in pairs if m is not None and a]
    total = sum(a for _, a in kept)
    if not total:
        return None
    weighted = sum((Decimal(m) * a for m, a in kept), Decimal(0)) / total
    return int(weighted.quantize(Decimal(1), ROUND_HALF_UP))
