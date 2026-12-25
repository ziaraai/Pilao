"""The quotes of the CRM (module CRM, lot 1): one register with the consultations' quotes."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, Job, Quote
from tests.api.crm_helpers import (
    BILLING,
    Factory,
    accepted_quote,
    crm_company,
    downloaded_crm,
    new_client,
    paris_today,
)
from tests.api.test_bids import new_bid
from tests.api.test_exports import FakeConverter
from tests.api.test_quotes import FORFAIT
from tests.conftest import FakeQueue, MemoryStorage, Outbox
from tests.exports.test_quote_docx import text_of

TITLE = "Nettoyage des parties communes"
HOURS = {"label": "Entretien hebdomadaire", "unit": "heure", "quantity": "10", "price_cents": 3000}


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


def lump(price_cents: int, label: str = "Remise en état", **more: Any) -> dict[str, Any]:
    return {"label": label, "unit": "forfait", "quantity": "1", "price_cents": price_cents, **more}


def new_quote(c: TestClient, client: str, *lines: dict[str, Any], **fields: Any) -> dict[str, Any]:
    body = {"client_id": client, "title": TITLE, "lines": list(lines) or [HOURS], **fields}
    res = c.post("/crm/quotes", json=body)
    assert res.status_code == 201, res.text
    return dict(res.json())


def stage(c: TestClient, quote: str, name: str, reason: str | None = None) -> Any:
    return c.put(f"/crm/quotes/{quote}/stage", json={"stage": name, "lost_reason": reason})


def consultation_quote(
    c: TestClient, queue: FakeQueue, converter: FakeConverter, buyer: str
) -> str:
    bid = new_bid(c, kind="consultation", title="Fin de chantier", buyer_name=buyer)
    assert c.post(f"/bids/{bid}/quote", json={"added_lines": [FORFAIT]}).status_code == 202
    queue.drain_quotes(converter)
    return bid


def test_a_lump_sum_quote_from_the_crm(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
    storage: MemoryStorage,
) -> None:
    c = crm_company(make_client, outbox, db, modules=("crm",))  # the CRM alone is enough
    res = c.put("/profile/rates", json={"hourly_rate_cents": 3000, "labour_cost_cents": 2200})
    assert res.status_code == 200, res.text
    client = new_client(c, "Résidence Les Tilleuls")
    c.post(
        f"/crm/clients/{client}/contacts",
        json={"name": "Mme Exemple", "email": "syndic@tilleuls.example"},
    )
    quote = new_quote(c, client)
    year = paris_today().year
    assert quote["number"] == f"D-{year}-0001" and quote["status"] == "drafting"
    queue.drain_quotes(converter)
    q = c.get(f"/crm/quotes/{quote['id']}").json()
    assert (q["status"], q["stage"], q["total_ht_cents"], q["margin_bp"]) == (
        "ready",
        "draft",
        30000,
        2667,
    )
    assert q["issued_on"] == paris_today().isoformat()
    assert q["valid_until"] == (paris_today() + timedelta(days=30)).isoformat()
    assert (q["client_name"], q["title"], q["bid_id"], q["costs_missing"]) == (
        "Résidence Les Tilleuls",
        TITLE,
        None,
        False,
    )
    text = text_of(downloaded_crm(c, storage, q["id"], "docx"))
    assert "Résidence Les Tilleuls" in text and TITLE in text
    assert "À l'attention de Mme Exemple" in text and "syndic@tilleuls.example" in text
    assert "Entretien hebdomadaire" in text


def test_crm_and_consultation_quotes_share_one_numbering(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    year = paris_today().year
    bid = consultation_quote(c, queue, converter, "Résidence Les Tilleuls")
    assert c.get(f"/bids/{bid}/quote").json()["quote"]["number"] == f"D-{year}-0001"
    client = new_client(c, "Boulangerie Hélène")
    assert new_quote(c, client)["number"] == f"D-{year}-0002"
    assert new_quote(c, client, number=f"EG-{year}-118")["number"] == f"EG-{year}-118"
    assert new_quote(c, client)["number"] == f"EG-{year}-119"


def test_a_number_taken_by_a_crm_quote_names_its_title(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    bid = consultation_quote(c, queue, converter, "Résidence Les Tilleuls")
    crm = new_quote(c, new_client(c, "Boulangerie Hélène"))
    res = c.put(f"/bids/{bid}/quote", json={"number": crm["number"]})
    assert res.status_code == 409 and res.json()["error"]["code"] == "number_taken"
    assert TITLE in res.json()["error"]["message"]
    # and the other way round: the dossier's number cited by its title
    queue.drain_quotes(converter)
    dossier_number = c.get(f"/bids/{bid}/quote").json()["quote"]["number"]
    res = c.put(
        f"/crm/quotes/{crm['id']}",
        json={
            "client_id": crm["client_id"],
            "title": TITLE,
            "lines": [HOURS],
            "number": dossier_number,
        },
    )
    assert res.status_code == 409 and "Fin de chantier" in res.json()["error"]["message"]


def test_the_margin_waits_for_every_cost(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/profile/rates", json={"hourly_rate_cents": 3000, "labour_cost_cents": 2200})
    client = new_client(c, "Résidence Les Tilleuls")
    quote = new_quote(c, client, HOURS, lump(50000))
    assert (quote["margin_bp"], quote["costs_missing"]) == (None, True)
    queue.drain_quotes(converter)
    res = c.put(
        f"/crm/quotes/{quote['id']}",
        json={"client_id": client, "title": TITLE, "lines": [HOURS, lump(50000, cost_cents=40000)]},
    )
    assert res.status_code == 200, res.text
    # (30000 + 50000 - 22000 - 40000) / 80000
    assert (res.json()["margin_bp"], res.json()["costs_missing"]) == (2250, False)
    assert res.json()["added_lines"][1]["cost_cents"] == 40000
    queue.drain_quotes(converter)
    # an option is out of the margin, whatever its cost
    res = c.put(
        f"/crm/quotes/{quote['id']}",
        json={
            "client_id": client,
            "title": TITLE,
            "lines": [HOURS, lump(50000, cost_cents=40000), lump(9000, "Vitres", option=True)],
        },
    )
    assert (res.json()["margin_bp"], res.json()["costs_missing"]) == (2250, False)


def test_the_stages_of_a_quote(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    quote = new_quote(c, new_client(c, "Résidence Les Tilleuls"))["id"]
    res = stage(c, quote, "sent")
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_ready"
    queue.drain_quotes(converter)
    res = stage(c, quote, "sent")
    assert res.status_code == 200 and res.json()["stage"] == "sent"
    assert res.json()["sent_at"] is not None and res.json()["decided_at"] is None
    assert stage(c, quote, "lost").status_code == 422
    assert stage(c, quote, "lost", "unknown").status_code == 422
    res = stage(c, quote, "lost", "price")
    assert res.status_code == 200 and res.json()["decided_at"] is not None
    assert res.json()["lost_reason"] == "price"
    res = stage(c, quote, "draft")
    assert (res.json()["sent_at"], res.json()["decided_at"], res.json()["lost_reason"]) == (
        None,
        None,
        None,
    )
    res = stage(c, quote, "accepted")
    assert res.json()["decided_at"] is not None and res.json()["lost_reason"] is None


def test_follow_up_and_expired_flags(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    quote = new_quote(c, new_client(c, "Résidence Les Tilleuls"))["id"]
    queue.drain_quotes(converter)
    assert stage(c, quote, "sent").json()["flags"] == []
    row = db.get_one(Quote, uuid.UUID(quote))
    row.sent_at = datetime.now(UTC) - timedelta(days=8)
    db.commit()
    assert c.get(f"/crm/quotes/{quote}").json()["flags"] == ["follow_up"]
    row.issued_on = paris_today() - timedelta(days=40)  # valid 30 days: passed
    db.commit()
    assert c.get(f"/crm/quotes/{quote}").json()["flags"] == ["expired"]


def test_the_figures_of_the_list(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    first = new_client(c, "Résidence Les Tilleuls")
    other = new_client(c, "Boulangerie Hélène")
    ids = [
        new_quote(c, first, lump(10000))["id"],
        new_quote(c, first, lump(20000))["id"],
        new_quote(c, other, lump(15000))["id"],
        new_quote(c, other, lump(5000))["id"],
    ]
    queue.drain_quotes(converter)
    for quote, (name, reason) in zip(
        ids, [("accepted", None), ("accepted", None), ("lost", "competitor"), ("sent", None)]
    ):
        assert stage(c, quote, "sent").status_code == 200
        assert stage(c, quote, name, reason).status_code == 200
    out = c.get("/crm/quotes").json()
    assert out["stats"] == {
        "pending_count": 1,
        "pending_ht_cents": 5000,
        "accepted_year_ht_cents": 30000,
        "success_rate_bp": 6667,
        "average_margin_bp": None,  # no cost given
    }
    assert [i["id"] for i in out["items"]] == list(reversed(ids))  # newest first
    accepted = c.get("/crm/quotes", params={"stage": "accepted"}).json()["items"]
    assert sorted(i["total_ht_cents"] for i in accepted) == [10000, 20000]
    mine = c.get("/crm/quotes", params={"client_id": other}).json()["items"]
    assert [i["client_name"] for i in mine] == ["Boulangerie Hélène"] * 2


def test_a_consultation_quote_is_listed_with_its_client(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    bid = consultation_quote(c, queue, converter, "Résidence Les Tilleuls")
    items = c.get("/crm/quotes").json()["items"]
    assert [(i["client_name"], i["bid_id"], i["title"]) for i in items] == [
        ("Résidence Les Tilleuls", bid, "Fin de chantier")
    ]
    clients = c.get("/crm/clients").json()
    assert [(k["name"], k["kind"], k["open_quotes"]) for k in clients] == [
        ("Résidence Les Tilleuls", "company", 1)
    ]
    assert items[0]["client_id"] == clients[0]["id"]
    # the same buyer, written otherwise: the same client
    consultation_quote(c, queue, converter, "residence les tilleuls")
    assert len(c.get("/crm/clients").json()) == 1
    assert {i["client_id"] for i in c.get("/crm/quotes").json()["items"]} == {clients[0]["id"]}


def test_an_old_consultation_quote_shows_its_amount(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    consultation_quote(c, queue, converter, "Résidence Les Tilleuls")
    item = c.get("/crm/quotes").json()["items"][0]
    row = db.get_one(Quote, uuid.UUID(item["id"]))
    assert row.total_ht_cents == 120000
    row.total_ht_cents, row.issued_on = None, None  # made before the CRM
    db.commit()
    assert c.get("/crm/quotes").json()["items"][0]["total_ht_cents"] == 120000
    assert stage(c, item["id"], "sent").status_code == 200
    assert c.get("/crm/quotes").json()["stats"]["pending_ht_cents"] == 120000


def test_a_dossier_quote_is_changed_in_its_dossier(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    consultation_quote(c, queue, converter, "Résidence Les Tilleuls")
    item = c.get("/crm/quotes").json()["items"][0]
    res = c.put(
        f"/crm/quotes/{item['id']}",
        json={"client_id": item["client_id"], "title": TITLE, "lines": [HOURS]},
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "in_dossier"
    assert res.json()["error"]["message"] == "Ce devis se modifie dans son dossier."
    assert stage(c, item["id"], "sent").status_code == 200


def test_quotes_stay_in_their_company(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Résidence Les Tilleuls")
    quote = new_quote(c, client)["id"]
    queue.drain_quotes(converter)
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get(f"/crm/quotes/{quote}").status_code == 404
    assert c2.get("/crm/quotes").json()["items"] == []
    assert stage(c2, quote, "sent").status_code == 404
    assert c2.post(f"/crm/quotes/{quote}/download", json={"format": "docx"}).status_code == 404
    res = c2.post("/crm/quotes", json={"client_id": client, "title": TITLE, "lines": [HOURS]})
    assert res.status_code == 404
    mine = new_client(c2, "Boulangerie Hélène")
    assert new_quote(c2, mine)["number"].endswith("-0001")  # its own numbering


def test_an_archived_client_gets_no_new_quote(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Résidence Les Tilleuls")
    assert c.delete(f"/crm/clients/{client}").status_code == 204
    res = c.post("/crm/quotes", json={"client_id": client, "title": TITLE, "lines": [HOURS]})
    assert res.status_code == 409 and res.json()["error"] == {
        "code": "client_archived",
        "message": "Ce client est archivé.",
    }


def test_a_site_of_another_client_is_refused(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    first = new_client(c, "Résidence Les Tilleuls")
    site = c.post(f"/crm/clients/{first}/sites", json={"name": "Bâtiment A"}).json()["id"]
    other = new_client(c, "Boulangerie Hélène")
    res = c.post(
        "/crm/quotes",
        json={"client_id": other, "site_id": site, "title": TITLE, "lines": [HOURS]},
    )
    assert res.status_code == 422
    assert new_quote(c, first, site_id=site)["site_id"] == site


def test_a_quote_needs_one_line(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Résidence Les Tilleuls")
    res = c.post("/crm/quotes", json={"client_id": client, "title": TITLE, "lines": []})
    assert res.status_code == 422
    res = c.post("/crm/quotes", json={"client_id": client, "title": " ", "lines": [HOURS]})
    assert res.status_code == 422


def test_a_service_of_the_price_list_keeps_its_cost(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db, modules=("crm",))
    services = [
        {"name": "Vitrerie", "unit": "m²", "price_cents": 300, "cost_cents": 180},
        {"name": "Remise en état", "unit": "forfait", "price_cents": 50000},
    ]
    res = c.put("/profile/services", json={"services": services})
    assert res.status_code == 200, res.text
    got = {s["name"]: s["cost_cents"] for s in c.get("/profile/services").json()}
    assert got == {"Vitrerie": 180, "Remise en état": None}
    bad = [{"name": "Vitrerie", "unit": "m²", "price_cents": 300, "cost_cents": -1}]
    assert c.put("/profile/services", json={"services": bad}).status_code == 422


def test_a_kept_line_brings_its_cost_to_the_price_list(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db, modules=("crm",))
    client = new_client(c, "Syndic Bellevue")
    services = [{"name": "Vitrerie", "unit": "m²", "price_cents": 300, "cost_cents": 180}]
    assert c.put("/profile/services", json={"services": services}).status_code == 200
    new_quote(
        c,
        client,
        lump(50000, cost_cents=32000, keep=True),
        {"label": "Vitrerie", "unit": "m²", "quantity": "40", "price_cents": 350, "keep": True},
    )
    got = {
        s["name"]: (s["price_cents"], s["cost_cents"]) for s in c.get("/profile/services").json()
    }
    # a new service takes the line's cost; a known one keeps its cost when the line gives none
    assert got == {"Vitrerie": (350, 180), "Remise en état": (50000, 32000)}
    new_quote(c, client, lump(52000, cost_cents=34000, keep=True))
    got = {s["name"]: s["cost_cents"] for s in c.get("/profile/services").json()}
    assert got["Remise en état"] == 34000


def test_a_quote_is_copied_for_another_client(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    q = accepted_quote(c, queue, converter, new_client(c, "Résidence Les Tilleuls"))
    original = c.get(f"/crm/quotes/{q}").json()
    other = new_client(c, "Clinique du Parc")
    res = c.post(f"/crm/quotes/{q}/copy", json={"client_id": other})
    assert res.status_code == 201, res.text
    copy = res.json()
    assert (copy["stage"], copy["client_id"], copy["status"]) == ("draft", other, "drafting")
    assert copy["number"] != original["number"] and copy["id"] != q
    assert (copy["title"], copy["total_ht_cents"]) == (
        original["title"],
        original["total_ht_cents"],
    )
    queue.drain_quotes(converter)
    assert c.get(f"/crm/quotes/{copy['id']}").json()["status"] == "ready"
    same = c.post(f"/crm/quotes/{q}/copy", json={}).json()
    assert same["client_id"] == original["client_id"]
    assert c.get(f"/crm/quotes/{q}").json()["stage"] == "accepted"  # the original is untouched


def test_what_cannot_be_copied(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    consultation_quote(c, queue, converter, "Entreprise générale Exemple")
    dossier = next(i for i in c.get("/crm/quotes").json()["items"] if i["bid_id"])
    res = c.post(f"/crm/quotes/{dossier['id']}/copy", json={})
    assert res.status_code == 409 and res.json()["error"]["code"] == "in_dossier"
    client = new_client(c, "Résidence Les Tilleuls")
    q = new_quote(c, client)["id"]
    assert c.delete(f"/crm/clients/{client}").status_code == 204
    res = c.post(f"/crm/quotes/{q}/copy", json={})
    assert res.status_code == 409 and res.json()["error"]["code"] == "client_archived"
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.post(f"/crm/quotes/{q}/copy", json={}).status_code == 404
    other = crm_company(make_client, outbox, db, modules=("veille", "reponse"), n=3)
    assert other.post(f"/crm/quotes/{q}/copy", json={}).status_code == 403


def test_the_average_margin_is_weighted(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Résidence Les Tilleuls")
    big = new_quote(c, client, lump(100_000, cost_cents=50_000))["id"]  # 1 000 € at 50 %
    small = new_quote(c, client, lump(10_000, cost_cents=9_000))["id"]  # 100 € at 10 %
    queue.drain_quotes(converter)
    for quote in (big, small):
        assert stage(c, quote, "sent").status_code == 200
        assert stage(c, quote, "accepted").status_code == 200
    assert c.get("/crm/quotes").json()["stats"]["average_margin_bp"] == 4636  # not 3000


def test_a_quote_to_a_person_names_the_mediator(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
    storage: MemoryStorage,
) -> None:
    c = crm_company(make_client, outbox, db)
    person = new_client(c, "Mme Hélène Martin", kind="individual")
    first = new_quote(c, person)["id"]
    queue.drain_quotes(converter)
    text = text_of(downloaded_crm(c, storage, first, "docx"))
    assert "Médiateur de la consommation : [À COMPLÉTER : médiateur de la consommation]" in text
    res = c.put("/crm/billing-settings", json={**BILLING, "mediator": "CM2C, 75017 Paris"})
    assert res.status_code == 200, res.text
    second = new_quote(c, person)["id"]
    company = new_quote(c, new_client(c, "Résidence Les Tilleuls"))["id"]
    queue.drain_quotes(converter)
    text = text_of(downloaded_crm(c, storage, second, "docx"))
    assert "Médiateur de la consommation : CM2C, 75017 Paris" in text
    assert "Médiateur" not in text_of(downloaded_crm(c, storage, company, "docx"))


def test_a_draft_quote_is_deleted_with_its_files(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
    storage: MemoryStorage,
) -> None:
    c = crm_company(make_client, outbox, db)
    quote = new_quote(c, new_client(c, "Martin"))["id"]
    queue.drain_quotes(converter)
    assert len(storage.objects) == 3  # the Word, the PDF, the ZIP
    assert c.delete(f"/crm/quotes/{quote}").status_code == 204
    assert c.get(f"/crm/quotes/{quote}").status_code == 404
    assert storage.objects == {}
    log = db.scalars(select(AuditLog).where(AuditLog.entity == "quote")).all()
    assert "delete" in [entry.action for entry in log]


def test_the_screen_waits_for_the_files(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Martin")
    quote = new_quote(c, client)["id"]
    body = {"client_id": client, "title": TITLE, "lines": [HOURS]}
    assert c.put(f"/crm/quotes/{quote}", json=body).json()["error"]["code"] == "busy"


def test_a_quote_deleted_while_its_files_are_made(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
    storage: MemoryStorage,
) -> None:
    c = crm_company(make_client, outbox, db)
    quote = new_quote(c, new_client(c, "Martin"))["id"]

    class Slow(FakeConverter):
        def convert(self, docx: bytes) -> bytes:
            assert c.delete(f"/crm/quotes/{quote}").status_code == 204  # meanwhile
            return super().convert(docx)

    queue.drain_quotes(Slow())
    assert storage.objects == {}  # nothing left behind
    later = new_quote(c, new_client(c, "Dupont"))["id"]
    assert c.delete(f"/crm/quotes/{later}").status_code == 204
    queue.drain_quotes(converter)  # its work finds nothing to do
    assert db.scalars(select(Job.status).where(Job.status.in_(("pending", "running")))).all() == []


def test_a_quote_that_counts_is_never_deleted(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    quote = accepted_quote(c, queue, converter, new_client(c, "Martin"))
    res = c.delete(f"/crm/quotes/{quote}")
    assert res.status_code == 409 and res.json()["error"]["code"] == "quote_not_draft"
    assert c.post(f"/crm/quotes/{quote}/project").status_code in (200, 201)
    stage(c, quote, "draft")  # back to a draft, but its project stays
    res = c.delete(f"/crm/quotes/{quote}")
    assert res.status_code == 409 and res.json()["error"]["code"] == "quote_used"
    bid = consultation_quote(c, queue, converter, "Mairie")
    in_dossier = c.get(f"/bids/{bid}/quote").json()["quote"]["id"]
    res = c.delete(f"/crm/quotes/{in_dossier}")
    assert res.status_code == 409 and res.json()["error"]["code"] == "in_dossier"
    other = crm_company(make_client, outbox, db, 2)
    assert other.delete(f"/crm/quotes/{quote}").status_code == 404
