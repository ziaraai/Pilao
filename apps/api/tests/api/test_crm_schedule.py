"""Module CRM, lot 2 (ADR-059): a contract's rhythm and its visits made 8 weeks ahead."""

import uuid
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CrmContract, CrmVisit, CrmVisitAgent, Organization
from app.services import crm_visits
from tests.api.crm_helpers import Factory, crm_company, new_agent, new_client, paris_today
from tests.api.test_crm_contracts import contract_body, new_contract
from tests.conftest import Outbox


def slot(weekday: int, agents: list[str], start: str = "07:00", minutes: int = 120) -> dict:
    return {
        "weekday": weekday,
        "start_time": start,
        "duration_minutes": minutes,
        "agent_ids": agents,
    }


def set_schedule(c: TestClient, contract_id: str, *slots: dict, **fields: Any) -> dict:
    body = {"every_weeks": 1, "holidays": "keep", "slots": list(slots), **fields}
    res = c.put(f"/crm/contracts/{contract_id}/schedule", json=body)
    assert res.status_code == 200, res.text
    return dict(res.json())


def visits(db: Session) -> list[CrmVisit]:
    db.expire_all()
    return list(db.scalars(select(CrmVisit).order_by(CrmVisit.day)))


def contract_row(db: Session, contract_id: str) -> CrmContract:
    row = db.get(CrmContract, uuid.UUID(contract_id))
    assert row is not None
    return row


def twice_a_week(c: TestClient, **fields: Any) -> tuple[str, str]:
    karim = new_agent(c, "Karim Benali")
    contract = new_contract(c, new_client(c, "Syndic Les Tilleuls"), **fields)
    set_schedule(c, contract["id"], slot(0, [karim]), slot(3, [karim]))
    return str(contract["id"]), karim


def test_a_schedule_makes_eight_weeks_of_visits(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    contract = new_contract(c, new_client(c, "Syndic Les Tilleuls"))
    out = set_schedule(c, contract["id"], slot(0, [karim]), slot(3, [karim]))
    assert out["planned_minutes_per_month"] == 1040
    assert [s["weekday"] for s in out["slots"]] == [0, 3]
    assert c.get(f"/crm/contracts/{contract['id']}/schedule").json() == out
    rows = visits(db)
    assert 15 <= len(rows) <= 17  # twice a week for 8 weeks, depending on today
    today = paris_today()
    assert all(today <= v.day < today + timedelta(weeks=8) for v in rows)
    assert {v.day.weekday() for v in rows} == {0, 3}
    assert all(v.slot_id is not None and v.slot_date == v.day for v in rows)
    on = db.scalars(select(CrmVisitAgent.agent_id)).all()
    assert len(on) == len(rows) and {str(a) for a in on} == {karim}
    shown = c.get(f"/crm/contracts/{contract['id']}").json()
    assert (shown["every_weeks"], shown["holidays"]) == (1, "keep")


def test_every_two_weeks(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    contract = new_contract(c, new_client(c, "Syndic Les Tilleuls"))
    out = set_schedule(c, contract["id"], slot(1, [karim]), every_weeks=2)
    assert out["planned_minutes_per_month"] == 260
    rows = visits(db)
    assert len(rows) == 4
    assert all((b.day - a.day).days == 14 for a, b in pairwise(rows))


def test_generation_is_idempotent_and_runs_every_night(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    twice_a_week(c)
    first = len(visits(db))
    today = paris_today()
    assert crm_visits.plan_all(db, today) == 0
    assert crm_visits.plan_all(db, today) == 0
    assert len(visits(db)) == first
    assert crm_visits.plan_all(db, today + timedelta(days=7)) == 2  # one more week only
    assert len(visits(db)) == first + 2


def test_the_night_skips_a_suspended_company_or_one_without_crm(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    from tests.api.test_modules import set_modules

    c = crm_company(make_client, outbox, db)
    contract_id, _ = twice_a_week(c)
    first = len(visits(db))
    set_modules(db, "user1@example.fr", ["veille"])
    assert crm_visits.plan_all(db, paris_today() + timedelta(days=7)) == 0
    set_modules(db, "user1@example.fr", ["veille", "crm"])
    org = db.get_one(Organization, contract_row(db, contract_id).org_id)
    org.suspended_at = datetime.now(UTC)
    db.commit()
    assert crm_visits.plan_all(db, paris_today() + timedelta(days=7)) == 0
    assert len(visits(db)) == first


def test_a_new_schedule_keeps_moved_and_clocked_visits(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    contract = new_contract(c, new_client(c, "Syndic Les Tilleuls"))
    set_schedule(c, contract["id"], slot(0, [karim]))
    rows = [v for v in visits(db) if v.day > paris_today()]
    moved, clocked = rows[0], rows[1]
    moved.edited = True
    moved.day = moved.day + timedelta(days=1)
    db.scalars(
        select(CrmVisitAgent).where(CrmVisitAgent.visit_id == clocked.id)
    ).one().arrived_at = datetime.now(UTC)
    db.commit()
    kept = {moved.id, clocked.id}

    set_schedule(c, contract["id"], slot(2, [karim], start="08:00"))
    after = visits(db)
    assert kept <= {v.id for v in after}
    others = [v for v in after if v.id not in kept]
    assert others and all(v.day.weekday() == 2 for v in others)
    assert all(v.start_time.hour == 8 for v in others)

    # the same rhythm again: the moved visit is not made a second time on its first day
    set_schedule(c, contract["id"], slot(0, [karim]))
    days = [v.day for v in visits(db) if v.id not in kept]
    assert moved.slot_date not in days and clocked.day not in days


def test_no_visit_after_the_end_unless_tacit_renewal(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    end = paris_today() + timedelta(days=10)
    twice_a_week(c, ends_on=end.isoformat(), tacit_renewal=False)
    rows = visits(db)
    assert rows and all(v.day <= end for v in rows)
    assert len(rows) <= 4


def test_a_tacit_renewal_plans_past_the_end(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    end = paris_today() + timedelta(days=10)
    twice_a_week(c, ends_on=end.isoformat(), tacit_renewal=True)
    assert max(v.day for v in visits(db)) > end + timedelta(weeks=5)


def test_pausing_removes_future_visits_and_active_brings_them_back(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    contract_id, _ = twice_a_week(c)
    client_id = c.get(f"/crm/contracts/{contract_id}").json()["client_id"]
    first = len(visits(db))
    res = c.put(f"/crm/contracts/{contract_id}", json=contract_body(client_id, status="paused"))
    assert res.status_code == 200
    assert visits(db) == []
    res = c.put(f"/crm/contracts/{contract_id}", json=contract_body(client_id, status="active"))
    assert res.status_code == 200
    assert len(visits(db)) == first


def test_moving_the_end_date_replans(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    contract_id, _ = twice_a_week(c)
    client_id = c.get(f"/crm/contracts/{contract_id}").json()["client_id"]
    end = paris_today() + timedelta(days=10)
    body = contract_body(client_id, ends_on=end.isoformat(), tacit_renewal=False)
    assert c.put(f"/crm/contracts/{contract_id}", json=body).status_code == 200
    assert all(v.day <= end for v in visits(db))


def test_holidays_are_skipped_by_default(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    contract = new_contract(c, new_client(c, "Syndic Les Tilleuls"), starts_on="2027-03-01")
    out = set_schedule(c, contract["id"], slot(0, [karim]), holidays="skip")
    assert out["holidays"] == "skip"
    assert visits(db) == []  # it starts after the 8 weeks to come
    made = crm_visits.generate(db, contract_row(db, contract["id"]), date(2027, 3, 22))
    db.commit()
    days = [v.day for v in visits(db)]
    assert made == len(days) and days[:2] == [date(2027, 3, 22), date(2027, 4, 5)]
    assert date(2027, 3, 29) not in days  # Easter Monday


def test_schedule_limits_and_foreign_agents(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    contract = new_contract(c, new_client(c, "Syndic Les Tilleuls"))
    url = f"/crm/contracts/{contract['id']}/schedule"

    def put(*slots: dict, **fields: Any) -> Any:
        return c.put(
            url, json={"every_weeks": 1, "holidays": "skip", "slots": list(slots), **fields}
        )

    assert put(*[slot(i % 7, [karim]) for i in range(15)]).status_code == 422
    assert put(slot(0, [karim], minutes=10)).status_code == 422
    assert put(slot(7, [karim])).status_code == 422
    assert put(slot(0, [karim]), every_weeks=53).status_code == 422
    assert put(slot(0, [karim]), holidays="move").status_code == 422
    c2 = crm_company(make_client, outbox, db, n=2)
    stranger = new_agent(c2, "Paul Durand")
    res = put(slot(0, [stranger]))
    assert res.status_code == 422 and res.json()["error"]["message"] == "Agent inconnu."
    gone = new_agent(c, "Léa Martin")
    assert c.delete(f"/crm/agents/{gone}").status_code == 204
    assert put(slot(0, [gone])).json()["error"]["message"] == "Agent inconnu."
    assert visits(db) == []


def test_a_one_off_visit(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    client = new_client(c, "Syndic Les Tilleuls", address_line="3 rue des Lilas", city="Lyon")
    contract = new_contract(c, client)
    day = paris_today() + timedelta(days=2)
    body = {
        "day": day.isoformat(),
        "start_time": "14:00",
        "duration_minutes": 180,
        "agent_ids": [karim],
        "office_note": "Vitres du hall",
    }
    res = c.post(f"/crm/contracts/{contract['id']}/visits", json=body)
    assert res.status_code == 201, res.text
    out = res.json()
    assert (out["day"], out["start_time"], out["state"]) == (
        day.isoformat(),
        "14:00:00",
        "upcoming",
    )
    assert out["client_name"] == "Syndic Les Tilleuls" and "Lyon" in out["address"]
    assert [a["name"] for a in out["agents"]] == ["Karim Benali"]
    row = visits(db)[0]
    assert row.slot_id is None and row.edited is False and row.office_note == "Vitres du hall"


def test_the_schedule_stays_in_its_company(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    contract_id, _ = twice_a_week(c)
    c2 = crm_company(make_client, outbox, db, n=2)
    url = f"/crm/contracts/{contract_id}"
    assert c2.get(f"{url}/schedule").status_code == 404
    body = {"every_weeks": 1, "holidays": "skip", "slots": []}
    assert c2.put(f"{url}/schedule", json=body).status_code == 404
    one = {"day": paris_today().isoformat(), "start_time": "07:00", "duration_minutes": 60}
    assert c2.post(f"{url}/visits", json={**one, "agent_ids": []}).status_code == 404
