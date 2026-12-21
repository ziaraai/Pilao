"""Module CRM, lot 4 (ADR-061): the articles of the stock, the count and the moves."""

import uuid

from sqlalchemy.orm import Session

from tests.api.crm_helpers import Factory, crm_company, new_product, product
from tests.conftest import Outbox


def test_a_product_is_created_with_its_stock_and_counted(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    pid = new_product(c, storage="A2", alert_qty="5", reorder_qty="24", stock_qty="12")
    got = product(c, pid)
    assert {"stock_qty": "12.00", "storage": "A2", "kind": "product"}.items() <= got.items()
    assert (got["alert_qty"], got["reorder_qty"]) == ("5.00", "24.00")
    res = c.post(f"/crm/products/{pid}/count", json={"quantity": "9"})
    assert res.status_code == 200, res.text
    assert res.json()["stock_qty"] == "9.00"
    moves = c.get(f"/crm/products/{pid}/moves").json()
    assert [(m["kind"], m["quantity"], m["what"]) for m in moves["items"]] == [
        ("count", "-3.00", "Inventaire"),
        ("count", "12.00", "Inventaire"),
    ]
    assert moves["more"] is False
    assert moves["items"][0]["who"]  # the user's name


def test_a_count_equal_to_the_stock_makes_no_move(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    pid = new_product(c, stock_qty="4")
    assert c.post(f"/crm/products/{pid}/count", json={"quantity": "4"}).status_code == 200
    assert len(c.get(f"/crm/products/{pid}/moves").json()["items"]) == 1


def test_editing_a_product_never_changes_its_stock(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    pid = new_product(c, stock_qty="4")
    res = c.put(
        f"/crm/products/{pid}",
        json={"name": "Sac 90 l", "unit": "rouleau", "stock_qty": "40", "storage": "B1"},
    )
    assert res.status_code == 200, res.text
    assert (res.json()["stock_qty"], res.json()["storage"]) == ("4.00", "B1")


def test_an_adjustment_needs_a_reason_and_may_go_below_zero(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    pid = new_product(c)
    assert (
        c.post(f"/crm/products/{pid}/adjust", json={"quantity": "-2", "note": ""}).status_code
        == 422
    )
    assert (
        c.post(f"/crm/products/{pid}/adjust", json={"quantity": "0", "note": "x"}).status_code
        == 422
    )
    res = c.post(f"/crm/products/{pid}/adjust", json={"quantity": "-2", "note": "cassé"})
    assert res.status_code == 200, res.text
    assert res.json()["stock_qty"] == "-2.00"
    move = c.get(f"/crm/products/{pid}/moves").json()["items"][0]
    assert (move["kind"], move["quantity"], move["what"]) == ("adjust", "-2.00", "cassé")


def test_equipment_is_only_counted(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    pid = new_product(c, name="Autolaveuse", unit="u", kind="equipment", alert_qty="1")
    assert product(c, pid)["alert_qty"] is None
    res = c.post(f"/crm/products/{pid}/adjust", json={"quantity": "1", "note": "achat"})
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "equipment"
    assert (
        c.post(f"/crm/products/{pid}/count", json={"quantity": "2"}).json()["stock_qty"] == "2.00"
    )


def test_a_product_names_its_supplier(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    body = {"name": "Savon", "unit": "bidon", "supplier_id": str(uuid.uuid4())}
    res = c.post("/crm/products", json=body)
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "unknown_supplier"


def test_inventory_changes_only_the_counted_products(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    a, b = new_product(c, stock_qty="10"), new_product(c, name="Savon", unit="bidon")
    res = c.post(
        "/crm/stock/inventory",
        json={"counts": [{"product_id": a, "quantity": "7"}, {"product_id": b, "quantity": "0"}]},
    )
    assert res.status_code == 200, res.text
    assert res.json() == {"changed": 1}
    assert (product(c, a)["stock_qty"], product(c, b)["stock_qty"]) == ("7.00", "0.00")


def test_moves_page_by_fifty(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    pid = new_product(c)
    for _ in range(55):
        c.post(f"/crm/products/{pid}/adjust", json={"quantity": "1", "note": "retour"})
    first = c.get(f"/crm/products/{pid}/moves").json()
    assert (len(first["items"]), first["more"]) == (50, True)
    before = first["items"][-1]["created_at"]
    rest = c.get(f"/crm/products/{pid}/moves", params={"before": before}).json()
    assert (len(rest["items"]), rest["more"]) == (5, False)


def test_another_company_sees_no_product_or_move(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    pid = new_product(c, stock_qty="3")
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.post(f"/crm/products/{pid}/count", json={"quantity": "1"}).status_code == 404
    assert (
        c2.post(f"/crm/products/{pid}/adjust", json={"quantity": "1", "note": "x"}).status_code
        == 404
    )
    assert c2.get(f"/crm/products/{pid}/moves").status_code == 404
    res = c2.post("/crm/stock/inventory", json={"counts": [{"product_id": pid, "quantity": "0"}]})
    assert res.status_code == 404
    assert product(c, pid)["stock_qty"] == "3.00"


def test_stock_needs_the_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("veille",))
    res = c.post("/crm/stock/inventory", json={"counts": []})
    assert res.json()["error"]["code"] == "module_disabled"
