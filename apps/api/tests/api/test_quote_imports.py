"""« Importer un devis » (ADR-080): an Excel or a photo becomes a quote of the register, its
client one of the CRM's, once the company has checked it."""

import io
import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai import llm
from app.core.config import get_settings
from app.db.models import AuditLog, CrmClient, CrmContact, CrmSite, File, Quote, QuoteImport
from app.services import quote_import as svc
from app.services.files import price_file_ids
from app.services.stale_works import sweep_stale_works
from tests.api.crm_helpers import Factory, crm_company, new_client
from tests.api.test_crm_quotes import new_quote
from tests.api.test_exports import FakeConverter
from tests.api.test_pricing import credits_left
from tests.conftest import FakeQueue, MemoryStorage, Outbox
from tests.exports.test_quote_docx import text_of

READ: dict[str, Any] = {
    "is_quote": True,
    "issuer_name": None,
    "client": {
        "name": "Syndic Les Tilleuls",
        "address_line": "4 place Bellecour",
        "postal_code": "69002",
        "city": "Lyon",
        "email": "contact@tilleuls.fr",
        "phone": "04 72 00 00 00",
        "contact_name": "Claire Martin",
    },
    "title": "Nettoyage des parties communes",
    "number": "EG-2025-041",
    "issued_on": "2025-03-12",
    "validity_days": 30,
    "lines": [
        {"label": "Nettoyage des halls", "unit": "m2", "quantity": 120, "unit_price": 2.5}
        | {"total": 300},
        {"label": "Vitrerie", "unit": "h", "quantity": "4", "unit_price": "32,50", "total": "130"},
    ],
    "vat_rates": ["20 %"],
    "total_ht": 430,
    "total_ttc": 516,
}


def excel() -> bytes:
    book = Workbook()
    sheet = book.active
    for row in (
        ["Devis n°", "EG-2025-041", "Date", "12/03/2025"],
        ["Client", "Syndic Les Tilleuls", "4 place Bellecour", "69002 Lyon", "Claire Martin"],
        ["contact@tilleuls.fr", "04 72 00 00 00"],
        ["Objet", "Nettoyage des parties communes"],
        ["Nettoyage des halls", "m2", 120, 2.5, 300],
        ["Vitrerie", "h", 4, 32.5, 130],
        ["Total HT", 430, "TVA 20 %", 86, "Total TTC", 516],
    ):
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def photo(color: str = "white") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (900, 1200), color).save(out, "JPEG")
    return out.getvalue()


class Model:
    """The model: answers READ, keeps what it was sent."""

    def __init__(self) -> None:
        self.reply: dict[str, Any] = READ
        self.sent: list[Any] = []
        self.fail = False

    def __call__(
        self, model: str, messages: list[dict[str, Any]], max_tokens: int | None = None
    ) -> tuple[str, int, int, float]:
        self.sent.append(messages[-1]["content"])
        if self.fail:
            raise llm.LlmProviderError("down")
        return json.dumps(self.reply), 900, 300, 0.002


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Model:
    monkeypatch.setattr(get_settings(), "llm_model_vision", "test/vision")
    fake = Model()
    monkeypatch.setattr(llm, "_call_provider", fake)
    return fake


@pytest.fixture
def crm(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db)


def deposit(c: TestClient, *files: tuple[str, bytes]) -> Any:
    return c.post("/crm/quote-imports", files=[("files", (name, data)) for name, data in files])


def read(c: TestClient, queue: FakeQueue, *files: tuple[str, bytes]) -> dict[str, Any]:
    res = deposit(c, *(files or (("Devis tilleuls.xlsx", excel()),)))
    assert res.status_code == 201, res.text
    queue.drain_quote_imports()
    return dict(c.get(f"/crm/quote-imports/{res.json()['id']}").json())


def body(item: dict[str, Any], **over: Any) -> dict[str, Any]:
    """What the review screen sends when nothing is changed."""
    found = item["found"]
    client = {k: v for k, v in found["client"].items() if k != "contact_name"}
    return {
        "client": client,
        "contact_name": found["client"].get("contact_name"),
        "title": found["title"],
        "number": found["number"],
        "issued_on": found["issued_on"],
        "validity_days": found["validity_days"],
        "vat_bp": found["vat_bp"],
        "lines": found["lines"],
        **over,
    }


def save(c: TestClient, item: dict[str, Any], **over: Any) -> Any:
    return c.post(f"/crm/quote-imports/{item['id']}/save", json=body(item, **over))


def test_an_excel_becomes_a_quote_and_its_client(
    crm: TestClient, model: Model, db: Session, queue: FakeQueue, storage: MemoryStorage
) -> None:
    before = credits_left(crm)
    item = read(crm, queue)
    assert item["status"] == "ready", item["error"]
    assert not item["photo"]
    assert item["found"]["notes"] == [], item["found"]["notes"]
    assert item["clients"] == [] and item["number_taken"] is None
    assert credits_left(crm) == before - 1
    assert "Syndic Les Tilleuls" in model.sent[0]  # the text of the sheet
    assert [i["id"] for i in crm.get("/crm/quote-imports").json()] == [item["id"]]
    assert db.scalars(select(CrmClient)).all() == []  # nothing enters before « Enregistrer »

    res = save(crm, item)
    assert res.status_code == 201, res.text
    quote = res.json()
    assert (quote["number"], quote["issued_on"]) == ("EG-2025-041", "2025-03-12")
    assert (quote["client_name"], quote["total_ht_cents"]) == ("Syndic Les Tilleuls", 43000)
    assert quote["source_file_id"] == item["file_id"] and quote["stage"] == "draft"
    client = db.scalars(select(CrmClient)).one()
    assert (client.city, client.email) == ("Lyon", "contact@tilleuls.fr")
    assert db.scalars(select(CrmContact.name)).all() == ["Claire Martin"]

    queue.drain_quotes(FakeConverter())  # Pilao's own Word and PDF keep its date
    after = crm.get(f"/crm/quotes/{quote['id']}").json()
    assert (after["status"], after["issued_on"]) == ("ready", "2025-03-12")
    word = db.get_one(File, db.scalars(select(Quote)).one().docx_file_id)
    text = text_of(storage.objects[word.storage_key])
    assert "EG-2025-041" in text and "Date\t12/03/2025" in text
    assert crm.get("/crm/quote-imports").json() == []
    assert save(crm, item).status_code == 409  # a second click
    # the original stays readable beside the quote, and does not go without it
    seen = crm.get(f"/files/{item['file_id']}/view").json()
    assert seen["shown"] == "sheets" and "Syndic Les Tilleuls" in seen["texts"][0]["text"]
    assert "[p." not in seen["texts"][0]["text"]
    assert crm.delete(f"/files/{item['file_id']}").json()["error"]["code"] == "file_in_use"
    assert "import" in db.scalars(select(AuditLog.action)).all()


def test_the_client_already_known_is_proposed_and_completed(
    crm: TestClient, model: Model, db: Session, queue: FakeQueue
) -> None:
    known = new_client(crm, "SYNDIC LES TILLEULS", phone="04 11 11 11 11")
    item = read(crm, queue)
    assert item["clients"] == [{"id": known, "name": "SYNDIC LES TILLEULS"}]
    assert save(crm, item, client_id=known).status_code == 201
    client = db.scalars(select(CrmClient)).one()
    assert client.phone == "04 11 11 11 11"  # what the company typed stays
    assert client.email == "contact@tilleuls.fr" and client.city == "Lyon"


def test_a_photo_is_sent_as_an_image_and_several_are_one_quote(
    crm: TestClient, model: Model, db: Session, queue: FakeQueue
) -> None:
    item = read(crm, queue, ("page.jpg", photo()))
    assert item["photo"] and item["mime"] == "image/jpeg"
    assert [p["type"] for p in model.sent[0]] == ["text", "image_url"]
    assert "number" in {n["on"] for n in item["found"]["notes"]}
    both = read(crm, queue, ("1.jpg", photo()), ("2.jpg", photo("gray")))
    assert both["mime"] == "application/pdf" and both["photo"]
    assert [p["type"] for p in model.sent[1]] == ["text", "image_url", "image_url"]
    mixed = deposit(crm, ("1.jpg", photo()), ("devis.xlsx", excel()))
    assert mixed.status_code == 422 and mixed.json()["error"]["code"] == "only_photos"


def test_a_number_already_used_is_told_then_refused(
    crm: TestClient, model: Model, queue: FakeQueue
) -> None:
    client = new_client(crm, "Régie Dupont")
    new_quote(crm, client, number="EG-2025-041")
    item = read(crm, queue)
    assert item["number_taken"] == "Nettoyage des parties communes"
    refused = save(crm, item)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "number_taken"
    assert len(crm.get("/crm/clients").json()) == 1  # nothing half saved
    assert save(crm, item, number="EG-2025-041 bis").status_code == 201


def test_an_old_quote_does_not_lead_the_numbering_and_the_latest_does(
    crm: TestClient, model: Model, queue: FakeQueue
) -> None:
    client = new_client(crm, "Régie Dupont")
    year = datetime.now(UTC).year
    new_quote(crm, client, number=f"EG-{year}-118")
    assert save(crm, read(crm, queue)).status_code == 201  # EG-2025-041, an old one
    assert new_quote(crm, client)["number"] == f"EG-{year}-119"


def test_an_accepted_old_quote_does_not_count_today(
    crm: TestClient, model: Model, queue: FakeQueue, db: Session
) -> None:
    item = read(crm, queue)
    assert save(crm, item, stage="lost").status_code == 422  # why?
    assert save(crm, item, stage="accepted", site_address="8 rue Vauban, Lyon").status_code == 201
    quote = db.scalars(select(Quote)).one()
    assert quote.decided_at is not None and quote.decided_at.date() == date(2025, 3, 12)
    assert quote.sent_at is not None and quote.sent_at.date() == date(2025, 3, 12)
    assert db.scalars(select(CrmSite.name)).all() == ["8 rue Vauban, Lyon"]
    assert crm.get("/crm/quotes").json()["stats"]["accepted_year_ht_cents"] == 0


def test_a_failure_gives_the_credit_back_and_is_tried_again(
    crm: TestClient, model: Model, queue: FakeQueue
) -> None:
    before = credits_left(crm)
    model.fail = True
    item = read(crm, queue)
    assert item["status"] == "error" and item["found"] is None
    assert credits_left(crm) == before
    model.fail = False
    assert crm.post(f"/crm/quote-imports/{item['id']}/read").json()["status"] == "reading"
    assert save(crm, {**item, "found": body_found()}).status_code == 409  # still reading
    queue.drain_quote_imports()
    assert crm.get(f"/crm/quote-imports/{item['id']}").json()["status"] == "ready"
    assert credits_left(crm) == before - 1


def body_found() -> dict[str, Any]:
    return {
        "client": {"name": "X"},
        "title": "T",
        "number": None,
        "issued_on": "2025-03-12",
        "validity_days": 30,
        "vat_bp": 2000,
        "lines": [{"label": "L", "unit": "u", "quantity": "1", "price_cents": 100}],
    }


def test_a_reading_left_for_dead_is_closed_and_paid_back(
    crm: TestClient, model: Model, db: Session, queue: FakeQueue
) -> None:
    before = credits_left(crm)
    item = deposit(crm, ("devis.xlsx", excel())).json()
    assert sweep_stale_works(db, queue) == 0
    db.execute(update(QuoteImport).values(updated_at=datetime.now(UTC) - timedelta(minutes=20)))
    db.commit()
    assert sweep_stale_works(db, queue) == 1
    assert crm.get(f"/crm/quote-imports/{item['id']}").json()["error"] == svc.INTERRUPTED
    assert credits_left(crm) == before


def test_the_date_of_an_imported_quote_can_be_corrected(
    crm: TestClient, model: Model, queue: FakeQueue
) -> None:
    quote = save(crm, read(crm, queue)).json()
    queue.drain_quotes(FakeConverter())
    edit = {"client_id": quote["client_id"], "title": "T", "lines": body_found()["lines"]}
    changed = crm.put(f"/crm/quotes/{quote['id']}", json={**edit, "dated_on": "2025-03-14"})
    assert changed.status_code == 200, changed.text
    queue.drain_quotes(FakeConverter())
    assert crm.get(f"/crm/quotes/{quote['id']}").json()["issued_on"] == "2025-03-14"
    crm.put(f"/crm/quotes/{quote['id']}", json=edit)  # not said: it stays
    queue.drain_quotes(FakeConverter())
    assert crm.get(f"/crm/quotes/{quote['id']}").json()["issued_on"] == "2025-03-14"


def test_typed_by_hand_when_the_file_says_nothing(
    crm: TestClient, model: Model, queue: FakeQueue
) -> None:
    empty = Workbook()
    out = io.BytesIO()
    empty.save(out)
    model.fail = True  # never asked for an empty file in the end, whatever it answers
    item = read(crm, queue, ("vide.xlsx", out.getvalue()))
    assert item["status"] == "error"
    assert save(crm, {**item, "found": body_found()}).status_code == 201


def test_a_discount_line_goes_to_the_quote(
    crm: TestClient, model: Model, queue: FakeQueue, db: Session
) -> None:
    model.reply = {**READ, "discount": "30", "total_ht": "400", "total_ttc": None}
    item = read(crm, queue, ("photo.jpg", photo()))
    assert item["found"]["lines"][-1]["price_cents"] == -3000
    res = save(crm, item)
    assert res.status_code == 201, res.text
    assert res.json()["total_ht_cents"] == 40000
    more = {"label": "Remise", "unit": "forfait", "quantity": "1", "price_cents": -90000}
    edit = {"client_id": res.json()["client_id"], "title": "Vitrerie", "lines": [more]}
    assert crm.put(f"/crm/quotes/{res.json()['id']}", json=edit).status_code == 422  # below zero


def test_a_quote_to_come_is_refused(crm: TestClient, model: Model, queue: FakeQueue) -> None:
    item = read(crm, queue)
    later = (datetime.now(UTC) + timedelta(days=3)).date().isoformat()
    assert save(crm, item, issued_on=later).status_code == 422


def test_dropped_or_forgotten_an_import_goes_with_its_file(
    crm: TestClient, model: Model, queue: FakeQueue, db: Session, storage: MemoryStorage
) -> None:
    item = read(crm, queue)
    assert crm.delete(f"/crm/quote-imports/{item['id']}").status_code == 204
    assert db.scalars(select(QuoteImport)).all() == [] and db.scalars(select(File)).all() == []
    old, kept = read(crm, queue), read(crm, queue)
    assert save(crm, kept).status_code == 201
    db.execute(update(QuoteImport).values(created_at=datetime.now(UTC) - timedelta(days=31)))
    db.commit()
    assert svc.purge(db, storage) == 1
    assert crm.get(f"/crm/quote-imports/{old['id']}").status_code == 404
    assert db.get(File, kept["file_id"]) is not None  # the original of the quote saved


def test_a_quote_deleted_takes_its_original(
    crm: TestClient, model: Model, queue: FakeQueue, db: Session
) -> None:
    quote = save(crm, read(crm, queue)).json()
    queue.drain_quotes(FakeConverter())
    assert crm.delete(f"/crm/quotes/{quote['id']}").status_code == 204
    assert db.scalars(select(File)).all() == []


def test_closed_without_the_prices_and_to_another_company(
    crm: TestClient,
    make_client: Factory,
    outbox: Outbox,
    model: Model,
    db: Session,
    queue: FakeQueue,
) -> None:
    item = read(crm, queue)
    other = crm_company(make_client, outbox, db, 2)
    assert other.get(f"/crm/quote-imports/{item['id']}").status_code == 404
    assert other.get("/crm/quote-imports").json() == []
    assert save(other, item).status_code == 404
    assert str(item["file_id"]) in {str(i) for i in price_file_ids(db)}


def test_not_enough_credits_leaves_nothing_behind(
    crm: TestClient, model: Model, db: Session, queue: FakeQueue, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(svc.credits, "price", lambda _db, _action: 10**9)
    refused = deposit(crm, ("devis.xlsx", excel()))
    assert refused.status_code == 402, refused.text
    assert db.scalars(select(QuoteImport)).all() == [] and db.scalars(select(File)).all() == []
