"""Word documents in the company's colours (US-4.5, US-4.6 CA1).

One builder for every generated document: A4, Arial (rendered by LibreOffice with its
metric-compatible Liberation Sans), headings in the brand colour, the logo in the header,
"Page X / Y" in the footer, and every ``[À COMPLÉTER : …]`` highlighted in yellow and
collected, so the document knows what the company still has to fill in.
"""

import io
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_BREAK, WD_COLOR_INDEX, WD_PARAGRAPH_ALIGNMENT, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.shared import Cm, Pt, RGBColor, Twips
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph

from app.domain import markdown as md
from app.domain.memoir_checks import marker_key

DEFAULT_BRAND = "011844"  # Pilao navy, when the company has not chosen a colour
FONT = "Arial"
BODY_SIZE = 10.5  # points (memoir_plan.BODY_SIZE counts words per page with it)
GREY = RGBColor(0x64, 0x74, 0x8B)
INK = RGBColor(0x1F, 0x29, 0x37)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
_HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")


def todo(what: str) -> str:
    return f"[À COMPLÉTER : {what}]"


@dataclass(frozen=True)
class Line:
    """What a document asks and what it says: a line the company can fill or correct (ADR-078)."""

    key: str
    text: str  # what is asked, as written in the marker
    label: str
    value: str | None  # None: still missing
    source: str | None = None
    answered: bool = False  # said by the company for this dossier
    options: tuple[str, ...] = ()  # boxes to tick: the answer is one of them…
    several: bool = False  # … or several, one a line


@dataclass(frozen=True)
class Theme:
    """How a document is dressed: the same content in each (ADR-108)."""

    chapter: Literal["banner", "bar", "line"] = "banner"  # what a chapter opens on
    in_brand: bool = True  # the titles in the company's colour, else in black
    head: Literal["brand", "soft", "plain"] = "brand"  # the first row of a table
    side_cm: float = 2.2  # the margins
    top_cm: float = 2.0
    body: float = BODY_SIZE
    titles: tuple[float, float, float] = (15, 12.5, 11)
    line: float = 1.15
    after: float = 6
    tight: bool = False  # tables and gaps as small as they can be read


def _brand(color: str | None) -> RGBColor:
    m = _HEX.match(color or "")
    return RGBColor.from_string((m.group(1) if m else DEFAULT_BRAND).upper())


def _set_font(style_font: object, size: float | None = None, name: str = FONT) -> None:
    font = style_font  # docx.text.font.Font
    font.name = name  # type: ignore[attr-defined]
    if size:
        font.size = Pt(size)  # type: ignore[attr-defined]
    r_pr = font._element.get_or_add_rPr()  # type: ignore[attr-defined]
    fonts = r_pr.get_or_add_rFonts()
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        fonts.set(qn(attr), name)
    for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        fonts.attrib.pop(qn(attr), None)  # a theme font would win over ours


def _field(
    paragraph: Paragraph, instruction: str, placeholder: str = "1", size_pt: float | None = None
) -> None:
    """A Word field (PAGE, NUMPAGES…) that Word and LibreOffice compute when laying out."""
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), instruction)
    run = OxmlElement("w:r")
    if size_pt is not None:  # the same small grey as the text around it
        r_pr = OxmlElement("w:rPr")
        color = OxmlElement("w:color")
        color.set(qn("w:val"), str(GREY))
        size = OxmlElement("w:sz")
        size.set(qn("w:val"), str(round(size_pt * 2)))
        r_pr.append(color)
        r_pr.append(size)
        run.append(r_pr)
    text = OxmlElement("w:t")
    text.text = placeholder
    run.append(text)
    field.append(run)
    paragraph._p.append(field)


def tint(color: RGBColor, keep: float) -> str:
    """The colour mixed with white (``keep`` of the colour): light fills from the brand."""
    return "".join(f"{round(255 - (255 - c) * keep):02X}" for c in (color[0], color[1], color[2]))


def _paragraph_shading(p_pr: BaseOxmlElement, hex_color: str) -> None:
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), hex_color)
    p_pr.append(shading)


def _paragraph_borders(p_pr: BaseOxmlElement, sides: dict[str, tuple[int, int, str]]) -> None:
    """``sides``: side → (size in eighths of a point, space in points, colour)."""
    borders = OxmlElement("w:pBdr")
    for side in ("top", "left", "bottom", "right"):
        if side not in sides:
            continue
        size, space, color = sides[side]
        border = OxmlElement(f"w:{side}")
        border.set(qn("w:val"), "single")
        border.set(qn("w:sz"), str(size))
        border.set(qn("w:space"), str(space))
        border.set(qn("w:color"), color)
        borders.append(border)
    p_pr.append(borders)


def _table_look(table: object, line: str, tight: bool = False) -> None:
    """Light lines between rows, none at the sides, roomy cells (no black grid)."""
    tbl_pr = table._tbl.tblPr  # type: ignore[attr-defined]
    borders = OxmlElement("w:tblBorders")
    for side, val in (
        ("top", "single"),
        ("left", "nil"),
        ("bottom", "single"),
        ("right", "nil"),
        ("insideH", "single"),
        ("insideV", "single"),
    ):
        border = OxmlElement(f"w:{side}")
        border.set(qn("w:val"), val)
        if val == "single":
            border.set(qn("w:sz"), "4")
            border.set(qn("w:space"), "0")
            border.set(qn("w:color"), line)
        borders.append(border)
    tbl_pr.append(borders)
    margins = OxmlElement("w:tblCellMar")
    high, wide = (30, 80) if tight else (70, 110)
    for side, width in (("top", high), ("left", wide), ("bottom", high), ("right", wide)):
        margin = OxmlElement(f"w:{side}")
        margin.set(qn("w:w"), str(width))
        margin.set(qn("w:type"), "dxa")
        margins.append(margin)
    tbl_pr.append(margins)


def _repeat_header(row: object) -> None:
    tr_pr = row._tr.get_or_add_trPr()  # type: ignore[attr-defined]
    for tag in ("w:tblHeader", "w:cantSplit"):
        element = OxmlElement(tag)
        element.set(qn("w:val"), "true")
        tr_pr.append(element)


def set_widths(table: Table, widths_cm: Sequence[float]) -> None:
    table.autofit = False
    grid = table._tbl.tblGrid
    for j, width in enumerate(widths_cm[: len(grid.gridCol_lst)]):
        grid.gridCol_lst[j].w = Cm(width)  # LibreOffice reads the grid
        for row in table.rows:
            row.cells[j].width = Cm(width)  # Word reads the cells


def _shade(cell: _Cell, hex_color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), hex_color)
    tc_pr.append(shading)


def keep_together(table: Table) -> None:
    """Its rows stay on one page."""
    for row in table.rows[:-1]:
        for cell in row.cells:
            for p in cell.paragraphs:
                p.paragraph_format.keep_with_next = True


def fitting(table: md.Table, width_cm: float) -> list[float]:
    """The width of each column, by what it holds: a number does not take the room of words."""
    rows = [table.head, *table.rows]
    columns = max(len(r) for r in rows)
    lengths = [
        [sum(len(run.text) for run in r[j]) if j < len(r) else 0 for r in rows]
        for j in range(columns)
    ]
    # the square root: three times longer does not need three times wider
    weights = [max(max(lengths[j]), len("Nombre")) ** 0.5 for j in range(columns)]
    least = min(1.9, width_cm / columns)
    widths = [max(least, width_cm * w / sum(weights)) for w in weights]
    return [w * width_cm / sum(widths) for w in widths]


class DocBuilder:
    def __init__(
        self,
        *,
        brand_color: str | None,
        logo: bytes | None,
        company: str,
        font: str | None = None,
        font_size: float | None = None,
        answers: Mapping[str, str] | None = None,
        theme: Theme | None = None,
    ) -> None:
        """``font`` / ``font_size``: what the RC imposes on the memoir; the body text, the
        headings and the small notes follow it (only the page header and footer stay small).
        ``answers``: what the company said of this dossier, by ``marker_key``; it is written in
        place of the marker, and wins over what the document would have said."""
        self.doc = Document()
        self.theme = theme or Theme()
        self.font = font or FONT
        self.body_size = font_size or self.theme.body
        self.min_size = font_size or 0.0
        self.brand = _brand(brand_color)
        self.logo = logo
        self.company = company
        self.todos: list[str] = []
        self.answers = answers or {}
        self.lines: dict[str, Line] = {}
        section = self.doc.sections[0]
        section.page_height, section.page_width = Cm(29.7), Cm(21.0)
        for side in ("left_margin", "right_margin"):
            setattr(section, side, Cm(self.theme.side_cm))
        section.top_margin = section.bottom_margin = Cm(self.theme.top_cm)
        if self.theme.tight:  # the header keeps its distance from a text that starts higher
            section.header_distance = section.footer_distance = Cm(0.7)
        self._styles()
        self.doc.core_properties.author = company
        self.doc.core_properties.comments = "Brouillon pré-rempli par Pilao, à relire."

    @property
    def width_cm(self) -> float:
        """What is written across an A4 page."""
        return 21.0 - 2 * self.theme.side_cm

    @property
    def title_color(self) -> RGBColor:
        return self.brand if self.theme.in_brand else INK

    def _styles(self) -> None:
        styles, look = self.doc.styles, self.theme
        normal = styles["Normal"]
        _set_font(normal.font, self.body_size, self.font)
        normal.paragraph_format.space_after = Pt(look.after)
        normal.paragraph_format.line_spacing = look.line
        levels = ("Heading 1", "Heading 2", "Heading 3")
        for name, size in (("Title", 22), *zip(levels, look.titles, strict=True)):
            style = styles[name]
            _set_font(style.font, size + self.body_size - look.body, self.font)
            style.font.bold = True
            style.font.color.rgb = self.title_color
            style.paragraph_format.space_before = Pt(2 * look.after if name != "Title" else 0)
            style.paragraph_format.space_after = Pt(look.after)
            style.paragraph_format.keep_with_next = True
        if look.tight:
            for name in ("List Bullet", "List Number"):
                styles[name].paragraph_format.space_after = Pt(1)
        self._chapter_style()
        # a section is underlined with a light line of the same colour
        section = styles["Heading 2"]
        section.paragraph_format.space_before = Pt(8 if look.tight else 14)
        if look.chapter == "banner":
            _paragraph_borders(
                section.element.get_or_add_pPr(), {"bottom": (6, 2, tint(self.brand, 0.35))}
            )

    def _chapter_style(self) -> None:
        chapter, brand = self.doc.styles["Heading 1"], str(self.brand)
        p_pr = chapter.element.get_or_add_pPr()
        room = chapter.paragraph_format
        if self.theme.chapter == "banner":  # white letters on the brand colour
            chapter.font.color.rgb = WHITE
            room.space_before, room.space_after = Pt(0), Pt(14)
            _paragraph_shading(p_pr, brand)
            _paragraph_borders(
                p_pr, {side: (4, 6, brand) for side in ("top", "left", "bottom", "right")}
            )
        elif self.theme.chapter == "bar":  # a thick bar of the brand colour on the left
            room.space_before, room.space_after = Pt(0), Pt(16)
            room.left_indent = Cm(0.45)
            _paragraph_borders(p_pr, {"left": (48, 8, brand)})
        else:  # a line under the title
            room.space_before = Pt(12 if self.theme.tight else 0)
            room.space_after = Pt(5 if self.theme.tight else 14)
            _paragraph_borders(p_pr, {"bottom": (8, 3, brand)})

    # ---------- text ------------------------------------------------------------------

    def runs(self, paragraph: Paragraph, text: str, bold: bool = False) -> Paragraph:
        """Plain text with its ``[À COMPLÉTER : …]`` markers highlighted (and collected)."""
        return self.md_runs(paragraph, md.inline(text), bold=bold)

    def md_runs(
        self, paragraph: Paragraph, runs: Sequence[md.Run], bold: bool = False
    ) -> Paragraph:
        for r in runs:
            if r.kind == "todo" and (said := self._line(r.text).value) is not None:
                paragraph.add_run(said)
            elif r.kind == "todo":
                self.todos.append(r.text)
                run = paragraph.add_run(todo(r.text))
                run.bold = True
                run.font.highlight_color = WD_COLOR_INDEX.YELLOW
            else:
                run = paragraph.add_run(r.text)
                if bold or r.kind == "strong":  # otherwise inherit (a heading is bold)
                    run.bold = True
                if r.kind == "em":
                    run.italic = True
        return paragraph

    def _line(
        self,
        text: str,
        label: str | None = None,
        value: str | None = None,
        source: str | None = None,
        options: Sequence[str] = (),
        several: bool = False,
    ) -> Line:
        """What the document says of ``text``: the company's answer first. Asked twice, it is one
        line."""
        text, key = text.strip(), marker_key(text)
        said = self.answers.get(key)
        line = Line(
            key,
            text,
            label or text[:1].upper() + text[1:],
            said or value,
            None if said else source,
            said is not None,
            tuple(options),
            several,
        )
        return self.lines.setdefault(key, line)

    def title(self, text: str, subtitle: str | None = None) -> None:
        self.doc.add_paragraph(text, style="Title")
        if subtitle:
            p = self.doc.add_paragraph()
            run = p.add_run(subtitle)
            run.font.size, run.font.color.rgb = Pt(12), GREY

    def heading(self, text: str, level: int = 1) -> None:
        self.runs(self.doc.add_paragraph(style=f"Heading {min(max(level, 1), 3)}"), text)

    def paragraph(self, text: str = "", *, bold: bool = False) -> Paragraph:
        return self.runs(self.doc.add_paragraph(), text, bold=bold)

    def note(self, text: str) -> None:
        """Small grey italic text: how to use the document, where a value comes from."""
        p = self.doc.add_paragraph()
        run = p.add_run(text)
        run.italic, run.font.size, run.font.color.rgb = True, Pt(max(9, self.min_size)), GREY

    def field(self, label: str, value: str | None, missing: str, source: str | None = None) -> None:
        """``Label : value`` — or ``Label : [À COMPLÉTER : missing]``; never a guess."""
        p = self.doc.add_paragraph()
        p.paragraph_format.space_after = Pt(3)
        p.add_run(f"{label} : ").bold = True
        line = self._line(missing, label, value or None, source)
        if line.answered:  # word for word: what someone typed is not formatting
            p.add_run(line.value or "")
        else:
            self.runs(p, line.value or todo(missing))
        if line.value and line.source:
            run = p.add_run(f"  (source : {line.source})")
            run.font.size, run.font.color.rgb = Pt(max(8.5, self.min_size)), GREY

    def checkboxes(self, *options: str) -> None:
        self.paragraph("     ".join(f"☐ {o}" for o in options))

    def choice(
        self, asked: str, label: str, options: Sequence[str], several: bool = False
    ) -> list[str]:
        """Boxes only the company ticks (ADR-021): empty and listed as missing until it says
        which. ``several`` puts them one under the other. Gives back the ones ticked."""
        line = self._line(asked, label, options=options, several=several)
        ticked = [o for o in options if o in (line.value or "").split("\n")]
        if not ticked:
            self.todos.append(line.text)
            self.lines[line.key] = replace(line, value=None, answered=False)
        boxes = [f"{'☒' if o in ticked else '☐'} {o}" for o in options]
        for text in boxes if several else ["     ".join(boxes)]:
            self.paragraph(text)
        return ticked

    def bullets(self, items: Sequence[str]) -> None:
        for item in items:
            self.runs(self.doc.add_paragraph(style="List Bullet"), item)

    def table(
        self,
        headers: Sequence[str],
        rows: Sequence[Sequence[str]],
        widths_cm: Sequence[float] | None = None,
    ) -> None:
        self.md_table(
            [md.inline(h) for h in headers], [[md.inline(c) for c in r] for r in rows], widths_cm
        )

    def md_table(
        self,
        head: Sequence[Sequence[md.Run]],
        rows: Sequence[Sequence[Sequence[md.Run]]],
        widths_cm: Sequence[float] | None = None,
    ) -> None:
        columns = max([len(head), *(len(r) for r in rows)])
        table = self.doc.add_table(rows=1 + len(rows), cols=columns)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        look = self.theme
        _table_look(table, tint(self.brand, 0.25) if look.in_brand else "CBD5E1", look.tight)
        _repeat_header(table.rows[0])
        if look.head == "brand":
            for i in range(2, 1 + len(rows), 2):  # every other row lightly tinted
                for cell in table.rows[i].cells:
                    _shade(cell, tint(self.brand, 0.07))
        for j in range(columns):
            cell = table.rows[0].cells[j]
            self._head_cell(cell)
            p = cell.paragraphs[0]
            p.alignment = WD_PARAGRAPH_ALIGNMENT.LEFT
            p.paragraph_format.space_after = Pt(0)
            for r in head[j] if j < len(head) else []:
                run = p.add_run(todo(r.text) if r.kind == "todo" else r.text)
                run.bold = True
                run.font.color.rgb = WHITE if look.head == "brand" else self.title_color
        for i, row in enumerate(rows, start=1):
            for j in range(columns):
                cell_p = table.rows[i].cells[j].paragraphs[0]
                cell_p.alignment = WD_PARAGRAPH_ALIGNMENT.LEFT  # never stretched like the body
                cell_p.paragraph_format.space_after = Pt(0)
                self.md_runs(cell_p, row[j] if j < len(row) else [])
        if widths_cm:
            set_widths(table, widths_cm)
        self.table_gap()

    def _head_cell(self, cell: _Cell) -> None:
        if self.theme.head == "brand":
            _shade(cell, str(self.brand))
        elif self.theme.head == "soft":
            _shade(cell, tint(self.brand, 0.12) if self.theme.in_brand else "F1F5F9")

    def table_gap(self) -> None:
        """What parts a table from the text after it."""
        p = self.doc.add_paragraph()
        if self.theme.tight:
            p.paragraph_format.space_after, p.paragraph_format.line_spacing = Pt(0), Pt(6)

    def chapter_table(self, table: md.Table) -> None:
        self.md_table(table.head, table.rows, fitting(table, self.width_cm))

    def markdown(self, source: str, heading_offset: int = 0) -> None:
        """A chapter: ``## Title`` becomes Heading 1 with ``heading_offset=-1``. Only the first
        title opens on the chapter banner: a later one of the same level is a section."""
        banner_used = False
        for block in md.parse(source):
            if isinstance(block, md.Heading):
                level = min(max(block.level + heading_offset, 1), 3)
                if level == 1:
                    level, banner_used = (2 if banner_used else 1), True
                self.md_runs(self.doc.add_paragraph(style=f"Heading {level}"), block.runs)
            elif isinstance(block, md.ListBlock):
                style = "List Number" if block.ordered else "List Bullet"
                for item in block.items:
                    self.md_runs(self.doc.add_paragraph(style=style), item)
            elif isinstance(block, md.Table):
                self.chapter_table(block)
            else:
                self.md_runs(self.doc.add_paragraph(), block.runs)

    def page_break(self) -> None:
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def new_section(self) -> None:
        self.doc.add_section(WD_SECTION.NEW_PAGE)

    # ---------- page furniture --------------------------------------------------------

    def header_footer(
        self, header_text: str, footer_text: str, first_page_plain: bool = False
    ) -> None:
        width = Cm(self.width_cm)
        for section in self.doc.sections:
            section.different_first_page_header_footer = first_page_plain
            header = section.header.paragraphs[0]
            header.alignment = WD_PARAGRAPH_ALIGNMENT.LEFT
            header.paragraph_format.tab_stops.add_tab_stop(Twips(4680), WD_TAB_ALIGNMENT.CLEAR)
            header.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)
            _paragraph_borders(
                header._p.get_or_add_pPr(), {"bottom": (6, 4, tint(self.brand, 0.5))}
            )
            if self.logo:
                header.add_run().add_picture(io.BytesIO(self.logo), height=Cm(1.0))
                header.add_run("  ")
            run = header.add_run(header_text)
            run.font.size, run.font.color.rgb = Pt(8.5), GREY
            footer = section.footer.paragraphs[0]
            footer.alignment = WD_PARAGRAPH_ALIGNMENT.LEFT
            # the template's centred tab would catch « Page »: cleared, the right one kept
            footer.paragraph_format.tab_stops.add_tab_stop(Twips(4680), WD_TAB_ALIGNMENT.CLEAR)
            footer.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)
            _paragraph_borders(footer._p.get_or_add_pPr(), {"top": (4, 4, tint(self.brand, 0.35))})
            run = footer.add_run(f"{footer_text}\tPage ")
            run.font.size, run.font.color.rgb = Pt(8.5), GREY
            _field(footer, "PAGE", size_pt=8.5)
            run = footer.add_run(" / ")
            run.font.size, run.font.color.rgb = Pt(8.5), GREY
            _field(footer, "NUMPAGES", size_pt=8.5)

    def to_bytes(self) -> bytes:
        out = io.BytesIO()
        self.doc.save(out)
        return out.getvalue()

    @property
    def to_complete(self) -> list[str]:
        return list(dict.fromkeys(self.todos))
