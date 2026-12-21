"""Module CRM, lot 2 (ADR-059): the agent's page, opened by a personal link without account —
their visits of the week, « J'arrive », « Je pars », a note, the products used."""

import json
import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CrmAgent, Organization
from app.services import crm_agent_link
from app.services.documents import PARIS
from tests.api.crm_helpers import (
    Factory,
    agent_link,
    crm_company,
    new_agent,
    new_client,
    paris_today,
    public_client,
)
from tests.api.test_crm_contracts import new_contract
from tests.api.test_modules import set_modules
from tests.conftest import Outbox


def a_visit(c: TestClient, owner: str, agents: list[str], days: int = 0, **fields: Any) -> str:
    """A visit of a contract (or a work: ``owner`` starts with "p:")."""
    body = {
        "day": (paris_today() + timedelta(days=days)).isoformat(),
        "start_time": "07:00",
        "duration_minutes": 120,
        "agent_ids": agents,
        **fields,
    }
    url = (
        f"/crm/projects/{owner[2:]}/visits"
        if owner.startswith("p:")
        else f"/crm/contracts/{owner}/visits"
    )
    res = c.post(url, json=body)
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def team(c: TestClient) -> tuple[str, str, str]:
    """Karim and Nadia, and a contract of a client with a phone and an e-mail."""
    karim, nadia = new_agent(c, "Karim Benali", phone="06 11"), new_agent(c, "Nadia Roux")
    client = new_client(
        c,
        "Syndic Les Tilleuls",
        address_line="12 rue des Lilas",
        city="Lyon",
        phone="04 78 00 00 00",
        email="syndic@exemple.fr",
    )
    contract = new_contract(c, client, annual_price_cents=1_200_000)
    return karim, nadia, str(contract["id"])


def visit_of(page: dict, visit_id: str) -> dict:
    return next(v for d in page["days"] for v in d["visits"] if v["id"] == visit_id)


def test_the_agent_sees_their_week_without_prices(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim, nadia, contract = team(c)
    today = a_visit(c, contract, [karim, nadia], office_note="Clé chez le gardien")
    later = a_visit(c, contract, [karim], days=3)
    a_visit(c, contract, [nadia], days=1)
    a_visit(c, contract, [karim], days=8)
    gone = a_visit(c, contract, [karim], days=2)
    c.post(f"/crm/visits/{gone}/cancel")
    c.post("/crm/products", json={"name": "Détergent", "unit": "litre", "cost_cents": 450})
    token = agent_link(c, karim)

    page = public_client(make_client).get(f"/agent/{token}").json()
    assert page["agent_name"] == "Karim Benali"
    assert [v["id"] for d in page["days"] for v in d["visits"]] == [today, later]
    first = visit_of(page, today)
    assert (first["start_time"], first["end_time"]) == ("07:00:00", "09:00:00")
    assert first["client_name"] == "Syndic Les Tilleuls"
    assert first["address"] == "12 rue des Lilas, Lyon"
    assert first["colleagues"] == ["Nadia Roux"] and first["office_note"] == "Clé chez le gardien"
    assert (first["can_arrive"], first["can_leave"], first["can_note"]) == (True, False, False)
    assert visit_of(page, later)["can_arrive"] is False
    assert page["products"] == [
        {"id": page["products"][0]["id"], "name": "Détergent", "unit": "litre", "kind": "product"}
    ]
    text = json.dumps(page)
    for word in ("price", "cost", "margin", "phone", "email", "cents", "06 11", "04 78", "syndic@"):
        assert word not in text


def test_arrive_then_leave_once(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim, _, contract = team(c)
    v = a_visit(c, contract, [karim])
    phone = public_client(make_client)
    token = agent_link(c, karim)
    url = f"/agent/{token}/visits/{v}"
    first = phone.post(f"{url}/arrive")
    assert first.status_code == 200, first.text
    arrived = first.json()["my_arrived_at"]
    assert arrived and first.json()["can_leave"] is True and first.json()["can_note"] is True
    assert phone.post(f"{url}/arrive").json()["my_arrived_at"] == arrived  # a second press
    left = phone.post(f"{url}/leave").json()
    assert left["my_left_at"] and left["can_leave"] is False
    assert phone.post(f"{url}/leave").json()["my_left_at"] == left["my_left_at"]
    shown = c.get(f"/crm/visits/{v}").json()
    assert shown["status"] == "done" and shown["agents"][0]["corrected"] is False


def test_the_first_arrival_starts_a_project(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim, _, _ = team(c)
    client = new_client(c, "Cabinet Martin")
    project = c.post("/crm/projects", json={"client_id": client, "title": "Vitrerie"}).json()
    v = a_visit(c, f"p:{project['id']}", [karim])
    token = agent_link(c, karim)
    assert public_client(make_client).post(f"/agent/{token}/visits/{v}/arrive").status_code == 200
    assert c.get(f"/crm/projects/{project['id']}").json()["status"] == "in_progress"


def test_only_today_can_be_clocked(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim, _, contract = team(c)
    tomorrow = a_visit(c, contract, [karim], days=1)
    yesterday = a_visit(c, contract, [karim], days=-1)
    old = a_visit(c, contract, [karim], days=-2)
    at = datetime.combine(paris_today() - timedelta(days=1), time(22), PARIS).astimezone(UTC)
    c.put(f"/crm/visits/{yesterday}/clock/{karim}", json={"arrived_at": at.isoformat()})
    c.put(
        f"/crm/visits/{old}/clock/{karim}",
        json={"arrived_at": (at - timedelta(days=1)).isoformat()},
    )
    phone, token = public_client(make_client), agent_link(c, karim)
    res = phone.post(f"/agent/{token}/visits/{tomorrow}/arrive")
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_today"
    page = phone.get(f"/agent/{token}").json()
    assert visit_of(page, yesterday)["can_leave"] is True  # a departure after midnight
    assert old not in json.dumps(page)  # nothing from before yesterday
    assert phone.post(f"/agent/{token}/visits/{yesterday}/leave").status_code == 200
    assert phone.post(f"/agent/{token}/visits/{old}/leave").status_code == 409
    res = phone.post(f"/agent/{token}/visits/{tomorrow}/leave")
    assert res.status_code == 409


def test_note_and_usages(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim, _, contract = team(c)
    v = a_visit(c, contract, [karim])
    product = c.post(
        "/crm/products", json={"name": "Détergent", "unit": "litre", "cost_cents": 450}
    ).json()["id"]
    phone, token = public_client(make_client), agent_link(c, karim)
    url = f"/agent/{token}/visits/{v}"
    assert phone.put(f"{url}/note", json={"note": "Porte fermée"}).status_code == 409  # not arrived
    phone.post(f"{url}/arrive")
    res = phone.put(f"{url}/note", json={"note": "  Porte fermée  "})
    assert res.status_code == 200 and res.json()["agent_note"] == "Porte fermée"
    used = phone.post(f"{url}/usages", json={"product_id": product, "quantity": "2"})
    assert used.status_code == 201, used.text
    line = used.json()["usages"][0]
    assert (line["product_name"], line["unit"], line["quantity"]) == ("Détergent", "litre", "2")
    assert set(line) == {"id", "product_name", "unit", "quantity"}
    office = c.get(f"/crm/visits/{v}").json()
    assert (
        office["agent_note"] == "Porte fermée"
        and office["usages"][0]["agent_name"] == "Karim Benali"
    )
    assert phone.delete(f"{url}/usages/{line['id']}").status_code == 200
    c2 = crm_company(make_client, outbox, db, n=2)
    foreign = c2.post("/crm/products", json={"name": "X", "unit": "l", "cost_cents": 1}).json()[
        "id"
    ]
    res = phone.post(f"{url}/usages", json={"product_id": foreign, "quantity": "1"})
    assert res.status_code == 422 and res.json()["error"]["message"] == "Produit inconnu."
    mine = c.post(f"/crm/visits/{v}/usages", json={"product_id": product, "quantity": "1"}).json()
    assert phone.delete(f"{url}/usages/{mine['id']}").status_code == 404  # the office's line


def test_a_visit_of_someone_else_is_404(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim, nadia, contract = team(c)
    hers = a_visit(c, contract, [nadia])
    c2 = crm_company(make_client, outbox, db, n=2)
    stranger = new_agent(c2, "Paul Durand")
    theirs = a_visit(c2, str(new_contract(c2, new_client(c2, "Autre"))["id"]), [stranger])
    phone, token = public_client(make_client), agent_link(c, karim)
    for visit in (hers, theirs, str(uuid.uuid4())):
        url = f"/agent/{token}/visits/{visit}"
        assert phone.post(f"{url}/arrive").status_code == 404
        assert phone.post(f"{url}/leave").status_code == 404
        assert phone.put(f"{url}/note", json={"note": "x"}).status_code == 404


@pytest.mark.parametrize(
    ("shift", "kept"),
    [
        (timedelta(minutes=-40), True),
        (timedelta(minutes=10), False),  # in the future
        (timedelta(days=-1), False),  # another day than the visit's
    ],
)
def test_a_clock_sent_late_keeps_the_time_of_the_press(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
    shift: timedelta,
    kept: bool,
) -> None:
    c = crm_company(make_client, outbox, db)
    karim, _, contract = team(c)
    v = a_visit(c, contract, [karim])
    now = datetime.combine(paris_today(), time(10), PARIS).astimezone(UTC)
    monkeypatch.setattr(crm_agent_link, "_now", lambda: now)
    at = now + shift
    res = public_client(make_client).post(
        f"/agent/{agent_link(c, karim)}/visits/{v}/arrive", json={"at": at.isoformat()}
    )
    assert res.status_code == 200, res.text
    got = datetime.fromisoformat(res.json()["my_arrived_at"])
    assert got == (at if kept else now)


def test_a_departure_after_midnight_sent_late(
    make_client: Factory, outbox: Outbox, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = crm_company(make_client, outbox, db)
    karim, _, contract = team(c)
    v = a_visit(c, contract, [karim], days=-1, start_time="21:00", duration_minutes=240)
    evening = datetime.combine(paris_today() - timedelta(days=1), time(21), PARIS)
    c.put(f"/crm/visits/{v}/clock/{karim}", json={"arrived_at": evening.isoformat()})
    pressed = datetime.combine(paris_today(), time(0, 40), PARIS).astimezone(UTC)
    monkeypatch.setattr(crm_agent_link, "_now", lambda: pressed + timedelta(hours=2))
    res = public_client(make_client).post(
        f"/agent/{agent_link(c, karim)}/visits/{v}/leave", json={"at": pressed.isoformat()}
    )
    assert res.status_code == 200, res.text
    assert datetime.fromisoformat(res.json()["my_left_at"]) == pressed


def test_closed_links(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim, nadia, _ = team(c)
    phone = public_client(make_client)

    def closed(token: str) -> bool:
        res = phone.get(f"/agent/{token}")
        return res.status_code == 404 and res.json()["error"]["code"] == "link_closed"

    assert closed("nimportequoi")
    cut = agent_link(c, karim)
    assert c.delete(f"/crm/agents/{karim}/link").status_code == 204
    assert closed(cut)
    archived = agent_link(c, karim)
    c.delete(f"/crm/agents/{karim}")
    assert closed(archived)
    token = agent_link(c, nadia)
    assert not closed(token)
    set_modules(db, "user1@example.fr", ["veille"])
    assert closed(token)
    set_modules(db, "user1@example.fr", ["veille", "crm"])
    assert not closed(token)
    org = db.get_one(Organization, db.scalars(select(CrmAgent.org_id)).first())
    org.suspended_at = datetime.now(UTC)
    db.commit()
    assert closed(token)
    message = phone.get(f"/agent/{token}").json()["error"]["message"]
    assert message == "Ce lien ne fonctionne plus. Demandez un nouveau lien à votre responsable."
