"""The Windows program « Pilao DCE » (ADR-105): its key, and the only things it opens."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_token
from app.db.models import PlatformAdmin, Tender
from tests.api.admin_helpers import activated_admin
from tests.api.test_admin_dce_library import (
    AWS,
    PLACE,
    last_audit,
    line,
    notice,
    page,
    queue_of,
    titles,
)
from tests.api.test_dce_uploads import EICAR

Factory = Callable[[], TestClient]
KEY, DESK = "/admin/dce-desk-key", "/dce-desk"
RC = b"%PDF-1.4 rc"


@pytest.fixture
def admin(make_client: Factory, db: Session) -> TestClient:
    return activated_admin(make_client, db)[0]


def new_key(admin: TestClient) -> str:
    res = admin.post(KEY)
    assert res.status_code == 201, res.text
    key: str = res.json()["key"]
    return key


@pytest.fixture
def desk(admin: TestClient, make_client: Factory) -> TestClient:
    """The program: no cookie, only the key."""
    key = new_key(admin)
    client = make_client()
    client.headers["Authorization"] = f"Bearer {key}"
    return client


def the_admin(db: Session) -> PlatformAdmin:
    db.expire_all()
    return db.query(PlatformAdmin).one()


def send(desk: TestClient, tender: Tender, name: str, data: bytes) -> Any:
    start = desk.post(
        f"{DESK}/{tender.id}/uploads", json={"files": [{"name": name, "size": len(data)}]}
    )
    assert start.status_code == 201, start.text
    up, size = start.json(), start.json()["part_bytes"]
    for n, at in enumerate(range(0, len(data), size)):
        res = desk.put(
            f"{DESK}/uploads/{up['id']}/parts/{n}",
            content=data[at : at + size],
            headers={"Content-Type": "application/octet-stream"},
        )
        assert res.status_code == 204, res.text
    return desk.post(f"{DESK}/uploads/{up['id']}/complete")


# ---------- the key -------------------------------------------------------------------------


def test_the_key_is_shown_once_and_kept_as_a_hash(admin: TestClient, db: Session) -> None:
    assert admin.get(KEY).json() == {"created_at": None, "used_at": None}
    key = new_key(admin)
    assert key.startswith("pilao_dce_") and len(key) > 40
    me = the_admin(db)
    assert me.desk_key_hash == hash_token(key)
    assert last_audit(db).action == "dce_desk_key_created"
    assert key not in str(last_audit(db).meta)
    shown = admin.get(KEY).json()
    assert shown["created_at"] is not None and shown["used_at"] is None
    assert "key" not in shown


def test_a_new_key_closes_the_one_before(
    admin: TestClient, desk: TestClient, make_client: Factory
) -> None:
    assert desk.get(DESK).status_code == 200
    other = make_client()
    other.headers["Authorization"] = f"Bearer {new_key(admin)}"
    assert other.get(DESK).status_code == 200
    refused = desk.get(DESK)
    assert refused.status_code == 401
    assert refused.json()["error"]["code"] == "desk_key_refused"


def test_a_closed_key_opens_nothing(admin: TestClient, desk: TestClient, db: Session) -> None:
    assert admin.delete(KEY).status_code == 204
    assert last_audit(db).action == "dce_desk_key_closed"
    assert desk.get(DESK).status_code == 401
    assert admin.get(KEY).json()["created_at"] is None
    assert admin.delete(KEY).status_code == 204  # clicked twice: nothing more in the journal


def test_a_disabled_administrator_loses_the_key(desk: TestClient, db: Session) -> None:
    the_admin(db).disabled_at = datetime.now(UTC)
    db.commit()
    assert desk.get(DESK).status_code == 401


@pytest.mark.parametrize("header", [None, "", "Bearer", "Bearer ", "Basic abc", "Bearer nope"])
def test_without_a_good_key_nothing_answers(
    make_client: Factory, db: Session, header: str | None
) -> None:
    tender = notice(db, 4)
    db.commit()
    client = make_client()
    if header is not None:
        client.headers["Authorization"] = header
    assert client.get(DESK).status_code == 401
    assert client.get(f"{DESK}/{tender.id}").status_code == 401
    assert client.post(f"{DESK}/{tender.id}/uploads", json={"files": []}).status_code == 401
    assert client.post(f"{DESK}/{tender.id}/finish").status_code == 401
    assert client.post(f"{DESK}/{tender.id}/skip").status_code == 401


def test_the_key_opens_nothing_of_the_administration(
    desk: TestClient, admin: TestClient, make_client: Factory
) -> None:
    for path in ("/admin/dce-library", "/admin/auth/me", KEY, "/admin/organizations"):
        assert desk.get(path).status_code == 401, path
    # and the administration's cookie is not a key
    assert admin.get(DESK).status_code == 401


def test_the_last_use_is_known(admin: TestClient, desk: TestClient) -> None:
    desk.get(DESK)
    assert admin.get(KEY).json()["used_at"] is not None


# ---------- the list ------------------------------------------------------------------------


def test_the_list_is_the_one_to_take_by_hand(
    desk: TestClient, admin: TestClient, db: Session
) -> None:
    notice(db, 5, buyer_reference="26-26")
    notice(db, 3)
    notice(db, 4, PLACE)  # the robot's
    notice(db, 6, cpv_codes=["45210000"], title="École")
    notice(db, 7, "https://www.marches-securises.fr/")
    db.commit()
    body = desk.get(DESK).json()
    assert body["trade"] == "cleaning"
    assert [t["trade"] for t in body["trades"]] == ["cleaning", "works", "others"]
    assert titles(body["notices"]) == titles(page(admin)["manual"])  # the page's own order
    of = {r["title"]: r for r in body["notices"]}
    assert set(of) == {"Nettoyage 3", "Nettoyage 5", "Nettoyage 7"}
    five = of["Nettoyage 5"]
    assert (five["platform"], five["home_only"]) == ("aws", False)
    assert five["page_url"] == AWS.format(n=5) and five["reference"] == "26-26"
    assert five["guide"][0].startswith("1. Cliquez")
    seven = of["Nettoyage 7"]
    assert (seven["platform"], seven["home_only"]) == ("marches_securises", True)
    assert "viewers" not in five  # who works on what stays in the administration
    works = desk.get(DESK, params={"trade": "works"}).json()
    assert titles(works["notices"]) == ["École"]


# ---------- a DCE sent ----------------------------------------------------------------------


def test_the_files_are_sent_then_given_to_everyone(
    desk: TestClient, admin: TestClient, db: Session
) -> None:
    tender = notice(db, 4)
    db.commit()
    assert send(desk, tender, "RC.pdf", RC).status_code == 202
    seen = desk.get(f"{DESK}/{tender.id}").json()
    assert (seen["status"], seen["checking"], seen["refused"]) == ("none", 1, [])
    queue_of(admin).drain_uploads()
    seen = desk.get(f"{DESK}/{tender.id}").json()
    assert (seen["status"], seen["checking"], seen["files"]) == ("draft", 0, ["RC.pdf"])
    assert desk.post(f"{DESK}/{tender.id}/finish").status_code == 204
    assert last_audit(db).action == "dce_library_deposited"
    kept = line(db, tender)
    assert kept is not None and kept.status == "done" and kept.deposited_by == the_admin(db).id
    assert desk.get(f"{DESK}/{tender.id}").json()["status"] == "done"
    assert desk.get(DESK).json()["notices"] == []


def test_a_refused_file_is_said_and_can_be_given_up(
    desk: TestClient, admin: TestClient, db: Session
) -> None:
    tender = notice(db, 4)
    db.commit()
    assert send(desk, tender, "RC.pdf", EICAR).status_code == 202
    queue_of(admin).drain_uploads()
    [refused] = desk.get(f"{DESK}/{tender.id}").json()["refused"]
    assert refused["name"] == "RC.pdf" and refused["reason"]
    assert desk.delete(f"{DESK}/uploads/{refused['id']}").status_code == 204
    assert desk.get(f"{DESK}/{tender.id}").json()["refused"] == []
    empty = desk.post(f"{DESK}/{tender.id}/finish")
    assert (empty.status_code, empty.json()["error"]["code"]) == (409, "no_file")


def test_a_notice_is_set_aside(desk: TestClient, db: Session) -> None:
    tender = notice(db, 4)
    db.commit()
    assert desk.post(f"{DESK}/{tender.id}/skip").status_code == 204
    kept = line(db, tender)
    assert kept is not None and kept.status == "skipped"
    assert desk.get(DESK).json()["notices"] == []
