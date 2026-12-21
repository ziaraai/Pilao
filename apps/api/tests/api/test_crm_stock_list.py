"""CRM lot 4 (ADR-061): the stock page — the week's need, what is on order, the state, the
quantity proposed — and « Préparer les commandes »."""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api.crm_helpers import (
    Factory,
    contract_for,
    crm_company,
    new_product,
    new_supplier,
    paris_today,
    placed_order,
    visit_on,
)
from tests.conftest import Outbox


def row(c: TestClient, product_id: str, filter: str = "all") -> dict[str, object]:
    res = c.get("/crm/stock", params={"filter": filter})
    assert res.status_code == 200, res.text
    return next(r for r in res.json()["rows"] if r["product"]["id"] == product_id)


def test_stock_counts_the_need_of_seven_days_and_what_is_on_order(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    contract = contract_for(c)
    bags = new_product(c, stock_qty="8", alert_qty="5")
    c.put(
        f"/crm/contracts/{contract}/picks",
        json={"items": [{"product_id": bags, "quantity": "4"}]},
    )
    url = f"/crm/contracts/{contract}/visits"
    visit_on(c, url, paris_today() + timedelta(days=2))
    visit_on(c, url, paris_today() + timedelta(days=8))
    got = row(c, bags)
    assert (got["need"], got["on_order"], got["state"], got["suggested"]) == (
        "4.00",
        "0.00",
        "to_order",
        "1.00",
    )
    stock = c.get("/crm/stock").json()
    assert (stock["articles"], stock["to_order"], stock["to_count"]) == (1, 1, 0)
    assert [r["product"]["id"] for r in c.get("/crm/stock?filter=order").json()["rows"]] == [bags]
    product = got["product"]
    assert isinstance(product, dict)
    c.put(f"/crm/products/{bags}", json={**product, "reorder_qty": "24"})
    assert row(c, bags)["suggested"] == "24.00"
    placed_order(c, [(bags, "24", 450)])
    got = row(c, bags)
    assert (got["on_order"], got["state"], got["suggested"]) == ("24.00", "ok", None)


def test_the_filters(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    short = new_product(c, "Savon", stock_qty="0")
    c.post(f"/crm/products/{short}/adjust", json={"quantity": "-2", "note": "cassé"})
    ladder = new_product(c, "Échelle", unit="pièce", kind="equipment", stock_qty="1")
    gone = new_product(c, "Ancien")
    c.delete(f"/crm/products/{gone}")
    ids = lambda f: [r["product"]["id"] for r in c.get(f"/crm/stock?filter={f}").json()["rows"]]
    assert ids("count") == [short]
    assert ids("equipment") == [ladder]
    assert ids("archived") == [gone]
    assert sorted(ids("all")) == sorted([short, ladder])
    assert c.get("/crm/stock").json()["to_count"] == 1
    assert c.get("/crm/stock?filter=nope").status_code == 422


def test_prepare_makes_one_draft_per_supplier_and_never_twice(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    supplier = new_supplier(c)
    bags = new_product(
        c, supplier_id=supplier, supplier_ref="SAC90", stock_qty="2", alert_qty="5", cost_cents=1860
    )
    res = c.post("/crm/orders/prepare")
    assert res.status_code == 200, res.text
    (draft,) = res.json()["orders"]
    assert draft["status"] == "draft" and draft["supplier"]["id"] == supplier
    line = draft["lines"][0]
    assert (
        line["product_id"],
        line["supplier_ref"],
        line["quantity"],
        line["unit_cost_cents"],
    ) == (
        bags,
        "SAC90",
        "3.00",
        1860,
    )
    assert draft["total_ht_cents"] == 5580
    lines = [{**ln, "quantity": "10"} for ln in draft["lines"]]
    body = {**draft, "supplier_id": supplier, "lines": lines}
    assert c.put(f"/crm/orders/{draft['id']}", json=body).status_code == 200
    again = c.post("/crm/orders/prepare").json()["orders"]
    assert [o["id"] for o in again] == [draft["id"]]
    assert [ln["quantity"] for ln in again[0]["lines"]] == ["10.00"]
    assert len(c.get("/crm/orders?status=draft").json()) == 1


def test_prepare_lists_products_without_supplier(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    new_product(c, "Savon", stock_qty="0", alert_qty="2")
    archived = new_supplier(c, "Ancien fournisseur")
    new_product(c, "Gants", supplier_id=archived, stock_qty="0", alert_qty="2")
    c.delete(f"/crm/suppliers/{archived}")
    res = c.post("/crm/orders/prepare").json()
    assert res["orders"] == [] and res["without_supplier"] == ["Gants", "Savon"]


def test_another_company_sees_no_stock(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c1 = crm_company(make_client, outbox, db)
    new_product(c1, stock_qty="0", alert_qty="5", supplier_id=new_supplier(c1))
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get("/crm/stock").json()["rows"] == []
    assert c2.post("/crm/orders/prepare").json() == {"orders": [], "without_supplier": []}


def test_stock_needs_the_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("reponse",))
    assert c.get("/crm/stock").json()["error"]["code"] == "module_disabled"
