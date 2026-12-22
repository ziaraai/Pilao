"""The files of a DCE in « Tous les DCE » (ADR-067): sent one by one, unpacked, listed by type,
completed and removed, then given to the companies when the administrator says it is whole."""

import io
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
from app.db.models import DceUpload, DceVersion, Tender, TenderDce, TenderDceFile
from app.documents.archive import ArchiveLimits
from app.services import dce_collect, dce_share, dce_upload
from app.services.admin import dce_pieces
from tests.api.admin_helpers import activated_admin
from tests.api.test_admin_dce_library import (
    PAGE,
    PLACE,
    add,
    finish,
    last_audit,
    line,
    notice,
    page,
    send,
    titles,
)
from tests.api.test_dce_share import Company, work
from tests.conftest import FakeQueue, FakeRobot, FakeScanner, MemoryStorage, Outbox
from tests.fixtures.fake_atexo import dce_zip

Factory = Callable[[], TestClient]
RC, CCTP, PLAN = b"%PDF-1.4 rc", b"%PDF-1.4 cctp", b"AC1032 plan"


@pytest.fixture
def admin(make_client: Factory, db: Session) -> TestClient:
    return activated_admin(make_client, db)[0]


@pytest.fixture
def tender(db: Session) -> Tender:
    found = notice(db, 4)
    db.commit()
    return found


@pytest.fixture
def one(make_client: Factory, outbox: Outbox, db: Session) -> Company:
    return Company(make_client, outbox, db, 1)


def zipped(*files: tuple[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for name, data in files:
            zf.writestr(name, data)
    return out.getvalue()


def locked_zip(name: str) -> bytes:
    """A ZIP whose only file asks for a password (the flag is enough)."""
    data = bytearray(zipped((name, b"secret")))
    data[6] |= 1  # local header
    data[data.index(b"PK\x01\x02") + 8] |= 1  # central directory
    return bytes(data)


def contents(admin: TestClient, tender: Tender) -> dict[str, Any]:
    res = admin.get(f"{PAGE}/{tender.id}")
    assert res.status_code == 200, res.text
    body: dict[str, Any] = res.json()
    return body


def listed(admin: TestClient, tender: Tender) -> list[tuple[str, str]]:
    return [(f["kind"], f["path"]) for f in contents(admin, tender)["files"]]


def file_id(admin: TestClient, tender: Tender, path: str) -> str:
    return next(str(f["id"]) for f in contents(admin, tender)["files"] if f["path"] == path)


def remove(admin: TestClient, tender: Tender, path: str) -> Any:
    return admin.delete(f"{PAGE}/{tender.id}/files/{file_id(admin, tender, path)}")


def package(client: TestClient, url: str) -> zipfile.ZipFile:
    """The ZIP behind a download link: no session is needed, the link is signed."""
    client.cookies.clear()
    res = client.get(url[url.index("/files/") :])
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "application/zip"
    return zipfile.ZipFile(io.BytesIO(res.content))


# ---------- what is there -------------------------------------------------------------------


def test_a_zip_is_unpacked_and_its_files_listed_by_type(
    admin: TestClient, tender: Tender, db: Session, storage: MemoryStorage
) -> None:
    assert contents(admin, tender)["files"] == []
    inner = zipped(("Lot 1/CCTP lot 1.pdf", CCTP))
    data = zipped(
        ("Plans/niveau 1.dwg", PLAN),
        ("26SERV02_RC.pdf", RC),
        ("BPU.xlsx", zipped(("xl/workbook.xml", b"<w/>"))),
        ("pieces.zip", inner),
        ("LISEZMOI.txt", b"bonjour"),
    )
    add(admin, tender, ("DCE 26SERV02.zip", data))
    body = contents(admin, tender)
    assert body["status"] == "draft" and body["notice"]["title"] == "Nettoyage 4"
    assert [(f["kind"], f["path"], f["size_bytes"]) for f in body["files"]] == [
        ("rc", "26SERV02_RC.pdf", len(RC)),
        ("cctp", "pieces.zip/Lot 1/CCTP lot 1.pdf", len(CCTP)),
        ("bpu", "BPU.xlsx", body["files"][2]["size_bytes"]),
        ("plan", "Plans/niveau 1.dwg", len(PLAN)),
        ("other", "LISEZMOI.txt", 7),
    ]
    assert all(f["note"] is None for f in body["files"])
    assert len(storage.objects) == 5  # the files, not the ZIP
    assert body["uploads"] == []


def test_a_file_no_name_tells_is_typed_by_its_first_page(admin: TestClient, tender: Tender) -> None:
    with zipfile.ZipFile(io.BytesIO(dce_zip())) as zf:
        reglement = zf.read("RC.pdf")
    add(admin, tender, ("document_4.pdf", reglement))
    assert listed(admin, tender) == [("rc", "document_4.pdf")]


def test_what_pilao_cannot_open_is_said(admin: TestClient, tender: Tender) -> None:
    rar = b"Rar!\x1a\x07\x01\x00" + b"\x00" * 64
    add(admin, tender, ("Annexes.rar", rar), ("Prix.zip", locked_zip("BPU.xlsx")), ("RC.pdf", RC))
    notes = {f["path"]: f["note"] for f in contents(admin, tender)["files"]}
    assert notes["RC.pdf"] is None
    assert notes["BPU.xlsx"] == "protégé par mot de passe"
    assert "ouvrez-la sur votre ordinateur" in notes["Annexes.rar"]


# ---------- one by one, forgotten, removed ----------------------------------------------------


def test_the_files_arrive_one_by_one_on_the_same_notice(
    admin: TestClient, tender: Tender, db: Session, storage: MemoryStorage
) -> None:
    add(admin, tender, ("RC.pdf", RC))
    add(admin, tender, ("CCTP.pdf", CCTP), ("niveau 1.dwg", PLAN))
    assert listed(admin, tender) == [
        ("rc", "RC.pdf"),
        ("cctp", "CCTP.pdf"),
        ("plan", "niveau 1.dwg"),
    ]
    # sent again: once; another document of the same name: both
    add(admin, tender, ("RC.pdf", RC), ("RC.pdf", b"%PDF-1.4 rc du lot 2"))
    assert [p for k, p in listed(admin, tender) if k == "rc"] == ["RC (2).pdf", "RC.pdf"]
    assert len(storage.objects) == 4
    [row] = page(admin)["manual"]  # begun: still to do, and it says so
    assert (row["started"], row["files"]) == (True, 4)
    assert page(admin)["done"] == []


def test_a_dropped_folder_keeps_its_folders(
    admin: TestClient, tender: Tender, storage: MemoryStorage
) -> None:
    same = b"%PDF-1.4 cadre"
    add(admin, tender, ("Lot 1/DPGF.pdf", same), ("Lot 2/DPGF.pdf", same))
    add(admin, tender, ("Lot 2/Plans.zip", zipped(("niveau 1.dwg", PLAN))))
    add(admin, tender, ("../..\\Lot 3/./RC.pdf", RC))  # never out of the DCE
    assert listed(admin, tender) == [
        ("rc", "Lot 3/RC.pdf"),
        ("dpgf", "Lot 1/DPGF.pdf"),
        ("dpgf", "Lot 2/DPGF.pdf"),
        ("plan", "Lot 2/niveau 1.dwg"),
    ]
    # the same files again, from their ZIP or from the folder above: nothing more
    add(admin, tender, ("DCE.zip", zipped(("Lot 1/DPGF.pdf", same), ("Lot 3/RC.pdf", RC))))
    add(admin, tender, ("DCE/Lot 2/DPGF.pdf", same), ("RC.pdf", RC))
    assert len(listed(admin, tender)) == len(storage.objects) == 4


def test_a_file_is_removed(
    admin: TestClient, tender: Tender, db: Session, storage: MemoryStorage
) -> None:
    add(admin, tender, ("RC.pdf", RC), ("autre marché.pdf", b"%PDF-1.4 rien a voir"))
    assert remove(admin, tender, "autre marché.pdf").status_code == 204
    assert listed(admin, tender) == [("rc", "RC.pdf")] and len(storage.objects) == 1
    gone = admin.delete(f"{PAGE}/{tender.id}/files/{uuid.uuid4()}")
    assert gone.status_code == 404
    other = notice(db, 5)
    db.commit()
    elsewhere = admin.delete(f"{PAGE}/{other.id}/files/{file_id(admin, tender, 'RC.pdf')}")
    assert elsewhere.status_code == 404
    # the last one: the notice as if nothing had been done
    assert remove(admin, tender, "RC.pdf").status_code == 204
    assert line(db, tender) is None and storage.objects == {}
    assert page(admin)["manual"][0]["started"] is False


def test_the_last_file_of_a_whole_dce_sends_the_notice_back(
    admin: TestClient, tender: Tender, db: Session
) -> None:
    add(admin, tender, ("RC.pdf", RC))
    finish(admin, tender)
    assert remove(admin, tender, "RC.pdf").status_code == 204
    assert last_audit(db).action == "dce_library_file_removed"
    assert last_audit(db).meta == {"notice": "Nettoyage 4", "filename": "RC.pdf"}
    assert titles(page(admin)["manual"]) == ["Nettoyage 4"]


def test_each_file_downloads(admin: TestClient, tender: Tender, db: Session) -> None:
    add(admin, tender, ("Prix.zip", locked_zip("BPU.xlsx")), ("RC.pdf", RC))
    root = f"{PAGE}/{tender.id}/files"
    res = admin.get(f"{root}/{file_id(admin, tender, 'RC.pdf')}/download-url")
    assert res.status_code == 200 and "library/dce/" in res.json()["url"]
    assert "name=RC.pdf" in res.json()["url"]
    lost = admin.get(f"{root}/{file_id(admin, tender, 'BPU.xlsx')}/download-url")
    assert lost.status_code == 404  # never received: only its name is known


# ---------- what is refused --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "data", "said"),
    [
        ("DCE.zip", b"<!doctype html><html>captcha</html>", "une page du site"),
        ("retrait", b"\n <HTML><body>Session expir", "une page du site"),
        ("DCE.zip", dce_zip()[:300], "abîmé"),  # a download cut halfway
        ("RC.pdf", b"n'importe quoi", "abîmé"),
        ("vide.zip", zipped(), "ne contient aucun fichier"),
        ("virus.pdf", b"%PDF-1.4 EICAR-STANDARD-ANTIVIRUS-TEST-FILE", "virus"),
    ],
)
def test_a_file_refused_never_stops_the_others(
    admin: TestClient, tender: Tender, storage: MemoryStorage, name: str, data: bytes, said: str
) -> None:
    add(admin, tender, ("RC.pdf", RC + b" bon"), (name, data), ("CCTP.pdf", CCTP))
    body = contents(admin, tender)
    assert [f["path"] for f in body["files"]] == ["RC.pdf", "CCTP.pdf"]
    [refused] = body["uploads"]
    assert (refused["filename"], refused["status"]) == (name, "error")
    assert said in refused["error"]
    assert not [k for k in storage.objects if k.startswith("uploads/")]


def test_a_trapped_zip_leaves_nothing(
    admin: TestClient, tender: Tender, storage: MemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dce_pieces, "LIMITS", ArchiveLimits(max_members=2))
    add(admin, tender, ("DCE.zip", zipped(("a.pdf", RC), ("b.pdf", CCTP), ("c.pdf", PLAN))))
    [refused] = contents(admin, tender)["uploads"]
    assert "Trop de fichiers" in refused["error"] and storage.objects == {}


def test_the_storage_down_keeps_nothing(
    admin: TestClient, tender: Tender, db: Session, storage: MemoryStorage, queue: FakeQueue
) -> None:
    assert send(admin, tender, "RC.pdf", RC).status_code == 202
    storage.fail_put = True
    with pytest.raises(RuntimeError):
        queue.drain_uploads()
    assert line(db, tender) is None and storage.objects == {}


# ---------- « DCE complet » -------------------------------------------------------------------


def test_nothing_goes_to_the_companies_before_the_dce_is_whole(
    admin: TestClient, tender: Tender, one: Company, db: Session, queue: FakeQueue
) -> None:
    bid_id = one.follow(tender)
    assert finish(admin, tender).status_code == 409  # nothing to give yet
    add(admin, tender, ("RC.pdf", RC))
    assert queue.pending_shares == [] and one.library(bid_id) is None
    assert one.client.get(f"/tenders/{tender.id}/dce-url").status_code == 404
    add(admin, tender, ("CCTP.pdf", CCTP))
    assert finish(admin, tender).status_code == 204
    entry = last_audit(db)
    assert entry.action == "dce_library_deposited"
    assert entry.meta == {"notice": "Nettoyage 4", "files": 2}
    [row] = page(admin)["done"]
    assert (row["files"], row["origin"], row["filename"]) == (2, "manual", "DCE.zip")
    work(queue)
    [version] = one.versions(bid_id)
    assert version["origin"] == "library"
    assert sorted(f["path"] for f in version["files"]) == ["CCTP.pdf", "RC.pdf"]
    assert finish(admin, tender).status_code == 204  # clicked twice: nothing more
    assert queue.pending_shares == []


def test_the_dce_downloads_as_one_zip(
    admin: TestClient, tender: Tender, make_client: Factory, one: Company
) -> None:
    bid_id = one.follow(tender)
    add(admin, tender, ("DCE.zip", zipped(("Plans/niveau 1.dwg", PLAN), ("RC.pdf", RC))))
    finish(admin, tender)
    links = [
        admin.get(f"{PAGE}/{tender.id}/download-url").json()["url"],
        one.client.get(f"/tenders/{tender.id}/dce-url").json()["url"],
        one.client.get(f"/bids/{bid_id}/dce/library/download-url").json()["url"],
    ]
    for url in links:
        zf = package(make_client(), url)
        assert sorted(zf.namelist()) == ["Plans/niveau 1.dwg", "RC.pdf"]
        assert zf.read("Plans/niveau 1.dwg") == PLAN and zf.testzip() is None
    path = links[0][links[0].index("/files/") :]
    stranger = make_client()
    assert stranger.get(path.replace("e=", "e=9")).status_code == 410  # altered
    assert stranger.get(path.replace(str(line_id(path)), str(uuid.uuid4()))).status_code == 410


def line_id(path: str) -> str:
    return path.split("?")[0].rsplit("/", 1)[-1]


def test_a_dce_of_one_file_downloads_as_it_is(admin: TestClient, tender: Tender) -> None:
    add(admin, tender, ("DCE complet.pdf", RC))
    finish(admin, tender)
    url = admin.get(f"{PAGE}/{tender.id}/download-url").json()["url"]
    assert "library/dce/" in url and "name=DCE complet.pdf" in url


# ---------- completed after it was given ---------------------------------------------------------


def test_a_forgotten_file_reaches_the_dossiers_that_have_the_dce(
    admin: TestClient, tender: Tender, one: Company, db: Session, queue: FakeQueue
) -> None:
    bid_id = one.follow(tender)
    add(admin, tender, ("RC.pdf", RC))
    finish(admin, tender)
    work(queue)
    add(admin, tender, ("CCTP.pdf", CCTP), ("niveau 1.dwg", PLAN))
    entry = last_audit(db)
    assert entry.action == "dce_library_completed" and entry.meta["filename"] == "niveau 1.dwg"
    assert page(admin)["done"][0]["downloaded"] is False
    assert len(queue.pending_shares) == 1  # one copy for the two files
    work(queue)
    [version] = one.versions(bid_id)  # completed, not a new version
    assert sorted(f["path"] for f in version["files"]) == ["CCTP.pdf", "RC.pdf"]
    assert [s["path"] for s in version["skipped"]] == ["niveau 1.dwg"]  # a drawing: only listed
    assert dce_share.catch_up(db, queue) == 0  # nothing is copied again and again


def test_a_file_added_while_the_dossier_is_being_read_waits_its_turn(
    admin: TestClient, tender: Tender, one: Company, db: Session, queue: FakeQueue
) -> None:
    bid_id = one.follow(tender)
    add(admin, tender, ("RC.pdf", RC))
    finish(admin, tender)
    queue.drain_shares()  # copied, not read yet
    add(admin, tender, ("CCTP.pdf", CCTP))
    queue.drain_shares()
    assert [d for _, d in queue.delayed_shares] == [dce_share.BUSY_RETRY_SECONDS]
    queue.drain_dce()
    queue.pending_shares = [b for b, _ in queue.delayed_shares]
    work(queue)
    [version] = one.versions(bid_id)
    assert sorted(f["path"] for f in version["files"]) == ["CCTP.pdf", "RC.pdf"]


def test_a_dossier_with_its_own_dce_is_never_completed(
    admin: TestClient, tender: Tender, one: Company, db: Session, queue: FakeQueue
) -> None:
    bid_id = one.follow(tender)
    db.add(DceVersion(org_id=one.org_id, bid_id=uuid.UUID(bid_id), version=1, status="ready"))
    db.commit()
    add(admin, tender, ("RC.pdf", RC))
    finish(admin, tender)
    add(admin, tender, ("CCTP.pdf", CCTP))
    assert queue.pending_shares == [] and dce_share.catch_up(db, queue) == 0


def test_the_dossiers_missed_are_completed_by_the_regular_pass(
    admin: TestClient, tender: Tender, one: Company, db: Session, queue: FakeQueue
) -> None:
    bid_id = one.follow(tender)
    add(admin, tender, ("RC.pdf", RC))
    finish(admin, tender)
    work(queue)
    add(admin, tender, ("CCTP.pdf", CCTP))
    queue.pending_shares.clear()  # the worker was killed
    db.execute(update(dce_share.Job).values(status="done"))
    db.commit()
    assert dce_share.catch_up(db, queue) == 1
    work(queue)
    assert len(one.versions(bid_id)[0]["files"]) == 2


# ---------- the robot -----------------------------------------------------------------------------


def test_the_robots_dce_is_unpacked_too(
    admin: TestClient, db: Session, queue: FakeQueue, storage: MemoryStorage
) -> None:
    tender = notice(db, 5, PLACE)
    now = datetime.now(UTC)
    dce_collect.start(db, now + timedelta(hours=2), queue, now)
    queue.run_collect(FakeRobot())
    body = contents(admin, tender)
    assert body["status"] == "done" and body["notice"]["origin"] == "robot"
    assert [f["path"] for f in body["files"]] == ["RC.pdf", "CCTP.pdf"]
    assert len(storage.objects) == 2


def test_the_robot_leaves_a_dce_begun_by_hand(
    admin: TestClient, db: Session, queue: FakeQueue, storage: MemoryStorage
) -> None:
    tender = notice(db, 5, PLACE)
    db.commit()
    add(admin, tender, ("RC.pdf", RC))
    now = datetime.now(UTC)
    dce_collect.start(db, now + timedelta(hours=2), queue, now)
    robot = FakeRobot()
    queue.run_collect(robot)
    assert robot.calls == [] and titles(page(admin)["manual"]) == ["Nettoyage 5"]

    # begun while the robot was there: its own DCE is dropped, the administrator's stays
    second = notice(db, 6, PLACE)
    db.commit()
    dce_collect.start(db, now + timedelta(hours=2), queue, now)
    queue.run_collect(FakeRobot(on_fetch=lambda: add(admin, second, ("RC.pdf", RC))))
    assert contents(admin, second)["status"] == "draft"
    assert listed(admin, second) == [("rc", "RC.pdf")] and len(storage.objects) == 2


# ---------- the DCE kept before (one ZIP, never opened) --------------------------------------------


def old_zip(db: Session, storage: MemoryStorage, tender: Tender, data: bytes) -> TenderDce:
    """As migration 0047 leaves a DCE kept until then."""
    key = f"library/dce/{uuid.uuid4()}"
    storage.objects[key] = data
    kept = TenderDce(
        tender_id=tender.id, status="done", attempts=0, origin="manual", filename="DCE_mairie.zip"
    )
    kept.fetched_at, kept.size_bytes = datetime.now(UTC), len(data)
    db.add(kept)
    db.flush()
    db.add(
        TenderDceFile(
            tender_dce_id=kept.id,
            path="DCE_mairie.zip",
            size_bytes=len(data),
            sha256="0" * 64,
            kind="other",
            storage_key=key,
            to_open=True,
        )
    )
    db.commit()
    return kept


def test_the_zips_kept_before_are_opened_by_the_regular_pass(
    admin: TestClient, tender: Tender, db: Session, storage: MemoryStorage, scanner: FakeScanner
) -> None:
    broken = notice(db, 6)
    old_zip(db, storage, tender, dce_zip())
    old_zip(db, storage, broken, b"PK\x03\x04 cut")
    [before] = contents(admin, tender)["files"]
    assert before["path"] == "DCE_mairie.zip" and "pas encore ouvert" in before["note"]
    dce_pieces.open_waiting(db, storage, scanner)
    assert [f["path"] for f in contents(admin, tender)["files"]] == ["RC.pdf", "CCTP.pdf"]
    [still] = contents(admin, broken)["files"]
    assert still["path"] == "DCE_mairie.zip" and "n'a pas pu l'ouvrir" in still["note"]
    assert len(storage.objects) == 3
    assert page(admin)["done"][0]["files"] in (1, 2)
    dce_pieces.open_waiting(db, storage, scanner)  # nothing more to do
    assert len(storage.objects) == 3


def test_a_dossier_that_has_the_old_zip_is_not_given_its_files_twice(
    admin: TestClient,
    tender: Tender,
    one: Company,
    db: Session,
    queue: FakeQueue,
    storage: MemoryStorage,
    scanner: FakeScanner,
) -> None:
    old_zip(db, storage, tender, dce_zip())
    bid_id = one.follow(tender)
    work(queue)
    assert len(one.versions(bid_id)[0]["files"]) == 2
    dce_pieces.open_waiting(db, storage, scanner)
    assert dce_share.catch_up(db, queue) == 0


# ---------- an upload cut, then taken up again -------------------------------------------------------


def test_an_upload_cut_goes_on_where_it_stopped(
    admin: TestClient,
    tender: Tender,
    db: Session,
    queue: FakeQueue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "dce_upload_part_bytes", 1000)
    data = b"%PDF-1.4" + b"7" * 2500
    base, root = f"{PAGE}/{tender.id}/uploads", f"{PAGE}/uploads"
    file = {"name": "RC.pdf", "size": len(data), "modified": 1_766_000_000_000}

    def put(upload_id: str, n: int) -> None:
        part = data[n * 1000 : (n + 1) * 1000]
        assert admin.put(f"{root}/{upload_id}/parts/{n}", content=part).status_code == 204

    up = admin.post(base, json={"files": [file]}).json()
    assert up["received"] == []
    put(up["id"], 0)
    put(up["id"], 1)
    # the page was closed: it says what is left halfway
    [cut] = contents(admin, tender)["uploads"]
    assert (cut["status"], cut["filename"]) == ("receiving", "RC.pdf")
    assert (cut["sent_bytes"], cut["size_bytes"]) == (2000, len(data))
    # the whole page says it too, once nothing has moved for a while (it may be another tab's)
    assert page(admin)["uploads"] == []
    db.execute(update(DceUpload).values(updated_at=datetime.now(UTC) - timedelta(minutes=3)))
    db.commit()
    assert [u["status"] for u in page(admin)["uploads"]] == ["receiving"]
    # the same file dropped again: only the rest is asked
    again = admin.post(base, json={"files": [file]}).json()
    assert (again["id"], again["received"]) == (up["id"], [0, 1])
    # another file of that name starts from the beginning, and the first one stays
    other = admin.post(base, json={"files": [{**file, "modified": 1}]}).json()
    assert other["id"] != up["id"] and other["received"] == []
    assert admin.delete(f"{root}/{other['id']}").status_code == 204
    put(up["id"], 2)
    assert admin.post(f"{root}/{up['id']}/complete").status_code == 202
    busy = admin.post(base, json={"files": [file]})
    assert busy.status_code == 409 and "vérification" in busy.json()["error"]["message"]
    queue.drain_uploads()
    assert listed(admin, tender) == [("rc", "RC.pdf")]


def test_several_files_are_on_their_way_together(
    admin: TestClient, tender: Tender, db: Session, storage: MemoryStorage
) -> None:
    base = f"{PAGE}/{tender.id}/uploads"
    first = admin.post(base, json={"files": [{"name": "RC.pdf", "size": 5}]}).json()
    second = admin.post(base, json={"files": [{"name": "CCTP.pdf", "size": 5}]}).json()
    assert first["id"] != second["id"]
    assert [u["filename"] for u in contents(admin, tender)["uploads"]] == ["RC.pdf", "CCTP.pdf"]
    # left there: a day later, forgotten
    late = datetime.now(UTC) + timedelta(hours=25)
    assert dce_upload.purge(db, storage, late) == 2
    assert db.scalars(select(DceUpload)).all() == []


# ---------- cleaning -----------------------------------------------------------------------------------


def test_a_dce_never_finished_is_cleaned_like_the_others(
    admin: TestClient, tender: Tender, db: Session, storage: MemoryStorage
) -> None:
    add(admin, tender, ("RC.pdf", RC))
    now = datetime.now(UTC)
    assert dce_collect.purge(db, storage, now + timedelta(days=33)) == 0
    assert dce_collect.purge(db, storage, now + timedelta(days=35)) == 1
    assert storage.objects == {} and db.scalar(select(TenderDceFile.id)) is None


def test_the_files_go_with_the_notice(
    admin: TestClient, tender: Tender, db: Session, storage: MemoryStorage
) -> None:
    add(admin, tender, ("RC.pdf", RC), ("CCTP.pdf", CCTP))
    finish(admin, tender)
    assert admin.delete(f"{PAGE}/{tender.id}").status_code == 204
    assert storage.objects == {} and db.scalar(select(TenderDceFile.id)) is None


def test_for_the_super_admin_only(tender: Tender, one: Company) -> None:
    root = f"{PAGE}/{tender.id}"
    somebody = f"{root}/files/{uuid.uuid4()}"
    assert one.client.get(root).status_code == 401
    assert one.client.post(f"{root}/finish").status_code == 401
    assert one.client.delete(somebody).status_code == 401
    assert one.client.get(f"{somebody}/download-url").status_code == 401
