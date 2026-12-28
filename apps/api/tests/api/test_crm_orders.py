"""CRM lot 4 (ADR-061): orders to the suppliers — draft, number BC-AAAA-NNNN, cancel."""

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api.crm_helpers import (
    Factory,
    bare_project,
    crm_company,
    new_product,
    new_supplier,
    paris_today,
)
from tests.conftest import FakeQueue, Outbox


def order_body(supplier_id: str, product_id: str, **fields: object) -> dict[str, object]:
    return {
        "supplier_id": supplier_id,
        "destination": "depot",
        "project_id": None,
        "delivery_address": "12 rue des Lilas, 69003 Lyon",
        "expected_on": None,
        "note": None,
        "lines": [
            {
                "product_id": product_id,
                "label": "Détergent sols 5 l",
                "supplier_ref": "DET-5",
                "unit": "bidon",
                "quantity": "12",
                "unit_cost_cents": 1860,
            }
        ],
        **fields,
    }


def draft_with_line(c: TestClient) -> str:
    """A draft to the depot with one line, 12 × 18,60 € = 223,20 €: its id."""
    sid = new_supplier(c)
    pid = new_product(c, "Détergent sols 5 l", unit="bidon", cost_cents=1860)
    oid = str(c.post("/crm/orders", json={"supplier_id": sid}).json()["id"])
    res = c.put(f"/crm/orders/{oid}", json=order_body(sid, pid))
    assert res.status_code == 200, res.text
    return oid


def test_a_draft_proposes_address_and_date(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    c.put(
        "/profile/company",
        json={
            "name": "Entreprise 1",
            "address_line": "12 rue des Lilas",
            "postal_code": "69003",
            "city": "Lyon",
        },
    )
    sid = new_supplier(c)
    res = c.post("/crm/orders", json={"supplier_id": sid})
    assert res.status_code == 201, res.text
    draft = res.json()
    assert draft["number"] is None and draft["status"] == "draft"
    assert draft["delivery_address"] == "12 rue des Lilas, 69003 Lyon"
    assert draft["expected_on"] == (paris_today() + timedelta(days=3)).isoformat()
    assert draft["supplier"] == {
        "id": sid,
        "name": "Hygiène Pro",
        "email": "commandes@hygiene-pro.fr",
    }
    assert draft["late"] is False and draft["lines"] == []


def test_the_last_depot_address_is_proposed_again(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    oid = draft_with_line(c)
    body = c.get(f"/crm/orders/{oid}").json()
    sid = body["supplier"]["id"]
    pid = body["lines"][0]["product_id"]
    c.put(f"/crm/orders/{oid}", json=order_body(sid, pid, delivery_address="Dépôt, 4 rue Garon"))
    c.post(f"/crm/orders/{oid}/place")
    other = new_supplier(c, "Sans délai", delay_days=None)
    draft = c.post("/crm/orders", json={"supplier_id": other}).json()
    assert draft["delivery_address"] == "Dépôt, 4 rue Garon"
    assert draft["expected_on"] is None


def test_a_work_order_goes_to_the_work_site(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    project = bare_project(c)
    sid = new_supplier(c)
    res = c.post(
        "/crm/orders", json={"supplier_id": sid, "destination": "project", "project_id": project}
    )
    assert res.status_code == 201, res.text
    draft = res.json()
    assert draft["destination"] == "project"
    assert draft["project"] == {"id": project, "title": "Vitrerie"}
    assert draft["delivery_address"]  # the client's address (no site on this work)
    res = c.post("/crm/orders", json={"supplier_id": sid, "destination": "project"})
    assert res.status_code == 422 and res.json()["error"]["code"] == "unknown_project"


def test_placing_numbers_and_freezes_the_lines(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    oid = draft_with_line(c)
    res = c.post(f"/crm/orders/{oid}/place")
    assert res.status_code == 200, res.text
    placed = res.json()
    assert {
        "number": f"BC-{paris_today().year}-0001",
        "status": "ordered",
        "total_ht_cents": 22320,
        "file_status": "making",
        "ordered_on": paris_today().isoformat(),
    }.items() <= placed.items()
    line = placed["lines"][0]
    assert (line["quantity"], line["received_qty"], line["total_cents"]) == ("12.00", "0.00", 22320)
    assert line["product_cost_cents"] == 1860
    assert queue.pending_order_files == [uuid.UUID(oid)]
    sid, pid = placed["supplier"]["id"], line["product_id"]
    res = c.put(f"/crm/orders/{oid}", json=order_body(sid, pid))
    assert res.status_code == 409 and res.json()["error"]["code"] == "order_placed"
    assert c.delete(f"/crm/orders/{oid}").status_code == 409
    res = c.put(f"/crm/orders/{oid}/terms", json={"expected_on": None, "note": "Livrer avant 10 h"})
    assert res.status_code == 200 and res.json()["note"] == "Livrer avant 10 h"
    assert c.post(f"/crm/orders/{oid}/place").status_code == 409


def test_a_queue_down_leaves_the_order_placed(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    oid = draft_with_line(c)
    queue.down = True
    placed = c.post(f"/crm/orders/{oid}/place").json()
    assert (placed["status"], placed["file_status"]) == ("ordered", "error")
    assert placed["file_error"]


def test_an_empty_draft_cannot_be_placed(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    oid = c.post("/crm/orders", json={"supplier_id": new_supplier(c)}).json()["id"]
    res = c.post(f"/crm/orders/{oid}/place")
    assert res.status_code == 422 and res.json()["error"]["code"] == "empty_order"


def test_a_line_needs_a_known_product(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    sid = new_supplier(c)
    oid = c.post("/crm/orders", json={"supplier_id": sid}).json()["id"]
    res = c.put(f"/crm/orders/{oid}", json=order_body(sid, str(uuid.uuid4())))
    assert res.status_code == 422 and res.json()["error"]["code"] == "unknown_product"
    free = order_body(sid, str(uuid.uuid4()))
    free["lines"][0] |= {"product_id": None, "label": "Gants nitrile", "unit": "boîte"}  # type: ignore[index]
    res = c.put(f"/crm/orders/{oid}", json=free)
    assert res.status_code == 200, res.text
    assert res.json()["lines"][0]["product_cost_cents"] is None


def test_two_orders_get_two_numbers(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    first = draft_with_line(c)
    thrown = c.post("/crm/orders", json={"supplier_id": new_supplier(c, "Autre")}).json()["id"]
    assert c.delete(f"/crm/orders/{thrown}").status_code == 204
    second = draft_with_line(c)
    year = paris_today().year
    assert c.post(f"/crm/orders/{first}/place").json()["number"] == f"BC-{year}-0001"
    assert c.post(f"/crm/orders/{second}/place").json()["number"] == f"BC-{year}-0002"
    listed = c.get("/crm/orders").json()
    assert [o["number"] for o in listed] == [f"BC-{year}-0002", f"BC-{year}-0001"]
    draft = draft_with_line(c)
    assert c.get("/crm/orders").json()[0]["id"] == draft  # drafts first
    assert [o["id"] for o in c.get("/crm/orders?status=draft").json()] == [draft]


def test_a_late_order(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    oid = draft_with_line(c)
    yesterday = (paris_today() - timedelta(days=1)).isoformat()
    assert (
        c.put(f"/crm/orders/{oid}/terms", json={"expected_on": yesterday}).json()["late"] is False
    )
    c.post(f"/crm/orders/{oid}/place")
    res = c.put(f"/crm/orders/{oid}/terms", json={"expected_on": yesterday, "note": None})
    assert res.json()["late"] is True


def test_cancel_only_without_reception(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    oid = draft_with_line(c)
    assert c.post(f"/crm/orders/{oid}/cancel").status_code == 409  # a draft is deleted
    c.post(f"/crm/orders/{oid}/place")
    res = c.post(f"/crm/orders/{oid}/cancel")
    assert res.status_code == 200 and res.json()["status"] == "cancelled"
    assert res.json()["late"] is False


def test_another_company_sees_no_order(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c1 = crm_company(make_client, outbox, db)
    oid = draft_with_line(c1)
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get("/crm/orders").json() == []
    assert c2.get(f"/crm/orders/{oid}").status_code == 404
    assert c2.post(f"/crm/orders/{oid}/place").status_code == 404
    assert c2.post(f"/crm/orders/{oid}/cancel").status_code == 404
    assert c2.put(f"/crm/orders/{oid}/terms", json={"note": "x"}).status_code == 404
    assert c2.delete(f"/crm/orders/{oid}").status_code == 404
    supplier = c1.get(f"/crm/orders/{oid}").json()["supplier"]["id"]
    res = c2.post("/crm/orders", json={"supplier_id": supplier})
    assert res.status_code == 422 and res.json()["error"]["code"] == "unknown_supplier"


def test_orders_need_the_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("reponse",))
    assert c.get("/crm/orders").json()["error"]["code"] == "module_disabled"


def test_the_orders_under_way(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    draft, placed, cancelled = (draft_with_line(c) for _ in range(3))
    for order in (placed, cancelled):
        assert c.post(f"/crm/orders/{order}/place").status_code == 200
    assert c.post(f"/crm/orders/{cancelled}/cancel").status_code == 200
    shown = c.get("/crm/orders", params={"status": "open"})
    assert shown.status_code == 200, shown.text
    assert {o["id"] for o in shown.json()} == {draft, placed}
