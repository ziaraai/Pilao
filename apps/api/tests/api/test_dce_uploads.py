"""A DCE sent in small parts, checked by the worker (ADR-065): most DCE carry plans, and one
request of 300 MB is cut by nginx, whatever Pilao accepts."""

import io
import random
import uuid
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import AuditLog, DceUpload, File, Organization, TenderDceFile
from app.services import dce_upload as svc
from app.services.org_data import erase_organization
from tests.api.admin_helpers import activated_admin
from tests.api.helpers import signed_in_client
from tests.api.test_admin_dce_library import PAGE, finish, line, notice, page, titles
from tests.conftest import FakeQueue, FakeScanner, MemoryStorage, Outbox
from tests.fixtures.fake_atexo import dce_zip

Factory = Callable[[], TestClient]
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
PART = 1000


@pytest.fixture(autouse=True)
def small_parts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "dce_upload_part_bytes", PART)


@pytest.fixture
def admin(make_client: Factory, db: Session) -> TestClient:
    return activated_admin(make_client, db)[0]


@pytest.fixture
def client(make_client: Factory, outbox: Outbox) -> TestClient:
    return signed_in_client(make_client, outbox)


def bid_of(client: TestClient) -> str:
    return str(client.post("/bids", json={"title": "École"}).json()["id"])


def announce(files: tuple[tuple[str, bytes], ...]) -> list[dict[str, Any]]:
    return [{"name": name, "size": len(data)} for name, data in files]


def send(client: TestClient, base: str, *files: tuple[str, bytes], **body: Any) -> Any:
    """What the page does; the answer of the first step refused, else of the last one."""
    start = client.post(base, json={"files": announce(files), **body})
    if start.status_code != 201:
        return start
    up = start.json()
    parts = [data[i : i + PART] for _, data in files for i in range(0, len(data), PART)]
    assert up["part_bytes"] == PART
    root = f"{PAGE}/uploads" if base.startswith(PAGE) else base
    for n, part in enumerate(parts):
        res = put(client, root, up["id"], n, part)
        assert res.status_code == 204, res.text
    return client.post(f"{root}/{up['id']}/complete")


def put(client: TestClient, root: str, upload_id: str, n: int, part: bytes) -> Any:
    return client.put(
        f"{root}/{upload_id}/parts/{n}",
        content=part,
        headers={"Content-Type": "application/octet-stream"},
    )


def of_notice(tender: Any) -> str:
    return f"{PAGE}/{tender.id}/uploads"


def of_bid(bid_id: str) -> str:
    return f"/bids/{bid_id}/dce/uploads"


def rows(db: Session) -> list[DceUpload]:
    db.expire_all()
    return list(db.scalars(select(DceUpload)))


def parts_left(storage: MemoryStorage) -> list[str]:
    return [k for k in storage.objects if k.startswith("uploads/")]


def heavy_zip() -> bytes:
    noise = random.Random(4).randbytes(3500)  # does not compress
    buffer = io.BytesIO(dce_zip())
    with zipfile.ZipFile(buffer, "a") as zf:
        zf.writestr("Plans/niveau 1.dwg", noise)
    return buffer.getvalue()


# ---------- « Tous les DCE » ----------------------------------------------------------------


def test_a_dce_arrives_in_parts_then_is_checked_by_the_worker(
    admin: TestClient, db: Session, storage: MemoryStorage, queue: FakeQueue
) -> None:
    tender = notice(db, 4)
    db.commit()
    zipped = heavy_zip()
    assert len(zipped) > 3 * PART
    assert send(admin, of_notice(tender), ("DCE 26SERV02.zip", zipped)).status_code == 202

    [checking] = page(admin)["uploads"]
    assert (checking["tender_id"], checking["title"]) == (str(tender.id), "Nettoyage 4")
    assert (checking["filename"], checking["status"]) == ("DCE 26SERV02.zip", "checking")
    assert titles(page(admin)["manual"]) == ["Nettoyage 4"]  # not kept yet

    queue.drain_uploads()
    assert rows(db) == [] and parts_left(storage) == []
    inside = zipfile.ZipFile(io.BytesIO(zipped))
    assert stored(db, storage) == {name: inside.read(name) for name in inside.namelist()}
    body = page(admin)
    assert body["uploads"] == [] and titles(body["manual"]) == ["Nettoyage 4"]
    assert body["manual"][0]["started"] is True  # not given to anyone yet
    assert finish(admin, tender).status_code == 204
    assert titles(page(admin)["done"]) == ["Nettoyage 4"]


def stored(db: Session, storage: MemoryStorage) -> dict[str, bytes]:
    """The files of the only DCE there is."""
    found = db.scalars(select(TenderDceFile)).all()
    assert len(storage.objects) == len(found)
    return {f.path: storage.objects[f.storage_key or ""] for f in found}


def test_several_files_in_one_sending(
    admin: TestClient, db: Session, storage: MemoryStorage, queue: FakeQueue
) -> None:
    tender = notice(db, 4)
    db.commit()
    plan = random.Random(1).randbytes(2300)
    sent = (("RC.pdf", b"%PDF-1.4 rc"), ("plan.dwg", plan))
    assert send(admin, of_notice(tender), *sent).status_code == 202
    assert page(admin)["uploads"][0]["filename"] == "2 fichiers"
    queue.drain_uploads()
    assert stored(db, storage) == dict(sent)


def test_a_refusal_of_the_antivirus_is_said_on_the_page(
    admin: TestClient, db: Session, storage: MemoryStorage, queue: FakeQueue
) -> None:
    tender = notice(db, 4)
    db.commit()
    bad = b"%PDF-1.4" + b"0" * 1500 + EICAR
    send(admin, of_notice(tender), ("DCE.pdf", bad))
    queue.drain_uploads()
    [refused] = page(admin)["uploads"]
    assert refused["status"] == "error" and "virus" in refused["error"]
    assert storage.objects == {}
    assert titles(page(admin)["manual"]) == ["Nettoyage 4"]
    # « Fermer »: forgotten; and the same file sent again replaces its refusal
    assert admin.delete(f"{PAGE}/uploads/{refused['id']}").status_code == 204
    assert page(admin)["uploads"] == []
    send(admin, of_notice(tender), ("DCE.pdf", bad))
    queue.drain_uploads()
    send(admin, of_notice(tender), ("RC.pdf", b"%PDF-1.4 rc"))  # another one: both are said
    queue.drain_uploads()
    assert [u["filename"] for u in page(admin)["uploads"]] == ["DCE.pdf"]
    send(admin, of_notice(tender), ("DCE.pdf", b"%PDF-1.4 the right one"))
    queue.drain_uploads()
    assert page(admin)["uploads"] == [] and set(stored(db, storage)) == {"RC.pdf", "DCE.pdf"}


def test_the_antivirus_down_is_tried_again(
    admin: TestClient,
    db: Session,
    storage: MemoryStorage,
    queue: FakeQueue,
    scanner: FakeScanner,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tender = notice(db, 4)
    db.commit()
    send(admin, of_notice(tender), ("DCE.zip", dce_zip()))
    [upload] = rows(db)
    scanner.down = True
    monkeypatch.setattr(svc, "will_retry", lambda: True)
    with pytest.raises(Exception, match="antivirus"):
        queue.drain_uploads()
    assert page(admin)["uploads"][0]["status"] == "checking" and parts_left(storage)
    scanner.down = False
    queue.pending_uploads.append(upload.id)
    queue.drain_uploads()
    assert page(admin)["uploads"] == [] and parts_left(storage) == []

    # the last try: said, nothing left behind
    monkeypatch.setattr(svc, "will_retry", lambda: False)
    scanner.down = True
    send(admin, of_notice(tender), ("DCE.zip", dce_zip()))
    queue.drain_uploads()
    assert page(admin)["uploads"][0]["status"] == "error" and parts_left(storage) == []


def test_what_is_refused_before_anything_is_sent(
    admin: TestClient, db: Session, storage: MemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    tender = notice(db, 4)
    db.commit()
    base = of_notice(tender)

    def refusal(files: list[dict[str, Any]]) -> tuple[int, str]:
        res = admin.post(base, json={"files": files})
        return res.status_code, res.json()["error"]["message"]

    monkeypatch.setattr(get_settings(), "max_dce_upload_bytes", 2 * 2**30)
    status, message = refusal(
        [{"name": "Plans.zip", "size": 2 * 2**30}, {"name": "RC.pdf", "size": 300 * 2**20}]
    )
    assert status == 413
    assert message == "Ce dépôt fait 2,3 Go (2 fichiers) : 2 Go maximum. Laissez des plans de côté."
    assert refusal([]) == (422, "Déposez au moins un fichier.")
    assert refusal([{"name": "a.pdf", "size": 1}] * 201)[0] == 422
    assert refusal([{"name": "RC.pdf", "size": 0}]) == (422, "« RC.pdf » est vide.")
    storage.free = 5 * 2**30  # the robot waits, a DCE of 177 Mo still goes, not one of 1,5 Go
    status, message = refusal([{"name": "Plans.zip", "size": 3 * 2**29}])
    assert status == 409 and "place" in message
    assert rows(db) == []
    small = {"files": [{"name": "DCE.zip", "size": 177 * 2**20}]}
    assert admin.post(base, json=small).status_code == 201
    storage.free = 2**30  # what is left is for the rest of the server
    assert refusal([{"name": "RC.pdf", "size": 10}])[0] == 409
    res = admin.post(f"{PAGE}/{uuid.uuid4()}/uploads", json={"files": [{"name": "a", "size": 1}]})
    assert res.status_code == 404


def test_each_part_has_the_size_expected(
    admin: TestClient, db: Session, storage: MemoryStorage, queue: FakeQueue
) -> None:
    tender = notice(db, 4)
    db.commit()
    data = b"%PDF-1.4" + b"1" * 1500
    up = admin.post(
        of_notice(tender), json={"files": [{"name": "RC.pdf", "size": len(data)}]}
    ).json()
    root = f"{PAGE}/uploads"
    assert put(admin, root, up["id"], 0, data[:999]).status_code == 422
    assert put(admin, root, up["id"], 2, b"x").status_code == 422  # there are two parts
    assert put(admin, root, up["id"], 0, data[:PART]).status_code == 204
    missing = admin.post(f"{root}/{up['id']}/complete")
    assert missing.status_code == 409 and queue.pending_uploads == []
    assert put(admin, root, up["id"], 1, b"0" * 508).status_code == 204
    assert put(admin, root, up["id"], 1, data[PART:]).status_code == 204  # sent again: replaced
    assert admin.post(f"{root}/{up['id']}/complete").status_code == 202
    assert put(admin, root, up["id"], 1, data[PART:]).status_code == 409  # too late
    assert admin.post(f"{root}/{up['id']}/complete").status_code == 202  # asked twice: once
    assert len(queue.pending_uploads) == 1
    queue.drain_uploads()
    assert line(db, tender) is not None and stored(db, storage) == {"RC.pdf": data}
    assert put(admin, root, str(uuid.uuid4()), 0, b"x").status_code == 404


def test_the_queue_down_is_said(
    admin: TestClient, db: Session, storage: MemoryStorage, queue: FakeQueue
) -> None:
    tender = notice(db, 4)
    db.commit()
    queue.down = True
    assert send(admin, of_notice(tender), ("DCE.zip", dce_zip())).status_code == 503
    assert rows(db) == [] and storage.objects == {}


# ---------- a company's dossier -------------------------------------------------------------


def test_a_company_deposits_its_dce_in_parts(
    client: TestClient, db: Session, storage: MemoryStorage, queue: FakeQueue
) -> None:
    bid_id = bid_of(client)
    assert client.get(of_bid(bid_id)).json() is None
    res = send(client, of_bid(bid_id), ("DCE.zip", heavy_zip()), mode="new", analyse=False)
    assert res.status_code == 202
    now = client.get(of_bid(bid_id)).json()
    assert (now["status"], now["error"]) == ("checking", None)
    # one deposit at a time
    again = client.post(of_bid(bid_id), json={"files": [{"name": "a.pdf", "size": 5}]})
    assert again.status_code == 409

    queue.drain_uploads()
    assert client.get(of_bid(bid_id)).json() is None and parts_left(storage) == []
    queue.drain_dce()
    [version] = client.get(f"/bids/{bid_id}/dce").json()
    assert (version["status"], version["origin"], version["version"]) == ("ready", "deposit", 1)
    assert queue.pending_analyses == []
    assert [s["path"] for s in version["skipped"]] == ["Plans/niveau 1.dwg"]
    assert db.scalar(select(AuditLog.user_id).where(AuditLog.action == "upload")) is not None

    # forgotten pieces complete it
    piece = ("CCAP.pdf", b"%PDF-1.4 ccap")
    assert send(client, of_bid(bid_id), piece, mode="add").status_code == 202
    queue.drain_uploads()
    queue.drain_dce()
    [version] = client.get(f"/bids/{bid_id}/dce").json()
    assert "CCAP.pdf" in [f["path"] for f in version["files"]]


def test_a_refused_deposit_is_said_in_the_dossier(
    client: TestClient, db: Session, storage: MemoryStorage, queue: FakeQueue
) -> None:
    bid_id = bid_of(client)
    # forgotten pieces need a DCE already read: said before anything is sent
    early = client.post(
        of_bid(bid_id), json={"files": [{"name": "a.pdf", "size": 5}], "mode": "add"}
    )
    assert early.status_code == 409
    send(client, of_bid(bid_id), ("page.html", b"<html>non</html>"))
    queue.drain_uploads()
    refused = client.get(of_bid(bid_id)).json()
    assert refused["status"] == "error" and "Format non accepté" in refused["error"]
    assert client.get(f"/bids/{bid_id}/dce").json() == [] and storage.objects == {}
    send(client, of_bid(bid_id), ("DCE.zip", dce_zip()))
    queue.drain_uploads()
    assert client.get(of_bid(bid_id)).json() is None


def test_no_room_in_the_company_s_space_is_said_before_anything_is_sent(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    bid_id = bid_of(client)
    monkeypatch.setattr(get_settings(), "org_storage_quota_bytes", 1000)
    res = client.post(of_bid(bid_id), json={"files": [{"name": "DCE.zip", "size": 1001}]})
    assert res.status_code == 413 and res.json()["error"]["code"] == "quota_exceeded"


def test_an_upload_belongs_to_its_company(
    client: TestClient, make_client: Factory, outbox: Outbox, admin: TestClient, db: Session
) -> None:
    bid_id = bid_of(client)
    up = client.post(of_bid(bid_id), json={"files": [{"name": "a.pdf", "size": 5}]}).json()
    other = signed_in_client(make_client, outbox, 2)
    theirs = bid_of(other)
    for bid in (bid_id, theirs):
        assert put(other, of_bid(bid), up["id"], 0, b"%PDF-").status_code == 404
        assert other.post(f"{of_bid(bid)}/{up['id']}/complete").status_code == 404
    second = bid_of(client)  # not through another dossier either
    assert put(client, of_bid(second), up["id"], 0, b"%PDF-").status_code == 404
    # nor through the administration, which only knows the public DCE
    assert put(admin, f"{PAGE}/uploads", up["id"], 0, b"%PDF-").status_code == 404
    assert admin.delete(f"{PAGE}/uploads/{up['id']}").status_code == 404
    assert page(admin)["uploads"] == []


# ---------- nothing left behind -------------------------------------------------------------


def started(client: TestClient, bid_id: str) -> str:
    up = client.post(of_bid(bid_id), json={"files": [{"name": "a.pdf", "size": 5}]}).json()
    assert put(client, of_bid(bid_id), up["id"], 0, b"%PDF-").status_code == 204
    return str(up["id"])


def test_an_upload_left_halfway_is_removed(
    client: TestClient, db: Session, storage: MemoryStorage, queue: FakeQueue
) -> None:
    left, dead = bid_of(client), bid_of(client)
    started(client, left)
    client.post(f"{of_bid(dead)}/{started(client, dead)}/complete")  # its worker was killed
    now = datetime.now(UTC)
    assert svc.purge(db, storage, now) == 0 and len(parts_left(storage)) == 2
    db.execute(update(DceUpload).values(updated_at=now - timedelta(hours=23)))
    db.commit()
    assert svc.purge(db, storage, now) == 1  # the check is over, the sending can still go on
    db.execute(update(DceUpload).values(updated_at=now - timedelta(hours=25)))
    db.commit()
    assert svc.purge(db, storage, now) == 1 and parts_left(storage) == []
    assert client.get(of_bid(left)).json() is None
    stopped = client.get(of_bid(dead)).json()
    assert stopped["status"] == "error" and "interrompue" in stopped["error"]
    db.execute(update(DceUpload).values(updated_at=now - timedelta(days=8)))  # the refusal, then
    db.commit()
    svc.purge(db, storage, now)
    assert rows(db) == []


def test_the_same_files_go_on_where_they_stopped(
    client: TestClient, db: Session, storage: MemoryStorage
) -> None:
    """A connection cut, the page closed: the parts already there are not sent again."""
    bid_id = bid_of(client)
    files = [{"name": "DCE.zip", "size": 2500, "modified": 17}]
    first = client.post(of_bid(bid_id), json={"files": files}).json()
    assert first["received"] == []
    assert put(client, of_bid(bid_id), first["id"], 1, b"x" * PART).status_code == 204
    again = client.post(of_bid(bid_id), json={"files": files}).json()
    assert (again["id"], again["received"]) == (first["id"], [1])
    # changed since on the computer, or meant for something else: from the beginning
    changed = [{**files[0], "modified": 18}]
    other = client.post(of_bid(bid_id), json={"files": changed}).json()
    assert other["id"] != first["id"] and other["received"] == []
    assert parts_left(storage) == []


def test_a_new_deposit_takes_the_place_of_the_one_left_halfway(
    client: TestClient, db: Session, storage: MemoryStorage
) -> None:
    bid_id = bid_of(client)
    started(client, bid_id)
    assert client.get(of_bid(bid_id)).json() is None  # nothing is being checked
    other = {"files": [{"name": "autre.pdf", "size": 5}]}
    assert client.post(of_bid(bid_id), json=other).status_code == 201
    assert len(rows(db)) == 1 and parts_left(storage) == []


def test_the_parts_go_with_the_dossier_and_with_the_company(
    client: TestClient, db: Session, storage: MemoryStorage, queue: FakeQueue
) -> None:
    bid_id = bid_of(client)
    upload_id = started(client, bid_id)
    client.post(f"{of_bid(bid_id)}/{upload_id}/complete")
    assert client.delete(f"/bids/{bid_id}").status_code == 204
    assert storage.objects == {}
    queue.drain_uploads()  # nothing to do any more
    started(client, bid_of(client))
    org_id = db.scalar(select(Organization.id))
    assert org_id is not None and erase_organization(db, org_id, storage, requested_at=None)
    assert storage.objects == {} and db.scalar(select(File.id)) is None
