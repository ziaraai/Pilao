"""Module CRM, lot 2 (ADR-059): the one-off works (« chantiers ») and their dates."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CrmVisit
from tests.api.crm_helpers import Factory, crm_company, new_agent, new_client, paris_today
from tests.api.test_crm_quotes import lump, new_quote, stage
from tests.api.test_exports import FakeConverter
from tests.conftest import Outbox


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


def new_project(c: TestClient, client: str, **fields: Any) -> dict[str, Any]:
    body = {"client_id": client, "title": "Remise en état après travaux", **fields}
    res = c.post("/crm/projects", json=body)
    assert res.status_code == 201, res.text
    return dict(res.json())


def add_date(c: TestClient, project: str, days: int, **fields: Any) -> Any:
    body = {
        "day": (paris_today() + timedelta(days=days)).isoformat(),
        "start_time": "08:00",
        "duration_minutes": 240,
        "agent_ids": [],
        **fields,
    }
    return c.post(f"/crm/projects/{project}/visits", json=body)


def test_a_project_from_an_accepted_quote(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Syndic Les Tilleuls")
    quote = new_quote(c, client, lump(90000, label="Remise en état après travaux"))
    res = c.post(f"/crm/quotes/{quote['id']}/project")
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_accepted"
    assert stage(c, quote["id"], "accepted").status_code == 200
    first = c.post(f"/crm/quotes/{quote['id']}/project")
    assert first.status_code == 201 and first.json()["client_name"] == "Syndic Les Tilleuls"
    assert first.json()["title"] == quote["title"] and first.json()["status"] == "planned"
    assert first.json()["quote_id"] == quote["id"] and first.json()["visits"] == []
    again = c.post(f"/crm/quotes/{quote['id']}/project")
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]


def test_a_project_by_hand(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Syndic Les Tilleuls", address_line="3 rue des Lilas", city="Lyon")
    site = c.post(
        f"/crm/clients/{client}/sites",
        json={"name": "Bâtiment B", "address_line": "5 rue des Lilas", "city": "Lyon"},
    ).json()["id"]
    p = new_project(c, client, site_id=site, notes="  ")
    assert (p["site_name"], p["notes"], p["next_day"], p["worked_minutes"]) == (
        "Bâtiment B",
        None,
        None,
        0,
    )
    res = c.put(
        f"/crm/projects/{p['id']}",
        json={"client_id": client, "title": "Vitrerie", "notes": "Nacelle"},
    )
    assert res.status_code == 200 and res.json()["title"] == "Vitrerie"
    assert res.json()["site_id"] is None
    other = new_client(c, "Cabinet Martin")
    bad = c.post("/crm/projects", json={"client_id": other, "title": "X", "site_id": site})
    assert bad.status_code == 422
    assert c.post("/crm/projects", json={"client_id": client, "title": " "}).status_code == 422
    assert c.delete(f"/crm/clients/{other}").status_code in (200, 204)
    gone = c.post("/crm/projects", json={"client_id": other, "title": "X"})
    assert gone.status_code == 409 and gone.json()["error"]["code"] == "client_archived"


def test_project_dates_and_finish(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    p = new_project(c, new_client(c, "Syndic Les Tilleuls", address_line="3 rue des Lilas"))
    assert add_date(c, p["id"], 9).status_code == 201
    res = add_date(c, p["id"], 2, agent_ids=[karim], office_note="Clés chez le gardien")
    assert res.status_code == 201
    assert res.json()["title"] == p["title"] and res.json()["address"] == "3 rue des Lilas"
    shown = c.get(f"/crm/projects/{p['id']}").json()
    assert shown["next_day"] == (paris_today() + timedelta(days=2)).isoformat()
    assert [v["day"] for v in shown["visits"]] == sorted(v["day"] for v in shown["visits"])
    assert shown["visits"][0]["agents"][0]["name"] == "Karim Benali"

    done = c.post(f"/crm/projects/{p['id']}/finish")
    assert done.status_code == 200 and done.json()["status"] == "done"
    assert done.json()["next_day"] is None
    db.expire_all()
    assert {v.status for v in db.scalars(select(CrmVisit))} == {"cancelled"}
    assert add_date(c, p["id"], 3).status_code == 409  # a finished work takes no new date


def test_a_project_can_be_cancelled(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    p = new_project(c, new_client(c, "Syndic Les Tilleuls"))
    add_date(c, p["id"], 4)
    res = c.post(f"/crm/projects/{p['id']}/cancel")
    assert res.status_code == 200 and res.json()["status"] == "cancelled"
    assert res.json()["visits"][0]["status"] == "cancelled"


def test_projects_list_filters(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Syndic Les Tilleuls")
    other = new_client(c, "Cabinet Martin")
    new_project(c, client)
    done = new_project(c, other, title="Vitrerie")
    c.post(f"/crm/projects/{done['id']}/finish")
    assert len(c.get("/crm/projects").json()["items"]) == 2
    only = c.get("/crm/projects", params={"status": "done"}).json()["items"]
    assert [p["title"] for p in only] == ["Vitrerie"]
    mine = c.get("/crm/projects", params={"client_id": client}).json()["items"]
    assert [p["client_name"] for p in mine] == ["Syndic Les Tilleuls"]
    assert c.get("/crm/projects", params={"status": "nope"}).status_code == 422


def test_projects_stay_in_their_company(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Syndic Les Tilleuls")
    p = new_project(c, client)
    quote = new_quote(c, client, lump(90000))
    stage(c, quote["id"], "accepted")
    c2 = crm_company(make_client, outbox, db, n=2)
    url = f"/crm/projects/{p['id']}"
    assert c2.get("/crm/projects").json()["items"] == []
    assert c2.get(url).status_code == 404
    assert c2.put(url, json={"client_id": client, "title": "X"}).status_code == 404
    assert add_date(c2, p["id"], 2).status_code == 404
    assert c2.post(f"{url}/finish").status_code == 404
    assert c2.post(f"{url}/cancel").status_code == 404
    assert c2.post("/crm/projects", json={"client_id": client, "title": "X"}).status_code == 404
    assert c2.post(f"/crm/quotes/{quote['id']}/project").status_code == 404
