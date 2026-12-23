"""A file opened on the screen (ADR-077): the pages of a PDF as pictures, a Word piece by its
text, the same rights as its download."""

import io
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.documents import render
from app.storage.objects import DiskStorage, InvalidLink
from tests.api.crm_helpers import Factory, crm_company, new_client
from tests.api.helpers import signed_in_client
from tests.api.test_bids import deposit, new_bid
from tests.api.test_crm_quotes import lump, new_quote
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox
from tests.documents_helpers import make_docx, make_pdf

PDF = make_pdf([["Règlement de la consultation"], ["Page deux"], ["Page trois"]])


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


def test_a_picture_and_a_word_file(c: TestClient, queue: FakeQueue) -> None:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), "navy").save(out, "PNG")
    picture = c.get(f"/files/{up(c, out.getvalue(), 'photo.png')}/view").json()
    assert picture["shown"] == "image" and picture["url"]
    word = make_docx([("Normal", "Nettoyage quotidien des bureaux, avant huit heures du matin")])
    alone = c.get(f"/files/{up(c, word, 'note.docx')}/view").json()
    assert (alone["shown"], alone["url"]) == ("none", None)
    bid = new_bid(c)
    deposit(c, bid, ("CCTP.docx", word))
    queue.drain_dce()
    piece = c.get(f"/bids/{bid}/dce").json()[0]["files"][0]
    view = c.get(f"/files/{piece['file_id']}/view").json()
    assert view["shown"] == "text" and "avant huit heures" in view["texts"][0]["text"]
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
    for path in ("view", "pages/1"):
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
