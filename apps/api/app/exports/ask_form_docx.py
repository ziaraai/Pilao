"""The Word with yellow boxes given to someone (ADR-101): made here, read back by
``app.documents.ask_form``."""

from collections.abc import Sequence

from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_ROW_HEIGHT_RULE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.table import Table, _Cell, _Row

from app.domain.ask_form import ANSWER, MARK, QUESTION, Ask, AskForm, AskTable
from app.exports.docx_builder import (
    GREY,
    DocBuilder,
    _repeat_header,
    _shade,
    _table_look,
    set_widths,
    tint,
)

YELLOW = "FFF3B0"
PORTRAIT, LANDSCAPE = 16.6, 25.3  # centimetres between the margins
HOW = (
    "Remplissez les cases jaunes, dans Word ou un logiciel équivalent, puis renvoyez ce fichier à "
    "{}. Une case que vous ne connaissez pas : laissez-la vide."
)
NOTHING = "Il ne manque rien pour le moment : il n'y a rien à remplir."
WAY_BACK = "Ne changez pas les questions : c'est grâce à elles que Pilao range vos réponses."


def _small(cell: _Cell, text: str, italic: bool = False) -> None:
    p = cell.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    run = p.add_run(text)
    run.font.size, run.font.color.rgb, run.italic = Pt(9), GREY, italic


def _whole(row: _Row, height_cm: float) -> None:
    """A row is never cut by the end of a page."""
    row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    row.height, row.height_rule = Cm(height_cm), WD_ROW_HEIGHT_RULE.AT_LEAST


def _mark(row: _Row, line: str, number: int) -> None:
    """Which line of the profile this row is: its name or its brand can then be corrected."""
    p = row.cells[0].paragraphs[0]._p
    for tag, name in (("w:bookmarkStart", f"{MARK}{line}"), ("w:bookmarkEnd", None)):
        mark = OxmlElement(tag)
        mark.set(qn("w:id"), str(number))
        if name:
            mark.set(qn("w:name"), name)
        p.append(mark)


def _head(b: DocBuilder, table: Table, headers: Sequence[str]) -> None:
    table.style = "Table Grid"
    _table_look(table, tint(b.brand, 0.35))
    _repeat_header(table.rows[0])
    for cell, text in zip(table.rows[0].cells, headers, strict=True):
        _shade(cell, str(b.brand))
        cell.paragraphs[0].paragraph_format.space_after = Pt(0)
        cell.paragraphs[0].paragraph_format.keep_with_next = True
        run = cell.paragraphs[0].add_run(text)
        run.bold, run.font.size = True, Pt(9.5)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)


def _questions(b: DocBuilder, asks: Sequence[Ask]) -> None:
    table = b.doc.add_table(rows=1 + len(asks), cols=2)
    _head(b, table, (QUESTION, ANSWER))
    for row, ask in zip(list(table.rows)[1:], asks, strict=True):
        _whole(row, 1.2)
        left, right = row.cells
        left.paragraphs[0].paragraph_format.space_after = Pt(0)
        left.paragraphs[0].add_run(ask.label).bold = True
        if ask.help:
            _small(left, ask.help)
        if ask.example:
            _small(left, f"Exemple : {ask.example}", italic=True)
        right.paragraphs[0].paragraph_format.space_after = Pt(0)
        _shade(right, YELLOW)
    set_widths(table, (PORTRAIT * 0.52, PORTRAIT * 0.48))
    b.doc.add_paragraph()


def _list(b: DocBuilder, asked: AskTable, first_mark: int) -> None:
    b.heading(asked.title, 2)
    b.note(asked.intro)
    b.doc.paragraphs[-1].paragraph_format.keep_with_next = True
    columns = len(asked.headers)
    rows = [*asked.rows, *([("",) * columns] * asked.blanks)]
    table = b.doc.add_table(rows=1 + len(rows), cols=columns)
    _head(b, table, asked.headers)
    for row, values in zip(list(table.rows)[1:], rows, strict=True):
        _whole(row, 0.9)
        for cell, value in zip(row.cells, values, strict=True):
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            if value:
                p.add_run(value).font.size = Pt(9.5)
            else:
                _shade(cell, YELLOW)
    for number, (row, line) in enumerate(zip(list(table.rows)[1:], asked.ids, strict=False)):
        if line:
            _mark(row, line, first_mark + number)
    width = (LANDSCAPE if asked.wide else PORTRAIT) / columns
    set_widths(table, [width] * columns)
    b.doc.add_paragraph()


def _on_its_side(b: DocBuilder) -> None:
    b.new_section()
    section = b.doc.sections[-1]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = Cm(29.7), Cm(21.0)


def build(form: AskForm, *, brand_color: str | None, logo: bytes | None) -> bytes:
    b = DocBuilder(brand_color=brand_color, logo=logo, company=form.company)
    b.doc.core_properties.title = f"{form.title} — {form.subtitle}"[:250]
    b.doc.core_properties.identifier = form.about
    b.doc.core_properties.comments = "Préparé par Pilao, à remplir puis à renvoyer."
    b.title(form.title, form.subtitle)
    if form.empty:
        b.paragraph(NOTHING)
    else:
        b.paragraph(HOW.format(form.company))
        b.note(WAY_BACK)
    for theme, asks in form.questions:
        b.heading(theme, 2)
        _questions(b, asks)
    marks = {id(t): 1000 * (i + 1) for i, t in enumerate(form.tables)}  # each one its own number
    for asked in (t for t in form.tables if not t.wide):
        _list(b, asked, marks[id(asked)])
    if form.papers:
        b.heading("Papiers à envoyer avec ce document", 2)
        b.note("En PDF ou en photo bien lisible.")
        b.bullets(form.papers)
    # before the page laid on its side, which takes the same header and footer
    b.header_footer(form.subtitle, form.company)
    wide = [t for t in form.tables if t.wide]
    if wide:
        _on_its_side(b)
    for asked in wide:
        _list(b, asked, marks[id(asked)])
    return b.to_bytes()
