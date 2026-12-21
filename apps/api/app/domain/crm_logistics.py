"""Lot 4 (ADR-061): the pure rules of the stock, the lists « à emporter » and the orders.

No database here: the services pass the numbers in."""

import re
import uuid
from collections.abc import Sequence
from datetime import date
from decimal import ROUND_CEILING, Decimal
from typing import Literal

ORDER_PREFIX = "BC"  # « BC-2026-0001 »: C- is already the contracts'
StockState = Literal["ok", "to_order", "to_count"]
OrderStatus = Literal["ordered", "partial", "received"]
_TOKENS = re.compile(r"\d+|\D+")
ZERO = Decimal(0)


def storage_key(storage: str | None) -> tuple[int, tuple[tuple[int, int | str], ...]]:
    """The natural order of the storage places (A1, A2, A10, B1…), blank ones last."""
    text = (storage or "").strip().lower()
    if not text:
        return (1, ())
    tokens = tuple(
        (0, int(part)) if part.isdigit() else (1, part) for part in _TOKENS.findall(text)
    )
    return (0, tokens)


def carrying_visits(visits: Sequence[tuple[uuid.UUID, date]], rhythm: str) -> set[uuid.UUID]:
    """The visits (sorted by day and time, none cancelled) a line of this rhythm goes to:
    all of them, the first of each ISO week, or the first of each month."""
    if rhythm == "each":
        return {visit_id for visit_id, _ in visits}
    seen: set[tuple[int, int]] = set()
    carrying: set[uuid.UUID] = set()
    for visit_id, day in visits:
        if rhythm == "week":
            iso = day.isocalendar()
            period = (iso.year, iso.week)
        else:
            period = (day.year, day.month)
        if period not in seen:
            seen.add(period)
            carrying.add(visit_id)
    return carrying


def _floor(alert: Decimal | None) -> Decimal:
    return alert if alert is not None else ZERO


def stock_state(
    kind: str, stock: Decimal, need: Decimal, on_order: Decimal, alert: Decimal | None
) -> StockState:
    """« À compter » below zero; « à commander » when what is left after the week's need,
    with what is on its way, falls under the alert (under zero without one)."""
    if stock < 0:
        return "to_count"
    if kind == "equipment":
        return "ok"
    return "to_order" if stock - need + on_order < _floor(alert) else "ok"


def suggested_qty(
    stock: Decimal,
    need: Decimal,
    on_order: Decimal,
    alert: Decimal | None,
    reorder: Decimal | None,
) -> Decimal:
    """need + alert − stock − on order, rounded up to a whole number, at least the usual
    quantity when there is one; 0 when nothing is to order."""
    missing = need + _floor(alert) - stock - on_order
    if missing <= 0:
        return ZERO
    whole = missing.to_integral_value(rounding=ROUND_CEILING)
    return max(whole, reorder) if reorder is not None else whole


def order_status(lines: Sequence[tuple[Decimal, Decimal]]) -> OrderStatus:
    """From each line's (ordered, received) quantities."""
    if all(received >= quantity for quantity, received in lines):
        return "received"
    if any(received > 0 for _, received in lines):
        return "partial"
    return "ordered"
