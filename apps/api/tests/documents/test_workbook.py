"""A workbook as the screen shows it: its texts, its colours, its merged cells and its sizes."""

import io
import zipfile
from datetime import datetime
from typing import Any

import pytest
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Color, Font, PatternFill, Side

from app.documents import workbook
from app.exports.xlsx_fill import fill_xlsx


def saved(wb: Workbook) -> bytes:
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def cells(sheet: dict[str, Any]) -> dict[tuple[int, int], list[Any]]:
    return {(c[0], c[1]): c for c in sheet["cells"]}


def price_file() -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "DPGF"
    ws["A1"] = "Nettoyage des écoles"
    ws["A1"].font = Font(bold=True, size=14, color="FFFFFF")
    ws["A1"].fill = PatternFill("solid", fgColor="1F4E78")
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.merge_cells("A1:C1")
    ws.append(["Vitrerie", 120, 2.5])
    ws["C2"].number_format = '#,##0.00\\ "€"'
    ws["C3"] = "=B2*C2"
    ws["A4"] = datetime(2027, 1, 15)
    ws["A4"].number_format = "mm-dd-yy"
    ws.column_dimensions["A"].width = 40
    ws.row_dimensions[1].height = 30
    return wb


def test_the_texts_the_sizes_and_the_merged_cells() -> None:
    book = workbook.read(saved(price_file()))
    [sheet] = book["sheets"]
    found = cells(sheet)
    assert sheet["name"] == "DPGF" and sheet["merges"] == [[0, 0, 0, 2]]
    assert found[(0, 0)][2] == "Nettoyage des écoles"
    assert [found[(1, c)][2] for c in range(3)] == ["Vitrerie", "120", "2,50 €"]
    assert found[(1, 1)][4] == 120 and found[(1, 0)][4] is None  # a number: it can be summed
    assert found[(3, 0)][2] == "15/01/2027" and found[(3, 0)][4] is None
    assert (sheet["widths"]["0"], sheet["width"]) == (285, 64)
    assert (sheet["heights"]["0"], sheet["height"]) == (40, 20)
    assert (sheet["rows"], sheet["columns"], sheet["cut"]) == (4, 3, False)
    style = book["styles"][found[(0, 0)][3]]
    assert style["bold"] and style["size"] == 14 and style["wrap"]
    assert (style["color"], style["fill"]) == ("#ffffff", "#1f4e78")
    assert (style["across"], style["down"]) == ("center", "middle")


def test_a_formula_not_counted_yet_is_told() -> None:
    data = saved(price_file())  # openpyxl keeps no result
    book = workbook.read(data)
    assert book["uncounted"]
    total = cells(book["sheets"][0])[(2, 2)]
    assert (total[2], total[5]) == ("", "=B2*C2")
    done = price_file()
    done["DPGF"]["C3"] = 300
    book = workbook.read(data, computed=saved(done))  # the same file, counted by LibreOffice
    total = cells(book["sheets"][0])[(2, 2)]
    assert (total[2], total[4], total[5]) == ("300", 300, "=B2*C2")
    assert not book["uncounted"]


def test_the_borders_of_a_merged_cell_are_those_around_it() -> None:
    wb = Workbook()
    ws = wb.active
    thin, thick = Side(style="thin"), Side(style="thick")
    ws["A1"] = "Total"
    ws["A1"].border = Border(left=thin, top=thin)
    ws["B2"].border = Border(right=thick, bottom=thin)
    ws.merge_cells("A1:B2")
    ws["B2"].border = Border(right=thick, bottom=thin)  # merging wipes it
    book = workbook.read(saved(wb))
    style = book["styles"][cells(book["sheets"][0])[(0, 0)][3]]
    assert style["border"] == [1, 3, 1, 1]  # top, right, bottom, left


def test_the_colours_of_the_theme() -> None:
    wb = Workbook()
    ws = wb.active
    ws["A1"], ws["A2"] = "bleu", "clair"
    ws["A1"].fill = PatternFill("solid", fgColor=Color(theme=4))
    ws["A2"].fill = PatternFill("solid", fgColor=Color(theme=4, tint=0.8))
    ws["A2"].font = Font(color=Color(theme=1))
    book = workbook.read(saved(wb))
    found = cells(book["sheets"][0])
    styles = [book["styles"][found[(r, 0)][3]] for r in range(2)]
    assert styles[0]["fill"] == "#4f81bd"
    assert styles[1]["fill"] == "#dce6f2" and styles[1]["color"] == "#000000"


def test_hidden_sheets_rows_and_columns_stay_hidden() -> None:
    wb = Workbook()
    ws = wb.active
    ws.append(["a", "b", "c"])
    ws.append(["d", "e", "f"])
    ws.column_dimensions["B"].hidden = True
    ws.row_dimensions[2].hidden = True
    wb.create_sheet("Calculs").sheet_state = "hidden"
    wb.create_sheet("Prix")["A1"] = "Vitrerie"
    book = workbook.read(saved(wb))
    sheet, prices = book["sheets"]
    assert (sheet["number"], prices["number"]) == (1, 3)  # as the analysis cites them
    assert (sheet["widths"]["1"], sheet["heights"]["1"], book["hidden"]) == (0, 0, 1)


def test_a_sheet_styled_to_its_end_stays_small(monkeypatch: pytest.MonkeyPatch) -> None:
    wb = Workbook()
    ws = wb.active
    ws["A1"] = "seul"
    ws["XFD1048576"].font = Font(bold=True)  # a style nobody sees
    [sheet] = workbook.read(saved(wb))["sheets"]
    assert (sheet["rows"], sheet["columns"]) == (1, 1)
    long = Workbook()
    for n in range(50):
        long.active.append([n])
    monkeypatch.setattr(workbook, "MAX_ROWS", 20)
    [sheet] = workbook.read(saved(long))["sheets"]
    assert (sheet["rows"], sheet["cut"]) == (20, True)


def test_what_does_not_open() -> None:
    with pytest.raises(workbook.Unreadable):
        workbook.read(b"PK\x03\x04 abime")


def test_a_giant_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workbook, "MAX_XML", 100)
    with pytest.raises(workbook.TooBig):
        workbook.read(saved(price_file()))


def test_a_filled_price_file_waits_for_its_totals() -> None:
    filled = fill_xlsx(saved(price_file()), {"DPGF": {"C2": 3.0}})
    assert workbook.read(filled)["uncounted"]


def test_a_number_json_cannot_write_is_only_a_text() -> None:
    wb = Workbook()
    wb.active["A1"] = 1.5
    data = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(saved(wb))) as old, zipfile.ZipFile(data, "w") as new:
        for name in old.namelist():
            new.writestr(name, old.read(name).replace(b"<v>1.5</v>", b"<v>1e999</v>"))
    [cell] = workbook.read(data.getvalue())["sheets"][0]["cells"]
    assert (cell[2], cell[4]) == ("inf", None)


def test_a_long_sheet_leaves_room_for_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workbook, "MAX_CELLS", 100)
    monkeypatch.setattr(workbook, "KEPT", 10)
    wb = Workbook()
    first = wb.active
    assert first is not None
    for r in range(200):
        first.append([r])
    for n in range(3):
        wb.create_sheet(f"Bâtiment {n}").append(["Surface", n])
    out = io.BytesIO()
    wb.save(out)
    long, *others = workbook.read(out.getvalue())["sheets"]
    assert (len(long["cells"]), long["cut"]) == (94, True)  # all but the six cells of the others
    assert [(len(s["cells"]), s["cut"]) for s in others] == [(2, False)] * 3
