"""« Tous les DCE » (administration, ADR-063): the page, the deposits, « Tout télécharger »."""

import io
import re
import uuid
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import PlatformAuditLog, Tender, TenderDce, TenderDceFile
from app.services import dce_collect
from app.storage.antivirus import SCAN_SECONDS
from app.workers.queue import (
    FETCH_JOB_TIMEOUT_SECONDS,
    SHARE_JOB_TIMEOUT_SECONDS,
    UPLOAD_JOB_TIMEOUT_SECONDS,
    get_job_queue,
)
from tests.api.admin_helpers import activated_admin
from tests.api.helpers import signed_in_client
from tests.conftest import FakeQueue, FakeScanner, MemoryStorage, Outbox
from tests.fixtures.fake_atexo import dce_zip

Factory = Callable[[], TestClient]
PAGE = "/admin/dce-library"
PLACE = "https://www.marches-publics.gouv.fr/entreprise/consultation/{n}?orgAcronyme=a1b"
AWS = "https://www.marches-publics.info/mpiaws/index.cfm?IDM={n}"


def notice(db: Session, n: int, url: str | None = AWS, **fields: Any) -> Tender:
    now = datetime.now(UTC)
    values: dict[str, Any] = {
        "source": "boamp",
        "source_id": f"L-{n}",
        "title": f"Nettoyage {n}",
        "buyer_name": f"Ville {n}",
        "cpv_codes": ["90911200"],
        "documents_url": url.format(n=n) if url else None,
        "notice_url": f"https://www.boamp.fr/avis/{n}",
        "published_at": now - timedelta(days=2),
        "deadline_at": now + timedelta(days=n),
        "buyer_reference": "",  # asked to BOAMP: none
        **fields,
    }
    tender = Tender(**values)
    db.add(tender)
    db.flush()
    return tender


@pytest.fixture
def admin(make_client: Factory, db: Session) -> TestClient:
    return activated_admin(make_client, db)[0]


def page(admin: TestClient, **params: Any) -> dict[str, Any]:
    res = admin.get(PAGE, params=params)
    assert res.status_code == 200, res.text
    body: dict[str, Any] = res.json()
    return body


def titles(rows: list[dict[str, Any]]) -> list[str]:
    return [r["title"] for r in rows]


def send(admin: TestClient, tender: Tender, name: str, data: bytes) -> Any:
    """One file, as the page sends it (one part here); the first refusal, else the last answer."""
    start = admin.post(
        f"{PAGE}/{tender.id}/uploads", json={"files": [{"name": name, "size": len(data)}]}
    )
    if start.status_code != 201:
        return start
    up, size = start.json(), start.json()["part_bytes"]
    for n, at in enumerate(range(0, len(data), size)):
        res = admin.put(
            f"{PAGE}/uploads/{up['id']}/parts/{n}",
            content=data[at : at + size],
            headers={"Content-Type": "application/octet-stream"},
        )
        assert res.status_code == 204, res.text
    return admin.post(f"{PAGE}/uploads/{up['id']}/complete")


def queue_of(admin: TestClient) -> FakeQueue:
    app: Any = admin.app
    found: FakeQueue = app.dependency_overrides[get_job_queue]()
    return found


def add(admin: TestClient, tender: Tender, *files: tuple[str, bytes]) -> None:
    """Files sent one by one, then checked by the worker: a DCE begun, or completed."""
    queue = queue_of(admin)
    down, queue.down = queue.down, False
    for name, data in files:
        res = send(admin, tender, name, data)
        assert res.status_code == 202, res.text
    queue.drain_uploads()
    queue.down = down


def finish(admin: TestClient, tender: Tender) -> Any:
    return admin.post(f"{PAGE}/{tender.id}/finish")


def deposit(admin: TestClient, tender: Tender, *files: tuple[str, bytes]) -> Any:
    """The whole gesture: the files, then « DCE complet »."""
    add(admin, tender, *files)
    return finish(admin, tender)


def line(db: Session, tender: Tender) -> TenderDce | None:
    db.expire_all()
    return db.scalar(select(TenderDce).where(TenderDce.tender_id == tender.id))


def last_audit(db: Session) -> PlatformAuditLog:
    return db.scalars(select(PlatformAuditLog).order_by(PlatformAuditLog.at.desc())).first()  # type: ignore[return-value]


# ---------- the page ------------------------------------------------------------------------


def test_each_open_notice_stands_in_one_list(admin: TestClient, db: Session) -> None:
    now = datetime.now(UTC)
    notice(db, 5, buyer_reference="26-26")
    notice(db, 3, deadline_at=now + timedelta(days=4))  # the nearest deadline comes first
    notice(db, 4, PLACE)
    notice(db, 9, None, deadline_at=None)  # no link, no deadline: last
    notice(db, 10, deadline_at=now - timedelta(hours=1))  # closed
    notice(db, 11, published_at=now - timedelta(days=40))  # out of the period
    notice(db, 12, notice_type="award")
    notice(db, 13, cpv_codes=["45210000"], title="École")
    first = notice(db, 14, PLACE)
    notice(db, 15, duplicate_of=first.id)
    db.commit()

    body = page(admin)
    assert (body["trade"], body["days"]) == ("cleaning", 30)
    assert titles(body["manual"]) == ["Nettoyage 3", "Nettoyage 5", "Nettoyage 9"]
    assert titles(body["robot"]) == ["Nettoyage 4", "Nettoyage 14"]
    assert body["counts"] == {"manual": 3, "robot": 2, "done": 0, "skipped": 0}
    assert (body["done_bytes"], body["new"], body["collecting"]) == (0, 0, False)
    five = body["manual"][1]
    assert five["reference"] == "26-26" and five["buyer_name"] == "Ville 5"
    assert five["site"] == "AWS (marches-publics.info)"
    assert five["page_url"] == AWS.format(n=5)
    assert five["guide"][0] == "1. Cliquez sur « retirer le DCE en mode anonyme »."
    nine = body["manual"][2]
    assert nine["page_url"] is None and nine["notice_url"].endswith("/9")
    assert nine["site"] == "Sans lien vers le DCE" and nine["guide"][0].startswith("1. Trouvez")

    assert titles(page(admin, trade="works")["manual"]) == ["École"]
    assert len(page(admin, days=90)["manual"]) == 4
    assert admin.get(PAGE, params={"days": 12}).status_code == 422
    assert admin.get(PAGE, params={"trade": "jardin"}).status_code == 422


def test_the_other_sources_link_serves_when_it_is_better(admin: TestClient, db: Session) -> None:
    """The same contract on TED (home page only) and BOAMP (the consultation itself)."""
    main = notice(db, 4, "https://www.marches-publics.gouv.fr/", source="ted")
    notice(db, 5, PLACE, duplicate_of=main.id, buyer_reference="26-26")
    db.commit()
    [row] = page(admin)["robot"]
    assert row["page_url"] == PLACE.format(n=5) and row["reference"] == "26-26"


def test_a_trade_switched_off_is_left_to_the_hand(admin: TestClient, db: Session) -> None:
    notice(db, 4, PLACE)
    notice(db, 6, PLACE, cpv_codes=["45210000"])
    db.commit()
    before = page(admin, trade="works")
    assert before["counts"]["manual"] == 1  # BTP is off at first
    assert [(t["trade"], t["enabled"]) for t in before["trades"]] == [
        ("cleaning", True),
        ("works", False),
        ("others", False),
    ]
    assert admin.put(f"{PAGE}/trades/works", json={"enabled": True}).status_code == 204
    after = page(admin, trade="works")
    assert after["counts"]["robot"] == 1
    entry = last_audit(db)
    assert entry.action == "setting_changed"
    assert entry.meta == {
        "setting": "dce_library.works",
        "label": "Tous les DCE : robot, BTP",
        "from": False,
        "to": True,
    }
    assert admin.put(f"{PAGE}/trades/jardin", json={"enabled": True}).status_code == 422
    # the robot stopped for everyone stops here too
    assert admin.put("/admin/settings/dce-robot", json={"enabled": False}).status_code == 200
    stopped = page(admin)
    assert stopped["robot_enabled"] is False
    assert (stopped["counts"]["robot"], stopped["counts"]["manual"]) == (0, 1)


def test_for_the_super_admin_only(make_client: Factory, outbox: Outbox, db: Session) -> None:
    tender = notice(db, 4)
    db.commit()
    company = signed_in_client(make_client, outbox, 1)
    assert company.get(PAGE).status_code == 401
    assert company.get(f"{PAGE}/archive").status_code == 401
    assert send(company, tender, "DCE.zip", dce_zip()).status_code == 401
    assert finish(company, tender).status_code == 401
    assert company.get(f"{PAGE}/{tender.id}").status_code == 401
    assert company.get(f"{PAGE}/{tender.id}/download-url").status_code == 401
    some = f"{PAGE}/{tender.id}/files/{uuid.uuid4()}"
    assert company.get(f"{some}/download-url").status_code == 401
    assert company.delete(some).status_code == 401


# ---------- by hand -------------------------------------------------------------------------


def test_deposit_then_download(admin: TestClient, db: Session, storage: MemoryStorage) -> None:
    tender = notice(db, 4)
    db.commit()
    data = b"%PDF-1.4 rc"
    assert deposit(admin, tender, ("RC Lyon.pdf", data)).status_code == 204
    body = page(admin)
    assert body["counts"] == {"manual": 0, "robot": 0, "done": 1, "skipped": 0}
    assert (body["done_bytes"], body["new"]) == (len(data), 1)
    [row] = body["done"]
    assert (row["origin"], row["filename"], row["size_bytes"], row["files"]) == (
        "manual",
        "RC Lyon.pdf",
        len(data),
        1,
    )
    kept = line(db, tender)
    assert kept is not None and kept.deposited_by is not None
    [(key, stored)] = storage.objects.items()
    assert key.startswith("library/dce/") and stored == data
    url = admin.get(f"{PAGE}/{tender.id}/download-url").json()["url"]
    assert key in url and "RC Lyon.pdf" in url
    entry = last_audit(db)
    assert entry.action == "dce_library_deposited"
    assert entry.meta == {"notice": "Nettoyage 4", "files": 1}


def refusal(admin: TestClient, tender: Tender) -> str:
    """What the page says of the file sent last, once the worker looked at it."""
    queue_of(admin).drain_uploads()
    body = admin.get(f"{PAGE}/{tender.id}").json()
    [refused] = body["uploads"]
    assert refused["status"] == "error"
    return str(refused["error"])


@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("page.zip", b"<!doctype html><html>captcha</html>", "une page du site"),
        ("virus.pdf", b"%PDF-1.4 EICAR-STANDARD-ANTIVIRUS-TEST-FILE", "virus"),
    ],
)
def test_what_is_refused(
    admin: TestClient, db: Session, storage: MemoryStorage, name: str, data: bytes, message: str
) -> None:
    tender = notice(db, 4)
    db.commit()
    assert send(admin, tender, name, data).status_code == 202
    assert message in refusal(admin, tender)
    assert line(db, tender) is None and storage.objects == {}
    assert finish(admin, tender).status_code == 409
    assert send(admin, tender, "vide.zip", b"").status_code == 422  # said before it is sent


def test_other_archives_and_limits(
    admin: TestClient, db: Session, scanner: FakeScanner, monkeypatch: pytest.MonkeyPatch
) -> None:
    tender = notice(db, 4)
    db.commit()
    seven = b"7z\xbc\xaf\x27\x1c" + b"\0" * 30  # some buyers still send .7z or .rar
    assert deposit(admin, tender, ("DCE.7z", seven)).status_code == 204
    kept = line(db, tender)
    assert kept is not None and kept.filename == "DCE.7z"
    scanner.down = True
    send(admin, tender, "DCE.zip", dce_zip())
    assert "antivirus" in refusal(admin, tender)
    scanner.down = False
    monkeypatch.setattr(get_settings(), "max_dce_upload_bytes", 10)
    assert send(admin, tender, "DCE.zip", dce_zip()).status_code == 413
    still = line(db, tender)
    assert still is not None and still.filename == "DCE.7z"  # the first one stays


def test_a_heavy_dce_has_the_limit_of_a_dce(
    admin: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A DCE with its plans is far above the limit of one request: its parts are under it."""
    tender = notice(db, 4)
    db.commit()
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 2**20)
    monkeypatch.setattr(get_settings(), "dce_upload_part_bytes", 2**19)
    plan = b"%PDF-1.4" + b"0" * 3 * 2**20
    assert deposit(admin, tender, ("plans.pdf", plan)).status_code == 204
    # the other requests of the administration keep the ordinary one
    res = admin.put(f"{PAGE}/trades/cleaning", content=b"0" * 3 * 2**20)
    assert res.status_code == 413
    monkeypatch.setattr(get_settings(), "max_dce_upload_bytes", 2 * 2**20)
    res = send(admin, tender, "plans 2.pdf", plan)
    assert res.status_code == 413
    assert "2 Mo maximum" in res.json()["error"]["message"]


def test_the_server_lets_the_largest_dce_through() -> None:
    """The antivirus must accept a little more than Pilao's own limit, nginx a little more than
    one request alone (the pages send a DCE in small parts, ADR-065)."""
    server = Path(__file__).resolve().parents[4] / "infra" / "server"
    nginx = re.search(r"client_max_body_size (\d+)m;", (server / "nginx-plesk.conf").read_text())
    clam = re.findall(
        r"CLAMD_CONF_(?:StreamMaxLength|MaxFileSize): (\d+)M",
        (server / "docker-compose.yml").read_text(),
    )
    limit = get_settings().max_dce_upload_bytes // 2**20
    alone = get_settings().direct_dce_upload_bytes // 2**20
    assert (limit, alone, get_settings().dce_upload_part_bytes) == (1024, 256, 2 * 2**20)
    assert nginx is not None and int(nginx[1]) > alone + 1
    assert len(clam) == 2 and all(int(c) > limit for c in clam)


def test_the_antivirus_answers_before_the_waits_around_it_end() -> None:
    """clamd gives up first, then Pilao, then the worker's job: a slow scan never looks like an
    outage."""
    server = Path(__file__).parents[4] / "infra" / "server"
    clamd = re.search(r"CLAMD_CONF_MaxScanTime: (\d+)", (server / "docker-compose.yml").read_text())
    assert clamd is not None
    jobs = (UPLOAD_JOB_TIMEOUT_SECONDS, SHARE_JOB_TIMEOUT_SECONDS, FETCH_JOB_TIMEOUT_SECONDS)
    assert int(clamd[1]) / 1000 < SCAN_SECONDS < min(jobs)


def test_set_aside_and_back(admin: TestClient, db: Session, storage: MemoryStorage) -> None:
    tender = notice(db, 4)
    db.commit()
    assert admin.post(f"{PAGE}/{tender.id}/skip").status_code == 204
    assert last_audit(db).action == "dce_library_skipped"
    assert titles(page(admin)["skipped"]) == ["Nettoyage 4"]
    assert admin.delete(f"{PAGE}/{tender.id}").status_code == 204
    assert last_audit(db).action == "dce_library_reset"
    assert titles(page(admin)["manual"]) == ["Nettoyage 4"]
    # a file put on the wrong notice: removed, and the notice comes back
    deposit(admin, tender, ("DCE.zip", dce_zip()))
    assert admin.post(f"{PAGE}/{tender.id}/skip").status_code == 409  # its DCE is there
    assert admin.delete(f"{PAGE}/{tender.id}").status_code == 204
    assert storage.objects == {} and titles(page(admin)["manual"]) == ["Nettoyage 4"]
    assert admin.get(f"{PAGE}/{tender.id}/download-url").status_code == 404
    assert admin.post(f"{PAGE}/{uuid.uuid4()}/skip").status_code == 404
    unknown = Tender(id=uuid.uuid4())
    assert send(admin, unknown, "a.zip", dce_zip()).status_code == 404
    assert finish(admin, unknown).status_code == 404


def test_the_storage_down_keeps_nothing(
    admin: TestClient, db: Session, storage: MemoryStorage
) -> None:
    tender = notice(db, 4)
    db.commit()
    storage.fail_put = True
    with pytest.raises(RuntimeError):
        deposit(admin, tender, ("DCE.zip", dce_zip()))
    assert line(db, tender) is None


# ---------- « Tout télécharger » --------------------------------------------------------------


def archive(admin: TestClient, **params: Any) -> tuple[zipfile.ZipFile, str]:
    res = admin.get(f"{PAGE}/archive", params=params)
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "application/zip"
    return zipfile.ZipFile(io.BytesIO(res.content)), res.headers["content-disposition"]


def sheet(zf: zipfile.ZipFile) -> list[tuple[Any, ...]]:
    book = load_workbook(io.BytesIO(zf.read("liste.xlsx")))
    assert book.active is not None
    return [tuple(c.value for c in row) for row in book.active.iter_rows()]


def test_everything_in_one_zip(admin: TestClient, db: Session, storage: MemoryStorage) -> None:
    day = datetime.now(UTC) + timedelta(days=20)
    noon = day.replace(hour=11, minute=0, second=0, microsecond=0)
    one = notice(db, 1, title="=1+1 Nettoyage : écoles", buyer_name="Lyon", deadline_at=noon)
    two = notice(db, 2, title="=1+1 Nettoyage : écoles", buyer_name="Lyon", deadline_at=noon)
    notice(db, 3, PLACE)
    data = dce_zip()
    sent = zipfile.ZipFile(io.BytesIO(data))
    inside = sent.namelist()
    db.commit()
    deposit(admin, one, ("DCE.zip", data))
    deposit(admin, two, ("DCE.zip", data))

    zf, disposition = archive(admin)
    folder = f"{noon:%Y-%m-%d} - Lyon - =1+1 Nettoyage écoles"
    assert sorted(zf.namelist()) == sorted(
        [f"{f}/{name}" for f in (folder, f"{folder} (2)") for name in inside] + ["liste.xlsx"]
    )
    assert zf.read(f"{folder}/{inside[0]}") == sent.read(inside[0])
    assert "DCE%20nettoyage" in disposition or "DCE nettoyage" in disposition
    rows = sheet(zf)
    assert rows[0] == (
        "État",
        "Objet",
        "Acheteur",
        "Référence",
        "Date limite",
        "Publiée le",
        "Site du DCE",
        "Page du DCE",
        "Annonce",
        "Dossier dans ce ZIP",
        "Remarque",
    )
    assert len(rows) == 4
    got = {r[9]: r for r in rows[1:] if r[9]}
    assert set(got) == {folder, f"{folder} (2)"}
    assert got[folder][0] == "Récupéré" and got[folder][1] == "=1+1 Nettoyage : écoles"
    waiting = next(r for r in rows[1:] if not r[9])
    assert waiting[0] == "En attente du robot" and waiting[7] == PLACE.format(n=3)
    book = load_workbook(io.BytesIO(zf.read("liste.xlsx")))
    assert all(c.data_type != "f" for row in book.active.iter_rows() for c in row)  # type: ignore[union-attr]


def test_only_the_new_ones(admin: TestClient, db: Session) -> None:
    one, two = notice(db, 1), notice(db, 2)
    db.commit()
    deposit(admin, one, ("RC.pdf", b"%PDF-1.4 rc"))
    assert len(archive(admin, only_new=True)[0].namelist()) == 2  # its file and the list
    assert page(admin)["new"] == 0
    deposit(admin, two, ("RC.pdf", b"%PDF-1.4 rc"))
    assert page(admin)["new"] == 1
    zf, _ = archive(admin, only_new=True)
    assert [n for n in zf.namelist() if "Ville 2" in n] and len(zf.namelist()) == 2
    assert next(r for r in sheet(zf) if r[1] == "Nettoyage 1")[10] == "Déjà téléchargé"
    assert len(archive(admin)[0].namelist()) == 3
    add(admin, one, ("RC.pdf", b"%PDF-1.4 rc"))  # the same file again: nothing new
    assert page(admin)["new"] == 0
    add(admin, one, ("CCTP.pdf", b"%PDF-1.4 cctp"))  # a DCE completed is new again
    assert page(admin)["new"] == 1


def test_a_lost_file_does_not_break_the_zip(
    admin: TestClient, db: Session, storage: MemoryStorage
) -> None:
    one, two = notice(db, 1), notice(db, 2)
    db.commit()
    deposit(admin, one, ("RC.pdf", b"%PDF-1.4 rc"), ("CCTP.pdf", b"%PDF-1.4 cctp"))
    deposit(admin, two, ("RC.pdf", b"%PDF-1.4 rc"))

    def lose(data: bytes) -> None:
        del storage.objects[next(k for k, v in storage.objects.items() if v == data)]

    lose(b"%PDF-1.4 cctp")
    zf, _ = archive(admin, only_new=True)
    assert len(zf.namelist()) == 3 and zf.testzip() is None
    assert next(r for r in sheet(zf) if r[1] == "Nettoyage 1")[10] == "Fichiers introuvables : 1"
    assert page(admin)["new"] == 1  # still to download
    lose(b"%PDF-1.4 rc")  # the first one's
    zf, _ = archive(admin, only_new=True)
    assert zf.namelist() == ["liste.xlsx"]
    assert next(r for r in sheet(zf) if r[1] == "Nettoyage 1")[10] == "Fichier introuvable"


def test_an_interrupted_download_marks_nothing(
    admin: TestClient, db: Session, storage: MemoryStorage
) -> None:
    from app.services.admin import dce_library as svc

    tender = notice(db, 1)
    db.commit()
    deposit(admin, tender, ("DCE.zip", dce_zip()))
    chunks = svc.archive(db, storage, "cleaning", 30, False, datetime.now(UTC))[1]
    next(chunks)
    chunks.close()  # the browser closed the connection
    assert page(admin)["new"] == 1


def test_the_robot_can_be_started_from_the_page(admin: TestClient, db: Session, queue: Any) -> None:
    notice(db, 4, PLACE)
    db.commit()
    assert admin.post(f"{PAGE}/collect").status_code == 202
    assert last_audit(db).action == "dce_library_collected"
    [(chain, until, delay)] = queue.pending_collects
    assert delay == 0
    left = datetime.fromisoformat(until) - datetime.now(UTC)
    assert timedelta(minutes=119) < left <= dce_collect.BY_HAND
    assert page(admin)["collecting"] is True
    again = admin.post(f"{PAGE}/collect")
    assert (again.status_code, again.json()["error"]["code"]) == (409, "collect_running")
    queue.pending_collects.clear()
    dce_collect.finish(db, chain)
    queue.down = True
    assert admin.post(f"{PAGE}/collect").status_code == 503
    assert page(admin)["collecting"] is False
    queue.down = False
    admin.put("/admin/settings/dce-robot", json={"enabled": False})
    off = admin.post(f"{PAGE}/collect")
    assert (off.status_code, off.json()["error"]["code"]) == (409, "robot_disabled")


def test_room_is_made_by_removing_what_was_downloaded(
    admin: TestClient, db: Session, storage: MemoryStorage, queue: Any, monkeypatch: Any
) -> None:
    taken, fresh = notice(db, 3), notice(db, 4)
    notice(db, 5, PLACE)
    db.commit()
    assert deposit(admin, taken, ("RC.pdf", b"%PDF-1.4 rc")).status_code == 204
    archive(admin)
    assert deposit(admin, fresh, ("RC.pdf", b"%PDF-1.4 rc")).status_code == 204
    body = page(admin)
    assert (body["full"], body["removable"]) == (False, 1)

    monkeypatch.setattr(get_settings(), "dce_library_max_bytes", body["done_bytes"])
    assert page(admin)["full"] is True
    refused = admin.post(f"{PAGE}/collect")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "library_full"
    assert queue.pending_collects == []

    assert admin.post(f"{PAGE}/make-room").status_code == 204
    entry = last_audit(db)
    assert (entry.action, entry.meta) == ("dce_library_cleared", {"files": 1})
    [left] = db.scalars(select(TenderDceFile))
    kept, gone = line(db, fresh), line(db, taken)
    assert kept is not None and left.tender_dce_id == kept.id
    assert list(storage.objects) == [left.storage_key]
    assert gone is not None and (gone.status, gone.size_bytes) == ("skipped", None)
    body = page(admin)
    assert (body["full"], body["removable"], body["counts"]["done"]) == (False, 0, 1)
    assert body["skipped"][0]["message"] == "Déjà téléchargé, puis effacé du serveur."
    assert admin.post(f"{PAGE}/collect").status_code == 202


def test_a_disk_almost_full_is_said(admin: TestClient, db: Session, storage: MemoryStorage) -> None:
    storage.free = 3 * 1024**3
    assert page(admin)["full"] is True
    storage.free = 50 * 1024**3
    assert page(admin)["full"] is False


def test_the_page_opened_is_the_search_when_the_notice_gives_the_home_page(
    admin: TestClient, db: Session
) -> None:
    home = "https://www.marches-publics.gouv.fr"
    notice(db, 1, home, buyer_reference="PPP1ZD-87/6199/2026-10-CC")
    notice(db, 2, home)  # no reference: by hand, from the home page
    db.commit()
    body = page(admin)
    assert (titles(body["robot"]), titles(body["manual"])) == (["Nettoyage 1"], ["Nettoyage 2"])
    assert body["robot"][0]["page_url"] == (
        f"{home}/?page=Entreprise.EntrepriseAdvancedSearch&searchAnnCons&keyWord=2026-10-CC"
    )
    assert body["manual"][0]["page_url"] == home
