"""The signed copy of a quote (ADR-093): the client's agreement in its box, then its own page."""

import io
from datetime import UTC, datetime

import pdfplumber
import pytest
from reportlab.pdfgen.canvas import Canvas

from app.exports.signed_quote import Agreement, signed_copy

STROKES = [[(0.1, 0.5), (0.3, 0.1), (0.5, 0.9)], [(0.6, 0.5), (0.9, 0.4)]]
AGREED = Agreement(
    number="D-2026-0012",
    title="Nettoyage des vitres — résidence « Les Tilleuls »",
    company="Net Pro",
    amount="1 123,20 € TTC",
    signer="Amélie Lefèvre",
    role="Gérante",
    at=datetime(2026, 12, 26, 13, 5, tzinfo=UTC),
    ip="203.0.113.7",
    browser="Safari, iPhone",
    sha256="ab" * 32,
    strokes=STROKES,
)


def quote_pdf(box: bool = True) -> bytes:
    """A quote of two pages, its signature box on the last one."""
    out = io.BytesIO()
    c = Canvas(out, pagesize=(595.3, 841.9))
    c.drawString(60, 700, "Devis D-2026-0012")
    c.showPage()
    if box:
        c.rect(306, 414, 247, 97)
        c.drawString(315, 497, "Le client")
        c.setFont("Helvetica", 8)
        c.drawString(315, 480, "Date, nom, cachet et signature, précédés de la mention")
        c.drawString(315, 471, "manuscrite « Bon pour accord » :")
    c.showPage()
    c.save()
    return out.getvalue()


def test_the_agreement_is_in_the_box_then_on_its_own_page() -> None:
    data = signed_copy(quote_pdf(), AGREED)
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        assert len(pdf.pages) == 3
        inside = pdf.pages[1].crop((306, 331, 553, 428))
        words = inside.extract_text() or ""
        assert "Amélie Lefèvre" in words and "26/12/2026" in words
        assert len(inside.curves) + len(inside.lines) >= 2  # the strokes of the finger
        last = (pdf.pages[2].extract_text() or "").replace("\xa0", " ")
    for said in (
        "Accord du client",
        "D-2026-0012",
        "Net Pro",
        "1 123,20 € TTC",
        "Amélie Lefèvre",
        "Gérante",
        "26/12/2026 à 14 h 05",  # the hour of Paris
        "203.0.113.7",
        "ab" * 32,
    ):
        assert said in last, said


def test_a_quote_without_the_box_keeps_its_pages() -> None:
    with pdfplumber.open(io.BytesIO(signed_copy(quote_pdf(box=False), AGREED))) as pdf:
        assert len(pdf.pages) == 3
        assert "Amélie" not in (pdf.pages[1].extract_text() or "")


@pytest.mark.parametrize("data", [None, b"%PDF-1.7 fake"])
def test_the_page_of_the_agreement_alone(data: bytes | None) -> None:
    """The quote's own file is gone or unreadable: the agreement is still written."""
    with pdfplumber.open(io.BytesIO(signed_copy(data, AGREED))) as pdf:
        assert len(pdf.pages) == 1
        assert "Accord du client" in (pdf.pages[0].extract_text() or "")
