"""An empty quantity in the buyer's price file (ADR-107): a lump sum counts for 1, shown and
written; any other unit is asked; a file with no quantity column is left as it was."""

import io
from decimal import Decimal

from openpyxl import Workbook, load_workbook

from app.domain.price_grid import read_workbook
from app.domain.pricing import (
    DocLineIn,
    LineIn,
    PriceLine,
    Rates,
    complete_reading,
    compute,
    effective,
    fill_writes,
    hours_summary,
    validate_document_lines,
    validate_lines,
)
from app.exports.xlsx_fill import fill_xlsx

RATES = Rates(5500, None, None, None)
HEAD = ["N°", "Désignation", "U", "Quantité", "PU HT", "Total HT"]
Row = tuple[str, str, object]


def dpgf(*rows: Row, head: list[str] = HEAD) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "DPGF"
    ws.append(head)
    for i, (label, unit, quantity) in enumerate(rows, start=2):
        ws.append([str(i - 1), label, unit, quantity, None, f"=D{i}*E{i}"])
    ws[f"F{len(rows) + 3}"] = f"=SUM(F2:F{len(rows) + 1})"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def asked(row: int, label: str, unit: str, cell: str | None) -> LineIn:
    return LineIn(
        sheet="DPGF", label=label, label_cell=f"B{row}", unit=unit,
        quantity_cell=cell, price_cell=f"E{row}",
    )  # fmt: skip


def read(data: bytes, *lines: LineIn) -> list[PriceLine]:
    return validate_lines(list(lines), read_workbook(data))[0]


def test_a_lump_sum_with_an_empty_quantity_counts_for_one_and_is_written() -> None:
    data = dpgf(("Nettoyage de fin de chantier", "Forfait", None))
    lines = read(data, asked(2, "Nettoyage de fin de chantier", "Forfait", "D2"))
    priced = compute(lines, {"DPGF!E2": {"hours": "720"}}, RATES, None)
    (one,) = priced.lines
    assert one.quantity == Decimal(1) and one.quantity_from == "lump_sum"
    assert one.total_cents == priced.total_cents == 3_960_000
    assert priced.missing_count == 0

    out = fill_xlsx(data, fill_writes(lines, priced, {}))
    ws = load_workbook(io.BytesIO(out))["DPGF"]
    assert (ws["D2"].value, ws["E2"].value, ws["F2"].value) == (1, 39600, "=D2*E2")


def test_the_model_forgot_the_empty_cell_the_buyers_formula_says_where_it_is() -> None:
    data = dpgf(("Nettoyage de fin de chantier", "Ens", None))
    lines = read(data, asked(2, "Nettoyage de fin de chantier", "Ens", None))
    assert lines[0].quantity_cell == "D2" and lines[0].quantity_asked


def test_or_the_column_of_the_other_lines() -> None:
    data = dpgf(("Vitres", "m²", 120), ("Mise en place", "ff", None))
    wb = load_workbook(io.BytesIO(data))
    wb["DPGF"]["F3"] = None  # no formula on that row
    buf = io.BytesIO()
    wb.save(buf)
    lines = read(
        buf.getvalue(), asked(2, "Vitres", "m²", "D2"), asked(3, "Mise en place", "ff", None)
    )
    assert lines[0].quantity == 120 and not lines[0].quantity_asked
    assert lines[1].quantity_cell == "D3" and lines[1].quantity_asked


def test_another_unit_with_an_empty_quantity_is_asked_never_guessed() -> None:
    data = dpgf(("Vitres", "m²", None))
    lines = read(data, asked(2, "Vitres", "m²", "D2"))
    entry = {"price_cents": 250}
    priced = compute(lines, {"DPGF!E2": entry}, RATES, None)
    assert priced.lines[0].quantity is None and priced.lines[0].quantity_from == "missing"
    assert (priced.missing_count, priced.missing_quantities, priced.missing_prices) == (1, 1, 0)
    assert "D2" not in fill_writes(lines, priced, {})["DPGF"]

    typed = compute(lines, {"DPGF!E2": {**entry, "quantity": "12.5"}}, RATES, None)
    assert typed.lines[0].quantity_from == "typed" and typed.total_cents == 3125
    assert typed.missing_count == 0
    assert fill_writes(lines, typed, {})["DPGF"]["D2"] == 12.5


def test_a_quantity_typed_on_a_lump_sum_wins() -> None:
    lines = read(dpgf(("Passage", "Forfait", None)), asked(2, "Passage", "Forfait", "D2"))
    priced = compute(lines, {"DPGF!E2": {"price_cents": 1000, "quantity": "3"}}, RATES, None)
    assert priced.total_cents == 3000 and priced.lines[0].quantity_from == "typed"


def test_the_buyers_quantity_is_never_replaced() -> None:
    lines = read(dpgf(("Passage", "Forfait", 4)), asked(2, "Passage", "Forfait", "D2"))
    priced = compute(lines, {"DPGF!E2": {"price_cents": 1000, "quantity": "9"}}, RATES, None)
    assert priced.total_cents == 4000 and priced.lines[0].quantity_from == "file"
    assert "D2" not in fill_writes(lines, priced, {})["DPGF"]


def test_a_price_list_without_quantities_asks_none() -> None:
    """A BPU: unit prices only, no total to make, no quantity to type."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "DPGF"
    ws.append(["Désignation", "Unité", "PU HT", "TVA", "PU TTC"])
    ws.append(["Déplacement", "Forfait", None, None, "=C2*D2"])  # a rate, not a quantity
    ws.append(["Vitres", "m²", None, None, "=C3*D3"])
    buf = io.BytesIO()
    wb.save(buf)
    lines = read(
        buf.getvalue(),
        LineIn(sheet="DPGF", label="Déplacement", label_cell="A2", unit="Forfait", price_cell="C2"),
        LineIn(sheet="DPGF", label="Vitres", label_cell="A3", unit="m²", price_cell="C3"),
    )
    assert not any(ln.quantity_asked for ln in lines)
    priced = compute(lines, {ln.id: {"price_cents": 500} for ln in lines}, RATES, None)
    assert priced.missing_count == 0 and priced.total_cents == 0
    assert set(fill_writes(lines, priced, {})["DPGF"]) == {"C2", "C3"}


def test_words_in_the_quantity_cell_are_left_alone() -> None:
    lines = read(dpgf(("Astreinte", "Forfait", "PM")), asked(2, "Astreinte", "Forfait", "D2"))
    assert not lines[0].quantity_asked


def test_an_option_without_quantity_never_holds_the_offer_back() -> None:
    data = dpgf(("OPTION : Vitres", "m²", None))
    lines = read(data, asked(2, "OPTION : Vitres", "m²", "D2"))
    priced = compute(lines, {"DPGF!E2": {"price_cents": 100}}, RATES, None)
    assert lines[0].option and priced.missing_count == 0


def test_hours_follow_the_quantity_used() -> None:
    lines = read(dpgf(("Nettoyage", "Forfait", None)), asked(2, "Nettoyage", "Forfait", "D2"))
    priced = compute(lines, {"DPGF!E2": {"hours": "720"}}, RATES, None)
    summary = hours_summary(effective(lines, priced), priced)
    assert summary is not None and summary["heures_totales"] == "720"
    assert summary["lignes"][0]["quantite"] == "1"


def test_a_document_asks_what_its_pages_do_not_give() -> None:
    pages = {1: "Nettoyage fin de chantier forfait\nVitres 120 m²\nPlinthes ml"}

    def ln(label: str, unit: str, quantity: str | None = None) -> DocLineIn:
        return DocLineIn(label=label, unit=unit, quantity=quantity, page=1)

    alone, _ = validate_document_lines([ln("Nettoyage fin de chantier", "forfait")], pages)
    assert alone[0].quantity_asked  # Pilao writes the DPGF: its total needs the 1
    several, _ = validate_document_lines([ln("Vitres", "m²", "120"), ln("Plinthes", "ml")], pages)
    assert [x.quantity_asked for x in several] == [False, True]
    unit_prices, _ = validate_document_lines([ln("Vitres", "m²"), ln("Plinthes", "ml")], pages)
    assert not any(x.quantity_asked for x in unit_prices)


def test_a_line_kept_and_read_back() -> None:
    lines = read(dpgf(("Nettoyage", "Forfait", None)), asked(2, "Nettoyage", "Forfait", "D2"))
    assert PriceLine.from_dict(lines[0].to_dict()) == lines[0]


def test_a_reading_from_before_is_completed_from_the_file() -> None:
    data = dpgf(("Vitres", "m²", 120), ("Nettoyage", "Forfait", None))
    lines = read(data, asked(2, "Vitres", "m²", "D2"), asked(3, "Nettoyage", "Forfait", "D3"))
    before = []
    for ln in lines:
        kept = ln.to_dict()
        del kept["quantity_cell"], kept["quantity_asked"]
        before.append(PriceLine.from_dict(kept))
    assert not any(ln.quantity_asked for ln in before)
    after = complete_reading(before, read_workbook(data))
    assert [(x.quantity_cell, x.quantity_asked) for x in after] == [("D2", False), ("D3", True)]
