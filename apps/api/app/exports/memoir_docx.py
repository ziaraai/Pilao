"""The technical memoir in Word (US-4.6 CA1).

Cover page with the logo, automatic table of contents, one chapter per section, a
correspondence table with the CCTP requirements, header and footer with page numbers; four
looks of the same text, the cover, the contents and the correspondence each left out at will
(ADR-108).

The table of contents is one line per chapter with a PAGEREF field to a bookmark on the
chapter title: LibreOffice computes those page references while laying out the PDF, and
Word refreshes them on opening (the file asks it to). A Word TOC field was tried first:
LibreOffice turns it into a static index and prints its cached page numbers (ADR-022).
"""

import io
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.shared import Cm, Pt, RGBColor
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph

from app.domain import markdown as md
from app.domain.memoir_layout import BODY, Layout, Template
from app.exports import memoir_charts
from app.exports.dc_forms import french_date
from app.exports.docx_builder import (
    GREY,
    INK,
    WHITE,
    DocBuilder,
    Theme,
    _paragraph_borders,
    _shade,
    set_widths,
    tint,
)

THEMES: dict[Template, Theme] = {
    "bandeau": Theme(),
    "moderne": Theme(chapter="bar", head="soft", titles=(20, 13, 11)),
    "sobre": Theme(chapter="line", in_brand=False, head="plain", titles=(17, 12.5, 11)),
    "compact": Theme(
        chapter="line",
        head="soft",
        side_cm=1.7,
        top_cm=1.6,
        body=BODY["compact"],
        titles=(13, 11, 10),
        line=1.0,
        after=4,
        tight=True,
    ),
}
CENTER, LEFT = WD_PARAGRAPH_ALIGNMENT.CENTER, WD_PARAGRAPH_ALIGNMENT.LEFT


@dataclass(frozen=True)
class Chapter:
    title: str
    markdown: str | None


@dataclass(frozen=True)
class RequirementRow:
    ref: str
    text: str
    chapter: str | None


@dataclass
class MemoirExportData:
    company: str
    tender_title: str
    buyer: str | None
    reference: str | None
    lot: str | None
    version: int
    exported_at: datetime  # Paris time
    chapters: list[Chapter]
    requirements: list[RequirementRow] = field(default_factory=list)
    brand_color: str | None = None
    logo: bytes | None = None
    font: str | None = None  # imposed by the RC (« Times New Roman, taille 11 »)
    font_size: float | None = None
    # the company's own coordinates for the cover (only what its profile holds)
    company_lines: list[str] = field(default_factory=list)
    signatory: str | None = None
    layout: Layout = field(default_factory=Layout)

    @property
    def facts(self) -> list[tuple[str, str]]:
        """What the buyer looks for on the first page."""
        said = (
            ("Acheteur", self.buyer),
            ("Référence", self.reference),
            ("Lot", self.lot),
            ("Date", french_date(self.exported_at.date())),
        )
        return [(label, value) for label, value in said if value]


class MemoirBuilder(DocBuilder):
    """A chapter's planning is drawn in bars, and its team above its table, once."""

    team_drawn = False

    def chapter_table(self, table: md.Table) -> None:
        if memoir_charts.planning(self, table):
            return
        posts = None if self.team_drawn else memoir_charts.posts_of(table)
        if posts:
            memoir_charts.team(self, posts)
            self.team_drawn = True
        super().chapter_table(table)


def _complex_field(paragraph: Paragraph, instruction: str, cached: str) -> None:
    def run_with(element: BaseOxmlElement) -> None:
        run = OxmlElement("w:r")
        run.append(element)
        paragraph._p.append(run)

    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    run_with(begin)
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {instruction} "
    run_with(instr)
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    run_with(separate)
    paragraph.add_run(cached)
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run_with(end)


def _bookmark(paragraph: Paragraph, name: str, number: int) -> None:
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(number))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(number))
    paragraph._p.insert(0, start)
    paragraph._p.append(end)


def _refresh_fields_on_open(b: DocBuilder) -> None:
    settings = b.doc.settings.element
    update = OxmlElement("w:updateFields")
    update.set(qn("w:val"), "true")
    settings.append(update)


def _cell_text(
    cell: _Cell, text: str, *, size: float, bold: bool = False, color: RGBColor | None = None
) -> Paragraph:
    p: Paragraph = cell.paragraphs[0]
    run = p.add_run(text)
    run.bold, run.font.size = bold, Pt(size)
    if color is not None:
        run.font.color.rgb = color
    return p


def _no_borders(table: Table) -> None:
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        border = OxmlElement(f"w:{side}")
        border.set(qn("w:val"), "nil")
        borders.append(border)
    table._tbl.tblPr.append(borders)


def _line(
    b: DocBuilder,
    text: str,
    size: float,
    *,
    bold: bool = False,
    color: RGBColor | None = None,
    align: WD_PARAGRAPH_ALIGNMENT = LEFT,
    before: float = 0,
    after: float = 0,
) -> Paragraph:
    p: Paragraph = b.doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(before), Pt(after)
    run = p.add_run(text)
    run.bold, run.font.size = bold, Pt(size)
    if color is not None:
        run.font.color.rgb = color
    return p


def _logo(b: DocBuilder, data: MemoirExportData, height: float, p: Paragraph) -> None:
    if data.logo:
        p.add_run().add_picture(io.BytesIO(data.logo), height=Cm(height))


def _facts(b: DocBuilder, facts: list[tuple[str, str]], widths: tuple[float, float]) -> None:
    box = b.doc.add_table(rows=len(facts), cols=2)
    _no_borders(box)
    box.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, (label, value) in enumerate(facts):
        left, right = box.rows[i].cells
        for c in (left, right):
            _shade(c, tint(b.brand, 0.08))
            c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            space = c.paragraphs[0].paragraph_format
            space.space_before = space.space_after = Pt(4)
            c.paragraphs[0].alignment = LEFT
        _cell_text(left, label, size=10.5, bold=True, color=GREY)
        _cell_text(right, value, size=11.5, bold=True)
    set_widths(box, widths)


def _company(data: MemoirExportData) -> list[str]:
    return [x for x in (*data.company_lines, data.signatory) if x]


def _cover_bandeau(b: DocBuilder, data: MemoirExportData) -> None:
    """A banner of the brand colour, the market, the buyer in a light box, the company and
    its coordinates at the bottom: what the buyer sees first."""
    doc = b.doc
    banner = doc.add_table(rows=1, cols=1)
    _no_borders(banner)
    cell = banner.rows[0].cells[0]
    _shade(cell, str(b.brand))
    p = _cell_text(cell, "MÉMOIRE TECHNIQUE", size=26, bold=True, color=WHITE)
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(28), Pt(4)
    p.alignment = CENTER
    p = cell.add_paragraph()
    p.alignment = CENTER
    p.paragraph_format.space_after = Pt(28)
    run = p.add_run("Réponse à la consultation")
    run.font.size, run.font.color.rgb = Pt(12), RGBColor.from_string(tint(b.brand, 0.25))
    for _ in range(2):
        doc.add_paragraph()
    if data.logo:
        p = doc.add_paragraph()
        p.alignment = CENTER
        _logo(b, data, 3, p)
    _line(b, data.tender_title, 18, bold=True, color=b.brand, align=CENTER, before=18, after=18)
    _facts(b, data.facts, (3.2, 11.3))
    for _ in range(3):
        doc.add_paragraph()
    _line(b, "Présenté par", 10, color=GREY, align=CENTER, after=6)
    _line(b, data.company, 16, bold=True, color=b.brand, align=CENTER, after=2)
    for line in _company(data):
        _line(b, line, 10, color=GREY, align=CENTER)
    b.page_break()


def _cover_moderne(b: DocBuilder, data: MemoirExportData) -> None:
    """A column of the brand colour on the left, all the way down: the company in it; the market
    on the right."""
    page = b.doc.add_table(rows=2, cols=2)
    _no_borders(page)
    set_widths(page, (5.6, b.width_cm - 5.6))
    for row, height in zip(page.rows, (17.0, 7.6), strict=True):
        row.height, row.height_rule = Cm(height), WD_ROW_HEIGHT_RULE.EXACTLY
        _shade(row.cells[0], str(b.brand))
    top, bottom = page.rows[0].cells, page.rows[1].cells
    p = _cell_text(top[0], "MÉMOIRE TECHNIQUE", size=19, bold=True, color=WHITE)
    p.paragraph_format.space_before, p.alignment = Pt(26), LEFT
    p.paragraph_format.left_indent = Cm(0.45)

    def add(cell: _Cell, text: str, size: float, color: RGBColor, **how: Any) -> None:
        q = cell.paragraphs[0] if not cell.paragraphs[0].runs else cell.add_paragraph()
        q.alignment = LEFT
        q.paragraph_format.space_before = Pt(how.get("before", 0))
        q.paragraph_format.space_after = Pt(how.get("after", 0))
        q.paragraph_format.left_indent = Cm(how.get("left", 0))
        run = q.add_run(text)
        run.bold, run.font.size, run.font.color.rgb = how.get("bold", False), Pt(size), color

    right = top[1]
    if data.logo:
        p = right.paragraphs[0]
        p.paragraph_format.left_indent, p.paragraph_format.space_before = Cm(0.9), Pt(20)
        _logo(b, data, 2.4, p)
    title = 24 if len(data.tender_title) < 90 else 18
    add(right, data.tender_title, title, INK, bold=True, before=60, after=26, left=0.9)
    for label, value in data.facts:
        add(right, label, 9.5, GREY, before=9, left=0.9)
        add(right, value, 12, INK, bold=True, left=0.9)
    bottom[0].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.BOTTOM
    add(bottom[0], data.company, 13, WHITE, bold=True, after=5, left=0.45)
    lines = _company(data)
    for n, line in enumerate(lines):
        add(bottom[0], line, 9, WHITE, after=20 if n == len(lines) - 1 else 3, left=0.45)
    b.page_break()


def _cover_sobre(b: DocBuilder, data: MemoirExportData) -> None:
    """White, the title large on the left, one thin line of the brand colour."""
    p = b.doc.add_paragraph()
    p.alignment = LEFT
    _logo(b, data, 2.4, p)
    _line(b, "MÉMOIRE TECHNIQUE", 12, bold=True, color=GREY, before=110, after=10)
    title = 28 if len(data.tender_title) < 90 else 20
    p = _line(b, data.tender_title, title, bold=True, color=INK, after=34)
    p.paragraph_format.line_spacing = 1.05
    _paragraph_borders(p._p.get_or_add_pPr(), {"bottom": (12, 14, str(b.brand))})
    for label, value in data.facts:
        p = _line(b, f"{label}\t", 10.5, color=GREY, after=6)
        p.paragraph_format.tab_stops.add_tab_stop(Cm(3))
        p.paragraph_format.left_indent = Cm(3)
        p.paragraph_format.first_line_indent = Cm(-3)
        run = p.add_run(value)
        run.bold, run.font.size = True, Pt(11.5)
    _line(b, data.company, 14, bold=True, color=INK, before=120, after=3)
    for line in _company(data):
        _line(b, line, 10, color=GREY, after=1)
    b.page_break()


def _cover_compact(b: DocBuilder, data: MemoirExportData) -> None:
    """The top of the first page only: the contents and the text follow on the same one."""
    if data.logo:
        p = b.doc.add_paragraph()
        p.alignment = LEFT
        p.paragraph_format.space_after = Pt(6)
        _logo(b, data, 1.6, p)
    banner = b.doc.add_table(rows=1, cols=1)
    _no_borders(banner)
    banner.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_widths(banner, [b.width_cm])
    cell = banner.rows[0].cells[0]
    _shade(cell, str(b.brand))
    p = _cell_text(cell, "MÉMOIRE TECHNIQUE", size=10, bold=True, color=WHITE)
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(8), Pt(2)
    p.alignment = LEFT
    p = cell.add_paragraph()
    p.alignment, p.paragraph_format.space_after = LEFT, Pt(10)
    run = p.add_run(data.tender_title)
    run.bold, run.font.size, run.font.color.rgb = True, Pt(16), WHITE
    company = ", ".join(_company(data))
    facts = [*data.facts, ("Candidat", data.company + (f"\n{company}" if company else ""))]
    box = b.doc.add_table(rows=len(facts), cols=2)
    _no_borders(box)
    box.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, (label, value) in enumerate(facts):
        for c in box.rows[i].cells:
            _shade(c, tint(b.brand, 0.08))
            c.paragraphs[0].alignment, c.paragraphs[0].paragraph_format.space_after = LEFT, Pt(2)
        _cell_text(box.rows[i].cells[0], label, size=9, bold=True, color=GREY)
        _cell_text(box.rows[i].cells[1], value, size=9.5)
    set_widths(box, (2.6, b.width_cm - 2.6))
    b.table_gap()


COVERS = {
    "bandeau": _cover_bandeau,
    "moderne": _cover_moderne,
    "sobre": _cover_sobre,
    "compact": _cover_compact,
}


def _toc(b: DocBuilder, titles: list[str]) -> None:
    tight = b.theme.tight
    p = b.doc.add_paragraph(style="Title")
    p.add_run("Sommaire").font.size = Pt(13 if tight else 20)
    _paragraph_borders(p._p.get_or_add_pPr(), {"bottom": (12, 4, str(b.brand))})
    p.paragraph_format.space_after = Pt(6 if tight else 18)
    for i, title in enumerate(titles):
        entry = b.doc.add_paragraph()
        entry.alignment = LEFT
        entry.paragraph_format.space_after = Pt(2 if tight else 8)
        entry.paragraph_format.tab_stops.add_tab_stop(
            Cm(b.width_cm), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS
        )
        run = entry.add_run(f"{title}\t")
        run.font.size = Pt(max(b.body_size if tight else 11.5, b.min_size))
        _complex_field(entry, f"PAGEREF _Toc{i + 1} \\h", "1")
    if not tight:
        b.page_break()


def build_memoir(data: MemoirExportData) -> DocBuilder:
    look = data.layout
    b = MemoirBuilder(
        brand_color=data.brand_color,
        logo=data.logo,
        company=data.company,
        font=data.font,
        font_size=data.font_size,
        theme=THEMES[look.template],
    )
    b.doc.core_properties.title = f"Mémoire technique — {data.tender_title}"[:250]
    b.doc.styles["Normal"].paragraph_format.alignment = WD_PARAGRAPH_ALIGNMENT.JUSTIFY
    requirements = data.requirements if look.requirements else []
    if look.cover:
        COVERS[look.template](b, data)
    titles = [c.title for c in data.chapters]
    if requirements:
        titles.append("Correspondance avec les exigences du CCTP")
    if look.contents:
        _toc(b, titles)
    apart = not b.theme.tight  # each chapter starts on a new page, unless pages are counted
    for i, chapter in enumerate(data.chapters, start=1):
        if i > 1 and apart:
            b.page_break()
        start = len(b.doc.paragraphs)
        if chapter.markdown:
            b.markdown(chapter.markdown, heading_offset=-1)
        else:
            b.heading(chapter.title, 1)
            b.paragraph("[À COMPLÉTER : chapitre non rédigé]")
        _bookmark(b.doc.paragraphs[start], f"_Toc{i}", i)
    if requirements:
        if apart:
            b.page_break()
        start = len(b.doc.paragraphs)
        b.heading("Correspondance avec les exigences du CCTP", 1)
        _bookmark(b.doc.paragraphs[start], f"_Toc{len(titles)}", len(titles))
        b.table(
            ["Exigence", "Contenu", "Traitée dans le chapitre"],
            [[r.ref, r.text, r.chapter or "—"] for r in requirements],
            widths_cm=[b.width_cm * part for part in (0.145, 0.555, 0.3)],
        )
    b.header_footer(
        f"{data.company} — {data.tender_title}"[:150],
        f"Mémoire technique — {data.company}"
        + (f" — Réf. {data.reference}" if data.reference else ""),
        first_page_plain=look.cover and apart,
    )
    _refresh_fields_on_open(b)
    return b
