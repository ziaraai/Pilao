"""The list of dossiers (ADR-102): where each one stands, put aside and put back, the state that
follows the work, and a quote sent to a client that is never lost with its dossier."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, Bid, CrmContract, Organization, Quote, TenderMatch
from app.services import dce_share
from app.services.dce_retrieval import _watched
from tests.api.crm_helpers import ALL, crm_company
from tests.api.helpers import signed_in_client
from tests.api.test_admin_dce_library import notice
from tests.api.test_bids import RC, Factory, new_bid, processed
from tests.api.test_dce_mail import mail, setup
from tests.api.test_dce_share import Company
from tests.api.test_dce_watch import NOW, World, retrieved
from tests.conftest import FakeQueue, FakeScanner, MemoryStorage, Outbox


def listed(c: TestClient) -> dict[str, dict[str, Any]]:
    return {b["title"]: b for b in c.get("/bids").json()}


def archive(c: TestClient, bid: Any) -> Any:
    return c.post(f"/bids/{bid}/archive")


# ---------- the list ------------------------------------------------------------------------


def test_each_dossier_says_where_it_stands(
    make_client: Factory, outbox: Outbox, queue: FakeQueue
) -> None:
    c = signed_in_client(make_client, outbox)
    read = new_bid(c, title="Écoles")
    new_bid(c, title="Mairie")
    processed(c, queue, read, ("RC.pdf", RC))
    rows = listed(c)
    assert (rows["Écoles"]["done"], rows["Écoles"]["waiting"]) == (["dce"], True)
    assert rows["Écoles"]["next_step"] == "Analyse du DCE en cours"
    assert (rows["Mairie"]["done"], rows["Mairie"]["next_step"]) == ([], "Déposer le DCE")
    assert rows["Mairie"]["archived_at"] is None


# ---------- put aside, put back -------------------------------------------------------------


def test_an_archived_dossier_leaves_the_work_and_comes_back(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    soon = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    bid = new_bid(c, title="Écoles", deadline_at=soon)
    assert [a["href"] for a in c.get("/dashboard").json()["actions"]] == [f"/dossiers/{bid}"]

    res = archive(c, bid)
    assert res.status_code == 200, res.text
    put_aside = res.json()["archived_at"]
    assert put_aside is not None and archive(c, bid).json()["archived_at"] == put_aside
    board = c.get("/dashboard").json()
    assert board["actions"] == [] and board["bids"] == []
    assert listed(c)["Écoles"]["archived_at"] == put_aside  # still in the list, apart
    assert c.get(f"/bids/{bid}").json()["archived_at"] == put_aside

    res = c.post(f"/bids/{bid}/restore")
    assert res.status_code == 200 and res.json()["archived_at"] is None
    assert [b["title"] for b in c.get("/dashboard").json()["bids"]] == ["Écoles"]
    done = db.scalars(select(AuditLog.action).where(AuditLog.entity_id == uuid.UUID(bid)))
    assert [a for a in done if a in ("archive", "restore")] == ["archive", "restore"]


def test_a_result_archived_still_counts_but_is_not_awaited(
    make_client: Factory, outbox: Outbox
) -> None:
    c = signed_in_client(make_client, outbox)
    for title, state in (("Gagné", "won"), ("Déposé", "submitted")):
        bid = new_bid(c, title=title)
        c.patch(f"/bids/{bid}", json={"status": state})
        archive(c, bid)
    results = c.get("/dashboard").json()["results"]
    assert (results["deposited"], results["won"], results["submitted"]) == (2, 1, 0)


def test_a_market_won_then_archived_asks_for_no_contract(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db, modules=ALL)
    bid = new_bid(c, title="Gagné")
    c.patch(f"/bids/{bid}", json={"status": "won"})

    def asked() -> bool:
        todo = c.get("/crm/dashboard").json()["todo"]
        return "won_without_contract" in [t["kind"] for t in todo]

    assert asked()
    archive(c, bid)
    assert not asked()


def test_another_company_neither_archives_nor_puts_back(
    make_client: Factory, outbox: Outbox
) -> None:
    mine, other = signed_in_client(make_client, outbox, 1), signed_in_client(make_client, outbox, 2)
    bid = new_bid(mine)
    assert archive(other, bid).status_code == 404
    assert other.post(f"/bids/{bid}/restore").status_code == 404


def test_the_robot_leaves_an_archived_dossier(
    make_client: Any, queue: FakeQueue, db: Session, outbox: Outbox
) -> None:
    world = World(make_client, outbox, db, 1)
    retrieved(world, queue)
    assert [b.id for b in _watched(db, NOW)] == [world.bid_id]
    archive(world.client, world.bid_id)
    db.expire_all()
    assert _watched(db, NOW) == []


def test_a_shared_dce_does_not_go_to_an_archived_dossier(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    one = Company(make_client, outbox, db, 1)
    bid = one.follow(notice(db, 5))
    assert len(db.execute(dce_share.waiting()).all()) == 1
    archive(one.client, bid)
    assert db.execute(dce_share.waiting()).all() == []


def test_an_email_does_not_go_to_an_archived_dossier(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    storage: MemoryStorage,
    conn: Connection,
) -> None:
    c, address, box = setup(make_client, outbox, conn, storage, FakeScanner(), queue)
    archive(c, new_bid(c, reference="26SERV02"))
    got = box.deliver(mail(address, subject="DCE 26SERV02"))
    assert got is not None and got.bid_id is None and got.suggested_bid_id is None
    assert len(c.get("/dce-mail/inbox").json()) == 1  # to be sorted by the company


def test_following_the_notice_again_puts_its_dossier_back(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    one = Company(make_client, outbox, db, 1)
    tender = notice(db, 5)
    bid = one.follow(tender)
    archive(one.client, bid)
    again = one.client.post(f"/tenders/{tender.id}/track")
    assert again.json()["bid"]["id"] == bid and again.json()["bid"]["archived_at"] is None


# ---------- the state follows the work ------------------------------------------------------


def test_working_on_a_dossier_puts_it_in_progress(make_client: Factory, outbox: Outbox) -> None:
    c = signed_in_client(make_client, outbox)
    bid = new_bid(c)
    assert c.get(f"/bids/{bid}").json()["status"] == "to_review"
    assert c.post(f"/bids/{bid}/documents/dc1").status_code == 201
    assert c.get(f"/bids/{bid}").json()["status"] == "in_progress"


@pytest.mark.parametrize("chosen", ["to_review", "dropped", "submitted"])
def test_a_state_chosen_by_hand_stays(make_client: Factory, outbox: Outbox, chosen: str) -> None:
    c = signed_in_client(make_client, outbox)
    bid = new_bid(c)
    c.patch(f"/bids/{bid}", json={"status": "in_progress"})
    c.patch(f"/bids/{bid}", json={"status": chosen})
    c.post(f"/bids/{bid}/documents/dc1")
    assert c.get(f"/bids/{bid}").json()["status"] == chosen


# ---------- a quote sent stays --------------------------------------------------------------


def with_quote(db: Session, c: TestClient, stage: str) -> tuple[str, Quote]:
    bid = new_bid(c, kind="consultation", title="Gymnases")
    row = db.get_one(Bid, uuid.UUID(bid))
    quote = Quote(org_id=row.org_id, bid_id=row.id, year=2026, seq=7, status="ready", stage=stage)
    db.add(quote)
    db.commit()
    return bid, quote


@pytest.mark.parametrize("stage", ["sent", "accepted", "lost"])
def test_a_dossier_whose_quote_was_sent_is_archived_not_deleted(
    make_client: Factory, outbox: Outbox, db: Session, stage: str
) -> None:
    c = crm_company(make_client, outbox, db, modules=ALL)
    bid, quote = with_quote(db, c, stage)
    res = c.delete(f"/bids/{bid}")
    assert (res.status_code, res.json()["error"]["code"]) == (409, "quote_sent")
    assert "archivez" in res.json()["error"]["message"].lower()
    db.expire_all()
    assert db.get(Quote, quote.id) is not None
    assert archive(c, bid).status_code == 200


def test_a_quote_said_to_be_sent_stays_too(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    """Without the CRM, « Déposé » on the dossier is the only word on the quote's way."""
    c = signed_in_client(make_client, outbox)
    bid, _ = with_quote(db, c, "draft")
    c.patch(f"/bids/{bid}", json={"status": "submitted"})
    assert c.delete(f"/bids/{bid}").json()["error"]["code"] == "quote_sent"


def test_a_draft_quote_goes_with_its_dossier_unless_something_came_out_of_it(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db, modules=ALL)
    bid, quote = with_quote(db, c, "draft")
    client = c.post("/crm/clients", json={"kind": "company", "name": "Donneur"}).json()
    contract = CrmContract(
        org_id=quote.org_id,
        client_id=uuid.UUID(client["id"]),
        year=2026,
        seq=1,
        base_number="C-2026-0001",
        title="Entretien",
        annual_price_cents=1000,
        starts_on=datetime.now(UTC).date(),
        quote_id=quote.id,
    )
    db.add(contract)
    db.commit()
    assert c.delete(f"/bids/{bid}").json()["error"]["code"] == "quote_used"
    contract.quote_id = None
    db.commit()
    assert c.delete(f"/bids/{bid}").status_code == 204
    db.expire_all()
    assert db.scalar(select(Quote.id).where(Quote.bid_id == uuid.UUID(bid))) is None


def test_deleting_a_dossier_gives_its_notice_back(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    one = Company(make_client, outbox, db, 1)
    bid = one.follow(notice(db, 5))
    assert one.client.delete(f"/bids/{bid}").status_code == 204
    db.expire_all()
    [match] = db.scalars(select(TenderMatch))
    assert (match.status, match.bid_id) == ("new", None)
    assert db.get(Organization, one.org_id) is not None
