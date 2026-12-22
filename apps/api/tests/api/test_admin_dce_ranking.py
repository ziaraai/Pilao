"""Which DCE to work first, and the administration's notifications (ADR-064)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.models import CompanyProfile, DceVersion, Organization, Tender, TenderMatch
from app.services import dce_collect
from tests.api.admin_helpers import activated_admin, seed_bid
from tests.api.test_admin_dce_library import PAGE, PLACE, deposit, notice, page, titles
from tests.conftest import FakeQueue, FakeRobot
from tests.fixtures.fake_atexo import dce_zip

Factory = Callable[[], TestClient]
BELL = "/admin/notifications"
WORKS = {"cpv_codes": ["45210000"]}


@pytest.fixture
def admin(make_client: Factory, db: Session) -> TestClient:
    return activated_admin(make_client, db)[0]


def company(db: Session, name: str, threshold: int = 60, **fields: Any) -> Organization:
    siren = f"{ord(name):09d}"
    org = Organization(name=name, siren=siren, siret=siren + "00001", **fields)
    db.add(org)
    db.flush()
    db.add(CompanyProfile(org_id=org.id, min_score_alert=threshold))
    db.flush()
    return org


def propose(db: Session, org: Organization, tender: Tender, **fields: Any) -> TenderMatch:
    match = TenderMatch(org_id=org.id, tender_id=tender.id, **fields)
    db.add(match)
    db.flush()
    return match


def bell(admin: TestClient) -> dict[str, Any]:
    res = admin.get(BELL)
    assert res.status_code == 200, res.text
    body: dict[str, Any] = res.json()
    return body


SEEN = {"viewed_at": datetime(2026, 12, 20, tzinfo=UTC)}


# ---------- the order -----------------------------------------------------------------------


def test_the_notices_come_in_the_order_to_work_them(admin: TestClient, db: Session) -> None:
    a, b = company(db, "A"), company(db, "B")
    late, urgent = notice(db, 2), notice(db, 20)
    later, proposed = notice(db, 4), notice(db, 12)
    asked_once, asked_twice = notice(db, 5), notice(db, 15)
    seed_bid(db, a.id, tender_id=urgent.id)
    propose(db, a, proposed, score=80)
    propose(db, a, later, score=59)  # under the company's own threshold: never sent to it
    propose(db, a, late, score=90, **SEEN)
    propose(db, a, asked_once, score=20, **SEEN)
    propose(db, a, asked_twice, **SEEN)
    propose(db, b, asked_twice, status="tracked")
    db.commit()

    body = page(admin)
    assert titles(body["manual"]) == [
        "Nettoyage 20",
        "Nettoyage 15",
        "Nettoyage 5",
        "Nettoyage 12",
        "Nettoyage 4",
        "Nettoyage 2",
    ]
    assert [r["rank"] for r in body["manual"]] == [
        "urgent", "asked", "asked", "proposed", "later", "late"
    ]  # fmt: skip
    first, second = body["manual"][:2]
    assert (first["dossiers"], first["viewers"], first["proposed"]) == (1, 0, 0)
    assert (second["dossiers"], second["viewers"], second["proposed"]) == (0, 2, 0)
    ranks = {"urgent": 1, "asked": 2, "proposed": 1, "later": 1, "late": 1}
    assert body["ranks"] == ranks

    only = page(admin, rank="asked")
    assert titles(only["manual"]) == ["Nettoyage 15", "Nettoyage 5"]
    assert only["ranks"] == ranks and only["counts"]["manual"] == 6  # the numbers stay whole
    assert admin.get(PAGE, params={"rank": "premier"}).status_code == 422


def test_what_does_not_count(admin: TestClient, db: Session) -> None:
    a, b = company(db, "A"), company(db, "B", suspended_at=datetime.now(UTC))
    tender = notice(db, 5)
    propose(db, a, tender, status="dismissed", score=90, **SEEN)  # not for them after all
    propose(db, b, tender, score=90, **SEEN)
    seed_bid(db, b.id, tender_id=tender.id)
    seed_bid(db, a.id, tender_id=tender.id, status="submitted")
    answered = seed_bid(db, a.id, tender_id=tender.id)
    db.add(DceVersion(org_id=a.id, bid_id=answered.id, version=1, status="ready"))
    db.commit()
    [row] = page(admin)["manual"]
    assert (row["rank"], row["dossiers"], row["viewers"], row["proposed"]) == ("later", 0, 0, 0)
    assert bell(admin) == {"count": 0, "items": []}


def test_the_other_sources_notice_counts_too(admin: TestClient, db: Session) -> None:
    a, b = company(db, "A"), company(db, "B")
    main = notice(db, 9, source="ted")
    twin = notice(db, 9, source_id="L-9b", duplicate_of=main.id)
    propose(db, a, main, **SEEN)
    propose(db, a, twin, **SEEN)
    propose(db, b, twin, **SEEN)
    seed_bid(db, b.id, tender_id=twin.id)
    db.commit()
    [row] = page(admin)["manual"]
    assert (row["dossiers"], row["viewers"]) == (1, 2)  # each company once


def test_a_waiting_dossier_brings_an_old_notice_back(admin: TestClient, db: Session) -> None:
    old = datetime.now(UTC) - timedelta(days=60)
    tender = notice(db, 5, published_at=old)
    notice(db, 6, published_at=old)
    db.commit()
    assert page(admin)["manual"] == []
    seed_bid(db, company(db, "A").id, tender_id=tender.id)
    db.commit()
    assert titles(page(admin, days=7)["manual"]) == ["Nettoyage 5"]


def test_a_notice_set_aside_before_a_client_took_it(admin: TestClient, db: Session) -> None:
    tender = notice(db, 5)
    db.commit()
    assert admin.post(f"{PAGE}/{tender.id}/skip").status_code == 204
    org = company(db, "A")
    seed_bid(db, org.id, tender_id=tender.id, created_at=datetime.now(UTC) + timedelta(seconds=5))
    db.commit()
    assert titles(page(admin)["manual"]) == ["Nettoyage 5"] and bell(admin)["count"] == 1


def test_set_aside_although_a_client_waits(admin: TestClient, db: Session) -> None:
    tender = notice(db, 5)
    seed_bid(db, company(db, "A").id, tender_id=tender.id)
    db.commit()
    assert admin.post(f"{PAGE}/{tender.id}/skip").status_code == 204
    assert page(admin)["counts"]["skipped"] == 1 and bell(admin)["count"] == 0
    # another client, then set aside again: the last word is the administrator's
    past = datetime.now(UTC) - timedelta(minutes=5)
    db.execute(text("update tender_dces set updated_at = :at"), {"at": past})
    db.commit()
    assert bell(admin)["count"] == 1
    assert admin.post(f"{PAGE}/{tender.id}/skip").status_code == 204
    assert bell(admin)["count"] == 0


def test_the_robot_follows_the_same_order(db: Session, queue: FakeQueue) -> None:
    soon, urgent = notice(db, 4, PLACE), notice(db, 20, PLACE)
    seed_bid(db, company(db, "A").id, tender_id=urgent.id)
    db.commit()
    now = datetime.now(UTC)
    dce_collect.start(db, now + timedelta(hours=2), queue, now)
    queue.run_collect(FakeRobot())
    states = {n.tender.id: n.state for n in dce_collect.open_notices(db, {"cleaning"}, now, None)}
    assert states == {urgent.id: "done", soon.id: "robot"}


# ---------- the bell ------------------------------------------------------------------------


def test_a_client_waiting_for_a_dce_rings(admin: TestClient, db: Session) -> None:
    a, b = company(db, "A"), company(db, "B")
    now = datetime.now(UTC)
    by_hand = notice(db, 9, title="École", published_at=now - timedelta(days=50), **WORKS)
    for_robot = notice(db, 6, PLACE)
    notice(db, 5)  # nobody waits for it
    closed = notice(db, 4, deadline_at=now - timedelta(hours=1))
    seed_bid(db, a.id, tender_id=by_hand.id, created_at=now - timedelta(hours=1))
    seed_bid(db, b.id, tender_id=by_hand.id, created_at=now - timedelta(hours=3))
    seed_bid(db, a.id, tender_id=for_robot.id)
    seed_bid(db, a.id, tender_id=closed.id)
    db.commit()

    body = bell(admin)
    assert body["count"] == 2
    robot, manual = body["items"]  # the nearest deadline first
    assert (robot["title"], robot["trade"], robot["robot"]) == ("Nettoyage 6", "cleaning", True)
    assert (manual["title"], manual["buyer_name"], manual["trade"]) == ("École", "Ville 9", "works")
    assert (manual["id"], manual["dossiers"], manual["robot"]) == (str(by_hand.id), 2, False)
    since = datetime.fromisoformat(manual["since"])
    assert abs(since - (now - timedelta(hours=3))) < timedelta(seconds=1)
    assert "org" not in str(body) and "Entreprise" not in str(body)

    assert deposit(admin, by_hand, ("DCE.zip", dce_zip())).status_code == 204
    assert [i["title"] for i in bell(admin)["items"]] == ["Nettoyage 6"]


def test_the_bell_stops_when_the_client_deposits_its_dce(admin: TestClient, db: Session) -> None:
    org = company(db, "A")
    bid = seed_bid(db, org.id, tender_id=notice(db, 5).id)
    db.commit()
    assert bell(admin)["count"] == 1
    db.add(DceVersion(org_id=org.id, bid_id=bid.id, version=1, status="pending"))
    db.commit()
    assert bell(admin)["count"] == 0
