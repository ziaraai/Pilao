"""« Crée un fournisseur », « fais un bon de commande » (ADR-097): Pilao asks, the person says
yes; the articles and prices are the company's own or dictated, never made up."""

from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api.assistant_helpers import says
from tests.api.crm_helpers import (
    Factory,
    PdfFake,
    bare_project,
    billing_ready,
    crm_company,
    new_product,
    new_supplier,
    placed_order,
    product,
)
from tests.api.test_assistant_crm_acts import sure
from tests.api.test_assistant_tools import ALL, offered, talk, use
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    ready = crm_company(make_client, outbox, db, modules=ALL)
    billing_ready(ready)
    return ready


def suppliers(c: TestClient) -> list[dict[str, Any]]:
    return list(c.get("/crm/suppliers").json())


def orders(c: TestClient) -> list[dict[str, Any]]:
    return list(c.get("/crm/orders").json())


def counts(order: dict[str, Any], what: str = "quantity") -> list[Decimal]:
    return [Decimal(str(x[what])) for x in order["lines"]]


# ---------- the suppliers ------------------------------------------------------------------


def test_a_supplier_is_created_after_the_yes(c: TestClient, db: Session) -> None:
    question, done = sure(
        c,
        db,
        "change_supplier",
        step="create",
        what="Hygiène Pro",
        phone="04 78 11 22 33",
        email="commandes@hygiene-pro.fr",
        contact_name="M. Karim",
        delay_days=3,
    )
    for told in ("Hygiène Pro", "04 78 11 22 33", "commandes@hygiene-pro.fr", "M. Karim"):
        assert told in question
    (made,) = suppliers(c)
    assert (made["name"], made["email"], made["contact_name"], made["delay_days"]) == (
        "Hygiène Pro",
        "commandes@hygiene-pro.fr",
        "M. Karim",
        3,
    )
    assert done["open"].startswith("/crm/commandes?onglet=fournisseurs")
    assert done["cards"][0]["kind"] == "supplier" and done["cards"][0]["id"] == made["id"]
    again = use(c, "change_supplier", step="create", what="hygiene pro")
    assert again["ok"] and "existe déjà" in again["facts"]["deja_la"]
    assert len(suppliers(c)) == 1


def test_nothing_is_created_without_the_yes(c: TestClient, db: Session) -> None:
    conversation = talk(c)
    use(c, "change_supplier", conversation, step="create", what="Hygiène Pro")
    says(db, conversation, "non, attends")
    assert not use(c, "change_supplier", conversation, step="create", what="Hygiène Pro")["ok"]
    assert suppliers(c) == []


def test_a_supplier_is_completed_then_archived(c: TestClient, db: Session) -> None:
    new_supplier(c, phone="04 00 00 00 00")
    out = use(c, "change_supplier", step="edit", what="Hygiène", phone="04 78 11 22 33")
    assert out["ok"], out
    (now,) = suppliers(c)
    assert (now["phone"], now["email"]) == ("04 78 11 22 33", "commandes@hygiene-pro.fr")
    wrong = use(c, "change_supplier", step="edit", what="Hygiène", email="pas une adresse")
    assert not wrong["ok"] and "e-mail" in wrong["facts"]["a_demander"]
    nothing = use(c, "change_supplier", step="edit", what="Hygiène")
    assert not nothing["ok"] and nothing["facts"]["a_demander"].endswith("?")
    sure(c, db, "change_supplier", step="archive", what="Hygiène Pro")
    assert suppliers(c) == []


def test_a_supplier_is_found_read_and_listed(c: TestClient) -> None:
    supplier = new_supplier(c, phone="04 78 11 22 33")
    new_supplier(c, "Papeterie du Rhône", email=None)
    found = use(c, "find", what="le fournisseur Hygiène")
    assert found["ok"] and found["cards"][0]["id"] == supplier
    assert found["facts"]["telephone"] == "04 78 11 22 33"
    listed = use(c, "list", kind="supplier")
    assert listed["facts"]["nombre"] == 2
    assert {f["nom"] for f in listed["facts"]["fiches"]} == {"Hygiène Pro", "Papeterie du Rhône"}
    assert listed["open"] == "/crm/commandes?onglet=fournisseurs"
    assert use(c, "list", kind="supplier", words="papeterie")["facts"]["nombre"] == 1
    searched = c.get("/crm/search", params={"q": "hygiene"}).json()["items"]
    assert [i["kind"] for i in searched] == ["supplier"]


# ---------- an order written on demand -----------------------------------------------------


def test_an_order_is_written_then_placed_after_the_yes(
    c: TestClient, db: Session, queue: FakeQueue
) -> None:
    supplier = new_supplier(c)
    bags = new_product(c, supplier_id=supplier, supplier_ref="SP90")
    conversation = talk(c)
    said: dict[str, Any] = {
        "supplier": "Hygiène Pro",
        "lines": [
            {"article": "sac poubelle", "quantity": 20},
            {"article": "Gants nitrile", "quantity": 3, "unit": "boîte", "price_euros": "6,50"},
        ],
    }
    out = use(c, "write_order", conversation, **said)
    (order,) = orders(c)
    assert order["status"] == "draft" and order["total_ht_cents"] == 20 * 450 + 3 * 650
    lines = [(x["label"], x["product_id"], x["supplier_ref"]) for x in order["lines"]]
    assert lines == [("Sac poubelle 90 l", bags, "SP90"), ("Gants nitrile", None, None)]
    assert counts(order) == [20, 3]
    # written, shown on the screen, and one question: is it placed?
    assert "brouillon" in out["facts"]["fait"] and out["open"] == f"/crm/commandes/{order['id']}"
    assert out["facts"]["a_demander"] == "Je passe la commande à Hygiène Pro (109,50 € HT) ?"
    assert out["cards"][0]["draft"] is True  # « Relire », « Supprimer »
    # the yes places it before the model says a word
    c.post("/assistant/messages", json={"text": "oui", "conversation_id": conversation})
    (order,) = orders(c)
    assert order["status"] == "ordered" and order["number"].startswith("BC-")


def test_the_same_order_said_twice_is_one_order(c: TestClient) -> None:
    supplier = new_supplier(c)
    new_product(c, supplier_id=supplier)
    said: dict[str, Any] = {
        "supplier": "Hygiène Pro",
        "lines": [{"article": "sac poubelle", "quantity": 20}],
    }
    first, second = use(c, "write_order", **said), use(c, "write_order", **said)
    assert first["open"] == second["open"] and len(orders(c)) == 1


def test_the_supplier_comes_from_the_articles_when_it_is_not_said(c: TestClient) -> None:
    supplier = new_supplier(c)
    new_product(c, supplier_id=supplier)
    new_product(c, "Javel", unit="bidon")
    out = use(c, "write_order", lines=[{"article": "sac poubelle", "quantity": 2}])
    assert out["facts"]["a_demander"].startswith("Je passe la commande à Hygiène Pro"), out
    asked = use(c, "write_order", lines=[{"article": "Javel", "quantity": 2}])
    assert not asked["ok"] and "fournisseur" in str(asked["facts"]["a_demander"])
    assert len(orders(c)) == 1


def test_what_is_missing_is_asked_all_at_once_and_nothing_is_written(c: TestClient) -> None:
    new_supplier(c)
    new_product(c, "Javel", unit="bidon", cost_cents=0)
    new_product(c, "Sac poubelle 50 l")
    new_product(c, "Sac poubelle 90 l")
    out = use(
        c,
        "write_order",
        supplier="Hygiène Pro",
        lines=[
            {"article": "Javel", "quantity": 4},  # no price in the stock
            {"article": "sac poubelle", "quantity": 4},  # two of them
            {"article": "Lavette", "quantity": 10},  # not in the stock, no price
            {"article": "Sac poubelle 90 l"},  # how many?
        ],
    )
    assert not out["ok"] and orders(c) == []
    asked = out["facts"]["a_demander"]
    assert len(asked) == 4
    assert "quel prix" in asked[0] and "50 l" in asked[1] and "quel prix" in asked[2]
    assert "combien" in asked[3]


def test_an_article_without_a_known_price_is_ordered_when_the_person_says_so(
    c: TestClient,
) -> None:
    new_supplier(c)
    out = use(
        c,
        "write_order",
        supplier="Hygiène Pro",
        lines=[{"article": "Lavette", "quantity": 10, "price_euros": 0}],
    )
    (order,) = orders(c)
    assert order["lines"][0]["unit_cost_cents"] == 0
    assert out["facts"]["lignes_sans_prix"] == ["Lavette"]


def test_an_unknown_supplier_is_created_with_the_order_after_the_yes(
    c: TestClient, db: Session
) -> None:
    said: dict[str, Any] = {
        "supplier": "Papeterie du Rhône",
        "lines": [{"article": "Ramette A4", "quantity": 5, "price_euros": 4}],
    }
    conversation = talk(c)
    says(db, conversation, "Commande 5 ramettes A4 à 4 euros chez Papeterie du Rhône")
    asked = use(c, "write_order", conversation, **said)
    assert "Papeterie du Rhône" in asked["facts"]["a_demander"]
    assert asked["facts"]["a_demander"].endswith("?")
    assert suppliers(c) == [] and orders(c) == []
    says(db, conversation)
    out = use(c, "write_order", conversation, **said)
    assert [s["name"] for s in suppliers(c)] == ["Papeterie du Rhône"]
    (order,) = orders(c)
    assert order["status"] == "draft"  # the yes was for the supplier and the draft, no more
    assert out["facts"]["a_demander"] == "Je passe la commande à Papeterie du Rhône (20,00 € HT) ?"


def test_a_supplier_nearly_of_this_name_is_proposed_first(c: TestClient) -> None:
    new_supplier(c)
    out = use(
        c,
        "write_order",
        supplier="Higiène Pro",
        lines=[{"article": "Lavette", "quantity": 10, "price_euros": 2}],
    )
    assert not out["ok"] and "Hygiène Pro" in str(out["facts"]) and orders(c) == []


def test_an_order_goes_to_a_project_with_its_date(c: TestClient) -> None:
    new_supplier(c)
    project = bare_project(c)
    use(
        c,
        "write_order",
        supplier="Hygiène Pro",
        project="Vitrerie",
        day="2027-01-15",
        note="Livrer avant 10 h",
        lines=[{"article": "Lavette", "quantity": 10, "price_euros": 2}],
    )
    (order,) = orders(c)
    assert (order["destination"], order["project"]["id"]) == ("project", project)
    assert (order["expected_on"], order["note"]) == ("2027-01-15", "Livrer avant 10 h")


def test_a_draft_is_corrected(c: TestClient) -> None:
    supplier = new_supplier(c)
    new_product(c, supplier_id=supplier)
    use(
        c,
        "write_order",
        supplier="Hygiène Pro",
        lines=[
            {"article": "sac poubelle", "quantity": 20},
            {"article": "Lavette", "quantity": 10, "price_euros": 2},
        ],
    )
    out = use(
        c,
        "write_order",
        order="Hygiène Pro",
        lines=[
            {"article": "sac poubelle", "quantity": 30},
            {"article": "lavette", "remove": True},
            {"article": "Éponge", "quantity": 6, "price_euros": 1},
        ],
    )
    (order,) = orders(c)
    assert [x["label"] for x in order["lines"]] == ["Sac poubelle 90 l", "Éponge"]
    assert counts(order) == [30, 6]
    assert out["facts"]["a_demander"] == "Je passe la commande à Hygiène Pro (141,00 € HT) ?"


def test_a_placed_order_keeps_its_lines(c: TestClient) -> None:
    placed_order(c, [(None, "4", 600)])
    out = use(
        c,
        "write_order",
        order="Hygiène Pro",
        lines=[{"article": "Lavette", "quantity": 1, "price_euros": 1}],
    )
    assert not out["ok"] and "ne change plus" in str(out["facts"])


# ---------- what comes of it ---------------------------------------------------------------


def test_a_delivery_in_part_then_the_rest_never_comes(c: TestClient, db: Session) -> None:
    bags = new_product(c, stock_qty="0")
    placed_order(c, [(bags, "20", 450), (None, "4", 600)])
    question, _ = sure(
        c,
        db,
        "change_order",
        step="received",
        what="Hygiène Pro",
        lines=[{"article": "sac", "quantity": 12}],
    )
    assert "12" in question and "Sac poubelle" in question
    (order,) = orders(c)
    assert order["status"] == "partial"
    assert counts(order, "received_qty") == [12, 0]
    assert Decimal(str(product(c, bags)["stock_qty"])) == 12
    over = use(
        c,
        "change_order",
        step="received",
        what="Hygiène Pro",
        lines=[{"article": "sac", "quantity": 50}],
    )
    assert not over["ok"] and "8" in str(over["facts"])
    sure(c, db, "change_order", step="close", what="Hygiène Pro")
    assert orders(c)[0]["status"] == "received"


def test_a_reception_is_corrected(c: TestClient, db: Session) -> None:
    bags = new_product(c, stock_qty="0")
    placed_order(c, [(bags, "20", 450)])
    sure(c, db, "change_order", step="received", what="Hygiène Pro")
    out = use(
        c,
        "change_order",
        step="correct",
        what="Hygiène Pro",
        lines=[{"article": "sac", "quantity": 18}],
    )
    assert out["ok"], out
    assert counts(orders(c)[0], "received_qty") == [18]
    assert Decimal(str(product(c, bags)["stock_qty"])) == 18


def test_ordered_otherwise_and_its_date(c: TestClient, queue: FakeQueue) -> None:
    placed_order(c, [(None, "4", 600)])
    queue.drain_order_files(PdfFake())
    out = use(c, "change_order", step="sent", what="Hygiène Pro")
    assert out["ok"] and orders(c)[0]["sent_how"] == "other", out
    dated = use(c, "change_order", step="edit", what="Hygiène Pro", day="2027-02-01")
    assert dated["ok"] and orders(c)[0]["expected_on"] == "2027-02-01", dated
    empty = use(c, "change_order", step="edit", what="Hygiène Pro")
    assert not empty["ok"]


def test_without_the_prices_neither_supplier_nor_order(
    c: TestClient, make_client: Factory, outbox: Outbox
) -> None:
    new_supplier(c)
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    assert {"change_supplier", "write_order"} <= offered(c)
    assert not {"change_supplier", "write_order"} & offered(office)
    assert not use(office, "find", what="Hygiène Pro")["ok"]
    assert office.get("/crm/search", params={"q": "hygiene"}).json()["items"] == []
