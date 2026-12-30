"""The two drawings of a memoir (ADR-108), made by code from the tables of its text: the
planning in bars and the team. A table that does not say enough stays a table."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.table import Table, _Cell

from app.domain import markdown as md
from app.domain.dce import normalize
from app.domain.zone_planning import Planned, planned_zones
from app.exports.docx_builder import (
    GREY,
    WHITE,
    DocBuilder,
    _repeat_header,
    _shade,
    keep_together,
    set_widths,
    tint,
    todo,
)

CENTER = WD_PARAGRAPH_ALIGNMENT.CENTER
LEFT = WD_PARAGRAPH_ALIGNMENT.LEFT
MAX_COLUMNS = 26
MONTHS = (
    "janv.",
    "févr.",
    "mars",
    "avr.",
    "mai",
    "juin",
    "juil.",
    "août",
    "sept.",
    "oct.",
    "nov.",
    "déc.",
)
LINE = "CBD5E1"


def _plain(runs: Sequence[md.Run]) -> str:
    return "".join(todo(r.text) if r.kind == "todo" else r.text for r in runs).strip()


def _lines(table: Table, color: str, size: int, inside: bool = True) -> None:
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        drawn = inside or not side.startswith("inside")
        border = OxmlElement(f"w:{side}")
        border.set(qn("w:val"), "single" if drawn else "nil")
        border.set(qn("w:sz"), str(size))
        border.set(qn("w:space"), "0")
        border.set(qn("w:color"), color)
        borders.append(border)
    table._tbl.tblPr.append(borders)


def _narrow(table: Table, wide: int = 40) -> None:
    margins = OxmlElement("w:tblCellMar")
    for side, width in (("top", 30), ("left", wide), ("bottom", 30), ("right", wide)):
        margin = OxmlElement(f"w:{side}")
        margin.set(qn("w:w"), str(width))
        margin.set(qn("w:type"), "dxa")
        margins.append(margin)
    table._tbl.tblPr.append(margins)


def _write(
    cell: _Cell,
    text: str,
    size: float,
    *,
    bold: bool = False,
    color: RGBColor | None = None,
    align: WD_PARAGRAPH_ALIGNMENT = LEFT,
) -> None:
    p = cell.paragraphs[0]
    p.alignment, p.paragraph_format.space_after = align, Pt(0)
    p.paragraph_format.line_spacing = 1
    run = p.add_run(text)
    run.bold, run.font.size = bold, Pt(size)
    if color is not None:
        run.font.color.rgb = color


# ---------- the planning -------------------------------------------------------------------------


def _steps(zones: Sequence[Planned]) -> list[tuple[date, date]]:
    """The columns of the drawing: weeks, or several weeks when the work is long."""
    first = min(z.start for z in zones)
    first -= timedelta(days=first.weekday())
    last = max(z.end for z in zones)
    weeks = (last - first).days // 7 + 1
    days = 7 * -(-weeks // MAX_COLUMNS)
    starts = (first + timedelta(days=i) for i in range(0, 7 * weeks, days))
    return [(start, start + timedelta(days=days - 1)) for start in starts]


def _when(zone: Planned) -> str:
    start = f"{zone.start:%d/%m}" if zone.start.year == zone.end.year else f"{zone.start:%d/%m/%Y}"
    return f"{start} au {zone.end:%d/%m/%Y}"


def planning(b: DocBuilder, table: md.Table) -> bool:
    """« Planning par zone » in bars: the dates of the text, the weeks beside."""
    zones = planned_zones(
        [_plain(h) for h in table.head], [[_plain(c) for c in row] for row in table.rows]
    )
    if not zones or len(zones) < 2:
        return False
    steps = _steps(zones)
    small = max(8.0, b.min_size)
    drawn = b.doc.add_table(rows=2 + len(zones), cols=2 + len(steps))
    drawn.alignment = WD_TABLE_ALIGNMENT.CENTER
    _lines(drawn, LINE, 4)
    _narrow(drawn)
    top, days = drawn.rows[0].cells, drawn.rows[1].cells
    for j, name in enumerate(("Zone", "Dates")):
        cell = top[j].merge(days[j])
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        _write(cell, name, small + 0.5, bold=True, color=b.title_color)
    j = 0
    while j < len(steps):  # one cell a month
        month = (steps[j][0].year, steps[j][0].month)
        end = j
        while end + 1 < len(steps) and (steps[end + 1][0].year, steps[end + 1][0].month) == month:
            end += 1
        cell = top[2 + j].merge(top[2 + end]) if end > j else top[2 + j]
        _write(
            cell,
            f"{MONTHS[month[1] - 1]} {month[0]}",
            7.5,
            bold=True,
            color=b.title_color,
            align=CENTER,
        )
        j = end + 1
    for j, (start, _) in enumerate(steps):
        _write(days[2 + j], str(start.day), 6.5, color=GREY, align=CENTER)
    for cell in {id(c._tc): c for row in (top, days) for c in row}.values():
        _shade(cell, tint(b.brand, 0.1) if b.theme.in_brand else "F1F5F9")
    for row in drawn.rows[:2]:
        _repeat_header(row)
    for i, zone in enumerate(zones):
        cells, runs = drawn.rows[2 + i].cells, table.rows[i]
        _write(cells[0], zone.name, small + 0.5, bold=True)
        _write(cells[1], _when(zone), small)
        for at, (cell, unit) in enumerate(((cells[1], " jours ouvrés"), (cells[0], "")), start=3):
            if at < len(runs) and (said := _plain(runs[at])) and said not in ("—", "-"):
                p = cell.add_paragraph()
                p.alignment, p.paragraph_format.space_after = LEFT, Pt(0)
                b.md_runs(p, [*runs[at], *([md.Run("text", unit)] if unit else [])])
                for run in p.runs:
                    run.font.size = Pt(small)
        for j, (first, last) in enumerate(steps):
            if zone.start <= last and zone.end >= first:
                _shade(cells[2 + j], str(b.brand))
    text = (4.2, 3.4)
    set_widths(drawn, [*text, *[(b.width_cm - sum(text)) / len(steps)] * len(steps)])
    if len(zones) <= 15:
        keep_together(drawn)
    b.table_gap()
    return True


# ---------- the team -----------------------------------------------------------------------------

_POST = re.compile(r"\b(postes?|fonctions?|roles?|qualites?|profils?)\b")
_COUNT = re.compile(r"\b(nombre|effectifs?|nb)\b")
_LEADS = re.compile(
    r"\b(chef\w*|responsable|encadr\w+|conduct\w+|referent\w*|direct\w+|dirigeant\w*|gerant\w*"
    r"|coordinat\w+|superviseur\w*)\b"
)
_STANDS_IN = re.compile(r"\bremplac\w+|\bsuppleant\w*|\bpool\b")


@dataclass(frozen=True)
class Post:
    name: str
    count: int

    @property
    def leads(self) -> bool:
        words = normalize(self.name)
        return bool(_LEADS.search(words)) and not _STANDS_IN.search(words)


def posts_of(table: md.Table) -> list[Post] | None:
    """The team as the text gives it: each post with its number. None when it is another table,
    or when one number is missing."""
    head = [normalize(_plain(h)) for h in table.head]
    post = next((j for j, h in enumerate(head) if _POST.search(h)), None)
    count = next((j for j, h in enumerate(head) if _COUNT.search(h)), None)
    if post is None or count is None or post == count:
        return None
    found = []
    for row in table.rows:
        if len(row) <= max(post, count):
            return None
        name, said = _plain(row[post]), re.match(r"\d+", _plain(row[count]))
        if normalize(name).startswith("total"):
            continue
        if not name or not said or "[" in name:
            return None
        if int(said.group()):
            found.append(Post(name, int(said.group())))
    under = [p for p in found if not p.leads]
    return found if 0 < len(under) <= 5 and len(under) < len(found) else None


def team(b: DocBuilder, posts: Sequence[Post]) -> None:
    """Who leads above, the others side by side below."""
    leaders = [p for p in posts if p.leads]
    under = [p for p in posts if not p.leads]
    drawn = b.doc.add_table(rows=len(leaders) + 1, cols=len(under))
    drawn.alignment = WD_TABLE_ALIGNMENT.CENTER
    _lines(drawn, "FFFFFF", 36)
    _narrow(drawn, 90)

    def box(cell: _Cell, post: Post, fill: str, color: RGBColor | None) -> None:
        _shade(cell, fill)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        size = max(9.5, b.min_size)
        _write(cell, post.name, size, bold=True, color=color, align=CENTER)
        p = cell.add_paragraph()
        p.alignment, p.paragraph_format.space_after = CENTER, Pt(0)
        run = p.add_run(f"{post.count} personne{'s' if post.count > 1 else ''}")
        run.font.size = Pt(max(8.5, b.min_size))
        if color is not None:
            run.font.color.rgb = color

    for i, post in enumerate(leaders):
        cells = drawn.rows[i].cells
        cell = cells[0].merge(cells[-1]) if len(under) > 1 else cells[0]
        box(cell, post, str(b.brand), WHITE)
    for cell, post in zip(drawn.rows[-1].cells, under, strict=True):
        soft = tint(b.brand, 0.14) if b.theme.in_brand else "E2E8F0"
        box(cell, post, soft, None)
    for row in drawn.rows:
        row.height = Cm(1.2)
    set_widths(drawn, [b.width_cm / len(under)] * len(under))
    keep_together(drawn)
    b.table_gap()
