"""A file opened on the screen (ADR-077, ADR-082): the pages of a PDF, a Word through its PDF, a
workbook by its sheets, the same rights as its download."""

import io
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from PIL import Image

from app.documents import render, workbook
from app.documents.convert import ConversionUnavailable
from app.main import app
from app.services import file_view
from app.storage.objects import DiskStorage, InvalidLink, get_storage
from tests.api.crm_helpers import Factory, crm_company, new_client
from tests.api.helpers import signed_in_client
from tests.api.test_bids import deposit, new_bid
from tests.api.test_crm_quotes import lump, new_quote
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, MemoryStorage, Outbox
from tests.documents_helpers import make_docx, make_pdf

PDF = make_pdf([["Règlement de la consultation"], ["Page deux"], ["Page trois"]])


def sheets(value: object) -> bytes:
    wb, out = Workbook(), io.BytesIO()
    wb.active.append(["Vitrerie", value])
    wb.save(out)
    return out.getvalue()


class Office:
    """LibreOffice: what it was asked, and what it gives back."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []
        self.down = False
        self.workbook = b""

    def __call__(self, data: bytes, extension: str, target: str, timeout: int) -> bytes:
        self.asked.append((extension, target))
        if self.down:
            raise ConversionUnavailable("absent")
        return PDF if target == "pdf" else self.workbook


@pytest.fixture
def office(monkeypatch: pytest.MonkeyPatch) -> Office:
    fake = Office()
    monkeypatch.setattr(file_view, "soffice_convert", fake)
    return fake


def up(c: TestClient, content: bytes, name: str) -> str:
    res = c.post("/files", files={"file": (name, content, "application/octet-stream")})
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


@pytest.fixture
def c(make_client: Factory, outbox: Outbox) -> TestClient:
    return signed_in_client(make_client, outbox, 1)


def test_a_pdf_is_shown_page_by_page(c: TestClient) -> None:
    file_id = up(c, PDF, "RC.pdf")
    view = c.get(f"/files/{file_id}/view").json()
    assert (view["filename"], view["shown"], view["pages"]) == ("RC.pdf", "pages", 3)
    assert "view=application/pdf" in view["url"]
    res = c.get(f"/files/{file_id}/pages/2")
    assert res.status_code == 200 and res.headers["content-type"] == "image/webp"
    assert res.headers["cache-control"] == "private, no-store"
    image = Image.open(io.BytesIO(res.content))
    assert image.size[0] in range(1595, 1606) and image.size[1] > image.size[0]
    assert res.content != c.get(f"/files/{file_id}/pages/1").content
    assert c.get(f"/files/{file_id}/pages/4").status_code == 404
    assert c.get(f"/files/{file_id}/pages/0").status_code == 422


def test_a_damaged_pdf_is_downloaded_instead(c: TestClient) -> None:
    file_id = up(c, b"%PDF-1.7\nabime", "abime.pdf")
    view = c.get(f"/files/{file_id}/view").json()
    assert view["shown"] == "none" and "téléchargez-le" in view["note"]
    assert c.get(f"/files/{file_id}/pages/1").status_code == 422


def test_the_reader_takes_a_pdf_in_pieces(
    c: TestClient, tmp_path: Path, storage: MemoryStorage
) -> None:
    file_id = up(c, PDF, "RC.pdf")
    whole = c.get(f"/files/{file_id}/content")
    assert whole.status_code == 200 and whole.content == PDF
    assert whole.headers["content-type"] == "application/pdf"
    assert whole.headers["cache-control"] == "private, no-store"
    disk = DiskStorage(tmp_path, "s" * 40, "https://app.pilao.pro/api")
    for key, data in storage.objects.items():
        disk.put(key, io.BytesIO(data), "application/pdf")
    app.dependency_overrides[get_storage] = lambda: disk
    part = c.get(f"/files/{file_id}/content", headers={"Range": "bytes=0-7"})
    assert part.status_code == 206 and part.content == PDF[:8]
    assert part.headers["content-range"] == f"bytes 0-7/{len(PDF)}"
    assert c.get(f"/files/{up(c, b'%PDF-1.7 abime', 'a.pdf')}/content").status_code == 200


def test_a_word_is_read_as_a_pdf_made_once(c: TestClient, office: Office) -> None:
    word = make_docx([("Normal", "Nettoyage quotidien des bureaux")])
    file_id = up(c, word, "note.docx")
    view = c.get(f"/files/{file_id}/view").json()
    assert (view["shown"], view["url"], view["pages"]) == ("word", None, None)
    for _ in range(2):
        res = c.get(f"/files/{file_id}/content")
        assert res.status_code == 200 and res.content == PDF
        assert res.headers["content-type"] == "application/pdf"
    assert office.asked == [("docx", "pdf")]


def test_a_word_libreoffice_cannot_read(c: TestClient, office: Office) -> None:
    office.down = True
    file_id = up(c, make_docx([("Normal", "Note")]), "note.docx")
    res = c.get(f"/files/{file_id}/content")
    assert res.status_code == 422 and "téléchargez-le" in res.json()["error"]["message"]
    out = io.BytesIO()
    Image.new("RGB", (40, 30), "navy").save(out, "PNG")
    picture = up(c, out.getvalue(), "photo.png")
    assert c.get(f"/files/{picture}/content").status_code == 409


def test_a_workbook_opens_by_its_sheets(c: TestClient, office: Office) -> None:
    file_id = up(c, sheets(300), "DPGF.xlsx")
    assert c.get(f"/files/{file_id}/view").json()["shown"] == "sheets"
    res = c.get(f"/files/{file_id}/workbook")
    assert res.status_code == 200 and res.headers["cache-control"] == "private, no-store"
    [sheet] = res.json()["sheets"]
    assert [cell[2] for cell in sheet["cells"]] == ["Vitrerie", "300"]
    assert res.json()["uncounted"] is False and office.asked == []
    assert c.get(f"/files/{up(c, PDF, 'RC.pdf')}/workbook").status_code == 409


def test_a_workbook_is_counted_by_libreoffice_when_its_totals_are_missing(
    c: TestClient, office: Office
) -> None:
    office.workbook = sheets(300)
    file_id = up(c, sheets("=100*3"), "DPGF.xlsx")  # written by a program: no result kept
    book = c.get(f"/files/{file_id}/workbook").json()
    assert book["sheets"][0]["cells"][1][2] == "300" and book["uncounted"] is False
    assert c.get(f"/files/{file_id}/workbook").json() == book
    assert office.asked == [("xlsx", "xlsx")]  # kept in memory, not made twice
    office.down = True
    late = c.get(f"/files/{up(c, sheets('=2*2'), 'autre.xlsx')}/workbook").json()
    assert late["sheets"][0]["cells"][1][2] == "" and late["uncounted"] is True


def test_a_workbook_too_big_or_damaged(c: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    file_id = up(c, sheets(1), "DPGF.xlsx")
    monkeypatch.setattr(workbook, "MAX_XML", 10)
    res = c.get(f"/files/{file_id}/workbook")
    assert res.status_code == 422 and "trop grand" in res.json()["error"]["message"]


def test_one_conversion_at_a_time(
    c: TestClient, office: Office, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(file_view, "WAIT_SECONDS", 0.01)
    file_id = up(c, make_docx([("Normal", "Note")]), "note.docx")
    with file_view._OFFICE:
        assert c.get(f"/files/{file_id}/content").status_code == 503
    assert c.get(f"/files/{file_id}/content").status_code == 200


def test_what_is_kept_in_memory_stays_small(monkeypatch: pytest.MonkeyPatch) -> None:
    kept = file_view._Kept(limit=10)
    kept.put(("a", "pdf"), b"12345")
    kept.put(("b", "pdf"), b"12345")
    assert kept.get(("a", "pdf")) == b"12345"  # used last: it stays
    kept.put(("c", "pdf"), b"12345")
    assert kept.get(("b", "pdf")) is None and kept.get(("a", "pdf")) == b"12345"
    kept.put(("d", "pdf"), b"12345678901")  # larger than everything: never kept
    assert kept.get(("d", "pdf")) is None and kept.get(("c", "pdf")) == b"12345"


def test_a_picture_and_a_word_file(c: TestClient, queue: FakeQueue) -> None:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), "navy").save(out, "PNG")
    picture = c.get(f"/files/{up(c, out.getvalue(), 'photo.png')}/view").json()
    assert picture["shown"] == "image" and picture["url"]
    word = make_docx([("Normal", "Nettoyage quotidien des bureaux, avant huit heures du matin")])
    alone = c.get(f"/files/{up(c, word, 'note.docx')}/view").json()
    assert (alone["shown"], alone["url"], alone["texts"]) == ("word", None, [])
    bid = new_bid(c)
    deposit(c, bid, ("CCTP.docx", word))
    queue.drain_dce()
    piece = c.get(f"/bids/{bid}/dce").json()[0]["files"][0]
    view = c.get(f"/files/{piece['file_id']}/view").json()
    # its text too: shown when the PDF cannot be made
    assert view["shown"] == "word" and "avant huit heures" in view["texts"][0]["text"]
    assert c.get(f"/files/{piece['file_id']}/pages/1").status_code == 409


def test_a_plan_keeps_its_small_print_without_a_gigantic_picture() -> None:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=(3370, 2384))  # an A0
    pdf.drawString(50, 50, "Plan")
    pdf.showPage()
    pdf.save()
    size = Image.open(io.BytesIO(render.draw(io.BytesIO(buf.getvalue()), 1))).size
    assert max(size) in range(4195, 4206)


def test_pages_are_drawn_one_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(render, "WAIT_SECONDS", 0.01)
    with render._ONE_AT_A_TIME, pytest.raises(render.Busy):
        render.draw(io.BytesIO(PDF), 1)
    assert render.page_count(io.BytesIO(PDF)) == 3


def test_the_same_rights_as_the_download(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, db: object
) -> None:
    c = crm_company(make_client, outbox, db)  # type: ignore[arg-type]
    quote = new_quote(c, new_client(c, "Dupont"), lump(10_000))
    queue.drain_quotes(FakeConverter())
    listed = [f for f in c.get("/files").json() if f["filename"].endswith(".pdf")]
    file_id = listed[0]["id"]
    assert quote["number"] in listed[0]["filename"]
    assert c.get(f"/files/{file_id}/view").status_code == 200
    colleague = colleague_of(c, make_client, outbox, sees_prices=False)
    other = signed_in_client(make_client, outbox, 2)
    for path in ("view", "pages/1", "content", "workbook"):
        assert colleague.get(f"/files/{file_id}/{path}").status_code == 403
        assert other.get(f"/files/{file_id}/{path}").status_code == 404
        assert make_client().get(f"/files/{file_id}/{path}").status_code == 401


def test_a_link_to_view_is_not_the_one_to_download(tmp_path: Path) -> None:
    disk = DiskStorage(tmp_path, "s" * 40, "https://app.pilao.pro/api")
    key = "library/dce/00000000-0000-4000-8000-000000000001"
    disk.put(key, io.BytesIO(b"x"), "application/pdf")
    url = disk.signed_view_url(key, "a.pdf", "application/pdf", 60)
    assert url.endswith("&v=1")
    signature = url.split("&s=")[1].split("&")[0]
    expires = int(time.time()) + 60
    assert disk.open_signed(key, expires, "a.pdf", signature, view=True).is_file()
    with pytest.raises(InvalidLink):
        disk.open_signed(key, expires, "a.pdf", signature)
