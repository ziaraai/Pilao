"""Module CRM, lot 2 (ADR-059): the team, the agents' personal links and the products."""

import uuid
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_token
from app.db.models import CrmAgent, CrmContract, CrmSlot, CrmVisit, CrmVisitAgent
from tests.api.crm_helpers import (
    Factory,
    agent_link,
    crm_company,
    new_agent,
    new_client,
    paris_today,
)
from tests.api.test_crm_contracts import new_contract
from tests.conftest import Outbox


def test_agents_are_listed_edited_and_archived(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    a = new_agent(c, "Karim Benali", phone="06 12 34 56 78", qualification="Agent de service")
    listed = c.get("/crm/agents").json()
    assert listed[0]["phone"] == "06 12 34 56 78" and listed[0]["has_link"] is False
    res = c.put(f"/crm/agents/{a}", json={"name": "Karim Benali", "hourly_cost_cents": 2300})
    assert res.status_code == 200 and res.json()["hourly_cost_cents"] == 2300
    assert res.json()["phone"] is None  # the whole card is sent each time
    assert c.delete(f"/crm/agents/{a}").status_code == 204
    assert c.get("/crm/agents").json() == []
    assert c.get("/crm/agents", params={"archived": "true"}).json()[0]["archived"] is True


def test_agent_fields_are_checked(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    assert c.post("/crm/agents", json={"name": "  "}).status_code == 422
    assert c.post("/crm/agents", json={"name": "A", "hourly_cost_cents": 0}).status_code == 422
    res = c.post("/crm/agents", json={"name": " Léa ", "phone": " ", "qualification": ""})
    assert res.status_code == 201
    assert (res.json()["name"], res.json()["phone"], res.json()["qualification"]) == (
        "Léa",
        None,
        None,
    )


def test_the_link_is_shown_once_and_replaced(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    a = new_agent(c, "Karim Benali")
    made = c.post(f"/crm/agents/{a}/link").json()
    first = made["url"]
    (agent,) = [x for x in c.get("/crm/agents").json() if x["id"] == a]
    assert made["phone"] == agent["phone"]  # the SMS opens on it
    assert "/a/" in first and c.get("/crm/agents").json()[0]["has_link"] is True
    assert "url" not in c.get("/crm/agents").json()[0]
    second = c.post(f"/crm/agents/{a}/link").json()["url"]
    assert second != first
    row = db.scalars(select(CrmAgent)).one()
    assert row.link_token_hash == hash_token(second.rsplit("/", 1)[1])
    assert c.delete(f"/crm/agents/{a}/link").status_code == 204
    assert c.get("/crm/agents").json()[0]["has_link"] is False


def test_an_archived_agent_gets_no_link(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    a = new_agent(c, "Karim Benali")
    agent_link(c, a)
    assert c.delete(f"/crm/agents/{a}").status_code == 204
    row = db.scalars(select(CrmAgent)).one()
    assert row.link_token_hash is None  # archiving cuts the link
    res = c.post(f"/crm/agents/{a}/link")
    assert res.status_code == 409 and res.json()["error"]["code"] == "agent_archived"


def test_archiving_frees_slots_and_future_visits(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    a, b = new_agent(c, "Karim Benali"), new_agent(c, "Léa Martin")
    contract = new_contract(c, new_client(c, "Résidence Les Tilleuls"))
    row = db.get(CrmContract, uuid.UUID(contract["id"]))
    assert row is not None
    org, aid, bid = row.org_id, uuid.UUID(a), uuid.UUID(b)
    today = paris_today()
    slot = CrmSlot(
        org_id=org,
        contract_id=row.id,
        weekday=0,
        start_time=time(7),
        duration_minutes=120,
        agent_ids=[aid, bid],
    )
    db.add(slot)
    visits = {}
    for name, day in (("past", today - timedelta(days=3)), ("future", today + timedelta(days=3))):
        v = CrmVisit(
            org_id=org, contract_id=row.id, day=day, start_time=time(7), duration_minutes=120
        )
        db.add(v)
        db.flush()
        visits[name] = v
        db.add(CrmVisitAgent(org_id=org, visit_id=v.id, agent_id=aid))
    clocked = CrmVisit(
        org_id=org,
        contract_id=row.id,
        day=today + timedelta(days=4),
        start_time=time(7),
        duration_minutes=120,
    )
    db.add(clocked)
    db.flush()
    db.add(
        CrmVisitAgent(org_id=org, visit_id=clocked.id, agent_id=aid, arrived_at=datetime.now(UTC))
    )
    db.commit()

    assert c.delete(f"/crm/agents/{a}").status_code == 204
    db.expire_all()
    assert db.get(CrmSlot, slot.id).agent_ids == [bid]  # type: ignore[union-attr]
    on = {
        v
        for (v,) in db.execute(select(CrmVisitAgent.visit_id).where(CrmVisitAgent.agent_id == aid))
    }
    assert on == {visits["past"].id, clocked.id}  # the past and the clocked stay


def test_products(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    p = c.post("/crm/products", json={"name": "Détergent", "unit": "litre", "cost_cents": 450})
    assert p.status_code == 201 and p.json()["archived"] is False
    assert (
        c.post("/crm/products", json={"name": "X", "unit": "l", "cost_cents": -1}).status_code
        == 422
    )
    assert (
        c.post("/crm/products", json={"name": "X", "unit": " ", "cost_cents": 1}).status_code == 422
    )
    pid = p.json()["id"]
    res = c.put(
        f"/crm/products/{pid}", json={"name": "Détergent", "unit": "bidon 5 l", "cost_cents": 1900}
    )
    assert res.status_code == 200 and res.json()["unit"] == "bidon 5 l"
    assert c.delete(f"/crm/products/{pid}").status_code == 204
    assert c.get("/crm/products").json() == []
    assert c.get("/crm/products", params={"archived": "true"}).json()[0]["archived"] is True


def test_the_team_stays_in_its_company(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    a = new_agent(c, "Karim Benali")
    p = c.post("/crm/products", json={"name": "Détergent", "unit": "litre", "cost_cents": 450})
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get("/crm/agents").json() == []
    assert c2.get("/crm/products").json() == []
    assert c2.put(f"/crm/agents/{a}", json={"name": "X"}).status_code == 404
    assert c2.delete(f"/crm/agents/{a}").status_code == 404
    assert c2.post(f"/crm/agents/{a}/link").status_code == 404
    assert c2.delete(f"/crm/agents/{a}/link").status_code == 404
    pid = p.json()["id"]
    assert c2.put(f"/crm/products/{pid}", json={"name": "X", "unit": "l"}).status_code == 404
    assert c2.delete(f"/crm/products/{pid}").status_code == 404


def test_the_team_needs_the_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("veille",))
    assert c.get("/crm/agents").json()["error"]["code"] == "module_disabled"
    assert c.get("/crm/products").json()["error"]["code"] == "module_disabled"
