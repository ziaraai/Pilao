"""CRM lot 4 (ADR-061): the lines « à emporter » of a visit — the rhythm, loading, unloading,
giving back, lines added by the office, missing reported by an agent."""

import uuid
from datetime import timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models import CrmContract, CrmPickExtra, CrmStockMove, CrmVisit
from tests.api.crm_helpers import (
    Factory,
    bare_project,
    contract_for,
    crm_company,
    new_product,
    next_monday,
    paris_today,
    product,
    visit_on,
)
from tests.conftest import Outbox


def picks(c: TestClient, visit: str) -> list[dict[str, object]]:
    res = c.get(f"/crm/visits/{visit}/picks")
    assert res.status_code == 200, res.text
    return list(res.json())


def names(c: TestClient, visit: str) -> list[tuple[object, object]]:
    return [(p["product_name"], p["quantity"]) for p in picks(c, visit)]


def set_list(c: TestClient, contract: str, *items: dict[str, object]) -> None:
    res = c.put(f"/crm/contracts/{contract}/picks", json={"items": list(items)})
    assert res.status_code == 200, res.text


def missing(db: Session, contract: str, product_id: str, quantity: str = "1") -> uuid.UUID:
    """A « missing » reported by an agent at that contract (the agent's route is lot 4 task 9)."""
    org_id = db.scalar(select(CrmContract.org_id).where(CrmContract.id == uuid.UUID(contract)))
    row = CrmPickExtra(
        org_id=org_id,
        contract_id=uuid.UUID(contract),
        product_id=uuid.UUID(product_id),
        quantity=Decimal(quantity),
        kind="missing",
        note="Plus de sacs",
    )
    db.add(row)
    db.commit()
    return row.id


def test_the_list_follows_the_rhythm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    contract = contract_for(c)
    bags = new_product(c, storage="A2")
    soap = new_product(c, name="Savon 5 l", unit="bidon", storage="A1")
    set_list(
        c,
        contract,
        {"product_id": bags, "quantity": "2"},
        {"product_id": soap, "quantity": "1", "rhythm": "week"},
    )
    monday = next_monday()
    url = f"/crm/contracts/{contract}/visits"
    first = visit_on(c, url, monday)
    second = visit_on(c, url, monday + timedelta(days=2))
    following = visit_on(c, url, monday + timedelta(days=7))
    assert names(c, first) == [("Savon 5 l", "1.00"), ("Sac poubelle 90 l", "2.00")]
    assert names(c, second) == [("Sac poubelle 90 l", "2.00")]
    assert names(c, following) == [("Savon 5 l", "1.00"), ("Sac poubelle 90 l", "2.00")]
    line = picks(c, first)[0]
    assert (line["sources"], line["loaded_qty"], line["returned_qty"]) == (["item"], None, "0.00")
    # the first visit cancelled: the week's soap goes to the second one
    c.post(f"/crm/visits/{first}/cancel")
    assert names(c, second) == [("Savon 5 l", "1.00"), ("Sac poubelle 90 l", "2.00")]


def test_load_unload_reload_leaves_the_stock_right(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    contract = contract_for(c)
    bags = new_product(c, stock_qty="10")
    set_list(c, contract, {"product_id": bags, "quantity": "2"})
    visit = visit_on(c, f"/crm/contracts/{contract}/visits", paris_today())
    res = c.post(f"/crm/visits/{visit}/picks/{bags}/load")
    assert res.status_code == 200, res.text
    assert res.json()[0]["loaded_qty"] == "2.00" and res.json()[0]["loaded_by"]
    assert product(c, bags)["stock_qty"] == "8.00"
    assert c.post(f"/crm/visits/{visit}/picks/{bags}/load").status_code == 200  # twice: once
    assert product(c, bags)["stock_qty"] == "8.00"
    assert c.delete(f"/crm/visits/{visit}/picks/{bags}/load").json()[0]["loaded_qty"] is None
    assert product(c, bags)["stock_qty"] == "10.00"
    c.post(f"/crm/visits/{visit}/picks/{bags}/load")
    assert product(c, bags)["stock_qty"] == "8.00"
    kinds = db.scalars(
        select(CrmStockMove.kind).where(CrmStockMove.product_id == uuid.UUID(bags))
    ).all()
    assert sorted(kinds) == ["count", "loaded"]
    res = c.post(f"/crm/visits/{visit}/picks/{bags}/return", json={"quantity": "1"})
    assert res.status_code == 200 and res.json()[0]["returned_qty"] == "1.00"
    assert product(c, bags)["stock_qty"] == "9.00"
    res = c.post(f"/crm/visits/{visit}/picks/{bags}/return", json={"quantity": "2"})
    assert res.status_code == 422 and res.json()["error"]["code"] == "too_much"
    c.delete(f"/crm/visits/{visit}/picks/{bags}/load")  # the return is undone too
    assert product(c, bags)["stock_qty"] == "10.00"
    res = c.post(f"/crm/visits/{visit}/picks/{bags}/return", json={"quantity": "1"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_loaded"


def test_equipment_is_listed_first_and_never_moves(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    contract = contract_for(c)
    bags = new_product(c, storage="A1", stock_qty="10")
    vacuum = new_product(
        c, "Aspirateur", unit="pièce", kind="equipment", storage="Z9", stock_qty="2"
    )
    set_list(
        c,
        contract,
        {"product_id": bags, "quantity": "2"},
        {"product_id": vacuum, "quantity": "1"},
    )
    visit = visit_on(c, f"/crm/contracts/{contract}/visits", paris_today())
    assert [p["kind"] for p in picks(c, visit)] == ["equipment", "product"]
    c.post(f"/crm/visits/{visit}/picks/{vacuum}/load")
    assert product(c, vacuum)["stock_qty"] == "2.00"
    assert picks(c, visit)[0]["loaded_qty"] == "1.00"
    res = c.post(f"/crm/visits/{visit}/picks/{vacuum}/return", json={"quantity": "1"})
    assert res.status_code == 409


def test_a_list_changed_after_loading_keeps_the_loaded_line(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    contract = contract_for(c)
    bags = new_product(c, stock_qty="10")
    set_list(c, contract, {"product_id": bags, "quantity": "2"})
    visit = visit_on(c, f"/crm/contracts/{contract}/visits", paris_today())
    c.post(f"/crm/visits/{visit}/picks/{bags}/load")
    set_list(c, contract)  # the bags leave the list
    line = picks(c, visit)[0]
    assert (line["product_id"], line["sources"], line["loaded_qty"]) == (bags, [], "2.00")
    assert c.delete(f"/crm/visits/{visit}/picks/{bags}/load").json() == []
    assert product(c, bags)["stock_qty"] == "10.00"
    res = c.post(f"/crm/visits/{visit}/picks/{bags}/load")
    assert res.status_code == 404 and res.json()["error"]["code"] == "no_line"


def test_an_added_line_and_its_removal(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    contract = contract_for(c)
    bags = new_product(c)
    set_list(c, contract, {"product_id": bags, "quantity": "2"})
    visit = visit_on(c, f"/crm/contracts/{contract}/visits", next_monday())
    res = c.post(
        f"/crm/visits/{visit}/picks",
        json={"product_id": bags, "quantity": "3", "note": "Grand ménage"},
    )
    assert res.status_code == 200, res.text
    line = res.json()[0]
    assert (line["quantity"], line["sources"], line["notes"]) == (
        "5.00",
        ["item", "added"],
        ["Grand ménage"],
    )
    extra = line["added_ids"][0]
    left = c.delete(f"/crm/visits/{visit}/picks/extras/{extra}").json()
    assert [(p["quantity"], p["sources"]) for p in left] == [("2.00", ["item"])]
    assert c.delete(f"/crm/visits/{visit}/picks/extras/{extra}").status_code == 404


def test_thirty_added_lines_at_most(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    visit = visit_on(c, f"/crm/contracts/{contract_for(c)}/visits", next_monday())
    bags = new_product(c)
    for _ in range(30):
        assert c.post(f"/crm/visits/{visit}/picks", json={"product_id": bags}).status_code == 200
    res = c.post(f"/crm/visits/{visit}/picks", json={"product_id": bags})
    assert res.status_code == 422 and res.json()["error"]["code"] == "extras_full"


def test_a_missing_goes_to_the_next_planned_visit_even_after_a_cancel(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    contract = contract_for(c)
    bags = new_product(c, stock_qty="10")
    monday = next_monday()
    url = f"/crm/contracts/{contract}/visits"
    first, second = visit_on(c, url, monday), visit_on(c, url, monday + timedelta(days=1))
    missing(db, contract, bags, "4")
    assert names(c, first) == [("Sac poubelle 90 l", "4.00")]
    assert picks(c, first)[0]["sources"] == ["missing"]
    assert picks(c, first)[0]["notes"] == ["Plus de sacs"]
    assert names(c, second) == []
    c.post(f"/crm/visits/{first}/cancel")
    assert names(c, second) == [("Sac poubelle 90 l", "4.00")]
    # loaded on the second visit: settled there, never on the next one
    db.execute(update(CrmVisit).where(CrmVisit.id == uuid.UUID(second)).values(day=paris_today()))
    db.commit()
    third = visit_on(c, url, monday + timedelta(days=2))
    c.post(f"/crm/visits/{second}/picks/{bags}/load")
    assert names(c, third) == []
    assert names(c, second) == [("Sac poubelle 90 l", "4.00")]
    # unloaded: open again, on the first planned visit from today
    c.delete(f"/crm/visits/{second}/picks/{bags}/load")
    assert names(c, second) == [("Sac poubelle 90 l", "4.00")]
    assert names(c, third) == []


def test_a_past_or_cancelled_visit_cannot_be_loaded(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    contract = contract_for(c)
    bags = new_product(c)
    set_list(c, contract, {"product_id": bags, "quantity": "2"})
    url = f"/crm/contracts/{contract}/visits"
    past, gone = visit_on(c, url, next_monday()), visit_on(c, url, next_monday())
    yesterday = paris_today() - timedelta(days=1)
    db.execute(update(CrmVisit).where(CrmVisit.id == uuid.UUID(past)).values(day=yesterday))
    db.commit()
    res = c.post(f"/crm/visits/{past}/picks/{bags}/load")
    assert res.status_code == 409 and res.json()["error"]["code"] == "past"
    assert c.post(f"/crm/visits/{past}/picks", json={"product_id": bags}).status_code == 409
    c.post(f"/crm/visits/{gone}/cancel")
    res = c.post(f"/crm/visits/{gone}/picks/{bags}/load")
    assert res.status_code == 409 and res.json()["error"]["code"] == "cancelled"
    assert picks(c, gone) == []
    # a future visit's load cannot be given back yet
    future = visit_on(c, url, next_monday())
    c.post(f"/crm/visits/{future}/picks/{bags}/load")
    res = c.post(f"/crm/visits/{future}/picks/{bags}/return", json={"quantity": "1"})
    assert res.status_code == 409


def test_a_project_visit_has_its_list(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    project = bare_project(c)
    ladder = new_product(c, "Échelle", unit="pièce", kind="equipment")
    res = c.put(
        f"/crm/projects/{project}/picks",
        json={"items": [{"product_id": ladder, "quantity": "1", "rhythm": "month"}]},
    )
    assert res.status_code == 200, res.text
    url = f"/crm/projects/{project}/visits"
    first = visit_on(c, url, next_monday())
    later = visit_on(c, url, next_monday(), start="14:00")
    assert names(c, first) == [("Échelle", "1.00")]
    assert names(c, later) == []


def test_another_company_sees_no_pick(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c1 = crm_company(make_client, outbox, db)
    contract = contract_for(c1)
    bags = new_product(c1)
    set_list(c1, contract, {"product_id": bags, "quantity": "2"})
    visit = visit_on(c1, f"/crm/contracts/{contract}/visits", paris_today())
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get(f"/crm/visits/{visit}/picks").status_code == 404
    assert c2.post(f"/crm/visits/{visit}/picks/{bags}/load").status_code == 404
    assert c2.delete(f"/crm/visits/{visit}/picks/{bags}/load").status_code == 404
    res = c2.post(f"/crm/visits/{visit}/picks/{bags}/return", json={"quantity": "1"})
    assert res.status_code == 404
    assert c2.post(f"/crm/visits/{visit}/picks", json={"product_id": bags}).status_code == 404
    # nor add its own article to another company's visit, nor another's article to its own
    own = visit_on(c2, f"/crm/contracts/{contract_for(c2)}/visits", next_monday())
    res = c2.post(f"/crm/visits/{own}/picks", json={"product_id": bags})
    assert res.status_code == 422 and res.json()["error"]["code"] == "unknown_product"
