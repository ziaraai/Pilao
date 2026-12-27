"""What a buyer asks again and again, given once in the profile (US-1.8, ADR-099)."""

import uuid
from collections.abc import Callable
from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ComplianceDocument, File, Organization
from tests.api.helpers import signed_in_client
from tests.api.test_price_right import colleague_of
from tests.conftest import MemoryStorage, Outbox
from tests.documents_helpers import make_pdf

Factory = Callable[[], TestClient]
PERSON = {
    "role": "site_manager",
    "name": "Claire Morel",
    "job_title": "Responsable d'exploitation",
    "years_total": 14,
    "years_company": 9,
    "diplomas": "BTS Métiers des services à l'environnement",
    "worksites": "Clinique des Tilleuls (2025)\nLycée Pasteur (2024)",
}
MACHINE = {
    "name": "Autolaveuse",
    "category": "autolaveuse",
    "quantity": 2,
    "brand": "Nilfisk",
    "model": "SC351",
    "noise_db": 68,
    "last_check_on": "2026-09-03",
    "ownership": "owned",
}


def uploaded(c: TestClient, name: str = "CV.pdf") -> str:
    res = c.post("/files", files={"file": (name, make_pdf([[name]]), "application/pdf")})
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def test_the_people_who_lead_the_work(make_client: Factory, outbox: Outbox) -> None:
    c = signed_in_client(make_client, outbox)
    made = c.post("/profile/people", json=PERSON)
    assert made.status_code == 201, made.text
    person = made.json()
    assert person["agreed"] is False  # named to a buyer only when the person said yes
    assert {k: person[k] for k in PERSON} == PERSON
    path = f"/profile/people/{person['id']}"
    changed = c.put(path, json={"role": "deputy", "name": "Claire Morel", "agreed": True}).json()
    assert (changed["role"], changed["agreed"], changed["years_total"]) == ("deputy", True, 14)
    assert c.post("/profile/people", json={**PERSON, "role": "boss"}).status_code == 422
    assert c.post("/profile/people", json={**PERSON, "years_total": 90}).status_code == 422
    other = signed_in_client(make_client, outbox, 2)
    assert other.get("/profile/people").json() == [] and other.get(path).status_code == 404


def test_a_cv_leaves_with_its_person(
    make_client: Factory, outbox: Outbox, db: Session, storage: MemoryStorage
) -> None:
    c = signed_in_client(make_client, outbox)
    first, second = uploaded(c, "CV 1.pdf"), uploaded(c, "CV 2.pdf")
    person = c.post("/profile/people", json={**PERSON, "cv_file_id": first}).json()
    path = f"/profile/people/{person['id']}"
    assert c.put(path, json={**PERSON, "cv_file_id": second}).json()["cv_file_id"] == second
    assert db.get(File, uuid.UUID(first)) is None  # the CV it had is not kept
    assert c.delete(path).status_code == 204
    assert db.scalars(select(File)).all() == [] and storage.objects == {}
    # a file of another company is never taken
    theirs = uploaded(signed_in_client(make_client, outbox, 2))
    assert c.post("/profile/people", json={**PERSON, "cv_file_id": theirs}).status_code == 422


def test_machines_and_products_with_what_a_buyer_asks(make_client: Factory, outbox: Outbox) -> None:
    c = signed_in_client(make_client, outbox)
    machine = c.post("/profile/equipment", json=MACHINE).json()
    assert {k: machine[k] for k in MACHINE} == MACHINE and machine["origin"] is None
    bad = {**MACHINE, "ownership": "borrowed"}
    assert c.post("/profile/equipment", json=bad).status_code == 422
    assert c.post("/profile/equipment", json={**MACHINE, "noise_db": 900}).status_code == 422
    product = {
        "name": "Détergent désinfectant",
        "brand": "Sanidet",
        "model": "SD-5L",
        "usage": "Sanitaires",
        "standard": "EN 14476",
        "sheet_file_id": uploaded(c, "FDS.pdf"),
        "sheet_date": "2026-01-08",
    }
    made = c.post("/profile/products", json=product)
    assert made.status_code == 201, made.text
    assert {k: made.json()[k] for k in product} == product
    staff = {"qualification": "Agent de service", "count": 10, "status": "8 CDI, 2 CDD"}
    assert c.post("/profile/human-resources", json=staff).json()["status"] == "8 CDI, 2 CDD"


def test_the_usual_promises_and_the_rest(make_client: Factory, outbox: Outbox) -> None:
    c = signed_in_client(make_client, outbox)
    usual = c.get("/profile/commitments").json()
    assert [u["key"] for u in usual] == [
        "rework",
        "replacement",
        "reinforcement",
        "waste",
        "noise",
    ]
    assert all(u["value"] is None and u["label"] and u["example"] for u in usual)
    said = c.put("/profile/commitments/rework", json={"value": " 24 heures "})
    assert said.status_code == 200, said.text
    assert said.json()[0]["value"] == "24 heures"
    assert c.put("/profile/commitments/rework", json={"value": "4 heures"}).status_code == 200
    assert c.get("/profile/commitments").json()[0]["value"] == "4 heures"
    assert c.get("/profile/facts").json() == []  # the usual ones have their own place
    assert c.put("/profile/commitments/rework", json={"value": ""}).json()[0]["value"] is None
    assert c.put("/profile/commitments/price", json={"value": "bas"}).status_code == 404
    fact = {"kind": "other", "label": "Clause d'insertion", "value": "2 postes par an"}
    made = c.post("/profile/facts", json=fact).json()
    promise = {"kind": "commitment", "label": "Astreinte", "value": "7 jours sur 7"}
    assert c.post("/profile/facts", json=promise).status_code == 201
    assert [f["label"] for f in c.get("/profile/facts").json()] == [
        "Clause d'insertion",
        "Astreinte",
    ]
    assert c.delete(f"/profile/facts/{made['id']}").status_code == 204
    assert c.post("/profile/facts", json={**fact, "value": " "}).status_code == 422
    assert signed_in_client(make_client, outbox, 2).get("/profile/facts").json() == []


def test_a_reference_with_its_surface_and_its_contact(make_client: Factory, outbox: Outbox) -> None:
    c = signed_in_client(make_client, outbox)
    body = {
        "client_name": "Clinique des Tilleuls",
        "client_type": "private",
        "title": "Nettoyage des locaux",
        "surface_m2": 4200,
        "sector": "santé",
        "contact": "Mme Royer, responsable des services généraux",
        "citation": "yes",
    }
    made = c.post("/profile/references", json=body).json()
    assert {k: made[k] for k in body} == body and made["origin"] is None
    assert c.post("/profile/references", json={**body, "citation": "maybe"}).status_code == 422


def test_the_turnover_is_hidden_without_the_prices(make_client: Factory, outbox: Outbox) -> None:
    admin = signed_in_client(make_client, outbox)
    years = {
        "revenue_y1_cents": 90_000_000,
        "revenue_y2_cents": 80_000_000,
        "revenue_y3_cents": 70_000_000,
        "activity_y1_cents": 60_000_000,
    }
    assert admin.put("/profile", json=years).json()["activity_y1_cents"] == 60_000_000
    ref = {
        "client_name": "Ville de Lyon",
        "client_type": "public",
        "title": "Écoles",
        "amount_cents": 8_500_000,
    }
    made = admin.post("/profile/references", json=ref).json()
    blind = colleague_of(admin, make_client, outbox, sees_prices=False)
    seen = blind.get("/profile").json()
    assert [seen[k] for k in years] == [None] * 4
    listed = blind.get("/profile/references").json()[0]
    assert listed["amount_cents"] is None and listed["title"] == "Écoles"
    # what this account saves keeps the amounts it does not see
    assert blind.put("/profile", json={**seen, "departments": ["69"]}).status_code == 200
    path = f"/profile/references/{made['id']}"
    assert blind.put(path, json={**listed, "title": "Écoles et gymnase"}).status_code == 200
    kept = admin.get("/profile").json()
    assert {k: kept[k] for k in years} == years and kept["departments"] == ["69"]
    assert admin.get(path).json()["amount_cents"] == 8_500_000
    new = blind.post("/profile/references", json={**ref, "title": "Mairie"}).json()
    assert admin.get(f"/profile/references/{new['id']}").json()["amount_cents"] is None


def test_the_eight_pieces_of_information(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = signed_in_client(make_client, outbox)
    first = c.get("/profile/essentials").json()
    assert first["hidden"] is False and len(first["items"]) == 8
    assert not any(i["done"] for i in first["items"])
    c.post("/profile/people", json=PERSON)
    c.post("/profile/people", json={**PERSON, "role": "deputy", "name": "Paul Girard"})
    c.post("/profile/human-resources", json={"qualification": "Agent", "count": 6})
    c.post("/profile/equipment", json=MACHINE)
    c.post("/profile/products", json={"name": "Détergent", "sheet_file_id": uploaded(c)})
    for n in range(3):
        c.post(
            "/profile/references",
            json={
                "client_name": f"Client {n}",
                "client_type": "public",
                "title": "Écoles",
                "contact": "M. Petit",
            },
        )
    c.put(
        "/profile",
        json={"revenue_y1_cents": 1, "revenue_y2_cents": 2, "revenue_y3_cents": 3},
    )
    c.put("/profile/commitments/rework", json={"value": "24 heures"})
    done = {i["key"]: i["done"] for i in c.get("/profile/essentials").json()["items"]}
    assert done == {
        "people": True,
        "staff": True,
        "references": True,
        "insurance": False,
        "revenue": True,
        "equipment": True,
        "products": True,
        "commitments": False,  # the time to replace someone is missing
    }
    c.put("/profile/commitments/replacement", json={"value": "4 heures"})
    org = db.scalars(select(Organization)).one()
    paper = File(
        org_id=org.id,
        storage_key="k",
        filename="RC.pdf",
        mime="application/pdf",
        size_bytes=1,
        sha256="0" * 64,
    )
    db.add(paper)
    db.flush()
    db.add(
        ComplianceDocument(
            org_id=org.id,
            file_id=paper.id,
            kind="insurance_rc_pro",
            valid_until=date.today() + timedelta(days=200),
            confirmed_at=org.created_at,
        )
    )
    db.commit()
    assert all(i["done"] for i in c.get("/profile/essentials").json()["items"])
    assert c.put("/profile/essentials", json={"hidden": True}).json()["hidden"] is True
    assert c.get("/profile/essentials").json()["hidden"] is True
    assert c.put("/profile/essentials", json={"hidden": False}).json()["hidden"] is False


def test_the_eight_are_counted_in_one_company_only(make_client: Factory, outbox: Outbox) -> None:
    """What another company holds is never « Rempli » here."""
    rich = signed_in_client(make_client, outbox)
    rich.post("/profile/people", json={"role": "site_manager", "name": "Ana Silva"})
    rich.post("/profile/people", json={"role": "deputy", "name": "Luc Roy"})
    rich.post("/profile/human-resources", json={"qualification": "Agent", "count": 4})
    for n in range(3):
        rich.post(
            "/profile/references",
            json={
                "client_name": f"Ville {n}",
                "client_type": "public",
                "title": "Écoles",
                "contact": "Mme Roy",
            },
        )
    rich.post(
        "/profile/equipment", json={"name": "Autolaveuse", "brand": "Nilfisk", "noise_db": 66}
    )
    rich.put("/profile/commitments/rework", json={"value": "24 heures"})
    rich.put("/profile/commitments/replacement", json={"value": "4 heures"})
    held = {i["key"] for i in rich.get("/profile/essentials").json()["items"] if i["done"]}
    assert {"people", "staff", "references"} <= held

    bare = signed_in_client(make_client, outbox, 2)
    items = bare.get("/profile/essentials").json()["items"]
    assert not any(i["done"] or i["detail"] for i in items), items
