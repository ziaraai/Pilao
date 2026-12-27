"""The buyer's « acte d'engagement » in Word: made-up files, in the shapes real buyers use."""

import io
import re
from collections.abc import Callable

import pytest
from docx import Document
from docx.document import Document as Doc
from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.domain.commitment import ADVANCE_OPTIONS, ALONE_OPTIONS, Plan, place
from app.exports.commitment_docx import ActReader, fill_act

W14 = "http://schemas.microsoft.com/office/word/2010/wordml"
VALUES = {
    "name": "NET EXEMPLE",
    "legal_form": "SARL",
    "signer": "Camille MARTIN",
    "last_name": "MARTIN",
    "first_name": "Camille",
    "role": "Gérant",
    "address": "4 rue des Lilas, 44000 Nantes",
    "phone": "02 40 00 00 00",
    "email": "contact@net-exemple.fr",
    "siret": "123 456 789 00012",
    "naf": "8121Z",
    "ht": "12 000,00 €",
    "vat_rate": "20 %",
    "vat_amount": "2 400,00 €",
    "ttc": "14 400,00 €",
}


def _bytes(doc: Doc) -> bytes:
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _fill(data: bytes, answers: frozenset[str] = frozenset(), **more: str) -> tuple[Plan, Doc]:
    """The act filled with VALUES, the boxes of ``answers`` ticked."""
    values = VALUES | more
    reader = ActReader(data)
    plan = place(reader.pieces, individual=False)
    texts = {
        p.spot: (
            (", ".join(values[f] for f in p.fields), False)
            if p.fields and all(f in values for f in p.fields)
            else (f"[À COMPLÉTER : {p.ask or '+'.join(p.fields)}]", True)
        )
        for p in plan.places
    }
    ticks = [b.spot for b in plan.boxes if b.option in answers]
    return plan, Document(io.BytesIO(fill_act(reader, texts, ticks)))


def _lines(doc: Doc) -> list[str]:
    return [p.text for p in doc.paragraphs if p.text.strip()]


def _rows(table: Table) -> list[list[str]]:
    return [[c.text for c in row.cells] for row in table.rows]


def _heading(doc: Doc, text: str = "Contractant, se présentant seul") -> None:
    doc.add_heading(text, level=1)


# ---------- blanks --------------------------------------------------------------------------


def test_the_cell_beside_a_label_is_filled_in_the_font_of_the_buyer() -> None:
    doc = Document()
    _heading(doc)
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text, table.cell(1, 0).text = "Raison sociale", "Numéro SIRET"
    mark = table.cell(0, 1).paragraphs[0]._p.get_or_add_pPr()
    mark.append(parse_xml(f'<w:rPr {nsdecls("w")}><w:i/><w:sz w:val="18"/></w:rPr>'))
    _, filled = _fill(_bytes(doc))
    assert _rows(filled.tables[0]) == [
        ["Raison sociale", "NET EXEMPLE"],
        ["Numéro SIRET", "123 456 789 00012"],
    ]
    run = filled.tables[0].cell(0, 1).paragraphs[0].runs[0]
    assert (run.italic, run.font.size) == (True, Pt(9))


def test_dots_leave_their_place_to_the_value_and_the_sentence_stays() -> None:
    doc = Document()
    _heading(doc)
    doc.add_paragraph("M. ……………………… agissant en qualité de .................... ;")
    paragraph = doc.add_paragraph("engage la société")
    paragraph.add_run("……………………").bold = True
    paragraph.add_run(", sur la base de son offre.")
    _, filled = _fill(_bytes(doc))
    assert _lines(filled)[1:] == [
        "M. Camille MARTIN agissant en qualité de Gérant ;",
        "engage la société NET EXEMPLE, sur la base de son offre.",
    ]
    bold = [r.text for r in filled.paragraphs[2].runs if r.bold]
    assert "".join(bold).strip() == "NET EXEMPLE"


def test_a_tab_that_draws_dots_is_a_blank() -> None:
    doc = Document()
    _heading(doc)
    for label in ("Agissant au nom et pour le compte de la Société ", "Ayant son siège social à "):
        paragraph = doc.add_paragraph(label + "\t")
        paragraph.paragraph_format.tab_stops.add_tab_stop(
            Cm(16), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS
        )
    doc.add_paragraph("Téléphone\tne pas remplir ici")  # a plain tab is only a space
    _, filled = _fill(_bytes(doc))
    assert _lines(filled)[1:] == [
        "Agissant au nom et pour le compte de la Société NET EXEMPLE",
        "Ayant son siège social à 4 rue des Lilas, 44000 Nantes",
        "Téléphone\tne pas remplir ici",
    ]


def test_dots_that_go_on_below_are_one_blank() -> None:
    doc = Document()
    _heading(doc)
    doc.add_paragraph("Adresse du siège social : ……………………………")
    doc.add_paragraph("………………………………………………………")
    doc.add_paragraph("Raison sociale")
    doc.add_paragraph("………………………………………………………")
    plan, filled = _fill(_bytes(doc))
    assert len(plan.places) == 2
    assert _lines(filled)[1:] == [
        "Adresse du siège social : 4 rue des Lilas, 44000 Nantes",
        "………………………………………………………",
        "Raison sociale",
        "NET EXEMPLE",
    ]


def test_a_label_and_nothing_after_it_is_answered_on_its_line() -> None:
    doc = Document()
    _heading(doc)
    doc.add_paragraph("Raison sociale : ")
    doc.add_paragraph("Remarques :")  # unknown, and nothing shows a blank: left as it is
    _, filled = _fill(_bytes(doc))
    assert _lines(filled)[1:] == ["Raison sociale : NET EXEMPLE", "Remarques :"]


def test_labels_stacked_in_one_cell_are_answered_line_by_line() -> None:
    doc = Document()
    _heading(doc)
    cell = doc.add_table(rows=1, cols=1).cell(0, 0)
    cell.text = "Nom commercial et dénomination sociale"
    for label in ("Adresse de l'établissement", "Téléphone", "Numéro SIRET :"):
        cell.add_paragraph(label)
    _, filled = _fill(_bytes(doc))
    assert filled.tables[0].cell(0, 0).text.split("\n") == [
        "Nom commercial et dénomination sociale : NET EXEMPLE",
        "Adresse de l'établissement : 4 rue des Lilas, 44000 Nantes",
        "Téléphone : 02 40 00 00 00",
        "Numéro SIRET : 123 456 789 00012",
    ]


def test_the_empty_paragraph_under_an_instruction_is_filled() -> None:
    doc = Document()
    _heading(doc)
    doc.add_paragraph("[Indiquer le nom commercial et la dénomination sociale, le numéro SIRET.]")
    doc.add_paragraph("")
    _, filled = _fill(_bytes(doc))
    assert _lines(filled)[2] == "NET EXEMPLE, 123 456 789 00012"


def test_a_grid_takes_one_character_a_cell() -> None:
    doc = Document()
    _heading(doc)
    table = doc.add_table(rows=1, cols=15)
    table.cell(0, 0).text = "N° SIRET"
    _, filled = _fill(_bytes(doc))
    assert _rows(filled.tables[0]) == [["N° SIRET", *"12345678900012"]]


def test_the_row_of_amounts_is_filled_under_its_titles() -> None:
    doc = Document()
    _heading(doc)
    doc.add_heading("Prix", level=1)
    table = doc.add_table(rows=2, cols=4)
    for i, title in enumerate(("Désignation", "Montant HT", "Taux de TVA", "Montant TTC")):
        table.cell(0, i).text = title
    table.cell(1, 0).text, table.cell(1, 3).text = "Prix global et forfaitaire", "€"
    _, filled = _fill(_bytes(doc), ttc="14 400,00")
    assert _rows(filled.tables[0])[1] == [
        "Prix global et forfaitaire",
        "12 000,00 €",
        "20 %",
        "14 400,00 €",
    ]


def test_what_is_missing_is_yellow() -> None:
    doc = Document()
    _heading(doc)
    doc.add_paragraph("Au capital de : ……………… euros")
    _, filled = _fill(_bytes(doc))
    paragraph = filled.paragraphs[1]
    assert paragraph.text == "Au capital de : [À COMPLÉTER : capital] euros"
    yellow = [r.text for r in paragraph.runs if r.font.highlight_color is not None]
    assert yellow == ["[À COMPLÉTER : capital]"]


def test_the_table_of_contents_is_not_a_list_of_blanks() -> None:
    doc = Document()
    doc.add_paragraph("Raison sociale ……………………………… 3")
    paragraph = doc.add_paragraph("2 - Adresse\t4")
    paragraph.paragraph_format.tab_stops.add_tab_stop(
        Cm(16), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS
    )
    assert ActReader(_bytes(doc)).pieces == []


# ---------- boxes ---------------------------------------------------------------------------


def _legacy(paragraph: Paragraph) -> None:
    for kind in ("begin", "end"):
        char = OxmlElement("w:fldChar")
        char.set(qn("w:fldCharType"), kind)
        if kind == "begin":
            char.append(
                parse_xml(
                    f'<w:ffData {nsdecls("w")}><w:checkBox><w:sizeAuto/>'
                    '<w:default w:val="0"/></w:checkBox></w:ffData>'
                )
            )
        paragraph.add_run()._r.append(char)


def _control(paragraph: Paragraph) -> None:
    paragraph._p.append(
        parse_xml(
            f'<w:sdt {nsdecls("w")} xmlns:w14="{W14}"><w:sdtPr><w14:checkbox>'
            '<w14:checked w14:val="0"/><w14:checkedState w14:val="2612" w14:font="MS Gothic"/>'
            "</w14:checkbox></w:sdtPr><w:sdtContent><w:r><w:t>☐</w:t></w:r></w:sdtContent></w:sdt>"
        )
    )


def _symbol(paragraph: Paragraph) -> None:
    char = OxmlElement("w:sym")
    char.set(qn("w:font"), "Wingdings")
    char.set(qn("w:char"), "F0A8")
    paragraph.add_run()._r.append(char)


def _wingdings(paragraph: Paragraph) -> None:
    run = paragraph.add_run("¨")
    run.font.name = "Wingdings"


def _state(paragraph: Paragraph) -> str:
    """What a person sees of the box of a line."""
    xml = paragraph._p.xml
    if "w:checkBox" in xml:
        return "ticked" if "<w:checked/>" in xml else "empty"
    if "w14:checkbox" in xml:
        return "ticked" if 'w14:checked w14:val="1"' in xml and "☒" in xml else "empty"
    ticked = 'w:char="F0FE"' in xml or any(mark in xml for mark in ("☒", "þ", "[X]"))
    return "ticked" if ticked else "empty"


@pytest.mark.parametrize(
    "draw",
    [
        _legacy,
        _control,
        _symbol,
        _wingdings,
        lambda p: p.add_run("☐"),
        lambda p: p.add_run("❏"),
        lambda p: p.add_run("[ ]"),
        lambda p: (p.add_run("["), p.add_run("  "), p.add_run("]")),
    ],
)
def test_the_box_of_the_answer_is_ticked_and_no_other(draw: Callable[[Paragraph], None]) -> None:
    doc = Document()
    _heading(doc)
    doc.add_paragraph("Avance : le titulaire")
    for option in ("Accepte de recevoir l'avance", "Refuse de recevoir l'avance"):
        paragraph = doc.add_paragraph()
        draw(paragraph)
        paragraph.add_run(f" {option}")
    plan, filled = _fill(_bytes(doc), answers=frozenset({ADVANCE_OPTIONS[1]}))
    assert [b.option for b in plan.boxes] == list(ADVANCE_OPTIONS)
    assert [_state(p) for p in filled.paragraphs[2:]] == ["empty", "ticked"]
    assert "Refuse de recevoir l'avance" in filled.paragraphs[3].text


def _picture(paragraph: Paragraph, size: str) -> None:
    paragraph.add_run()._r.append(
        parse_xml(
            f'<w:pict {nsdecls("w")} xmlns:v="urn:schemas-microsoft-com:vml">'
            f'<v:shape style="width:{size};height:{size}"/></w:pict>'
        )
    )


def test_the_picture_of_a_box_is_a_box_but_not_the_icon_of_a_summary() -> None:
    doc = Document()
    summary = doc.add_table(rows=1, cols=3)
    _picture(summary.cell(0, 0).paragraphs[0], "12pt")
    summary.cell(0, 1).text, summary.cell(0, 2).text = "Avance", "Avec"
    doc.add_heading("Identification du contractant", level=1)
    table = doc.add_table(rows=2, cols=3)
    for row, text in enumerate(("Le signataire (Candidat individuel),", "Candidat groupé")):
        _picture(table.cell(row, 0).paragraphs[0], "12pt" if row == 0 else "90pt")
        table.cell(row, 2).text = text
    plan, filled = _fill(_bytes(doc), answers=frozenset(ALONE_OPTIONS))
    assert [b.option for b in plan.boxes] == [ALONE_OPTIONS[0]]
    assert [row[0] for row in _rows(filled.tables[1])] == ["☒", ""]


def test_an_empty_cell_before_a_choice_takes_a_cross() -> None:
    doc = Document()
    _heading(doc)
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 1).text = "Agissant en tant que prestataire unique"
    table.cell(1, 1).text = "Agissant en tant que membre d'un groupement"
    _, filled = _fill(_bytes(doc), answers=frozenset({ALONE_OPTIONS[0]}))
    assert [row[0] for row in _rows(filled.tables[0])] == ["X", ""]


def test_two_empty_cells_before_two_choices_are_two_boxes() -> None:
    doc = Document()
    _heading(doc)
    doc.add_paragraph("Avance")
    table = doc.add_table(rows=1, cols=5)
    for i, text in enumerate(("Le candidat", "", "Accepte", "", "Refuse l'avance")):
        table.cell(0, i).text = text
    _, filled = _fill(_bytes(doc), answers=frozenset({ADVANCE_OPTIONS[1]}))
    assert _rows(filled.tables[0]) == [["Le candidat", "", "Accepte", "X", "Refuse l'avance"]]


# ---------- the buyer's text -----------------------------------------------------------------


def test_the_text_of_the_buyer_never_changes() -> None:
    """Whatever is written, every word of the act is still there, in its order."""
    doc = Document()
    _heading(doc)
    doc.add_paragraph("☐ M. …………, agissant en qualité de …………, engage la société ………… ;")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Code APE"
    doc.add_paragraph("Bénéfice de l'avance : ☐ Oui\t☐ Non")
    doc.add_paragraph("IBAN : …………………… Fait à …………, le …………")
    before = re.findall(r"\w+", " ".join(p.text for p in doc.paragraphs))
    plan, filled = _fill(_bytes(doc), answers=frozenset(ALONE_OPTIONS + ADVANCE_OPTIONS))
    after = iter(re.findall(r"\w+", " ".join(p.text for p in filled.paragraphs)))
    assert all(word in after for word in before)
    assert set(plan.left) == {"bank", "sign"}
    assert filled.paragraphs[-1].text == "IBAN : …………………… Fait à …………, le …………"


def test_the_unit_of_the_next_cell_says_which_amount_is_asked() -> None:
    doc = Document()
    doc.add_paragraph("MONTANT DE LA PROPOSITION")
    table = doc.add_table(rows=3, cols=4)
    rows = [
        ("MONTANT :", "", "", "€ HT"),
        ("TVA :", "………%", "", "€"),
        ("MONTANT :", "", "", "€ TTC"),
    ]
    for row, texts in zip(table.rows, rows, strict=True):
        for cell, text in zip(row.cells, texts, strict=True):
            cell.text = text
    _, filled = _fill(_bytes(doc))
    assert _rows(filled.tables[0]) == [
        ["MONTANT :", "12 000,00 €", "", "€ HT"],
        ["TVA :", "20 %%", "2 400,00 €", "€"],  # the unit said twice leaves with ``fit``
        ["MONTANT :", "14 400,00 €", "", "€ TTC"],
    ]


def test_the_status_of_the_company_is_answered_beside_yes_or_no() -> None:
    doc = Document()
    doc.add_paragraph("IDENTIFICATION DU CANDIDAT")
    table = doc.add_table(rows=2, cols=3)
    for cell, text in zip(table.rows[0].cells, ("RAISON SOCIALE :", "", ""), strict=True):
        cell.text = text
    for cell, text in zip(table.rows[1].cells, ("STATUT DE PME :", "OUI - NON", ""), strict=True):
        cell.text = text
    _, filled = _fill(_bytes(doc), sme="Oui")
    assert _rows(filled.tables[0])[1] == ["STATUT DE PME :", "OUI - NON", "Oui"]
