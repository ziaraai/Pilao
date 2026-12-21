"""CRM lot 4 (ADR-061): receiving an order — line by line, the stock, the new prices, closing."""

import uuid

from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.tenancy import scope_session
from app.services import crm_orders
from tests.api.crm_helpers import (
    Factory,
    bare_project,
    crm_company,
    new_product,
    placed_order,
    product,
)
from tests.conftest import Outbox


def receive(c: TestClient, order_id: str, *pairs: tuple[int, str], **extra: object) -> Response:
    lines = c.get(f"/crm/orders/{order_id}").json()["lines"]
    body = {"lines": [{"line_id": lines[i]["id"], "quantity": q} for i, q in pairs], **extra}
    return c.post(f"/crm/orders/{order_id}/receive", json=body)


def test_a_partial_then_full_reception_moves_the_stock(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    pid = new_product(c, cost_cents=1860)
    oid = placed_order(c, [(pid, "12", 1860), (None, "3", 990)])
    res = receive(c, oid, (0, "5"))
    assert res.status_code == 200, res.text
    assert (res.json()["status"], res.json()["lines_received"]) == ("partial", 0)
    assert res.json()["lines"][0]["received_qty"] == "5.00"
    assert product(c, pid)["stock_qty"] == "5.00"
    res = receive(c, oid, (0, "7"), (1, "3"))
    assert (res.json()["status"], res.json()["lines_received"]) == ("received", 2)
    assert product(c, pid)["stock_qty"] == "12.00"
    moves = c.get(f"/crm/products/{pid}/moves").json()["items"]
    assert [(m["kind"], m["quantity"]) for m in moves] == [
        ("received", "7.00"),
        ("received", "5.00"),
    ]
    assert moves[0]["what"].startswith("Commande BC-")
    # nothing left: one more is refused
    assert receive(c, oid, (0, "1")).json()["error"]["code"] == "not_open"


def test_receiving_more_than_left_changes_nothing(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    pid = new_product(c)
    other = new_product(c, "Gants vinyle", unit="boîte")
    oid = placed_order(c, [(pid, "12", 450), (other, "4", 300)])
    receive(c, oid, (0, "5"))
    res = receive(c, oid, (1, "4"), (0, "8"))
    assert res.status_code == 422 and res.json()["error"]["code"] == "too_much"
    assert res.json()["error"]["message"] == "Il reste 7 à recevoir sur cette ligne."
    lines = c.get(f"/crm/orders/{oid}").json()["lines"]
    assert [ln["received_qty"] for ln in lines] == ["5.00", "0.00"]
    assert (product(c, pid)["stock_qty"], product(c, other)["stock_qty"]) == ("5.00", "0.00")


def test_a_new_price_updates_the_cost_only_when_ticked(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    pid = new_product(c, cost_cents=1860)
    first = placed_order(c, [(pid, "2", 1920)])
    receive(c, first, (0, "2"))
    assert product(c, pid)["cost_cents"] == 1860
    second = placed_order(c, [(pid, "2", 1920), (None, "1", 990)])
    lines = c.get(f"/crm/orders/{second}").json()["lines"]
    res = receive(
        c, second, (0, "2"), (1, "1"), update_cost_line_ids=[lines[0]["id"], lines[1]["id"]]
    )
    assert res.status_code == 200, res.text
    assert product(c, pid)["cost_cents"] == 1920


def test_a_project_order_never_touches_the_stock_and_counts_in_its_purchases(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    project = bare_project(c)
    pid = new_product(c)
    oid = placed_order(c, [(pid, "2", 5000)], destination="project", project_id=project)
    receive(c, oid, (0, "2"))
    assert product(c, pid)["stock_qty"] == "0.00"
    assert c.get(f"/crm/products/{pid}/moves").json()["items"] == []
    org_id = db.execute(text("select org_id from crm_orders where id = :id"), {"id": oid})
    scope_session(db, org_id.scalar_one())
    assert crm_orders.project_purchases(db, [uuid.UUID(project)]) == {uuid.UUID(project): 10000}


def test_close_and_correct(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    pid = new_product(c)
    oid = placed_order(c, [(pid, "12", 450)])
    assert c.post(f"/crm/orders/{oid}/close").json()["error"]["code"] == "not_partial"
    receive(c, oid, (0, "5"))
    line = c.get(f"/crm/orders/{oid}").json()["lines"][0]["id"]
    res = c.put(f"/crm/orders/{oid}/lines/{line}/received", json={"received_qty": "4"})
    assert res.status_code == 200, res.text
    assert res.json()["lines"][0]["received_qty"] == "4.00"
    assert product(c, pid)["stock_qty"] == "4.00"
    assert (
        c.put(f"/crm/orders/{oid}/lines/{line}/received", json={"received_qty": "13"}).status_code
        == 422
    )
    res = c.post(f"/crm/orders/{oid}/close")
    assert (res.json()["status"], res.json()["closed_short"]) == ("received", True)
    assert c.post(f"/crm/orders/{oid}/cancel").json()["error"]["code"] == "order_received"
    # back to zero received: open again, and cancellable
    res = c.put(f"/crm/orders/{oid}/lines/{line}/received", json={"received_qty": "0"})
    assert (res.json()["status"], res.json()["closed_short"]) == ("ordered", False)
    assert product(c, pid)["stock_qty"] == "0.00"


def test_a_cancelled_order_is_not_received(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    pid = new_product(c)
    oid = placed_order(c, [(pid, "12", 450)])
    c.post(f"/crm/orders/{oid}/cancel")
    assert receive(c, oid, (0, "1")).json()["error"]["code"] == "not_open"
    line = c.get(f"/crm/orders/{oid}").json()["lines"][0]["id"]
    res = c.put(f"/crm/orders/{oid}/lines/{line}/received", json={"received_qty": "1"})
    assert res.status_code == 409


def test_another_company_receives_nothing(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c1 = crm_company(make_client, outbox, db)
    oid = placed_order(c1, [(new_product(c1), "12", 450)])
    line = c1.get(f"/crm/orders/{oid}").json()["lines"][0]["id"]
    c2 = crm_company(make_client, outbox, db, n=2)
    body = {"lines": [{"line_id": line, "quantity": "1"}]}
    assert c2.post(f"/crm/orders/{oid}/receive", json=body).status_code == 404
    res = c2.put(f"/crm/orders/{oid}/lines/{line}/received", json={"received_qty": "1"})
    assert res.status_code == 404
    assert c2.post(f"/crm/orders/{oid}/close").status_code == 404
