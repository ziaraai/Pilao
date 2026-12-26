"""The signed copy of a quote (ADR-093): the quote's own PDF, the client's signature in the box
« Le client », and one page more, « Accord du client », which says who agreed to what and when.
Drawn on the PDF the client read, never on another one: nothing is made again."""

import io
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import pdfplumber
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from app.domain.quote_acceptance import FRAME, Point

logger = logging.getLogger("pilao.exports.signed")

PARIS = ZoneInfo("Europe/Paris")
FOLDER = Path("/usr/share/fonts/truetype/liberation")
INK, GREY, PEN = (0.12, 0.16, 0.22), (0.39, 0.45, 0.55), (0.0, 0.07, 0.27)
MARGIN = 56.0


@dataclass(frozen=True)
class Agreement:
    number: str
    title: str | None
    company: str
    amount: str | None  # « 1 123,20 € TTC »; None: unit prices, no total
    signer: str
    role: str | None
    at: datetime
    ip: str | None
    browser: str | None
    sha256: str | None
    strokes: Sequence[Sequence[Point]]


@lru_cache
def _fonts() -> tuple[str, str]:
    """Liberation Sans, as the rest of the quote; else the PDF's own Helvetica."""
    try:
        for name, file in (("Pilao", "Regular"), ("Pilao-Bold", "Bold")):
            pdfmetrics.registerFont(TTFont(name, str(FOLDER / f"LiberationSans-{file}.ttf")))
    except Exception:  # noqa: BLE001 - a font missing or broken: the PDF is still made
        logger.warning("Liberation Sans not found: Helvetica instead")
        return "Helvetica", "Helvetica-Bold"
    return "Pilao", "Pilao-Bold"


def when(at: datetime) -> str:
    return at.astimezone(PARIS).strftime("%d/%m/%Y à %H\u00a0h\u00a0%M")


def _draw_strokes(
    c: Canvas, strokes: Sequence[Sequence[Point]], x: float, y: float, w: float
) -> None:
    """The signature in a frame ``w`` wide whose lower left corner is (x, y)."""
    height = w / FRAME
    c.saveState()
    c.setStrokeColorRGB(*PEN)
    c.setLineWidth(max(w / 110, 0.9))
    c.setLineCap(1)
    c.setLineJoin(1)
    for stroke in strokes:
        points = [(x + px * w, y + (1 - py) * height) for px, py in stroke]
        path = c.beginPath()
        path.moveTo(*points[0])
        for point in points[1:] or points:  # a dot is a line of no length, its cap is round
            path.lineTo(*point)
        c.drawPath(path)
    c.restoreState()


@dataclass(frozen=True)
class _Box:
    """What is left free in the box « Le client », in points from the top left of its page."""

    page: int
    x0: float
    top: float
    x1: float
    bottom: float


def _box_of(pdf: bytes) -> _Box | None:
    """Under « … Bon pour accord » in the box « Le client », the last one of the document."""
    with pdfplumber.open(io.BytesIO(pdf)) as document:
        for index in range(len(document.pages) - 1, -1, -1):
            page = document.pages[index]
            titles = page.search(r"Le client", return_chars=False)
            asked = page.search(r"Bon pour accord", return_chars=False)
            if not titles or not asked:
                continue
            title, words = titles[-1], asked[-1]
            if not 0 < words["top"] - title["top"] < 80:
                continue
            left, top = float(title["x0"]), float(words["bottom"]) + 2
            edges = [
                float(line["top"])
                for line in [*page.horizontal_edges]
                if line["top"] > top + 20 and line["x0"] <= left + 5 <= line["x1"]
            ]
            bottom = min([*edges, top + 58, float(page.height) - 20])
            return _Box(index, left, top, min(left + 232, float(page.width) - 30), bottom - 3)
    return None


def _shorter(text: str, font: str, size: float, width: float) -> str:
    if pdfmetrics.stringWidth(text, font, size) <= width:
        return text
    while text and pdfmetrics.stringWidth(f"{text}…", font, size) > width:
        text = text[:-1]
    return f"{text.rstrip()}…"


def _stamp(box: _Box, width: float, height: float, a: Agreement) -> bytes:
    """The signature and its words, on an empty page of the same size."""
    regular, bold = _fonts()
    out = io.BytesIO()
    c = Canvas(out, pagesize=(width, height))
    high = box.bottom - box.top
    wide = min(high * FRAME, (box.x1 - box.x0) * 0.5)
    _draw_strokes(c, a.strokes, box.x0, height - box.bottom + (high - wide / FRAME) / 2, wide)
    x, y = box.x0 + wide + 8, height - box.top - 9
    lines = [("Bon pour accord", bold), (a.signer, bold)]
    lines += [(a.role, regular)] if a.role else []
    lines += [(f"Le {when(a.at)}, en ligne", regular)]
    c.setFillColorRGB(*INK)
    for text, font in lines:
        c.setFont(font, 7.5)
        c.drawString(x, y, _shorter(text, font, 7.5, box.x1 - x))
        y -= 11
    c.save()
    return out.getvalue()


def _agreement_page(a: Agreement, with_quote: bool) -> bytes:
    regular, bold = _fonts()
    out = io.BytesIO()
    c = Canvas(out, pagesize=A4)
    c.setTitle(f"Accord du client, devis {a.number}")
    width, height = A4
    room = width - 2 * MARGIN
    y = height - 80

    def write(
        text: str, font: str, size: float, color: tuple[float, float, float], x: float
    ) -> None:
        nonlocal y
        c.setFillColorRGB(*color)
        c.setFont(font, size)
        for line in simpleSplit(text, font, size, width - MARGIN - x):
            c.drawString(x, y, line)
            y -= size * 1.4

    write("Accord du client", bold, 18, PEN, MARGIN)
    y -= 6
    write(
        f"{a.signer} a accepté le devis {a.number} de {a.company} et l'a signé en ligne "
        f"le {when(a.at)} (heure de Paris).",
        regular,
        10.5,
        INK,
        MARGIN,
    )
    y -= 10
    rows = [
        ("Devis", a.number),
        ("Objet", a.title),
        ("Entreprise", a.company),
        ("Montant", a.amount or "Prix unitaires, selon les quantités commandées"),
        ("Signataire", a.signer),
        ("Fonction", a.role),
        ("Date et heure", when(a.at)),
        ("Mention", "« Bon pour accord », cochée par le signataire"),
        ("Adresse IP", a.ip),
        ("Appareil", a.browser),
        ("Empreinte du devis (SHA-256)", a.sha256),
    ]
    for label, value in rows:
        if not value:
            continue
        c.setFillColorRGB(*GREY)
        c.setFont(regular, 9)
        c.drawString(MARGIN, y, label)
        write(value, regular, 9.5, INK, MARGIN + 150)
        y -= 4
    y -= 14
    write("Signature", bold, 11, PEN, MARGIN)
    wide = 230.0
    y -= wide / FRAME - 6
    c.setStrokeColorRGB(0.8, 0.84, 0.88)
    c.setLineWidth(0.8)
    c.roundRect(MARGIN, y, wide, wide / FRAME, 4)
    _draw_strokes(c, a.strokes, MARGIN, y, wide)
    y -= 26
    before = "Les pages qui précèdent sont" if with_quote else "Le devis accepté est"
    write(
        f"{before} le devis tel que le client l'a lu ; son empreinte permet de le vérifier. "
        "Signature électronique simple au sens du règlement européen eIDAS.",
        regular,
        8.5,
        GREY,
        MARGIN,
    )
    c.setFont(regular, 8)
    c.drawString(
        MARGIN, 40, _shorter(f"Accord recueilli par Pilao pour {a.company}", regular, 8, room)
    )
    c.save()
    return out.getvalue()


def signed_copy(quote: bytes | None, agreement: Agreement) -> bytes:
    """``quote``: the PDF the client read; None, or unreadable: the page of the agreement alone."""
    writer = PdfWriter()
    if quote is not None:
        try:
            writer.append(PdfReader(io.BytesIO(quote)))
        except Exception:
            logger.exception("the quote %s could not be read again", agreement.number)
            writer = PdfWriter()
    whole = len(writer.pages) > 0
    if whole and quote is not None:
        try:
            box = _box_of(quote)
            if box is not None:
                page = writer.pages[box.page]
                size = (float(page.mediabox.width), float(page.mediabox.height))
                page.merge_page(PdfReader(io.BytesIO(_stamp(box, *size, agreement))).pages[0])
        except Exception:  # the box is a comfort: the agreement has its own page
            logger.exception("no signature in the box of the quote %s", agreement.number)
    writer.append(PdfReader(io.BytesIO(_agreement_page(agreement, whole))))
    writer.add_metadata({"/Title": f"Devis {agreement.number} signé"})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
