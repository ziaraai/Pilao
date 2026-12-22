"""The DCE of « Tous les DCE » available to every company (ADR-064): in the notices, in the
dossiers already open on the notice and in the new ones."""

import io
import uuid
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Bid, DceVersion, File, Job, Organization, Tender, TenderDce, TenderMatch
from app.services import dce_collect
from app.services import dce_share as svc
from tests.api.admin_helpers import activated_admin, org_named, seed_bid
from tests.api.helpers import signed_in_client
from tests.api.test_admin_dce_library import PAGE, PLACE, deposit, notice
from tests.api.test_bids import deposit as client_deposit
from tests.conftest import FakeQueue, FakeRobot, FakeScanner, MemoryStorage, Outbox
from tests.fixtures.fake_atexo import dce_zip

Factory = Callable[[], TestClient]
RAR = b"Rar!\x1a\x07\x01\x00" + b"\x00" * 64


@pytest.fixture
def admin(make_client: Factory, db: Session) -> TestClient:
    return activated_admin(make_client, db)[0]


class Company:
    """A signed-in company to which notices are proposed."""

    def __init__(self, make_client: Factory, outbox: Outbox, db: Session, n: int = 1) -> None:
        self.client = signed_in_client(make_client, outbox, n)
        self.db, self.org_id = db, org_named(db, f"Entreprise {n}").id

    def match(self, tender: Tender, **fields: Any) -> TenderMatch:
        match = TenderMatch(org_id=self.org_id, tender_id=tender.id, **fields)
        self.db.add(match)
        self.db.commit()
        return match

    def follow(self, tender: Tender) -> str:
        self.match(tender)
        res = self.client.post(f"/tenders/{tender.id}/track")
        assert res.status_code == 201, res.text
        return str(res.json()["bid"]["id"])

    def versions(self, bid_id: Any) -> list[dict[str, Any]]:
        return self.client.get(f"/bids/{bid_id}/dce").json()  # type: ignore[no-any-return]

    def library(self, bid_id: Any) -> Any:
        res = self.client.get(f"/bids/{bid_id}/dce/source")
        assert res.status_code == 200, res.text
        return res.json()["library"]


@pytest.fixture
def one(make_client: Factory, outbox: Outbox, db: Session) -> Company:
    return Company(make_client, outbox, db, 1)


@pytest.fixture
def two(make_client: Factory, outbox: Outbox, db: Session) -> Company:
    return Company(make_client, outbox, db, 2)


def work(queue: FakeQueue) -> None:
    queue.drain_shares()
    queue.drain_dce()


# ---------- dossiers already open -----------------------------------------------------------


def test_a_dce_deposited_reaches_every_dossier_that_waits(
    admin: TestClient,
    one: Company,
    two: Company,
    db: Session,
    queue: FakeQueue,
    storage: MemoryStorage,
) -> None:
    tender = notice(db, 5)
    first, second = one.follow(tender), two.follow(tender)
    other = one.follow(notice(db, 6))
    assert queue.pending_shares == [] and one.library(first) is None

    zipped = dce_zip()
    assert deposit(admin, tender, ("DCE.zip", zipped)).status_code == 204
    coming = one.library(first)
    assert (coming["filename"], coming["coming"], coming["error"]) == ("DCE.zip", True, None)
    work(queue)

    for company, bid_id in ((one, first), (two, second)):
        [version] = company.versions(bid_id)
        assert (version["origin"], version["status"], version["version"]) == ("library", "ready", 1)
        assert version["files"]
        assert company.library(bid_id) is None  # it is in the dossier now
        version_row = db.get_one(DceVersion, uuid.UUID(version["id"]))
        [file] = db.scalars(select(File).where(File.id.in_(version_row.source_file_ids)))
        assert file.org_id == company.org_id  # its own copy
        copy = zipfile.ZipFile(io.BytesIO(storage.objects[file.storage_key]))
        inside = zipfile.ZipFile(io.BytesIO(zipped))
        assert {n: copy.read(n) for n in copy.namelist()} == {
            n: inside.read(n) for n in inside.namelist()
        }
    assert queue.pending_analyses == []  # « Lancer l'analyse » takes credits: the company's go
    assert one.versions(other) == []


def test_a_dossier_with_its_own_dce_is_left_alone(
    admin: TestClient, one: Company, db: Session, queue: FakeQueue
) -> None:
    tender = notice(db, 5)
    bid_id = one.follow(tender)
    assert client_deposit(one.client, bid_id, ("DCE.zip", dce_zip())).status_code == 202
    queue.drain_dce()
    deposit(admin, tender, ("autre.zip", dce_zip()))
    assert queue.pending_shares == [] and one.library(bid_id) is None
    # deposited by the company while the copy was waiting: same thing
    later = notice(db, 7)
    waiting = one.follow(later)
    deposit(admin, later, ("DCE.zip", dce_zip()))
    client_deposit(one.client, waiting, ("le-mien.zip", dce_zip()))
    work(queue)
    assert [v["origin"] for v in one.versions(waiting)] == ["deposit"]


def test_the_companys_own_dce_wins_a_race(
    admin: TestClient,
    one: Company,
    db: Session,
    queue: FakeQueue,
    storage: MemoryStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Deposited while Pilao's copy goes through the antivirus."""
    tender = notice(db, 5)
    bid_id = one.follow(tender)
    deposit(admin, tender, ("DCE.zip", dce_zip()))
    check = svc.dce_svc._store_uploads

    def slow(*args: Any, **kw: Any) -> Any:
        stored = check(*args, **kw)
        bid = db.get_one(Bid, uuid.UUID(bid_id))
        db.add(DceVersion(org_id=bid.org_id, bid_id=bid.id, version=1, status="ready"))
        db.commit()
        return stored

    monkeypatch.setattr(svc.dce_svc, "_store_uploads", slow)
    before = len(storage.objects)
    queue.drain_shares()
    assert [v["origin"] for v in one.versions(bid_id)] == ["deposit"]
    assert len(storage.objects) == before  # no copy left behind
    assert one.library(bid_id) is None


def test_the_dossiers_left_behind_are_caught_up_once(
    admin: TestClient, one: Company, two: Company, db: Session, queue: FakeQueue
) -> None:
    """A DCE kept before the sharing existed, a company back from a suspension, the other
    source's notice paired later: no event gave these dossiers their DCE."""
    tender = notice(db, 5)
    bid_id = one.follow(tender)
    now = datetime.now(UTC)
    org = db.get_one(Organization, one.org_id)
    org.suspended_at = now
    db.commit()
    deposit(admin, tender, ("DCE.zip", dce_zip()))
    two.follow(notice(db, 6))  # no DCE for this one
    assert svc.catch_up(db, queue) == 0
    org.suspended_at = None
    db.commit()
    assert svc.catch_up(db, queue) == 1
    assert svc.catch_up(db, queue) == 0  # on its way
    work(queue)
    assert [v["origin"] for v in one.versions(bid_id)] == ["library"]


def test_a_copy_refused_is_not_asked_again_and_again(
    admin: TestClient, one: Company, db: Session, queue: FakeQueue
) -> None:
    tender = notice(db, 5)
    bid_id = one.follow(tender)
    deposit(admin, tender, ("DCE.rar", RAR))
    work(queue)
    assert svc.catch_up(db, queue) == 0
    deposit(admin, tender, ("DCE.zip", dce_zip()))  # the administrator sends a ZIP instead
    work(queue)
    assert [v["origin"] for v in one.versions(bid_id)] == ["library"]


@pytest.mark.parametrize(
    "change",
    [
        {"status": "submitted"},
        {"status": "dropped"},
        {"kind": "consultation"},
    ],
)
def test_only_an_open_answer_waits_for_a_dce(
    admin: TestClient, one: Company, db: Session, queue: FakeQueue, change: dict[str, str]
) -> None:
    tender = notice(db, 5)
    seed_bid(db, one.org_id, tender_id=tender.id, **change)
    db.commit()
    deposit(admin, tender, ("DCE.zip", dce_zip()))
    assert queue.pending_shares == []


def test_a_suspended_company_gets_nothing(
    admin: TestClient, one: Company, db: Session, queue: FakeQueue
) -> None:
    tender = notice(db, 5)
    one.follow(tender)
    db.get_one(Organization, one.org_id).suspended_at = datetime.now(UTC)
    db.commit()
    deposit(admin, tender, ("DCE.zip", dce_zip()))
    assert queue.pending_shares == []


def test_the_robots_dce_too(
    one: Company, db: Session, queue: FakeQueue, storage: MemoryStorage
) -> None:
    bid_id = one.follow(notice(db, 5, PLACE))
    now = datetime.now(UTC)
    dce_collect.start(db, now + timedelta(hours=2), queue, now)
    queue.run_collect(FakeRobot())
    work(queue)
    [version] = one.versions(bid_id)
    assert version["origin"] == "library"


# ---------- new dossiers --------------------------------------------------------------------


def test_a_new_dossier_opens_with_its_dce(
    admin: TestClient, one: Company, db: Session, queue: FakeQueue
) -> None:
    tender = notice(db, 5)
    db.commit()
    deposit(admin, tender, ("DCE.zip", dce_zip()))
    bid_id = one.follow(tender)
    assert one.library(bid_id)["coming"] is True
    assert one.client.post(f"/tenders/{tender.id}/track").status_code == 201  # clicked twice
    assert len(queue.pending_shares) == 1
    work(queue)
    assert [v["origin"] for v in one.versions(bid_id)] == ["library"]


def test_the_other_sources_notice_shares_its_dce(
    admin: TestClient, one: Company, two: Company, db: Session, queue: FakeQueue
) -> None:
    """The same contract at TED and BOAMP: one DCE for both notices."""
    main = notice(db, 5, source="ted")
    twin = notice(db, 6)
    db.commit()
    on_twin = one.follow(twin)
    twin.duplicate_of = main.id  # paired after the dossier was opened
    db.commit()
    deposit(admin, main, ("DCE.zip", dce_zip()))
    work(queue)
    assert [v["origin"] for v in one.versions(on_twin)] == ["library"]
    on_main = two.follow(main)
    work(queue)
    assert [v["origin"] for v in two.versions(on_main)] == ["library"]


# ---------- when it does not go through -----------------------------------------------------


def test_an_archive_pilao_does_not_read(
    admin: TestClient, one: Company, db: Session, queue: FakeQueue
) -> None:
    tender = notice(db, 5)
    bid_id = one.follow(tender)
    assert deposit(admin, tender, ("DCE.rar", RAR)).status_code == 204
    work(queue)
    assert one.versions(bid_id) == []
    library = one.library(bid_id)
    assert library["coming"] is False
    assert library["error"] == (
        "Pilao ne lit pas ce format (.rar) : téléchargez le DCE, puis déposez ses fichiers "
        "ci-dessous."
    )
    res = one.client.get(f"/bids/{bid_id}/dce/library/download-url")
    assert res.status_code == 200 and "name=DCE.rar" in res.json()["url"]


def test_the_copy_is_asked_again_by_hand(
    admin: TestClient,
    one: Company,
    db: Session,
    queue: FakeQueue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tender = notice(db, 5)
    bid_id = one.follow(tender)
    queue.down = True
    assert deposit(admin, tender, ("DCE.zip", dce_zip())).status_code == 204  # kept anyway
    library = one.library(bid_id)
    assert library["coming"] is False and library["error"] == svc.QUEUE_DOWN
    queue.down = False

    monkeypatch.setattr(get_settings(), "org_storage_quota_bytes", 10)
    assert one.client.post(f"/bids/{bid_id}/dce/library").status_code == 202
    work(queue)
    assert one.library(bid_id)["error"] == "Espace de stockage de l'organisation dépassé."
    monkeypatch.undo()
    assert one.client.post(f"/bids/{bid_id}/dce/library").status_code == 202
    work(queue)
    assert [v["origin"] for v in one.versions(bid_id)] == ["library"]
    again = one.client.post(f"/bids/{bid_id}/dce/library")
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_there"


def test_a_copy_left_for_dead_can_be_asked_again(
    admin: TestClient, one: Company, db: Session, queue: FakeQueue
) -> None:
    tender = notice(db, 5)
    bid_id = one.follow(tender)
    deposit(admin, tender, ("DCE.zip", dce_zip()))
    job = db.scalars(select(Job).where(Job.kind == svc.JOB_KIND)).one()
    job.created_at = datetime.now(UTC) - svc.ALIVE - timedelta(minutes=1)
    db.commit()
    assert one.library(bid_id)["coming"] is False
    queue.pending_shares.clear()  # the worker was killed
    assert one.client.post(f"/bids/{bid_id}/dce/library").status_code == 202
    work(queue)
    assert len(one.versions(bid_id)) == 1


def test_the_antivirus_down_is_tried_again(
    admin: TestClient, one: Company, db: Session, queue: FakeQueue, scanner: FakeScanner
) -> None:
    tender = notice(db, 5)
    bid_id = one.follow(tender)
    deposit(admin, tender, ("DCE.zip", dce_zip()))
    scanner.down = True
    work(queue)  # the last attempt: said in the dossier
    assert "antivirus" in one.library(bid_id)["error"]


def test_a_dossier_deleted_meanwhile(
    admin: TestClient, one: Company, db: Session, queue: FakeQueue
) -> None:
    tender = notice(db, 5)
    bid_id = one.follow(tender)
    deposit(admin, tender, ("DCE.zip", dce_zip()))
    assert one.client.delete(f"/bids/{bid_id}").status_code == 204
    work(queue)
    assert db.scalar(select(DceVersion.id)) is None


def test_a_dce_removed_from_the_library(
    admin: TestClient, one: Company, db: Session, queue: FakeQueue
) -> None:
    tender = notice(db, 5)
    bid_id = one.follow(tender)
    deposit(admin, tender, ("DCE.zip", dce_zip()))
    assert admin.delete(f"{PAGE}/{tender.id}").status_code == 204
    work(queue)  # removed before the copy: nothing happens
    assert one.versions(bid_id) == [] and one.library(bid_id) is None
    assert one.client.post(f"/bids/{bid_id}/dce/library").status_code == 404
    assert one.client.get(f"/bids/{bid_id}/dce/library/download-url").status_code == 404


# ---------- the notices ---------------------------------------------------------------------


def test_the_dce_downloads_from_the_notice(
    admin: TestClient, one: Company, two: Company, db: Session
) -> None:
    tender, without = notice(db, 5), notice(db, 6)
    match = one.match(tender)
    one.match(without)
    inside = zipfile.ZipFile(io.BytesIO(dce_zip())).infolist()
    deposit(admin, tender, ("DCE.zip", dce_zip()))
    items = {i["title"]: i["dce"] for i in one.client.get("/tenders").json()["items"]}
    assert items == {
        "Nettoyage 5": {"filename": "DCE.zip", "size_bytes": sum(i.file_size for i in inside)},
        "Nettoyage 6": None,
    }
    assert one.client.get("/dashboard").json()["best_tenders"][0]["dce"] is not None
    res = one.client.get(f"/tenders/{tender.id}/dce-url")
    assert res.status_code == 200 and "/files/dce/" in res.json()["url"]
    db.expire_all()
    assert match.viewed_at is not None
    assert one.client.get(f"/tenders/{without.id}/dce-url").status_code == 404
    # a notice this company was never shown
    assert two.client.get(f"/tenders/{tender.id}/dce-url").status_code == 404


def test_a_notice_opened_is_remembered_once(one: Company, two: Company, db: Session) -> None:
    tender = notice(db, 5)
    match = one.match(tender)
    assert one.client.post(f"/tenders/{tender.id}/view").status_code == 204
    db.expire_all()
    first = match.viewed_at
    assert first is not None
    assert one.client.post(f"/tenders/{tender.id}/view").status_code == 204
    db.expire_all()
    assert match.viewed_at == first
    assert two.client.post(f"/tenders/{tender.id}/view").status_code == 404
    # following a notice counts as opening it
    other = notice(db, 6)
    one.follow(other)
    db.expire_all()
    followed = db.scalars(select(TenderMatch).where(TenderMatch.tender_id == other.id)).one()
    assert followed.viewed_at is not None


def test_no_dossier_of_another_company(
    admin: TestClient, one: Company, two: Company, db: Session
) -> None:
    tender = notice(db, 5)
    bid_id = one.follow(tender)
    deposit(admin, tender, ("DCE.zip", dce_zip()))
    assert two.client.post(f"/bids/{bid_id}/dce/library").status_code == 404
    assert two.client.get(f"/bids/{bid_id}/dce/library/download-url").status_code == 404
    assert db.scalar(select(Bid.org_id)) == one.org_id
    assert db.scalar(select(TenderDce.status)) == "done"
