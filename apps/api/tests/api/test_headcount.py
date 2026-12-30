"""The total headcount, given once, and the lines that count the same people twice (ADR-107)."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, HumanResource, Organization
from app.domain.missing import marker_key
from app.services.company_data import company_data
from tests.api.helpers import signed_in_client
from tests.api.test_document_answers import answer, line, new_bid
from tests.api.test_documents import generate, text_of
from tests.api.test_memoir import Factory
from tests.conftest import MemoryStorage, Outbox

PATH = "/profile/headcount"
TOTAL = marker_key("effectif total de l'entreprise")


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    client = signed_in_client(make_client, outbox)
    org = db.scalars(select(Organization)).one()
    org.headcount_range = "11"
    db.commit()
    return client


def team(c: TestClient, *lines: tuple[str, int]) -> list[str]:
    made = [
        c.post("/profile/human-resources", json={"qualification": name, "count": count}).json()
        for name, count in lines
    ]
    return [str(row["id"]) for row in made]


def shown(c: TestClient) -> dict[str, Any]:
    res = c.get(PATH)
    assert res.status_code == 200, res.text
    return dict(res.json())


def test_the_total_is_given_once_and_goes_into_the_documents(
    c: TestClient, db: Session, storage: MemoryStorage
) -> None:
    team(c, ("Agent de service", 9), ("Chef d'équipe", 2))
    before = shown(c)
    assert (before["total"], before["counted"], before["notice"]) == (None, 11, None)
    assert before["official_range"] == "10 à 19 salariés" and before["alike"] == []

    now = c.put(PATH, json={"total": 13}).json()
    assert (now["total"], now["counted"], now["notice"]) == (13, 11, None)
    assert db.scalars(select(AuditLog).where(AuditLog.action == "set_headcount")).one()

    bid = new_bid(c)
    dc2 = text_of(storage, db, generate(c, bid, "dc2")["file_id"])
    assert "Effectif total de l'entreprise : 13 personnes" in dc2 and "11 personnes" not in dc2
    assert "Tranche d'effectif" not in dc2
    staff = text_of(storage, db, generate(c, bid, "staff_list")["file_id"])
    assert "Effectif total de l'entreprise : 13 personnes" in staff and "Total\n11" not in staff

    assert c.put(PATH, json={"total": -1}).status_code == 422
    assert c.put(PATH, json={"total": None}).json()["total"] is None


def test_the_dc2_never_adds_people_who_may_be_counted_twice(
    c: TestClient, db: Session, storage: MemoryStorage
) -> None:
    team(c, ("Agent de propreté", 10), ("Agents de service", 15))
    assert "25 personnes" in shown(c)["notice"]
    bid = new_bid(c)
    doc = generate(c, bid, "dc2")
    text = text_of(storage, db, doc["file_id"])
    assert "25 personnes" not in text
    assert "effectif total de l'entreprise" in doc["to_complete"]
    assert "Tranche d'effectif (répertoire SIRENE) : 10 à 19 salariés" in text
    assert "effectif total de l'entreprise" in generate(c, bid, "staff_list")["to_complete"]
    asked = line(doc, TOTAL)
    assert asked["profile"] is True and asked["example"]

    docs = answer(c, bid, TOTAL, "13 salariés", keep=True)
    assert shown(c)["total"] == 13
    assert "13 personnes" in text_of(storage, db, docs["dc2"]["file_id"])
    assert "effectif total de l'entreprise" not in docs["staff_list"]["to_complete"]


def test_a_total_that_is_not_a_number_is_not_filed(c: TestClient) -> None:
    team(c, ("Agent de propreté", 10), ("Agents de service", 15))
    bid = new_bid(c)
    generate(c, bid, "dc2")
    res = c.put(
        f"/bids/{bid}/documents/answers",
        json={"answers": [{"key": TOTAL, "answer": "une dizaine", "keep": True}]},
    )
    assert res.status_code == 422 and res.json()["error"]["code"] == "not_for_profile"


def test_the_same_people_are_kept_in_one_line(c: TestClient, db: Session) -> None:
    ids = team(c, ("Agent de propreté", 10), ("Agents de service", 13), ("Chef d'équipe", 2))
    c.put(
        f"/profile/human-resources/{ids[0]}",
        json={"qualification": "Agent de propreté", "count": 10, "status": "8 CDI, 2 CDD"},
    )
    group = shown(c)["alike"]
    assert [[x["name"] for x in g] for g in group] == [["Agent de propreté", "Agents de service"]]
    assert [x["kept"] for x in group[0]] == [False, True]

    now = c.post(f"{PATH}/same", json={"ids": ids[:2]})
    assert now.status_code == 200, now.text
    assert now.json()["alike"] == [] and now.json()["counted"] == 15
    left = {r["qualification"]: r for r in c.get("/profile/human-resources").json()}
    assert set(left) == {"Agents de service", "Chef d'équipe"}
    assert left["Agents de service"]["status"] == "8 CDI, 2 CDD"  # what only the other one said
    # twice on the button, or a screen left open: nothing else goes away
    again = c.post(f"{PATH}/same", json={"ids": ids[:2]})
    assert again.status_code == 409 and again.json()["error"]["code"] == "stale"
    assert db.query(HumanResource).count() == 2


def test_other_people_are_no_longer_asked(c: TestClient) -> None:
    ids = team(c, ("Agent de propreté", 4), ("Agents de service", 8))
    now = c.post(f"{PATH}/apart", json={"ids": ids}).json()
    assert now["alike"] == [] and now["notice"] is None and now["counted"] == 12


def test_a_company_only_touches_its_own_team(
    c: TestClient, make_client: Factory, outbox: Outbox
) -> None:
    ids = team(c, ("Agent de propreté", 4), ("Agents de service", 8))
    other = signed_in_client(make_client, outbox, 2)
    assert shown(other)["alike"] == [] and shown(other)["counted"] == 0
    for action in ("same", "apart"):
        assert other.post(f"{PATH}/{action}", json={"ids": ids}).status_code == 409
        res = c.post(f"{PATH}/{action}", json={"ids": [ids[0], str(uuid.uuid4())]})
        assert res.status_code == 409
    assert len(shown(c)["alike"]) == 1


def test_the_memoir_knows_the_total(c: TestClient, db: Session) -> None:
    org = db.scalars(select(Organization)).one()
    db.info["org_id"] = org.id
    assert "headcount" not in company_data(db, org)["identity"]
    c.put(PATH, json={"total": 13})
    db.refresh(org)
    assert company_data(db, org)["identity"]["headcount"] == 13
