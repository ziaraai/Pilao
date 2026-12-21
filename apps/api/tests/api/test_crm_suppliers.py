"""CRM lot 4 (ADR-061): the suppliers of the company."""

import pytest
from sqlalchemy.orm import Session

from app.services import crm_suppliers
from tests.api.crm_helpers import Factory, crm_company, new_supplier
from tests.conftest import Outbox


def test_a_supplier_is_created_and_changed(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    sid = new_supplier(c, contact_name="Mme Durand", phone="04 72 00 00 00")
    res = c.put(
        f"/crm/suppliers/{sid}",
        json={"name": "Hygiène Pro Lyon", "email": "", "delay_days": None, "note": "Franco 300 €"},
    )
    assert res.status_code == 200, res.text
    listed = c.get("/crm/suppliers").json()
    assert [(s["name"], s["email"], s["delay_days"], s["note"], s["orders"]) for s in listed] == [
        ("Hygiène Pro Lyon", None, None, "Franco 300 €", 0)
    ]


def test_a_delay_is_checked(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    assert c.post("/crm/suppliers", json={"name": "A", "delay_days": 400}).status_code == 422
    assert c.post("/crm/suppliers", json={"name": "A", "email": "pas-un-mail"}).status_code == 422


def test_suppliers_are_archived_not_deleted(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    sid = new_supplier(c)
    c.post("/crm/orders", json={"supplier_id": sid})
    assert c.get("/crm/suppliers").json()[0]["orders"] == 1
    assert c.delete(f"/crm/suppliers/{sid}").status_code == 204
    assert c.get("/crm/suppliers").json() == []
    archived = c.get("/crm/suppliers?archived=true").json()
    assert [(s["id"], s["archived"]) for s in archived] == [(sid, True)]
    # an archived supplier takes no new order
    res = c.post("/crm/orders", json={"supplier_id": sid})
    assert res.status_code == 422 and res.json()["error"]["code"] == "unknown_supplier"


def test_suppliers_have_a_ceiling(
    make_client: Factory, outbox: Outbox, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(crm_suppliers, "MAX_SUPPLIERS", 1)
    c = crm_company(make_client, outbox, db)
    new_supplier(c)
    res = c.post("/crm/suppliers", json={"name": "Second"})
    assert res.status_code == 422 and res.json()["error"]["code"] == "suppliers_full"


def test_another_company_sees_no_supplier(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c1 = crm_company(make_client, outbox, db)
    sid = new_supplier(c1)
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get("/crm/suppliers").json() == []
    assert c2.put(f"/crm/suppliers/{sid}", json={"name": "X"}).status_code == 404
    assert c2.delete(f"/crm/suppliers/{sid}").status_code == 404


def test_suppliers_need_the_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("reponse",))
    res = c.get("/crm/suppliers")
    assert res.status_code == 403 and res.json()["error"]["code"] == "module_disabled"
