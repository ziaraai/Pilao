"""The page layout of the company's commercial documents (ADR-090): quote, invoice, credit note,
order. The one French companies are used to: the company at the top left, the document's name,
number and dates at the top right, the client's address in the right-hand window, the lines in
one table, the conditions at the bottom left, the totals at the bottom right, the legal line at
the foot of every page.

Three looks of the same page (``Look.template``), chosen by the company: « classique » (a grid,
as office software prints it), « moderne » (the company's colour) and « epure » (thin lines).
"""

import io
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from docx.enum.table import WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT, WD_TABLE_DIRECTION
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT, WD_TAB_ALIGNMENT
from docx.image.image import Image
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor, Twips
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph

from app.exports.docx_builder import GREY, DocBuilder, _field, _shade, set_widths, tint, todo

Template = Literal["classique", "moderne", "epure"]
TEMPLATES: tuple[Template, ...] = ("classique", "moderne", "epure")

MARGIN = 1.5  # cm, left and right
WIDTH = 21.0 - 2 * MARGIN  # 18 cm
SIZE = 9.5
SMALL = 8.0
INK = RGBColor(0x1F, 0x29, 0x37)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
LINE = "CBD5E1"  # the grey of the grids
SOFT = "F1F5F9"  # the grey of the classic header
BON_POUR_ACCORD = (
    "Date, nom, cachet et signature, précédés de la mention manuscrite « Bon pour accord » :"
)
LEFT, RIGHT, CENTER = (
    WD_PARAGRAPH_ALIGNMENT.LEFT,
    WD_PARAGRAPH_ALIGNMENT.RIGHT,
    WD_PARAGRAPH_ALIGNMENT.CENTER,
)


@dataclass(frozen=True)
class Look:
    template: Template = "classique"
    color: str | None = None  # the company's colour, « #0d9488 »
    logo: bytes | None = None
    line_numbers: bool = True
    section_totals: bool = True


@dataclass(frozen=True)
class Column:
    title: str
    width: float  # cm; the description takes what is left
    align: WD_PARAGRAPH_ALIGNMENT = LEFT


@dataclass(frozen=True)
class Row:
    cells: tuple[str, ...]
    kind: Literal["line", "section", "subtotal"] = "line"


@dataclass(frozen=True)
class Total:
    label: str
    amount: str
    strong: bool = False


@dataclass(frozen=True)
class Party:
    name: str
    lines: tuple[str, ...] = ()


def siret(value: str) -> str:
    s = value.replace(" ", "")
    return f"{s[:3]} {s[3:6]} {s[6:9]} {s[9:]}" if len(s) == 14 else s


def place(party: Mapping[str, Any]) -> list[str]:
    """« 1 place Bellecour », « 69002 Lyon »."""
    town = " ".join(str(x) for x in (party.get("postal_code"), party.get("city")) if x)
    return [str(x) for x in (party.get("address_line"), town) if x]


def where(site: Mapping[str, Any] | None, buyer: Mapping[str, Any]) -> str | None:
    """« Annexe, 3 rue du Stade, 69100 Villeurbanne », when it is not the client's address."""
    if not site or (place(site) and place(site) == place(buyer)):
        return None
    return ", ".join([str(site["name"])] * bool(site.get("name")) + place(site)) or None


def seller_party(s: Mapping[str, Any]) -> Party:
    """The company at the top left: where it is and how to reach it."""
    place = " ".join(str(x) for x in (s.get("postal_code"), s.get("city")) if x)
    if s.get("address_line") and place:
        lines = [str(s["address_line"]), place]
    else:
        lines = [todo("adresse de l'entreprise")]
    lines += [f"Tél. {s['phone']}"] if s.get("phone") else []
    lines += [str(s["email"])] if s.get("email") else []
    return Party(str(s.get("name") or ""), tuple(lines))


def legal_line(s: Mapping[str, Any]) -> str:
    """What the law wants on every document, on one line at the foot of the page; only what the
    company gave (what an invoice cannot do without is asked before it is issued)."""
    form = f", {s['legal_form']}" if s.get("legal_form") else ""
    capital = f" au capital de {s['capital']}" if s.get("capital") else ""
    parts = [f"{s.get('name') or ''}{form}{capital}"]
    if s.get("siret"):
        parts.append(f"SIRET {siret(str(s['siret']))}")
    if s.get("registry"):
        parts.append(str(s["registry"]))
    if s.get("vat_number"):
        parts.append(f"TVA {s['vat_number']}")
    return " — ".join(parts)


def _borders(cell: _Cell, **sides: tuple[int, str] | None) -> None:
    """``top=(size in eighths of a point, colour)``; None: no line on that side."""
    tc_pr = cell._tc.get_or_add_tcPr()
    found = tc_pr.find(qn("w:tcBorders"))
    if found is None:
        found = OxmlElement("w:tcBorders")
        tc_pr.append(found)
    for side in ("top", "left", "bottom", "right"):
        if side not in sides:
            continue
        line = sides[side]
        border = OxmlElement(f"w:{side}")
        border.set(qn("w:val"), "single" if line else "nil")
        if line:
            border.set(qn("w:sz"), str(line[0]))
            border.set(qn("w:space"), "0")
            border.set(qn("w:color"), line[1])
        found.append(border)


def _box(cell: _Cell, size: int, color: str) -> None:
    _borders(cell, top=(size, color), left=(size, color), bottom=(size, color), right=(size, color))


def _margins(table: Table, top: int, side: int, bottom: int) -> None:
    tbl_pr = table._tbl.tblPr
    margins = OxmlElement("w:tblCellMar")
    for name, width in (("top", top), ("left", side), ("bottom", bottom), ("right", side)):
        margin = OxmlElement(f"w:{name}")
        margin.set(qn("w:w"), str(width))
        margin.set(qn("w:type"), "dxa")
        margins.append(margin)
    tbl_pr.append(margins)


def _row_flags(row: object, *, header: bool = False) -> None:
    tr_pr = row._tr.get_or_add_trPr()  # type: ignore[attr-defined]
    for tag in ("w:cantSplit", *(("w:tblHeader",) if header else ())):
        element = OxmlElement(tag)
        element.set(qn("w:val"), "true")
        tr_pr.append(element)


class CommercialDoc(DocBuilder):
    def __init__(self, look: Look, company: str) -> None:
        super().__init__(brand_color=look.color, logo=look.logo, company=company, font_size=SIZE)
        self.look = look
        section = self.doc.sections[0]
        section.left_margin = section.right_margin = Cm(MARGIN)
        section.top_margin, section.bottom_margin = Cm(1.3), Cm(1.6)
        section.header_distance = section.footer_distance = Cm(0.8)
        normal = self.doc.styles["Normal"]
        normal.paragraph_format.space_after = Pt(0)
        normal.paragraph_format.line_spacing = 1.1
        normal.font.color.rgb = INK

    # ---------- small pieces ----------------------------------------------------------

    @property
    def accent(self) -> RGBColor:
        """The colour of the titles: the company's, except on the classic page."""
        return INK if self.look.template == "classique" else self.brand

    def _write(
        self,
        p: Paragraph,
        text: str,
        *,
        size: float = SIZE,
        color: RGBColor | None = None,
        bold: bool = False,
        align: WD_PARAGRAPH_ALIGNMENT = LEFT,
        after: float = 0,
        before: float = 0,
    ) -> Paragraph:
        """One line of text, its ``[À COMPLÉTER : …]`` in yellow and collected."""
        first = len(p.runs)
        self.runs(p, text, bold=bold)
        for run in p.runs[first:]:
            run.font.size = Pt(size)
            if color is not None and run.font.highlight_color is None:
                run.font.color.rgb = color
        p.alignment = align
        p.paragraph_format.space_after, p.paragraph_format.space_before = Pt(after), Pt(before)
        return p

    def _first(self, cell: _Cell) -> Paragraph:
        """The empty paragraph a cell is born with, then a new one."""
        p: Paragraph = cell.paragraphs[0]
        return p if not p.runs and len(cell.paragraphs) == 1 else cell.add_paragraph()

    def _layout(self, rows: int, widths: Sequence[float]) -> Table:
        """A table that only places things: no line, no inner margin."""
        table: Table = self.doc.add_table(rows=rows, cols=len(widths))
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.table_direction = WD_TABLE_DIRECTION.LTR
        _margins(table, 0, 0, 0)
        set_widths(table, widths)
        return table

    def gap(self, points: float) -> None:
        p = self.doc.add_paragraph()
        p.paragraph_format.line_spacing = Pt(points)
        p.paragraph_format.space_after = Pt(0)

    # ---------- the top of the page ---------------------------------------------------

    def top(
        self,
        title: str,
        number: str,
        facts: Sequence[tuple[str, str]],
        seller: Party,
        buyer: Party,
        buyer_label: str = "Client",
    ) -> None:
        """The company and the document, then the facts and the client's window."""
        look = self.look.template
        head = self._layout(2, (9.6, 8.4))
        left = head.cell(0, 0).merge(head.cell(1, 0))  # the title only as tall as itself
        right = head.cell(0, 1)
        if self.logo:
            p = self._first(left)
            image = Image.from_blob(self.logo)
            ratio = image.px_width / max(image.px_height, 1)
            height = min(2.0, 6.0 / max(ratio, 0.01))
            picture = p.add_run().add_picture(io.BytesIO(self.logo), height=Cm(height))
            for side in ("distT", "distB", "distL", "distR"):  # flush with the text below
                picture._inline.set(side, "0")
            p.paragraph_format.space_after = Pt(4)
        self._write(self._first(left), seller.name, size=12, bold=True, color=self.accent, after=1)
        for line in seller.lines:
            self._write(self._first(left), line, size=8.5, color=GREY)

        if look == "moderne":
            _shade(right, str(self.brand))
            self._write(
                self._first(right),
                title.upper(),
                size=20,
                bold=True,
                color=WHITE,
                align=CENTER,
                before=8,
            )
            self._write(
                self._first(right), f"N° {number}", size=11, color=WHITE, align=CENTER, after=8
            )
        else:
            self._write(
                self._first(right),
                title.upper(),
                size=22 if look == "classique" else 24,
                bold=look == "classique",
                color=self.accent,
                align=RIGHT,
            )
            self._write(self._first(right), f"N° {number}", size=11.5, bold=True, align=RIGHT)

        self.gap(10)
        middle = self._layout(1, (9.0, 0.6, 8.4))
        facts_cell, _, window = middle.rows[0].cells
        self._facts(facts_cell, facts)
        self._window(window, buyer, buyer_label)
        self.gap(12)

    def _facts(self, cell: _Cell, facts: Sequence[tuple[str, str]]) -> None:
        for label, value in facts:
            p = self._first(cell)
            p.paragraph_format.tab_stops.add_tab_stop(Cm(3.6), WD_TAB_ALIGNMENT.LEFT)
            p.paragraph_format.left_indent = Cm(3.6)
            p.paragraph_format.first_line_indent = Cm(-3.6)
            run = p.add_run(f"{label}\t")
            run.font.size, run.font.color.rgb = Pt(9), GREY
            self.runs(p, value)
            p.paragraph_format.space_after = Pt(2.5)

    def _window(self, cell: _Cell, party: Party, label: str) -> None:
        look = self.look.template
        if look == "classique":
            _box(cell, 6, "94A3B8")
        elif look == "moderne":
            _shade(cell, tint(self.brand, 0.08))
        else:
            _borders(cell, left=(18, str(self.brand)))
        pad = Cm(0.35)

        def line(text: str, **kw: object) -> None:
            p = self._write(self._first(cell), text, **kw)  # type: ignore[arg-type]
            p.paragraph_format.left_indent = p.paragraph_format.right_indent = pad

        line(label, size=8, color=GREY, before=5, after=2)
        line(party.name, size=11, bold=True, after=1)
        for text in party.lines:
            line(text)
        cell.paragraphs[-1].paragraph_format.space_after = Pt(7)

    def titled(self, text: str) -> None:
        """A title inside the page, kept with what it announces."""
        p = self._write(
            self.doc.add_paragraph(), text, size=10.5, bold=True, color=self.accent, after=3
        )
        p.paragraph_format.keep_with_next = True

    def subject(self, text: str, details: Sequence[str] = ()) -> None:
        p = self.doc.add_paragraph()
        run = p.add_run("Objet : ")
        run.bold = True
        self.runs(p, text)
        p.paragraph_format.space_after = Pt(2)
        for detail in details:
            self._write(self.doc.add_paragraph(), detail, size=9, color=GREY)
        self.gap(6)

    # ---------- the lines -------------------------------------------------------------

    def detail(self, columns: Sequence[Column], rows: Sequence[Row], numbered: int = 0) -> None:
        """``numbered``: the column of the description (where a section's name is written)."""
        look = self.look.template
        table = self.doc.add_table(rows=1 + len(rows), cols=len(columns))
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        _margins(table, 55, 80, 55)
        header = table.rows[0]
        _row_flags(header, header=True)
        for column, cell in zip(columns, header.cells, strict=True):
            if look == "classique":
                _shade(cell, SOFT)
                _box(cell, 6, "94A3B8")
                color = INK
            elif look == "moderne":
                _shade(cell, str(self.brand))
                color = WHITE
            else:
                _borders(cell, bottom=(12, str(self.brand)))
                color = GREY
            self._write(
                cell.paragraphs[0],
                column.title,
                size=8.5,
                bold=True,
                color=color,
                align=column.align,
            )
        last = len(rows) - 1
        for i, row in enumerate(rows):
            placed = table.rows[i + 1]
            _row_flags(placed)
            for j, cell in enumerate(placed.cells):
                self._line_borders(cell, last=i == last)
                if row.kind == "section" and look != "epure":
                    _shade(cell, "F8FAFC" if look == "classique" else tint(self.brand, 0.10))
                self._write(
                    cell.paragraphs[0],
                    row.cells[j],
                    size=9,
                    bold=row.kind != "line",
                    color=self.accent if row.kind == "section" else None,
                    align=columns[j].align if row.kind != "subtotal" or j != numbered else RIGHT,
                )
                if row.kind == "section":
                    cell.paragraphs[0].paragraph_format.keep_with_next = True
        set_widths(table, [c.width for c in columns])
        self.gap(8)

    def _line_borders(self, cell: _Cell, *, last: bool) -> None:
        look = self.look.template
        if look == "classique":
            edge = (6, "94A3B8")
            _borders(cell, left=edge, right=edge, bottom=edge if last else (2, "E2E8F0"))
        elif look == "moderne":
            _borders(cell, bottom=(8, str(self.brand)) if last else (4, LINE))
        else:
            _borders(cell, bottom=(4, LINE))

    # ---------- the bottom of the page ------------------------------------------------

    def closing(self, conditions: Sequence[tuple[str, str]], totals: Sequence[Total]) -> None:
        """The conditions on the left, the totals on the right, never cut by a page."""
        look = self.look.template
        table = self._layout(len(totals), (9.8, 0.5, 4.7, 3.0))
        notes = table.cell(0, 0).merge(table.cell(len(totals) - 1, 0))
        for label, value in conditions:
            p = self._first(notes)
            run = p.add_run(f"{label} : " if label else "")
            run.bold, run.font.size = True, Pt(9)
            first = len(p.runs)
            self.runs(p, value)
            for r in p.runs[first:]:
                r.font.size = Pt(9)
            p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.keep_with_next = True
        for i, total in enumerate(totals):
            row = table.rows[i]
            _row_flags(row)
            row.height, row.height_rule = Cm(0.62), WD_ROW_HEIGHT_RULE.AT_LEAST
            for j, (text, align) in enumerate(((total.label, LEFT), (total.amount, RIGHT)), 2):
                cell = row.cells[j]
                color = None
                if look == "classique":
                    edge = (6, "94A3B8")
                    _borders(cell, top=edge, bottom=edge, **{"left" if j == 2 else "right": edge})
                    if total.strong:
                        _shade(cell, SOFT)
                elif look == "moderne":
                    _borders(cell, bottom=(4, LINE))
                    if total.strong:
                        _shade(cell, str(self.brand))
                        color = WHITE
                else:
                    _borders(
                        cell,
                        top=(12, str(self.brand)) if total.strong else None,
                        bottom=None if total.strong else (4, LINE),
                    )
                p = self._write(
                    cell.paragraphs[0],
                    text,
                    bold=total.strong,
                    color=color,
                    size=10.5 if total.strong else 9.5,
                    align=align,
                    before=3,
                    after=3,
                )
                p.paragraph_format.left_indent = p.paragraph_format.right_indent = Cm(0.2)
                if i < len(totals) - 1:
                    p.paragraph_format.keep_with_next = True
        self.gap(8)

    def signature(self, seller: str) -> None:
        """The two signatures of a quote, together on one page."""
        table = self._layout(1, (8.7, 0.6, 8.7))
        row = table.rows[0]
        _row_flags(row)
        row.height, row.height_rule = Cm(3.4), WD_ROW_HEIGHT_RULE.AT_LEAST
        color = "94A3B8" if self.look.template == "classique" else tint(self.brand, 0.5)
        for cell, title, text in (
            (row.cells[0], "L'entreprise", seller),
            (
                row.cells[2],
                "Le client",
                BON_POUR_ACCORD,
            ),
        ):
            _box(cell, 6, color)
            p = self._write(
                self._first(cell), title, bold=True, color=self.accent, before=5, after=2
            )
            q = self._write(self._first(cell), text, size=8.5, color=GREY)
            for x in (p, q):
                x.paragraph_format.left_indent = x.paragraph_format.right_indent = Cm(0.3)
        self.gap(8)

    def block(self, title: str, items: Sequence[str]) -> None:
        """A titled list under the table (« Prestations comprises »)."""
        self.titled(title)
        for item in items:
            q = self.runs(self.doc.add_paragraph(style="List Bullet"), item)
            q.paragraph_format.space_after = Pt(1.5)
            for run in q.runs:
                run.font.size = Pt(9)
        self.gap(8)

    def small(self, text: str) -> None:
        self._write(self.doc.add_paragraph(), text, size=SMALL, color=GREY, after=2)

    # ---------- every page ------------------------------------------------------------

    def every_page(self, legal: str, running: str) -> None:
        """The legal line and « Page 1 / 2 » at the foot of every page; from the second one, the
        document's name at the top."""
        section = self.doc.sections[0]
        section.different_first_page_header_footer = True
        header = section.header.paragraphs[0]
        self._write(header, running, size=8.5, color=GREY, align=RIGHT, after=6)
        for footer in (section.first_page_footer, section.footer):
            p = footer.paragraphs[0]
            p.paragraph_format.tab_stops.add_tab_stop(Twips(4680), WD_TAB_ALIGNMENT.CLEAR)
            self._write(p, legal, size=7.5, color=GREY, align=CENTER)
            q = footer.add_paragraph()
            self._write(q, "Page ", size=7.5, color=GREY, align=CENTER)
            _field(q, "PAGE", size_pt=7.5)
            run = q.add_run(" / ")
            run.font.size, run.font.color.rgb = Pt(7.5), GREY
            _field(q, "NUMPAGES", size_pt=7.5)
