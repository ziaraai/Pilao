"""Module CRM, lot 2 (ADR-059): the planning — today, a week, a visit moved, cancelled, clocked
again by the office, the products used."""

from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services import crm_visits
from app.services.documents import PARIS
from tests.api.crm_helpers import Factory, crm_company, new_agent, new_client, paris_today
from tests.api.test_crm_contracts import new_contract
from tests.conftest import Outbox


def paris(hour: int, minute: int = 0, days: int = 0) -> str:
    """An instant of today in Paris (or another day), as the browser sends it."""
    at = datetime.combine(paris_today() + timedelta(days=days), time(hour, minute), PARIS)
    return at.astimezone(UTC).isoformat()


def a_contract(c: TestClient) -> str:
    client = new_client(c, "Syndic Les Tilleuls", address_line="3 rue des Lilas", city="Lyon")
    return str(new_contract(c, client)["id"])


def a_visit(
    c: TestClient, contract: str, start: str = "07:00", days: int = 0, **fields: Any
) -> dict:
    body = {
        "day": (paris_today() + timedelta(days=days)).isoformat(),
        "start_time": start,
        "duration_minutes": 120,
        "agent_ids": [],
        **fields,
    }
    res = c.post(f"/crm/contracts/{contract}/visits", json=body)
    assert res.status_code == 201, res.text
    return dict(res.json())


def clock(c: TestClient, visit: str, agent: str, arrived: str | None, left: str | None) -> Any:
    return c.put(
        f"/crm/visits/{visit}/clock/{agent}", json={"arrived_at": arrived, "left_at": left}
    )


def test_today_counts_and_states(
    make_client: Factory, outbox: Outbox, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    contract = a_contract(c)
    late = a_visit(c, contract, "07:00", agent_ids=[karim])
    going = a_visit(c, contract, "08:00", agent_ids=[karim])
    over = a_visit(c, contract, "06:00", agent_ids=[karim])
    a_visit(c, contract, "10:00", days=1)  # tomorrow: not today
    cancelled = a_visit(c, contract, "11:00")
    assert c.post(f"/crm/visits/{cancelled['id']}/cancel").status_code == 200
    assert clock(c, going["id"], karim, paris(8, 5), None).status_code == 200
    assert clock(c, over["id"], karim, paris(6), paris(7, 30)).status_code == 200
    monkeypatch.setattr(crm_visits, "_now", lambda: datetime.fromisoformat(paris(9)))

    today = c.get("/crm/visits/today").json()
    assert today["day"] == paris_today().isoformat()
    assert (today["count"], today["done"], today["in_progress"], today["late"]) == (3, 1, 1, 1)
    states = {v["id"]: v["state"] for v in today["visits"]}
    assert states[late["id"]] == "late" and states[going["id"]] == "in_progress"
    assert states[over["id"]] == "done" and states[cancelled["id"]] == "cancelled"
    assert [v["start_time"] for v in today["visits"]][:3] == ["06:00:00", "07:00:00", "08:00:00"]


def test_moving_a_visit_marks_it_edited(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim, lea = new_agent(c, "Karim Benali"), new_agent(c, "Léa Martin")
    v = a_visit(c, a_contract(c), agent_ids=[karim], days=2)
    day = (paris_today() + timedelta(days=3)).isoformat()
    body = {
        "day": day,
        "start_time": "09:30",
        "duration_minutes": 90,
        "agent_ids": [lea],
        "office_note": "Code 1234",
    }
    res = c.put(f"/crm/visits/{v['id']}", json=body)
    assert res.status_code == 200, res.text
    out = res.json()
    assert (out["day"], out["start_time"], out["edited"]) == (day, "09:30:00", True)
    assert [a["name"] for a in out["agents"]] == ["Léa Martin"]
    assert out["office_note"] == "Code 1234"
    eleven = [new_agent(c, f"Agent {i}") for i in range(11)]
    too_many = c.put(f"/crm/visits/{v['id']}", json={**body, "agent_ids": eleven})
    assert too_many.status_code == 422


def test_a_clocked_agent_stays_on_a_moved_visit(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim, lea = new_agent(c, "Karim Benali"), new_agent(c, "Léa Martin")
    v = a_visit(c, a_contract(c), agent_ids=[karim])
    clock(c, v["id"], karim, paris(7), None)
    body = {"day": v["day"], "start_time": "07:00", "duration_minutes": 120, "agent_ids": [lea]}
    out = c.put(f"/crm/visits/{v['id']}", json=body).json()
    assert sorted(a["name"] for a in out["agents"]) == ["Karim Benali", "Léa Martin"]


def test_cancel_restore_done(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    v = a_visit(c, a_contract(c), days=1)
    url = f"/crm/visits/{v['id']}"
    assert c.post(f"{url}/cancel").json()["status"] == "cancelled"
    assert c.post(f"{url}/restore").json()["status"] == "planned"
    assert c.post(f"{url}/done").json()["status"] == "done"
    assert c.get(url).json()["state"] == "done"


def test_the_office_corrects_a_clock(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim, lea = new_agent(c, "Karim Benali"), new_agent(c, "Léa Martin")
    v = a_visit(c, a_contract(c), agent_ids=[karim])
    res = clock(c, v["id"], karim, paris(7), paris(9, 10))
    assert res.status_code == 200
    out = res.json()
    assert out["agents"][0]["corrected"] is True and out["worked_minutes"] == 130
    assert out["status"] == "done"  # everyone left
    assert clock(c, v["id"], karim, paris(9), paris(8)).status_code == 422
    assert clock(c, v["id"], karim, None, paris(8)).status_code == 422
    assert clock(c, v["id"], lea, paris(7), None).status_code == 404


def test_the_first_clock_starts_a_project(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    client = new_client(c, "Syndic Les Tilleuls")
    project = c.post("/crm/projects", json={"client_id": client, "title": "Vitrerie"}).json()
    body = {
        "day": paris_today().isoformat(),
        "start_time": "08:00",
        "duration_minutes": 240,
        "agent_ids": [karim],
    }
    v = c.post(f"/crm/projects/{project['id']}/visits", json=body).json()
    clock(c, v["id"], karim, paris(8), None)
    shown = c.get(f"/crm/projects/{project['id']}").json()
    assert shown["status"] == "in_progress"


def test_usages(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    v = a_visit(c, a_contract(c))
    product = c.post(
        "/crm/products", json={"name": "Détergent", "unit": "litre", "cost_cents": 450}
    ).json()["id"]
    url = f"/crm/visits/{v['id']}/usages"
    res = c.post(url, json={"product_id": product, "quantity": "2,5"})
    assert res.status_code == 422  # a decimal point, as the screen sends it
    res = c.post(url, json={"product_id": product, "quantity": "2.5"})
    assert res.status_code == 201, res.text
    usage = res.json()
    assert (usage["product_name"], usage["unit"], usage["quantity"]) == (
        "Détergent",
        "litre",
        "2.5",
    )
    assert usage["agent_name"] is None
    assert c.post(url, json={"product_id": product, "quantity": "0"}).status_code == 422
    assert c.get(f"/crm/visits/{v['id']}").json()["usages"][0]["quantity"] == "2.5"
    for _ in range(29):
        c.post(url, json={"product_id": product, "quantity": "1"})
    full = c.post(url, json={"product_id": product, "quantity": "1"})
    assert full.status_code == 422 and full.json()["error"]["code"] == "usages_full"
    assert c.delete(f"{url}/{usage['id']}").status_code == 204
    assert len(c.get(f"/crm/visits/{v['id']}").json()["usages"]) == 29
    old = c.post("/crm/products", json={"name": "Vieux", "unit": "l", "cost_cents": 1}).json()
    c.delete(f"/crm/products/{old['id']}")
    gone = c.post(url, json={"product_id": old["id"], "quantity": "1"})
    assert gone.status_code == 422 and gone.json()["error"]["message"] == "Produit inconnu."


def test_week_range_and_agent_filter(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    contract = a_contract(c)
    mine = a_visit(c, contract, days=1, agent_ids=[karim])
    a_visit(c, contract, days=3)
    a_visit(c, contract, days=9)
    start = paris_today()
    week = {"from": start.isoformat(), "to": (start + timedelta(days=6)).isoformat()}
    assert len(c.get("/crm/visits", params=week).json()) == 2
    only = c.get("/crm/visits", params={**week, "agent_id": karim}).json()
    assert [v["id"] for v in only] == [mine["id"]]
    long = {"from": start.isoformat(), "to": (start + timedelta(days=62)).isoformat()}
    assert c.get("/crm/visits", params=long).status_code == 422
    back = {"from": start.isoformat(), "to": (start - timedelta(days=1)).isoformat()}
    assert c.get("/crm/visits", params=back).status_code == 422


def test_a_contracts_visits(make_client: Factory, outbox: Outbox, db: Session) -> None:
    """The contract page lists its own next visits, not the other contracts'."""
    c = crm_company(make_client, outbox, db)
    contract = a_contract(c)
    other = a_contract(c)
    own = a_visit(c, contract, days=2)
    a_visit(c, other, days=2)
    start = paris_today()
    week = {"from": start.isoformat(), "to": (start + timedelta(days=6)).isoformat()}
    listed = c.get("/crm/visits", params={**week, "contract_id": contract}).json()
    assert [v["id"] for v in listed] == [own["id"]]


def test_visits_stay_in_their_company(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    v = a_visit(c, a_contract(c), agent_ids=[karim])
    product = c.post(
        "/crm/products", json={"name": "Détergent", "unit": "litre", "cost_cents": 450}
    ).json()["id"]
    usage = c.post(f"/crm/visits/{v['id']}/usages", json={"product_id": product, "quantity": "1"})
    c2 = crm_company(make_client, outbox, db, n=2)
    url = f"/crm/visits/{v['id']}"
    assert c2.get(url).status_code == 404
    body = {"day": v["day"], "start_time": "07:00", "duration_minutes": 60, "agent_ids": []}
    assert c2.put(url, json=body).status_code == 404
    for action in ("cancel", "restore", "done"):
        assert c2.post(f"{url}/{action}").status_code == 404
    assert clock(c2, v["id"], karim, paris(7), None).status_code == 404
    assert (
        c2.post(f"{url}/usages", json={"product_id": product, "quantity": "1"}).status_code == 404
    )
    assert c2.delete(f"{url}/usages/{usage.json()['id']}").status_code == 404
    assert c2.get("/crm/visits/today").json()["count"] == 0
    day = {"from": v["day"], "to": v["day"]}
    assert c2.get("/crm/visits", params=day).json() == []
