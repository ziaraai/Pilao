"""Lot 4 (ADR-061): the pure rules of the stock, the lists « à emporter » and the orders."""

import uuid
from datetime import date
from decimal import Decimal

from app.domain.crm_logistics import (
    ORDER_PREFIX,
    carrying_visits,
    order_status,
    stock_state,
    storage_key,
    suggested_qty,
)


def test_storage_sorts_naturally_and_blank_last() -> None:
    shelves = ["B1", "a10", None, "A2", " a1 ", "", "Camionnette 1"]
    assert sorted(shelves, key=storage_key) == [
        " a1 ",
        "A2",
        "a10",
        "B1",
        "Camionnette 1",
        None,
        "",
    ]


def test_rhythm_week_takes_the_first_visit_of_each_iso_week() -> None:
    a, b, c, d = (uuid.uuid4() for _ in range(4))
    visits = [
        (a, date(2026, 12, 21)),
        (b, date(2026, 12, 23)),
        (c, date(2026, 12, 28)),
        (d, date(2027, 1, 4)),
    ]
    assert carrying_visits(visits, "each") == {a, b, c, d}
    assert carrying_visits(visits, "week") == {a, c, d}
    assert carrying_visits(visits, "month") == {a, d}


def test_rhythm_week_across_new_year_uses_the_iso_week() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    # 31/12/2026 is a Thursday, 01/01/2027 a Friday: the same ISO week (2026-W53)
    visits = [(a, date(2026, 12, 31)), (b, date(2027, 1, 1))]
    assert carrying_visits(visits, "week") == {a}
    assert carrying_visits(visits, "month") == {a, b}


def test_stock_state() -> None:
    D = Decimal
    assert stock_state("product", D(8), D(4), D(0), D(5)) == "to_order"  # 8 - 4 < 5
    assert stock_state("product", D(8), D(4), D(2), D(5)) == "ok"  # 8 - 4 + 2 = 6
    assert stock_state("product", D(3), D(4), D(0), None) == "to_order"  # no alert: below zero
    assert stock_state("product", D(4), D(4), D(0), None) == "ok"
    assert stock_state("product", D(-1), D(0), D(0), D(5)) == "to_count"
    assert stock_state("equipment", D(1), D(3), D(0), None) == "ok"
    assert stock_state("equipment", D(-1), D(0), D(0), None) == "to_count"


def test_suggested_qty() -> None:
    D = Decimal
    assert suggested_qty(D(10), D(4), D(0), D(5), None) == D(0)  # 10 - 4 ≥ 5
    assert suggested_qty(D("2.5"), D(4), D(1), D(5), None) == D(6)  # 4 + 5 - 2.5 - 1 = 5.5 → 6
    assert suggested_qty(D(2), D(4), D(0), D(5), D(24)) == D(24)  # at least the usual quantity
    assert suggested_qty(D(3), D(4), D(0), None, None) == D(1)
    assert suggested_qty(D(8), D(4), D(0), D(5), None) == D(1)


def test_order_status_from_lines() -> None:
    D = Decimal
    assert order_status([(D(12), D(0)), (D(3), D(0))]) == "ordered"
    assert order_status([(D(12), D(12)), (D(3), D(0))]) == "partial"
    assert order_status([(D(12), D("0.5")), (D(3), D(0))]) == "partial"
    assert order_status([(D(12), D(12)), (D(3), D(3))]) == "received"


def test_the_order_prefix() -> None:
    assert ORDER_PREFIX == "BC"
