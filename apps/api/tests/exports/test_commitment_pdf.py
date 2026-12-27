"""The buyer's « acte d'engagement » in PDF: the values are written over its pages (ADR-098)."""

import io
import re
import shutil
from collections import Counter
from dataclasses import replace
from typing import Any

import pdfplumber
import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from app.domain.commitment import ALONE, ALONE_OPTIONS
from app.domain.memoir_checks import marker_key
from app.exports.commitment_fill import NothingToFill, fill
from tests.acts import FACTS, act_docx, act_pdf


def words(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def ours(o: dict[str, Any]) -> bool:
    """What Pilao wrote: the made-up act is in another font."""
    return o["object_type"] != "char" or "Helvetica" not in o["fontname"]


def written(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join(page.filter(ours).extract_text() or "" for page in pdf.pages)


def at(data: bytes, text: str, by_pilao: bool = False) -> dict[str, float]:
    """Where the first words saying ``text`` are, on the first page."""
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        page = pdf.pages[0].filter(ours) if by_pilao else pdf.pages[0]
        found = page.search(re.escape(text))
        assert found, f"{text!r} is not on the page"
        return {k: float(found[0][k]) for k in ("x0", "x1", "top", "bottom")}


def test_the_values_go_over_the_dots_and_in_the_cells() -> None:
    act = act_pdf()
    out = fill(act, FACTS)
    said = written(out.content)
    # on the line of its label, after it
    label, value = at(act, "engage la société"), at(out.content, "NET EXEMPLE", True)
    assert value["x0"] > label["x1"] and abs(value["bottom"] - label["bottom"]) < 4
    # in its cell, beside its label
    label, value = at(act, "Numéro SIRET"), at(out.content, "123 456 789 00012")
    assert value["x0"] > label["x1"] and abs(value["top"] - label["top"]) < 6
    # after « Courriel : », that shows no blank
    label, value = at(act, "Courriel :"), at(out.content, "contact@net-exemple.fr")
    assert 0 < value["x0"] - label["x1"] < 12
    assert "[À COMPLÉTER" not in said
    assert "48 250,50" in said.replace("\u00a0", " ")
    assert "cinquante-sept mille neuf cents euros et soixante centimes" in said


def test_what_is_missing_is_yellow() -> None:
    out = fill(act_pdf(), replace(FACTS, capital=None))
    assert "[À COMPLÉTER : capital social]" in words(out.content)
    place = at(out.content, "[À COMPLÉTER")
    with pdfplumber.open(io.BytesIO(out.content)) as pdf:
        behind = [r for r in pdf.pages[0].rects if r["fill"] and r["x0"] <= place["x0"] <= r["x1"]]
    assert any(r["top"] <= place["top"] + 3 and r["bottom"] >= place["bottom"] - 3 for r in behind)


def test_nothing_of_the_buyer_leaves_its_pages() -> None:
    act = act_pdf()
    before = Counter(c for c in words(act) if not c.isspace())
    after = Counter(words(fill(act, FACTS).content))
    assert not before - after


def test_the_box_of_the_answer_is_ticked() -> None:
    out = fill(act_pdf(), FACTS)
    assert "X" not in written(out.content).split()
    alone = {marker_key(ALONE): ALONE_OPTIONS[0]}
    ticked = fill(act_pdf(), replace(FACTS, answers=alone))
    cross = at(ticked.content, "X", True)
    label = at(act_pdf(), "Le candidat se présentant seul")
    assert cross["x1"] < label["x0"] + 1 and abs(cross["bottom"] - label["bottom"]) < 5


def test_the_foot_of_the_page_does_not_cut_the_part_of_the_company() -> None:
    """« Acte d'engagement — Notification : page 1 / 3 » names the buyer's part in the middle."""
    out = fill(act_pdf(pages=4), FACTS)
    said = words(out.content)
    assert "02 40 00 00 00" in said  # asked on the second page


def test_a_page_cropped_or_turned_is_written_at_the_right_place() -> None:
    writer = PdfWriter(clone_from=io.BytesIO(act_pdf()))
    page = writer.pages[0]
    box = page.mediabox
    page.mediabox = RectangleObject((box.left - 30, box.bottom - 20, box.right, box.top))
    buffer = io.BytesIO()
    writer.write(buffer)
    act = buffer.getvalue()
    out = fill(act, FACTS)
    label, value = at(act, "Numéro SIRET"), at(out.content, "123 456 789 00012")
    assert value["x0"] > label["x1"] and abs(value["top"] - label["top"]) < 6


def test_a_scanned_act_is_filled_by_hand() -> None:
    buffer = io.BytesIO()
    c = Canvas(buffer, pagesize=A4)
    c.rect(100, 100, 300, 400, fill=1)
    c.save()
    with pytest.raises(NothingToFill):
        fill(buffer.getvalue(), FACTS)


def test_an_act_with_fields_to_type_in_is_left_to_the_company() -> None:
    """Its fields are drawn over the page: what is written under them would not be seen."""
    buffer = io.BytesIO()
    c = Canvas(buffer, pagesize=A4)
    c.drawString(60, 700, "Le candidat individuel")
    c.drawString(60, 680, "Raison sociale :")
    c.acroForm.textfield(name="nom", x=160, y=675, width=200, height=18)
    c.save()
    assert "/AcroForm" in PdfReader(io.BytesIO(buffer.getvalue())).trailer["/Root"]
    with pytest.raises(NothingToFill):
        fill(buffer.getvalue(), FACTS)


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice absent")
def test_the_same_act_in_word_and_in_pdf_asks_the_same() -> None:
    from app.documents.convert import soffice_convert

    word = act_docx()
    pdf = soffice_convert(word, "docx", "pdf")
    in_word, in_pdf = fill(word, FACTS), fill(pdf, FACTS)
    assert [x.key for x in in_pdf.lines] == [x.key for x in in_word.lines]
    assert [x.value for x in in_pdf.lines] == [x.value for x in in_word.lines]
