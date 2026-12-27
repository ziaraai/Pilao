"""The buyer's « acte d'engagement » in PDF, filled by writing on its pages (ADR-098).

As a person would by hand: the values go over the dots, in the empty cells and after the labels.
Nothing of the buyer's page is taken away. Read with pdfplumber, the text of a page has no
paragraph and no field: lines, blanks and boxes are found from where the characters are.
"""

import io
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from itertools import groupby
from statistics import median
from typing import Any

import pdfplumber
from pdfminer.pdftypes import resolve1
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen.canvas import Canvas

from app.domain.commitment import fields_of
from app.exports.commitment_read import (
    BOX,
    BOX_CHARS,
    LEADER,
    UNIT,
    CellRead,
    NothingToFill,
    Paragraph,
    PieceReader,
    Spot,
)
from app.exports.signed_quote import INK, fonts

MAX_PAGES = 60  # an act has ten pages; a whole file of the market is not one
_SYMBOLS = re.compile("Wingdings|Webdings|Symbol|Dingbats", re.IGNORECASE)
_SYMBOL_BOXES = "¨oqr❑\uf06f\uf071\uf072\uf0a8\uf02a\uf030"
_COLUMN_GAP = 2.2  # in heights of character: further, it is another column
_YELLOW = (1.0, 0.93, 0.4)
_SMALLEST, _LARGEST = 6.0, 10.5


@dataclass(frozen=True)
class Glyph:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float
    size: float


@dataclass(frozen=True)
class Area:
    """A place to write: a stretch of a line, or a cell (several lines)."""

    page: int
    x0: float
    x1: float
    top: float
    bottom: float
    size: float
    cell: bool = False
    dots: bool = False  # written a little above them, to be read


class _Write(Spot):
    def __init__(self, reader: "PdfActReader", area: Area) -> None:
        self.reader, self.area = reader, area

    def write(self, value: str, todo: bool) -> None:
        self.reader.written.append((self.area, value, todo))

    def tick(self) -> None:  # an empty cell that stands for a box
        self.write("X", False)


class _Tick(Spot):
    def __init__(self, reader: "PdfActReader", page: int, glyph: Glyph) -> None:
        self.reader, self.page, self.glyph = reader, page, glyph

    def tick(self) -> None:
        self.reader.ticked.append((self.page, self.glyph))


@dataclass
class _Line:
    """A line of one column: its text, and the glyph of each character (none: a space)."""

    glyphs: list[Glyph]
    page: int
    limit: float  # how far a value written after it may go
    text: str = ""
    at: list[Glyph | None] = field(default_factory=list)

    def __post_init__(self) -> None:
        last: Glyph | None = None
        for g in self.glyphs:
            if last is not None and g.x0 - last.x1 > 0.18 * last.size and last.text != " ":
                self.text += " "
                self.at.append(None)
            self.text += g.text
            self.at += [g] * len(g.text)
            last = g

    @property
    def x0(self) -> float:
        return self.glyphs[0].x0

    @property
    def x1(self) -> float:
        return self.glyphs[-1].x1

    @property
    def top(self) -> float:
        return min(g.top for g in self.glyphs)

    @property
    def bottom(self) -> float:
        return max(g.bottom for g in self.glyphs)

    @property
    def size(self) -> float:
        return max(g.size for g in self.glyphs)


class _Paragraph:
    """One line, or the lines of a clause that goes on."""

    def __init__(self, reader: "PdfActReader", lines: Sequence[_Line]) -> None:
        self.reader, self.lines = reader, lines
        self.text = " ".join(line.text for line in lines)
        self.at: list[tuple[_Line, Glyph] | None] = []
        for i, line in enumerate(lines):
            self.at += ([None] if i else []) + [(line, g) if g else None for g in line.at]

    def _area(self, line: _Line, x0: float, x1: float) -> Area:
        return Area(line.page, x0, x1, line.top, line.bottom, line.size)

    def dots(self, start: int, end: int) -> Spot:
        held = [x for x in self.at[start:end] if x is not None]
        line, first = held[0]
        last = [g for own, g in held if own is line][-1]
        return _Write(self.reader, replace(self._area(line, first.x0 + 1, last.x1), dots=True))

    def box(self, start: int, end: int) -> Spot:
        line, glyph = next(x for x in self.at[start:end] if x is not None)
        return _Tick(self.reader, line.page, glyph)

    def after(self) -> Spot:
        line = self.lines[-1]
        return _Write(self.reader, self._area(line, line.x1 + 4, line.limit))

    def inside(self) -> Spot:  # a PDF has no empty paragraph
        raise NotImplementedError


class _Gap:
    """The white space left under « [Indiquer le nom commercial… ] »."""

    text = ""

    def __init__(self, reader: "PdfActReader", under: _Line, bottom: float) -> None:
        self.reader = reader
        self.area = Area(under.page, under.x0, under.limit, under.bottom, bottom, under.size, True)

    def inside(self) -> Spot:
        return _Write(self.reader, self.area)

    def dots(self, start: int, end: int) -> Spot:
        raise NotImplementedError

    box = dots

    def after(self) -> Spot:
        raise NotImplementedError


class _Cell:
    def __init__(
        self, reader: "PdfActReader", page: int, box: tuple[float, ...], lines: list[_Line]
    ) -> None:
        self.reader, self.page, self.box, self.lines = reader, page, box, lines

    def paragraphs(self) -> Sequence[_Paragraph]:
        return self.reader.joined(self.lines, self.box[2])

    def spot(self) -> Spot:
        x0, top, x1, bottom = self.box
        size = 9.0
        if self.lines:  # dots, or a unit: the value goes over the first, before the second
            line = self.lines[0]
            size = line.size
            if not LEADER.search(line.text) and line.x0 > x0 + 24:
                x1 = line.x0
            elif UNIT.match(line.text) and not LEADER.search(line.text):
                x0 = line.x1
        return _Write(self.reader, Area(self.page, x0 + 4, x1 - 3, top, bottom, size, cell=True))


class PdfActReader(PieceReader):
    """The act of a PDF file."""

    def __init__(self, data: bytes) -> None:
        super().__init__()
        self.data = data
        self.written: list[tuple[Area, str, bool]] = []
        self.ticked: list[tuple[int, Glyph]] = []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(pdf.pages) > MAX_PAGES or _has_fields(pdf.doc.catalog):
                raise NothingToFill
            glyphs = [
                [g for c in page.chars if c.get("upright", True) and (g := _glyph(c))]
                for page in pdf.pages
            ]
            self.sizes = [(float(page.width), float(page.height)) for page in pdf.pages]
            self.body = median([g.size for own in glyphs for g in own] or [10.0])
            running = _running(glyphs, [high for _, high in self.sizes])
            for number, page in enumerate(pdf.pages):
                self._page(number, page, running[number])
                page.close()

    # ---- a page

    def _page(self, number: int, page: Any, glyphs: list[Glyph]) -> None:
        glyphs += _drawn_boxes([*page.rects, *page.curves], glyphs)
        if not glyphs:
            return
        right = max(min(max(g.x1 for g in glyphs), float(page.width) - 20), page.width * 0.85)
        tables = _tables(page)
        blocks: list[tuple[float, Any]] = []
        for table in tables:
            inside = [g for g in glyphs if _in(g, table.bbox)]
            glyphs = [g for g in glyphs if not _in(g, table.bbox)]
            blocks.append((table.bbox[1], self._rows(number, table, inside)))
        lines = _lines(glyphs, number, right)
        said = [p for p in self.joined(lines, right) if not self._note(p)]
        blocks = sorted([*blocks, *((p.lines[0].top, p) for p in said)], key=lambda b: b[0])
        if not blocks:
            return
        ends = [top for top, _ in blocks[1:]] + [float(page.height) * 0.92]
        pending: list[Paragraph] = []
        for (_, block), end in zip(blocks, ends, strict=True):
            if isinstance(block, _Paragraph):
                pending.append(block)
                last = block.lines[-1]
                if block.text.lstrip().startswith("[") and end - last.bottom > 1.2 * last.size:
                    pending.append(_Gap(self, last, end))
                continue
            self._said(pending)
            pending = []
            self._table(block)
        self._said(pending)

    def _said(self, paragraphs: list[Paragraph]) -> None:
        """« Nom commercial… / Adresse… / Téléphone / SIRET », each on its line in a frame: labels
        with nothing after, as in the cell of a table."""
        for framed, run in groupby(paragraphs, key=lambda p: _bare_label(p.text)):
            group = list(run)
            self._paragraphs(group, cell=framed and len(group) >= 3)

    def _note(self, paragraph: _Paragraph) -> bool:
        """A note at the foot of a page: it comes in the middle of a table that goes on."""
        return bool(
            paragraph.lines[0].size < self.body - 0.8
            and re.match(r"\s*(?:\(?\d{1,2}\)?|\*+)\s", paragraph.text)
        )

    def joined(self, lines: list[_Line], right: float) -> list[_Paragraph]:
        """The lines of a clause put together: one goes on when it reaches the right side and the
        next follows closely in the same size."""
        groups: list[list[_Line]] = []
        for line in lines:
            last = groups[-1][-1] if groups else None
            if (
                last is not None
                and line.top - last.bottom < 0.9 * last.size
                and line.top > last.top
                and abs(line.size - last.size) < 0.6
                and (last.x1 > right - 0.12 * (right - last.x0) - 12 or _goes_on(last, line))
                and not LEADER.search(last.text[-6:])
                and not _starts_anew(line.text)
            ):
                groups[-1].append(line)
            else:
                groups.append([line])
        return [_Paragraph(self, g) for g in groups]

    def _rows(self, number: int, table: Any, glyphs: list[Glyph]) -> list[list[CellRead]]:
        rows = []
        for row in table.rows:
            cells = []
            for column, box in enumerate(row.cells):
                if box is None:
                    continue
                held = _lines([g for g in glyphs if _in(g, box)], number, box[2] - 3)
                text = " ".join(" ".join(line.text for line in held).split())
                bare = "".join(c for c in text if c != BOX and c not in BOX_CHARS).strip()
                has_box = text != bare and any(c == BOX or c in BOX_CHARS for c in text)
                empty = not has_box and bool(UNIT.match(LEADER.sub("", bare)))
                wide = box[2] - box[0] > 8 and box[3] - box[1] > 7
                if empty and not wide:
                    continue  # a border drawn double
                place = _Cell(self, number, box, held)
                cells.append(CellRead(place, column, bare, empty, has_box and not bare))
            rows.append(cells)
        return rows

    # ---- writing

    def to_bytes(self) -> bytes:
        writer = PdfWriter(clone_from=io.BytesIO(self.data))
        for number, page in enumerate(writer.pages):
            areas = [w for w in self.written if w[0].page == number]
            ticks = [g for at, g in self.ticked if at == number]
            if areas or ticks:
                page.transfer_rotation_to_content()
                layer = PdfReader(io.BytesIO(_layer(self.sizes[number], areas, ticks))).pages[0]
                box = page.mediabox
                page.merge_translated_page(layer, float(box.left), float(box.bottom))
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()


# ---------- reading a page ------------------------------------------------------------------


def _has_fields(catalog: dict[str, Any]) -> bool:
    """A form to type in: its fields are drawn over the page and would hide what is written."""
    form = resolve1(catalog.get("AcroForm"))
    return bool(form and resolve1(form.get("Fields")))


def _glyph(c: dict[str, Any]) -> Glyph | None:
    text = c["text"]
    if not text.strip():
        return None
    if _SYMBOLS.search(c.get("fontname") or "") and text in _SYMBOL_BOXES:
        text = BOX
    return Glyph(text, c["x0"], c["x1"], c["top"], c["bottom"], float(c["size"]))


def _running(pages: list[list[Glyph]], heights: Sequence[float]) -> list[list[Glyph]]:
    """The pages without the lines that come back at their top or at their foot."""
    edges: list[list[tuple[str, list[Glyph]]]] = []
    for glyphs, height in zip(pages, heights, strict=True):
        at_edge = [g for g in glyphs if g.bottom < height * 0.1 or g.top > height * 0.9]
        rows: dict[int, list[Glyph]] = {}
        for g in at_edge:
            rows.setdefault(round(g.bottom / 3), []).append(g)
        edges.append(
            [(re.sub(r"[\d\s]", "", "".join(g.text for g in row)), row) for row in rows.values()]
        )
    count = Counter(text for own in edges for text in {text for text, _ in own})
    often = max(3, len(pages) / 2)
    out = []
    for glyphs, own in zip(pages, edges, strict=True):
        gone = {
            id(g)
            for text, row in own
            if count[text] >= often or re.search(r"page(sur|/)?$", text, re.IGNORECASE)
            for g in row
        }
        out.append([g for g in glyphs if id(g) not in gone])
    return out


def _drawn_boxes(shapes: Iterable[dict[str, Any]], glyphs: Sequence[Glyph]) -> list[Glyph]:
    """The small empty squares drawn on the page."""
    found: list[Glyph] = []
    for s in shapes:
        x0, x1, top, bottom = s["x0"], s["x1"], s["top"], s["bottom"]
        wide, high = x1 - x0, bottom - top
        if not (5 <= wide <= 16 and abs(wide - high) < 2):
            continue
        middle = ((x0 + x1) / 2, (top + bottom) / 2)
        if any(g.x0 < middle[0] < g.x1 and g.top < middle[1] < g.bottom for g in glyphs):
            continue
        if any(abs(b.x0 - x0) < 4 and abs(b.top - top) < 4 for b in found):
            continue
        found.append(Glyph(BOX, x0, x1, top, bottom, high))
    return found


def _in(g: Glyph, box: Sequence[float]) -> bool:
    x, y = (g.x0 + g.x1) / 2, (g.top + g.bottom) / 2
    return box[0] <= x < box[2] and box[1] <= y < box[3]


def _tables(page: Any) -> list[Any]:
    """The tables of the page: one inside another left out, and a frame drawn around others."""
    found = page.filter(lambda o: not _highlight(o)).find_tables()
    found.sort(key=lambda t: -(t.bbox[2] - t.bbox[0]) * (t.bbox[3] - t.bbox[1]))
    kept: list[Any] = []
    for i, t in enumerate(found):
        if any(_holds(k, t) for k in kept):
            continue
        if len(t.cells) == 1 and any(_holds(t, other) for other in found[i + 1 :]):
            continue
        kept.append(t)
    return kept


def _holds(table: Any, other: Any) -> bool:
    x, y = (other.bbox[0] + other.bbox[2]) / 2, (other.bbox[1] + other.bbox[3]) / 2
    x0, top, x1, bottom = table.bbox
    return bool(x0 <= x <= x1 and top <= y <= bottom)


def _highlight(o: dict[str, Any]) -> bool:
    """The yellow behind words to change: not the side of a cell."""
    color = o.get("non_stroking_color")
    if o["object_type"] != "rect" or not isinstance(color, tuple | list) or len(color) != 3:
        return False
    red, green, blue = color
    return bool(red > 0.9 and green > 0.9 and blue < 0.6 and o["bottom"] - o["top"] < 24)


def _lines(glyphs: list[Glyph], page: int, right: float) -> list[_Line]:
    """The lines, cut where a wide gap opens another column."""
    rows: list[list[Glyph]] = []
    for g in sorted(glyphs, key=lambda g: ((g.top + g.bottom) / 2, g.x0)):
        middle = (g.top + g.bottom) / 2
        row = rows[-1] if rows else None
        if row and abs(middle - sum((x.top + x.bottom) / 2 for x in row) / len(row)) < 0.35 * max(
            g.size, 6
        ):
            row.append(g)
        else:
            rows.append([g])
    out: list[_Line] = []
    for row in rows:
        row.sort(key=lambda g: g.x0)
        parts = [[row[0]]]
        for g in row[1:]:
            last = parts[-1][-1]
            wide = g.x0 - last.x1 > _COLUMN_GAP * max(last.size, g.size)
            if wide and last.text != BOX:
                parts.append([g])
            else:
                parts[-1].append(g)
        for part, after in zip(parts, [*parts[1:], None], strict=True):
            out.append(_Line(part, page, after[0].x0 - 6 if after else right))
    return out


def _bare_label(text: str) -> bool:
    return 0 < len(text) < 120 and not text.rstrip().endswith(":") and bool(fields_of(text))


def _goes_on(last: _Line, line: _Line) -> bool:
    """« Nom commercial et dénomination / sociale »: a label cut in the middle."""
    return line.text[:1].islower() and last.text.rstrip()[-1:] not in ":.;,)"


def _starts_anew(text: str) -> bool:
    """A list item, a box or a numbered title: not the rest of the line above."""
    return bool(re.match(rf"\s*(?:[{BOX}{BOX_CHARS}\-–•·▪■►➢*]|\d+(?:[.\-)]|\s-))", text))


# ---------- writing on it -------------------------------------------------------------------


def _layer(
    page: tuple[float, float],
    areas: Sequence[tuple[Area, str, bool]],
    ticks: Sequence[Glyph],
) -> bytes:
    """An empty page of the same size with the values where they go."""
    regular, bold = fonts()
    out = io.BytesIO()
    c = Canvas(out, pagesize=page)
    for area, value, todo in areas:
        _write(c, page[1], area, value.replace("\u202f", "\u00a0"), todo, regular)
    c.setFillColorRGB(*INK)
    for g in ticks:
        size = max(g.x1 - g.x0, g.bottom - g.top, 8) * 0.95
        c.setFont(bold, size)
        middle = (g.x0 + g.x1) / 2
        c.drawCentredString(middle, page[1] - (g.top + g.bottom) / 2 - size * 0.35, "X")
    c.save()
    return out.getvalue()


def _write(c: Canvas, height: float, area: Area, value: str, todo: bool, font: str) -> None:
    wide = max(area.x1 - area.x0, 20.0)
    size = min(max(area.size, 8.0), _LARGEST)
    room = area.bottom - area.top if area.cell else size * 1.2
    while size > _SMALLEST:
        lines = simpleSplit(value, font, size, wide)
        if len(lines) * size * 1.15 <= max(room, size * 1.2):
            break
        size -= 0.5
    lines = simpleSplit(value, font, size, wide) if area.cell else [value]
    if area.cell:
        y = height - (area.top + area.bottom) / 2 + (len(lines) * size * 1.15) / 2 - size * 0.9
    else:
        y = height - area.bottom + 0.22 * area.size + (2.2 if area.dots and not todo else 0)
    for line in lines:
        if todo:
            c.setFillColorRGB(*_YELLOW)
            long = pdfmetrics.stringWidth(line, font, size)
            c.rect(area.x0 - 1, y - size * 0.25, long + 2, size * 1.15, stroke=0, fill=1)
        c.setFillColorRGB(*INK)
        c.setFont(font, size)
        c.drawString(area.x0, y, line)
        y -= size * 1.15
