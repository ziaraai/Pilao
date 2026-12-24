"""A workbook read for the screen (ADR-082): what each cell shows, its colours, its borders, the
merged cells and the sizes, in a small JSON the page draws as Excel does. The file comes from
outside: its size is looked at before anything is opened, and a sheet is cut rather than endless.
"""

import colorsys
import io
import math
import re
import zipfile
from typing import Any

from lxml import etree
from openpyxl import load_workbook
from openpyxl.styles.colors import COLOR_INDEX, Color
from openpyxl.utils import column_index_from_string
from openpyxl.worksheet.worksheet import Worksheet

from app.domain.cell_text import cell_text

MAX_XML = 25 * 1024 * 1024  # of the sheets once unzipped: a few seconds of reading
MAX_ROWS = 3000
MAX_COLUMNS = 150
MAX_CELLS = 60_000  # of the whole workbook
KEPT = 4_000  # of them, at most, for a sheet that follows a long one
WIDTH = 64  # pixels of a column nobody sized, as Excel draws it
HEIGHT = 20
_BORDERS = {
    **dict.fromkeys(("hair", "thin", "dotted", "dashed", "dashDot", "dashDotDot"), 1),
    **dict.fromkeys(("medium", "mediumDashed", "mediumDashDot", "mediumDashDotDot"), 2),
    **dict.fromkeys(("slantDashDot", "double"), 2),
    "thick": 3,
}
_DOWN = {"center": "middle", "top": "top", "justify": "top", "distributed": "middle"}
# the colours of a workbook that brings no theme of its own (Office 2007-2010)
_THEME = ["ffffff", "000000", "eeece1", "1f497d", "4f81bd", "c0504d"]
_THEME += ["9bbb59", "8064a2", "4bacc6", "f79646", "0000ff", "800080"]
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


class Unreadable(Exception):
    """Not a workbook openpyxl can open (damaged, or closed by a password)."""


class TooBig(Exception):
    """Too heavy to be drawn here: it is downloaded."""


def _weigh(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as packed:
            heavy = sum(
                entry.file_size
                for entry in packed.infolist()
                if entry.filename.startswith(("xl/worksheets/", "xl/sharedStrings", "xl/styles"))
            )
    except (zipfile.BadZipFile, ValueError, OSError) as exc:
        raise Unreadable from exc
    if heavy > MAX_XML:
        raise TooBig


def _opened(data: bytes, results: bool) -> Any:
    try:
        return load_workbook(io.BytesIO(data), data_only=results)
    except Exception as exc:  # a file from outside: openpyxl raises anything on a damaged one
        raise Unreadable from exc


# ---------- the colours --------------------------------------------------------------------


def _theme(raw: Any) -> list[str]:
    if not raw:
        return _THEME
    try:
        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        scheme = etree.fromstring(raw, parser).find(f".//{_A}clrScheme")
        found = [c[0].get("lastClr") or c[0].get("val") for c in scheme]
    except (etree.XMLSyntaxError, TypeError, IndexError):
        return _THEME
    if len(found) < 12 or not all(re.fullmatch(r"[0-9A-Fa-f]{6}", c or "") for c in found[:12]):
        return _THEME
    # Excel counts the light one first, the file writes the dark one first
    return [found[1], found[0], found[3], found[2], *found[4:12]]


def _tinted(rgb: str, tint: float) -> str:
    red, green, blue = (int(rgb[i : i + 2], 16) / 255 for i in (0, 2, 4))
    hue, light, much = colorsys.rgb_to_hls(red, green, blue)
    light = light * (1 + tint) if tint < 0 else light * (1 - tint) + tint
    return "".join(f"{round(c * 255):02x}" for c in colorsys.hls_to_rgb(hue, light, much))


def _colour(color: Color | None, theme: list[str]) -> str | None:
    if color is None:
        return None
    if color.type == "theme":
        at = color.theme
        rgb = theme[at] if isinstance(at, int) and 0 <= at < len(theme) else None
    elif color.type == "indexed":
        at = color.indexed
        rgb = COLOR_INDEX[at][2:] if isinstance(at, int) and 0 <= at < 64 else None
    else:
        rgb = color.rgb[-6:] if isinstance(color.rgb, str) else None
    if rgb is None or not re.fullmatch(r"[0-9A-Fa-f]{6}", rgb):
        return None
    return "#" + (_tinted(rgb, color.tint) if color.tint else rgb).lower()


# ---------- the style of a cell ------------------------------------------------------------


def _sides(cell: Any) -> list[int]:
    """Its lines: above, right, below, left."""
    border = cell.border
    sides = (border.top, border.right, border.bottom, border.left)
    return [_BORDERS.get(side.style, 0) if side is not None and side.style else 0 for side in sides]


def _style(cell: Any, theme: list[str]) -> dict[str, Any]:
    font, fill, place = cell.font, cell.fill, cell.alignment
    across = place.horizontal
    if across in ("centerContinuous", "distributed"):
        across = "center"
    solid = getattr(fill, "patternType", None) == "solid"
    said = {
        "bold": bool(font.b),
        "italic": bool(font.i),
        "underline": bool(font.u),
        "strike": bool(font.strike),
        "size": float(font.sz) if font.sz and font.sz != 11 else None,
        "color": _colour(font.color, theme),
        "fill": _colour(fill.fgColor, theme) if solid else None,
        "across": across if across in ("left", "center", "right", "justify") else None,
        "down": _DOWN.get(place.vertical or ""),
        "wrap": bool(place.wrap_text) or across == "justify",
        "indent": int(place.indent) if place.indent else None,
        "border": _sides(cell),
    }
    empty = (None, False, [0, 0, 0, 0])
    return {k: v for k, v in said.items() if v not in empty}


class _Styles:
    """Each look once: a cell only says which one is its own."""

    def __init__(self, theme: list[str]) -> None:
        self.theme = theme
        self.all: list[dict[str, Any]] = []
        self._known: dict[str, int] = {}
        self._of: dict[int, int] = {}

    def _keep(self, style: dict[str, Any]) -> int:
        key = repr(style)
        if key not in self._known:
            self._known[key] = len(self.all)
            self.all.append(style)
        return self._known[key]

    def of(self, cell: Any) -> int:
        if cell.style_id not in self._of:
            self._of[cell.style_id] = self._keep(_style(cell, self.theme))
        return self._of[cell.style_id]

    def around(self, sheet: Worksheet, box: Any) -> int:
        """A merged cell has the look of its first one, and the lines of its four sides."""
        first = sheet.cell(box.min_row, box.min_col)
        last = sheet.cell(box.max_row, box.max_col)
        one, other = _sides(first), _sides(last)
        lines = [one[0], other[1] or one[1], other[2] or one[2], one[3]]
        style = {k: v for k, v in _style(first, self.theme).items() if k != "border"}
        return self._keep(style | ({"border": lines} if any(lines) else {}))

    def seen(self, at: int) -> bool:
        return "fill" in self.all[at] or "border" in self.all[at]


# ---------- a sheet ------------------------------------------------------------------------


def _widths(sheet: Worksheet, columns: int) -> tuple[int, dict[str, int]]:
    usual = sheet.sheet_format.defaultColWidth
    out = {}
    for letter, column in sheet.column_dimensions.items():
        first = column.min or column_index_from_string(letter)
        for at in range(first, min(column.max or first, columns) + 1):
            if column.hidden:
                out[str(at - 1)] = 0
            elif column.width and column.customWidth:
                out[str(at - 1)] = int(column.width * 7 + 5)
    return int(usual * 7 + 5) if usual else WIDTH, out


def _heights(sheet: Worksheet, rows: int) -> tuple[int, dict[str, int]]:
    out = {}
    for at, row in sheet.row_dimensions.items():
        if at <= rows and row.hidden:
            out[str(at - 1)] = 0
        elif at <= rows and row.height:
            out[str(at - 1)] = round(row.height * 4 / 3)
    usual = sheet.sheet_format.defaultRowHeight
    return round(usual * 4 / 3) if usual else HEIGHT, out


def _kept(value: Any) -> int | float | None:
    """What the page adds up when several cells are chosen."""
    number = isinstance(value, int | float) and not isinstance(value, bool)
    return value if number and math.isfinite(value) else None


def _formula(cell: Any) -> str | None:
    if getattr(cell, "data_type", None) != "f":
        return None
    text = getattr(cell.value, "text", cell.value)  # an array formula keeps its text there
    return str(text) if text else None


def _cells(sheet: Worksheet) -> list[tuple[int, int, Any]]:
    """Those the file writes, row after row: a sheet may say it goes to its millionth row."""
    return [(*at, sheet._cells[at]) for at in sorted(sheet._cells)]


def _sheet(sheet: Worksheet, values: Worksheet, styles: _Styles, left: int) -> dict[str, Any]:
    boxes = {(b.min_row, b.min_col): b for b in sheet.merged_cells.ranges}
    inside = {
        at
        for b in boxes.values()
        if (b.max_row - b.min_row + 1) * (b.max_col - b.min_col + 1) <= MAX_CELLS
        for at in (
            (r, c) for r in range(b.min_row, b.max_row + 1) for c in range(b.min_col, b.max_col + 1)
        )
    } - set(boxes)
    cells: list[list[Any]] = []
    merges: list[list[int]] = []
    rows = columns = 0
    cut = False
    for row, column, cell in _cells(sheet):
        if (row, column) in inside:
            continue
        box = boxes.get((row, column))
        style = styles.around(sheet, box) if box is not None else styles.of(cell)
        kept = values._cells.get((row, column))
        value = kept.value if kept is not None else None
        text = cell_text(value, cell.number_format)
        formula = _formula(cell)
        if not text and formula is None and not styles.seen(style):
            continue
        if row > MAX_ROWS or column > MAX_COLUMNS or len(cells) >= left:
            cut = cut or bool(text)
            continue
        cells.append([row - 1, column - 1, text, style, _kept(value), formula])
        rows = max(rows, min(box.max_row, MAX_ROWS) if box else row)
        columns = max(columns, min(box.max_col, MAX_COLUMNS) if box else column)
        if box is not None:
            merges.append(
                [
                    row - 1,
                    column - 1,
                    min(box.max_row, MAX_ROWS) - 1,
                    min(box.max_col, MAX_COLUMNS) - 1,
                ]
            )
    width, widths = _widths(sheet, columns)
    height, heights = _heights(sheet, rows)
    return {
        "name": sheet.title,
        "rows": rows,
        "columns": columns,
        "width": width,
        "widths": widths,
        "height": height,
        "heights": heights,
        "merges": merges,
        "cells": cells,
        "cut": cut,
    }


# ---------- the workbook -------------------------------------------------------------------


def _uncounted(written: Any, values: Any) -> bool:
    """A formula without its result: the file was written by a program, not by Excel (a price
    file Pilao filled)."""
    return any(
        cell.data_type == "f" and values[sheet.title]._cells[at].value is None
        for sheet in written.worksheets
        if sheet.title in values.sheetnames
        for at, cell in sheet._cells.items()
        if at in values[sheet.title]._cells
    )


def read(data: bytes, computed: bytes | None = None) -> dict[str, Any]:
    """The sheets a person sees. ``uncounted``: some formulas have no result yet; LibreOffice
    counts them, and the same workbook comes back in ``computed``."""
    _weigh(data)
    written = _opened(data, results=False)
    values = _opened(computed or data, results=True)
    styles = _Styles(_theme(written.loaded_theme))
    sheets, left = [], MAX_CELLS
    shown = [
        (number, sheet)
        for number, sheet in enumerate(written.worksheets, start=1)
        if sheet.sheet_state == "visible" and sheet.title in values.sheetnames
    ]
    share = min(KEPT, MAX_CELLS // max(len(shown), 1))
    waiting = sum(min(share, len(sheet._cells)) for _, sheet in shown)
    for number, sheet in shown:
        waiting -= min(share, len(sheet._cells))
        # its number counts the hidden ones: it is the « page » the analysis cites
        drawn = _sheet(sheet, values[sheet.title], styles, left - waiting)
        sheets.append({"number": number, **drawn})
        left -= len(drawn["cells"])
    hidden = sum(s.sheet_state != "visible" for s in written.worksheets)
    return {
        "sheets": sheets,
        "styles": styles.all,
        "hidden": hidden,
        "uncounted": _uncounted(written, values),
    }
