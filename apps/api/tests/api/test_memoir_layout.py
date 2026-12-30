"""The look of the memoir, chosen by the company, and the pages really counted (ADR-108)."""

import io
from collections.abc import Callable
from typing import Any

from docx import Document
from docx.shared import Pt
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy.orm import Session

from app.exports.pdf import PdfUnavailable
from tests.api.crm_helpers import crm_company
from tests.api.helpers import signed_in_client
from tests.api.test_analysis import SRC_RC
from tests.api.test_assistant_tools import ALL, use
from tests.api.test_exports import FakeConverter, content, converter, exported
from tests.api.test_memoir import analyzed_bid
from tests.api.test_memoir_drafting import WriterModel, drafted, latest, model, prepared
from tests.conftest import FakeQueue, MemoryStorage, Outbox

Factory = Callable[[], TestClient]
__all__ = ["converter", "model"]


def limited(model: WriterModel, pages: int) -> None:
    model.extra = {
        "memoir_requirements": {
            "imposed_outline": ["1. Moyens", "2. Méthodologie"],
            "max_pages": pages,
            "source": {"file": SRC_RC, "page": 2},
        }
    }


def pdf(pages: int) -> bytes:
    writer, out = PdfWriter(), io.BytesIO()
    for _ in range(pages):
        writer.add_blank_page(100, 100)
    writer.write(out)
    return out.getvalue()


def look(m: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(m["layout"][k] for k in ("template", "cover", "contents", "requirements"))


def test_the_company_chooses_the_look(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    model: WriterModel,
    converter: FakeConverter,
    storage: MemoryStorage,
    db: Session,
) -> None:
    c = crm_company(make_client, outbox, db, modules=ALL)
    m = drafted(c, queue)
    assert look(m) == ("bandeau", True, True, True)
    body = {"template": "sobre", "cover": False, "contents": True, "requirements": False}
    m = c.put(f"/memoirs/{m['id']}/layout", json=body).json()
    assert look(m) == ("sobre", False, True, False)
    assert c.put(f"/memoirs/{m['id']}/layout", json={**body, "template": "x"}).status_code == 422

    doc = exported(c, queue, converter, m["id"], "docx")
    texts = [p.text for p in Document(io.BytesIO(content(storage, db, doc["file_id"]))).paragraphs]
    assert "Sommaire" in texts and not any("Correspondance" in t for t in texts)
    # the next memoir starts with the same look
    again = c.post(f"/bids/{c.get('/bids').json()[0]['id']}/memoir").json()
    assert look(again) == ("sobre", False, True, False)
    # so does the assistant's
    told = use(c, "memoir_plan", what="Nettoyage", step="layout", look="moderne", cover=True)
    assert told["ok"], told
    assert look(latest(c, again["id"])) == ("moderne", True, True, False)


def test_a_page_limit_proposes_the_compact_look_and_counts_the_pages(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    model: WriterModel,
    converter: FakeConverter,
    storage: MemoryStorage,
    db: Session,
) -> None:
    limited(model, 3)
    c = signed_in_client(make_client, outbox)
    m = drafted(c, queue)
    assert look(m)[0] == "compact"
    converter.pdf = pdf(5)
    over = "Le document fait 5 pages, page de garde et sommaire compris, pour 3 autorisées."
    for fmt in ("docx", "pdf", "zip"):
        doc = exported(c, queue, converter, m["id"], fmt)
        assert over in doc["warnings"], fmt
        assert doc["pages"] == 5
    word = exported(c, queue, converter, m["id"], "docx")
    styles = Document(io.BytesIO(content(storage, db, word["file_id"]))).styles
    assert styles["Normal"].font.size == Pt(10)
    converter.pdf = pdf(3)
    fits = exported(c, queue, converter, m["id"], "pdf")
    assert fits["pages"] == 3 and not any("Le document fait" in w for w in fits["warnings"])
    # no LibreOffice: the Word file is made all the same
    converter.error = PdfUnavailable("La conversion PDF a échoué.")
    kept = exported(c, queue, converter, m["id"], "docx")
    assert kept["status"] == "ready" and kept["pages"] is None


def test_the_look_is_chosen_before_the_drafting_too(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: WriterModel
) -> None:
    a, b = signed_in_client(make_client, outbox, 1), signed_in_client(make_client, outbox, 2)
    m = prepared(a, queue)
    body = {"template": "moderne", "cover": True, "contents": True, "requirements": True}
    assert look(a.put(f"/memoirs/{m['id']}/layout", json=body).json())[0] == "moderne"
    assert b.put(f"/memoirs/{m['id']}/layout", json=body).status_code == 404
    other = prepared(b, queue)
    assert look(other)[0] == "bandeau"  # one company's choice is not another's


def test_a_look_chosen_in_a_dossier_stays_there_and_the_last_one_elsewhere(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: WriterModel
) -> None:
    c = signed_in_client(make_client, outbox)
    free = prepared(c, queue)
    body = {"template": "sobre", "cover": True, "contents": True, "requirements": True}
    c.put(f"/memoirs/{free['id']}/layout", json=body)
    # its pages are counted: the compact one is proposed, not the last choice
    limited(model, 3)
    bid = analyzed_bid(c, queue)
    counted = c.post(f"/bids/{bid}/memoir").json()
    assert look(counted)[0] == "compact" and not counted["layout"]["chosen"]
    # which hides nothing from the next dossier
    model.extra = {}
    assert look(c.post(f"/bids/{analyzed_bid(c, queue)}/memoir").json())[0] == "sobre"
    # the company prefers another one there: a new version of that memoir keeps it
    c.put(f"/memoirs/{counted['id']}/layout", json={**body, "template": "moderne"})
    assert look(c.post(f"/bids/{bid}/memoir").json())[0] == "moderne"
