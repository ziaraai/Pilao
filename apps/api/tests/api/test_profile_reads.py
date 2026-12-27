"""A photo or a file read to fill a line of the profile (US-1.9, ADR-101)."""

import io
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from docx import Document
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai import llm
from app.core.config import get_settings
from app.db.models import (
    AiCall,
    CrmProduct,
    File,
    ProfileRead,
)
from app.domain import quick_read as qr
from app.services import profile_reads as svc
from app.services.stale_works import sweep_stale_works
from tests.api.crm_helpers import Factory, crm_company
from tests.api.helpers import signed_in_client
from tests.conftest import FakeQueue, MemoryStorage, Outbox

SHEET = [
    "Fiche de données de sécurité",
    "Sani Plus, détergent désinfectant   Réf. 420103",
    "Hydrachim, 35370 Le Pertre",
    "Utilisation : sanitaires - Norme EN 14476",
    "Date de révision : 12/03/2025",
]
PRODUCT = {
    "kind": "product",
    "name": "Sani Plus, détergent désinfectant",
    "brand": "Hydrachim",
    "model": "420103",
    "usage": "sanitaires",
    "standard": "EN 14476",
    "sheet_date": "2025-03-12",
}
MACHINE = {
    "kind": "equipment",
    "name": "Autolaveuse",
    "category": "autolaveuse",
    "brand": "Nilfisk",
    "model": "SC351",
    "noise_db": "66 dB(A)",
}
CV = ["Ana SILVA", "Née le 04/05/1985", "Responsable de secteur", "2012 : chef d'équipe", "SST"]
PERSON = {
    "kind": "person",
    "name": "Ana Silva",
    "job_title": "Responsable de secteur",
    "first_year": 2012,
    "diplomas": ["SST"],
}


def word(lines: list[str]) -> bytes:
    doc, out = Document(), io.BytesIO()
    for line in lines:
        doc.add_paragraph(line)
    doc.save(out)
    return out.getvalue()


def photo(color: str = "white") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (900, 600), color).save(out, "JPEG")
    return out.getvalue()


class Model:
    def __init__(self) -> None:
        self.reply: dict[str, Any] = PRODUCT
        self.sent: list[Any] = []
        self.fail = False

    def __call__(
        self, model: str, messages: list[dict[str, Any]], max_tokens: int | None = None
    ) -> tuple[str, int, int, float]:
        self.sent.append(messages[-1]["content"])
        if self.fail:
            raise llm.LlmProviderError("down")
        return json.dumps(self.reply), 900, 100, 0.001


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Model:
    monkeypatch.setattr(get_settings(), "llm_model_vision", "test/vision")
    fake = Model()
    monkeypatch.setattr(llm, "_call_provider", fake)
    return fake


@pytest.fixture
def me(make_client: Factory, outbox: Outbox) -> TestClient:
    return signed_in_client(make_client, outbox, 1)


def deposit(c: TestClient, kind: str, *files: tuple[str, bytes]) -> Any:
    return c.post("/profile/reads", data={"kind": kind}, files=[("files", f) for f in files])


def read(c: TestClient, queue: FakeQueue, kind: str, *files: tuple[str, bytes]) -> dict[str, Any]:
    res = deposit(c, kind, *files)
    assert res.status_code == 201, res.text
    queue.drain_profile_reads()
    return dict(c.get(f"/profile/reads/{res.json()['id']}").json())


def notes(out: dict[str, Any]) -> dict[str, str]:
    return {n["on"]: n["text"] for n in out["notes"]}


def save(c: TestClient, out: dict[str, Any], into: str | None = None, **line: Any) -> Any:
    values = {k: v for k, v in out["values"].items()} | line
    return c.post(f"/profile/reads/{out['id']}/save", json={"line": values, "into": into})


# ---------- reading ------------------------------------------------------------------------------


def test_a_safety_sheet_becomes_a_product_with_its_sheet(
    me: TestClient, model: Model, queue: FakeQueue, db: Session
) -> None:
    res = deposit(me, "product", ("fds.docx", word(SHEET)))
    assert (res.status_code, res.json()["status"]) == (201, "reading")
    queue.drain_profile_reads()
    out = me.get(f"/profile/reads/{res.json()['id']}").json()
    assert (out["status"], out["photo"], out["filename"]) == ("ready", False, "fds.docx")
    assert out["values"] == {
        "name": "Sani Plus, détergent désinfectant",
        "brand": "Hydrachim",
        "model": "420103",
        "usage": "sanitaires",
        "standard": "EN 14476",
        "sheet_date": "2025-03-12",
        "sheet_file_id": out["file_id"],
    }
    assert out["notes"] == [] and out["same"] is None
    assert "la fiche ou l'étiquette d'un produit" in str(model.sent[0])
    assert db.scalar(select(AiCall.task)) == "profile_read"

    saved = save(me, out)
    assert saved.status_code == 201, saved.text
    [product] = me.get("/profile/products").json()
    assert (product["name"], product["sheet_file_id"]) == (out["values"]["name"], out["file_id"])
    assert me.get("/profile/reads").json() == []  # nothing left to check
    assert me.get(f"/files/{out['file_id']}").status_code == 200


def test_the_photo_of_a_plate_is_read_then_thrown_away(
    me: TestClient, model: Model, queue: FakeQueue, storage: MemoryStorage, db: Session
) -> None:
    model.reply = MACHINE
    out = read(me, queue, "equipment", ("plaque.jpg", photo()))
    assert out["photo"] is True and out["values"]["noise_db"] == 66
    assert "spec_file_id" not in out["values"]
    assert notes(out) == {"file": qr.CHECK_PHOTO}
    assert save(me, out, quantity=2).status_code == 201
    [machine] = me.get("/profile/equipment").json()
    assert (machine["model"], machine["quantity"], machine["spec_file_id"]) == ("SC351", 2, None)
    assert db.scalar(select(File.id)) is None and not storage.objects


def test_a_cv_keeps_its_file_and_asks_for_the_agreement(
    me: TestClient, model: Model, queue: FakeQueue
) -> None:
    model.reply = PERSON
    out = read(me, queue, "person", ("cv.docx", word(CV)))
    assert out["values"]["years_total"] == datetime.now(UTC).year - 2012
    assert out["values"]["cv_file_id"] == out["file_id"]
    assert notes(out)["cv_file_id"] == qr.PRIVATE
    assert "role" not in out["values"] and "agreed" not in out["values"]
    assert save(me, out).status_code == 422  # their role is the company's to say
    assert save(me, out, role="deputy").status_code == 201
    [person] = me.get("/profile/people").json()
    assert (person["name"], person["agreed"]) == ("Ana Silva", False)
    assert person["cv_file_id"] == out["file_id"]


def test_the_photos_of_a_cv_are_one_document(
    me: TestClient, model: Model, queue: FakeQueue
) -> None:
    model.reply = PERSON
    out = read(me, queue, "person", ("1.jpg", photo()), ("2.jpg", photo("grey")))
    assert out["photo"] is True and out["filename"].endswith(".pdf")
    assert sum(p["type"] == "image_url" for p in model.sent[0]) == 2
    res = deposit(me, "person", ("cv.docx", word(CV)), ("2.jpg", photo()))
    assert (res.status_code, res.json()["error"]["code"]) == (422, "only_photos")


def test_a_kept_file_can_be_left_out(
    me: TestClient, model: Model, queue: FakeQueue, db: Session
) -> None:
    out = read(me, queue, "product", ("fds.docx", word(SHEET)))
    assert save(me, out, sheet_file_id=None).status_code == 201
    [product] = me.get("/profile/products").json()
    assert product["sheet_file_id"] is None
    assert db.scalar(select(File.id)) is None


def test_the_technical_sheet_of_a_machine_goes_with_it(
    me: TestClient, model: Model, queue: FakeQueue
) -> None:
    model.reply = MACHINE
    out = read(me, queue, "equipment", ("sc351.docx", word(["Autolaveuse Nilfisk SC351 66 dB(A)"])))
    assert out["values"]["spec_file_id"] == out["file_id"]
    form = {k: v for k, v in out["values"].items() if k != "spec_file_id"}  # no such field there
    res = me.post(f"/profile/reads/{out['id']}/save", json={"line": form, "into": None})
    assert res.status_code == 201
    assert me.get("/profile/equipment").json()[0]["spec_file_id"] == out["file_id"]


# ---------- a line that is already there -----------------------------------------------------------


def test_a_product_already_there_is_completed(
    me: TestClient, model: Model, queue: FakeQueue
) -> None:
    line = me.post("/profile/products", json={"name": "sani plus", "model": "420 103"}).json()
    out = read(me, queue, "product", ("fds.docx", word(SHEET)))
    same = out["same"]
    assert (same["id"], same["name"], same["in_stock"]) == (line["id"], "sani plus", False)
    assert same["values"]["name"] == "sani plus" and same["values"]["brand"] == "Hydrachim"
    assert same["values"]["sheet_file_id"] == out["file_id"]
    res = me.post(
        f"/profile/reads/{out['id']}/save", json={"line": same["values"], "into": line["id"]}
    )
    assert res.status_code == 201, res.text
    [product] = me.get("/profile/products").json()
    assert (product["id"], product["brand"]) == (line["id"], "Hydrachim")
    assert product["sheet_date"] == "2025-03-12"


def test_what_the_file_says_otherwise_is_told_not_written(
    me: TestClient, model: Model, queue: FakeQueue
) -> None:
    me.post("/profile/equipment", json={"name": "Autolaveuse", "model": "SC351", "noise_db": 70})
    model.reply = MACHINE
    out = read(me, queue, "equipment", ("plaque.jpg", photo()))
    assert out["same"]["values"]["noise_db"] == 70
    told = {n["on"]: n["text"] for n in out["same"]["notes"]}
    assert told["noise_db"] == "Le fichier dit : 66."


def test_a_line_that_comes_from_the_stock_is_completed_in_the_stock(
    make_client: Factory, outbox: Outbox, db: Session, model: Model, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    article = c.post("/crm/products", json={"name": "Sani Plus 5 L", "unit": "bidon"}).json()
    c.post("/profile/crm-proposals/accept", json={"sources": [f"product:{article['id']}"]})
    [line] = c.get("/profile/products").json()
    model.reply = PRODUCT | {"name": "Sani Plus 5 L"}
    out = read(c, queue, "product", ("fds.docx", word([*SHEET, "Sani Plus 5 L"])))
    assert (out["same"]["id"], out["same"]["in_stock"]) == (line["id"], True)
    res = c.post(
        f"/profile/reads/{out['id']}/save",
        json={"line": out["same"]["values"], "into": line["id"]},
    )
    assert res.status_code == 201, res.text
    stock = db.scalars(select(CrmProduct)).one()
    db.refresh(stock)
    assert (stock.brand, str(stock.sheet_file_id)) == ("Hydrachim", out["file_id"])
    [line] = c.get("/profile/products").json()
    assert (line["brand"], line["origin"], line["sheet_file_id"]) == (
        "Hydrachim",
        "stock",
        out["file_id"],
    )


def test_a_line_of_another_company_is_never_reached(
    me: TestClient, make_client: Factory, outbox: Outbox, model: Model, queue: FakeQueue
) -> None:
    other = signed_in_client(make_client, outbox, 2)
    theirs = other.post("/profile/products", json={"name": "Sani Plus", "model": "420103"}).json()
    out = read(me, queue, "product", ("fds.docx", word(SHEET)))
    assert out["same"] is None
    assert save(me, out, into=theirs["id"]).status_code == 404
    assert other.get(f"/profile/reads/{out['id']}").status_code == 404
    assert other.get("/profile/reads").json() == []
    assert other.post(f"/profile/reads/{out['id']}/save", json={"line": {}}).status_code == 404
    assert other.delete(f"/profile/reads/{out['id']}").status_code == 404


# ---------- when it does not go well ----------------------------------------------------------------


def test_a_reading_that_fails_can_be_done_again(
    me: TestClient, model: Model, queue: FakeQueue
) -> None:
    model.fail = True
    out = read(me, queue, "product", ("fds.docx", word(SHEET)))
    assert (out["status"], out["error"]) == ("error", svc.PROVIDER_DOWN)
    assert save(me, out, name="X").json()["error"]["code"] == "not_ready"
    model.fail = False
    assert me.post(f"/profile/reads/{out['id']}/read").json()["status"] == "reading"
    queue.drain_profile_reads()
    assert me.get(f"/profile/reads/{out['id']}").json()["status"] == "ready"


def test_an_empty_file_is_said_without_asking_the_model(
    me: TestClient, model: Model, queue: FakeQueue
) -> None:
    out = read(me, queue, "product", ("vide.docx", word([])))
    assert (out["status"], out["error"]) == ("error", svc.NO_TEXT)
    assert model.sent == []


def test_an_excel_is_refused(me: TestClient) -> None:
    from tests.api.test_quote_imports import excel

    assert deposit(me, "product", ("liste.xlsx", excel())).status_code == 415
    assert deposit(me, "camion", ("fds.docx", word(SHEET))).status_code == 422


def test_the_queue_is_down(me: TestClient, queue: FakeQueue) -> None:
    queue.down = True
    out = deposit(me, "product", ("fds.docx", word(SHEET))).json()
    assert (out["status"], out["error"]) == ("error", svc.QUEUE_DOWN)


def test_leaving_a_reading_takes_its_file_unless_a_line_holds_it(
    me: TestClient, model: Model, queue: FakeQueue, db: Session
) -> None:
    out = read(me, queue, "product", ("fds.docx", word(SHEET)))
    assert me.delete(f"/profile/reads/{out['id']}").status_code == 204
    assert db.scalar(select(File.id)) is None
    held = read(me, queue, "product", ("fds.docx", word(SHEET)))
    me.post("/profile/products", json=held["values"])  # saved by another form
    assert me.delete(f"/profile/reads/{held['id']}").status_code == 204
    assert db.scalar(select(ProfileRead.id)) is None
    assert str(db.scalar(select(File.id))) == held["file_id"]


def test_what_nobody_saved_goes_after_a_week(
    me: TestClient, model: Model, queue: FakeQueue, storage: MemoryStorage, db: Session
) -> None:
    read(me, queue, "product", ("fds.docx", word(SHEET)))
    assert svc.purge(db, storage) == 0
    assert svc.purge(db, storage, datetime.now(UTC) + timedelta(days=8)) == 1
    assert db.scalar(select(ProfileRead.id)) is None and not storage.objects


def test_a_reading_left_for_dead_is_closed(me: TestClient, queue: FakeQueue, db: Session) -> None:
    out = deposit(me, "product", ("fds.docx", word(SHEET))).json()
    old = datetime.now(UTC) - timedelta(hours=1)
    db.execute(update(ProfileRead).values(updated_at=old))
    db.commit()
    assert sweep_stale_works(db, queue) == 1
    after = me.get(f"/profile/reads/{out['id']}").json()
    assert (after["status"], after["error"]) == ("error", svc.INTERRUPTED)


def test_an_account_and_a_module_are_needed(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    assert make_client().get("/profile/reads").status_code == 401
    only_notices = crm_company(make_client, outbox, db, modules=["veille"])
    assert only_notices.get("/profile/reads").status_code == 403
