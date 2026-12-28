"""What the « ⋯ » of the CRM's lists does (ADR-103): a contract or a work made by mistake goes, a
closed work opens again, a contract waits, and each list shows first what is under way."""

import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, CrmInvoice, CrmProject, CrmVisit
from tests.api.crm_helpers import (
    Factory,
    bare_project,
    billing_ready,
    clocked_visit,
    contract_with_clocked_hours,
    crm_company,
    invoice_client,
    issued,
    new_agent,
    new_client,
    new_invoice,
    new_product,
    new_supplier,
    paris_today,
)
from tests.api.test_crm_contracts import new_contract
from tests.api.test_crm_projects import add_date, new_project
from tests.api.test_crm_quotes import lump, new_quote, stage
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    ready = crm_company(make_client, outbox, db)
    billing_ready(ready)
    return ready


def refused(res: Any, code: str) -> str:
    assert res.status_code == 409 and res.json()["error"]["code"] == code, res.text
    return str(res.json()["error"]["message"])


def actions(db: Session, record: str) -> list[str]:
    """What the journal says of a record."""
    query = select(AuditLog.action).where(AuditLog.entity_id == uuid.UUID(record))
    return list(db.scalars(query))


# ---------- a contract ---------------------------------------------------------------------


def test_a_contract_made_by_mistake_goes_with_its_visits_and_its_draft(
    c: TestClient, db: Session
) -> None:
    contract = new_contract(c, invoice_client(c))["id"]
    day = (paris_today() + timedelta(days=3)).isoformat()
    visit = {"day": day, "start_time": "08:00", "duration_minutes": 60, "agent_ids": []}
    assert c.post(f"/crm/contracts/{contract}/visits", json=visit).status_code == 201
    period = {"day": paris_today().isoformat()}
    assert c.post(f"/crm/contracts/{contract}/invoices", json=period).status_code == 201
    assert c.delete(f"/crm/contracts/{contract}").status_code == 204
    assert c.get(f"/crm/contracts/{contract}").status_code == 404
    assert c.get("/crm/invoices").json()["items"] == []
    assert db.scalars(select(CrmVisit)).all() == []
    assert actions(db, contract).count("delete") == 1


def test_a_contract_that_worked_stays(c: TestClient, db: Session) -> None:
    contract = contract_with_clocked_hours(c, db, 60, 1500)
    said = refused(c.delete(f"/crm/contracts/{contract}"), "contract_used")
    assert "arrêtez-le" in said
    assert c.get(f"/crm/contracts/{contract}").status_code == 200


def test_an_issued_invoice_keeps_its_contract(c: TestClient) -> None:
    contract = new_contract(c, invoice_client(c))["id"]
    period = {"day": paris_today().isoformat()}
    made = c.post(f"/crm/contracts/{contract}/invoices", json=period).json()
    issued(c, made["id"])
    refused(c.delete(f"/crm/contracts/{contract}"), "contract_used")


def test_the_quote_of_a_deleted_contract_can_make_another(c: TestClient) -> None:
    quote = new_quote(c, new_client(c, "Tilleuls"), lump(90_000))["id"]
    stage(c, quote, "accepted")
    first = c.post(f"/crm/quotes/{quote}/contract").json()["id"]
    assert c.delete(f"/crm/contracts/{first}").status_code == 204
    again = c.post(f"/crm/quotes/{quote}/contract")
    assert again.status_code == 201 and again.json()["id"] != first


def test_a_contract_waits_and_starts_again(c: TestClient, db: Session) -> None:
    contract = new_contract(c, new_client(c, "Tilleuls"), notes="Clé à la loge")
    path = f"/crm/contracts/{contract['id']}"
    for status in ("paused", "stopped", "active"):
        res = c.put(f"{path}/status", json={"status": status})
        assert res.status_code == 200 and res.json()["status"] == status, res.text
    now = c.get(path).json()
    assert now == {**contract, "status": "active"}  # nothing else moved
    assert c.put(f"{path}/status", json={"status": "lost"}).status_code == 422


def test_a_contract_that_waits_has_no_more_visits_to_come(c: TestClient) -> None:
    contract = new_contract(c, new_client(c, "Tilleuls"))["id"]
    day = paris_today() + timedelta(days=7)
    slot = {"weekday": day.weekday(), "start_time": "08:00", "duration_minutes": 60}
    rhythm = {"every_weeks": 1, "holidays": "keep", "slots": [{**slot, "agent_ids": []}]}
    path = f"/crm/contracts/{contract}"
    assert c.put(f"{path}/schedule", json=rhythm).status_code == 200
    assert len(_planned(c, day)) == 1
    c.put(f"{path}/status", json={"status": "paused"})
    assert _planned(c, day) == []
    c.put(f"{path}/status", json={"status": "active"})
    assert len(_planned(c, day)) == 1


def _planned(c: TestClient, day: date) -> list[Any]:
    res = c.get("/crm/visits", params={"from": day.isoformat(), "to": day.isoformat()})
    assert res.status_code == 200, res.text
    return [v for v in res.json() if v["status"] == "planned"]


# ---------- a work -------------------------------------------------------------------------


def test_a_work_made_by_mistake_goes_with_its_dates(c: TestClient, db: Session) -> None:
    project = new_project(c, new_client(c, "Tilleuls"))["id"]
    assert add_date(c, project, 3).status_code == 201
    assert c.delete(f"/crm/projects/{project}").status_code == 204
    assert c.get(f"/crm/projects/{project}").status_code == 404
    assert db.scalars(select(CrmVisit)).all() == []
    assert actions(db, project).count("delete") == 1


def test_a_work_with_hours_an_invoice_or_an_order_stays(c: TestClient, db: Session) -> None:
    clocked = bare_project(c)
    clocked_visit(c, db, clocked, 60)
    assert "terminez-le" in refused(c.delete(f"/crm/projects/{clocked}"), "project_used")

    invoiced = new_project(c, new_client(c, "Pins"))["id"]
    invoice = new_invoice(c, invoice_client(c, "Pins 2"))
    db.get_one(CrmInvoice, uuid.UUID(invoice)).project_id = uuid.UUID(invoiced)
    db.commit()
    refused(c.delete(f"/crm/projects/{invoiced}"), "project_used")

    ordered = new_project(c, new_client(c, "Chênes"))["id"]
    body = {"supplier_id": new_supplier(c), "destination": "project", "project_id": ordered}
    assert c.post("/crm/orders", json=body).status_code == 201
    refused(c.delete(f"/crm/projects/{ordered}"), "project_used")


def test_a_visit_with_a_product_taken_is_real_work(c: TestClient) -> None:
    project = new_project(c, new_client(c, "Tilleuls"))["id"]
    visit = add_date(c, project, 1, agent_ids=[new_agent(c, "Karim")]).json()["id"]
    line = {"product_id": new_product(c), "quantity": "1"}
    assert c.post(f"/crm/visits/{visit}/usages", json=line).status_code == 201
    refused(c.delete(f"/crm/projects/{project}"), "project_used")


def test_a_work_closed_by_mistake_opens_again_with_its_dates(c: TestClient, db: Session) -> None:
    project = new_project(c, new_client(c, "Tilleuls"))["id"]
    kept, dropped, past = (add_date(c, project, days).json()["id"] for days in (3, 5, 4))
    assert c.post(f"/crm/visits/{dropped}/cancel").status_code == 200  # by hand, before
    path = f"/crm/projects/{project}"
    assert c.post(f"{path}/cancel").json()["status"] == "cancelled"
    db.get_one(CrmVisit, uuid.UUID(past)).day = paris_today() - timedelta(days=1)
    db.commit()
    res = c.post(f"{path}/reopen")
    assert res.status_code == 200 and res.json()["status"] == "planned", res.text
    states = {v["id"]: v["status"] for v in res.json()["visits"]}
    assert states == {kept: "planned", dropped: "cancelled", past: "cancelled"}
    assert add_date(c, project, 6).status_code == 201  # it takes dates again
    assert actions(db, project).count("reopen") == 1


def test_a_work_begun_is_under_way_once_open_again(c: TestClient, db: Session) -> None:
    project = bare_project(c)
    clocked_visit(c, db, project, 60)
    c.post(f"/crm/projects/{project}/finish")
    assert c.post(f"/crm/projects/{project}/reopen").json()["status"] == "in_progress"
    # twice: nothing more
    assert c.post(f"/crm/projects/{project}/reopen").json()["status"] == "in_progress"
    assert actions(db, project).count("reopen") == 1


# ---------- the rights ---------------------------------------------------------------------


def test_another_company_changes_nothing(make_client: Factory, outbox: Outbox, db: Session) -> None:
    mine, other = (crm_company(make_client, outbox, db, n) for n in (1, 2))
    client = new_client(mine, "Tilleuls")
    contract, project = new_contract(mine, client)["id"], new_project(mine, client)["id"]
    assert other.delete(f"/crm/contracts/{contract}").status_code == 404
    paused = other.put(f"/crm/contracts/{contract}/status", json={"status": "paused"})
    assert paused.status_code == 404
    assert other.delete(f"/crm/projects/{project}").status_code == 404
    assert other.post(f"/crm/projects/{project}/reopen").status_code == 404
    assert mine.get(f"/crm/contracts/{contract}").json()["status"] == "active"
    assert db.get(CrmProject, uuid.UUID(project)) is not None


def test_without_the_prices_the_contracts_do_not_move(
    make_client: Factory, outbox: Outbox, c: TestClient
) -> None:
    contract = new_contract(c, new_client(c, "Tilleuls"))["id"]
    colleague = colleague_of(c, make_client, outbox, sees_prices=False)
    assert colleague.delete(f"/crm/contracts/{contract}").status_code == 403
    paused = colleague.put(f"/crm/contracts/{contract}/status", json={"status": "paused"})
    assert paused.status_code == 403


# ---------- « En cours » first -------------------------------------------------------------


def _titles(c: TestClient, path: str, **params: str) -> set[str]:
    res = c.get(path, params=params)
    assert res.status_code == 200, res.text
    return {i["title"] for i in res.json()["items"]}


def test_the_quotes_under_way(c: TestClient, queue: FakeQueue, converter: FakeConverter) -> None:
    client = new_client(c, "Tilleuls")
    ids = {
        name: new_quote(c, client, lump(10_000), title=name)["id"]
        for name in ("draft", "sent", "accepted", "lost")
    }
    queue.drain_quotes(converter)
    for name in ("sent", "accepted"):
        assert stage(c, ids[name], name).status_code == 200
    assert stage(c, ids["lost"], "lost", "price").status_code == 200
    assert _titles(c, "/crm/quotes", stage="open") == {"draft", "sent"}
    assert _titles(c, "/crm/quotes") == set(ids)


def test_the_works_under_way(c: TestClient, db: Session) -> None:
    client = new_client(c, "Tilleuls")
    ids = {name: new_project(c, client, title=name)["id"] for name in ("next", "now", "done")}
    clocked_visit(c, db, ids["now"], 60)
    c.post(f"/crm/projects/{ids['done']}/finish")
    assert _titles(c, "/crm/projects", status="open") == {"next", "now"}


def test_the_invoices_under_way(c: TestClient, queue: FakeQueue) -> None:
    client = invoice_client(c)
    ids = {
        name: new_invoice(c, client, title=name)
        for name in ("draft", "to collect", "paid", "cancelled")
    }
    for name in ("to collect", "paid", "cancelled"):
        issued(c, ids[name])
    due = c.get(f"/crm/invoices/{ids['paid']}").json()["remaining_cents"]
    money = {"paid_on": paris_today().isoformat(), "amount_cents": due, "method": "transfer"}
    assert c.post(f"/crm/invoices/{ids['paid']}/payments", json=money).status_code == 201
    credit = c.post(f"/crm/invoices/{ids['cancelled']}/cancel").json()
    under_way = {"draft", "to collect", credit["title"]}  # the credit note is still to send
    assert _titles(c, "/crm/invoices", filter="open") == under_way
    c.post(f"/crm/invoices/{credit['id']}/mark-sent", json={"how": "manual"})
    assert _titles(c, "/crm/invoices", filter="open") == under_way - {credit["title"]}


def test_a_line_of_the_invoices_says_if_its_file_is_ready(c: TestClient, queue: FakeQueue) -> None:
    invoice = new_invoice(c, invoice_client(c))
    for _ in ("a draft", "issued"):
        page = c.get(f"/crm/invoices/{invoice}").json()
        [line] = c.get("/crm/invoices").json()["items"]
        assert line["file_status"] == page["file_status"]
        issued(c, invoice) if page["state"] == "draft" else None
