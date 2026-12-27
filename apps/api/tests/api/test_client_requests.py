"""A client's request on the public page (ADR-095): written, read, corrected, then sent once the
e-mail is confirmed."""

import io
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import AiCall, ClientRequest, ClientRequestFile
from app.services.requests import access, intake
from tests.api.crm_helpers import Factory
from tests.api.request_helpers import (
    TEXT,
    Model,
    ask,
    code_of,
    draft,
    latest_request,
    opened,
    setting,
    use_model,
)
from tests.conftest import FakeQueue, FakeScanner, MemoryStorage, Outbox


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Model:
    return use_model(monkeypatch)


@pytest.fixture
def visitor(make_client: Factory, db: Session) -> TestClient:
    setting(db, "requests.open", True)
    return make_client()


def photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (900, 600), "white").save(out, "JPEG")
    return out.getvalue()


def test_the_page_is_closed_until_the_administration_opens_it(
    make_client: Factory, db: Session, queue: FakeQueue, model: Model
) -> None:
    c = make_client()
    assert c.get("/client-requests/access").json()["open"] is False
    refused = c.post("/client-requests", data={"text": TEXT})
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "requests_closed")
    code = access.trial_code()
    assert c.get("/client-requests/access", params={"trial": code}).json()["open"] is True
    assert c.get("/client-requests/access", params={"trial": "faux"}).json()["open"] is False
    ask(c, queue, trial=code)
    assert latest_request(db).trial is True


def test_a_request_is_read_and_shown_to_be_corrected(
    visitor: TestClient, queue: FakeQueue, model: Model, db: Session
) -> None:
    res = visitor.post("/client-requests", data={"text": TEXT})
    token = res.json()["token"]
    assert visitor.get(f"/client-requests/{token}").json()["status"] == "reading"
    queue.drain_request_reads()
    shown = visitor.get(f"/client-requests/{token}").json()
    assert shown["status"] == "draft" and shown["error"] is None
    assert shown["need"]["title"] == "Nettoyage d'une école"
    assert (shown["need"]["surface_m2"], shown["need"]["city"]) == (1200, "Saint-Étienne")
    assert shown["need"]["postal_code"] is None  # Saint-Étienne has three: it is asked
    call = db.scalars(select(AiCall).where(AiCall.task == "request_read")).one()
    assert call.org_id is None  # the platform's, no company pays for it
    stored = latest_request(db)
    assert token not in (stored.token_hash, stored.secret)


def test_photos_and_documents_go_with_the_request(
    visitor: TestClient,
    queue: FakeQueue,
    model: Model,
    db: Session,
    storage: MemoryStorage,
    scanner: FakeScanner,
) -> None:
    files = [("files", ("couloir.jpg", photo())), ("files", ("hall.jpg", photo()))]
    res = visitor.post("/client-requests", data={"text": TEXT}, files=files)
    assert res.status_code == 201, res.text
    queue.drain_request_reads()
    sent = model.sent[-1][1]
    assert [part["type"] for part in sent] == ["text", "image_url", "image_url"]
    kept = db.scalars(select(ClientRequestFile).order_by(ClientRequestFile.position)).all()
    assert [f.filename for f in kept] == ["couloir.jpg", "hall.jpg"]
    assert all(f.storage_key in storage.objects for f in kept)
    shown = visitor.get(f"/client-requests/{res.json()['token']}").json()
    assert [f["name"] for f in shown["files"]] == ["couloir.jpg", "hall.jpg"]

    def refused(*given: tuple[str, bytes]) -> tuple[int, str]:
        res = visitor.post(
            "/client-requests", data={"text": TEXT}, files=[("files", f) for f in given]
        )
        return res.status_code, res.json()["error"]["code"]

    before = len(storage.objects)
    assert refused(("a.exe", b"MZ" + b"0" * 50)) == (415, "unsupported_type")
    assert refused(*[(f"{i}.jpg", photo()) for i in range(6)]) == (422, "too_many_files")
    virus = photo() + b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE"
    assert refused(("ok.jpg", photo()), ("virus.jpg", virus)) == (422, "infected_file")
    scanner.down = True
    assert refused(("a.jpg", photo())) == (503, "scan_unavailable")
    assert len(storage.objects) == before  # nothing refused is left behind


def test_a_reading_that_fails_leaves_an_empty_form(
    visitor: TestClient, queue: FakeQueue, model: Model
) -> None:
    model.fail = True
    shown = ask(visitor, queue)
    assert shown["status"] == "draft" and shown["need"] is None
    assert "remplissez" in shown["error"]


def test_a_reading_left_for_dead_gives_the_form_back(
    visitor: TestClient, queue: FakeQueue, model: Model, db: Session
) -> None:
    token = visitor.post("/client-requests", data={"text": TEXT}).json()["token"]
    request = latest_request(db)
    request.updated_at = datetime.now(UTC) - intake.READING_STALE - timedelta(seconds=1)
    db.commit()
    shown = visitor.get(f"/client-requests/{token}").json()
    assert shown["status"] == "draft" and "remplissez" in shown["error"]


def test_the_queue_down_gives_the_form_at_once(
    visitor: TestClient, queue: FakeQueue, model: Model
) -> None:
    queue.down = True
    token = visitor.post("/client-requests", data={"text": TEXT}).json()["token"]
    assert visitor.get(f"/client-requests/{token}").json()["status"] == "draft"


def test_the_request_leaves_with_the_code_received(
    visitor: TestClient, queue: FakeQueue, model: Model, outbox: Outbox, db: Session
) -> None:
    shown = ask(visitor, queue)
    page = f"/client-requests/{shown['token']}"
    res = visitor.post(f"{page}/code", json=draft(shown))
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "draft" and res.json()["code_sent"] is True
    mail = outbox.sent[-1]
    assert mail.to == "direction@ecole.fr"
    assert "école" not in mail.body.lower()  # nothing a stranger typed goes to an unchecked address
    code = code_of(outbox)
    wrong = "000000" if code != "000000" else "111111"
    bad = visitor.post(f"{page}/confirm", json={"code": wrong})
    assert (bad.status_code, bad.json()["error"]["code"]) == (422, "wrong_code")
    done = visitor.post(f"{page}/confirm", json={"code": f" {code[:3]} {code[3:]} "})
    assert done.status_code == 200 and done.json()["status"] == "open"
    request = latest_request(db)
    assert request.opened_at is not None and request.closes_on is not None
    assert request.priorities == ["price", "experience"] and request.name == "École Jules-Ferry"
    assert f"/demande/{shown['token']}" in outbox.sent[-1].body  # to come back to the page
    again = visitor.post(f"{page}/confirm", json={"code": code})
    assert again.status_code == 200  # pressed twice
    changed = visitor.post(f"{page}/code", json=draft(shown))
    assert (changed.status_code, changed.json()["error"]["code"]) == (409, "already_sent")


def test_a_code_dies_after_five_mistakes_or_twenty_minutes(
    visitor: TestClient,
    queue: FakeQueue,
    model: Model,
    outbox: Outbox,
    db: Session,
) -> None:
    shown = ask(visitor, queue)
    page = f"/client-requests/{shown['token']}"
    visitor.post(f"{page}/code", json=draft(shown))
    code = code_of(outbox)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        visitor.post(f"{page}/confirm", json={"code": wrong})
    dead = visitor.post(f"{page}/confirm", json={"code": code})
    assert (dead.status_code, dead.json()["error"]["code"]) == (409, "code_expired")
    soon = visitor.post(f"{page}/code", json=draft(shown))
    assert (soon.status_code, soon.json()["error"]["code"]) == (429, "code_too_soon")
    request = latest_request(db)
    request.code_sent_at = datetime.now(UTC) - timedelta(minutes=2)
    db.commit()
    assert visitor.post(f"{page}/code", json=draft(shown)).status_code == 200
    fresh = code_of(outbox)
    request = latest_request(db)
    request.code_sent_at = datetime.now(UTC) - timedelta(minutes=21)
    db.commit()
    assert (
        visitor.post(f"{page}/confirm", json={"code": fresh}).json()["error"]["code"]
        == "code_expired"
    )


def test_nobody_floods_the_address_of_someone_else(
    visitor: TestClient,
    queue: FakeQueue,
    model: Model,
    outbox: Outbox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ten codes an hour for one address, whatever the requests and however it is typed."""
    monkeypatch.setattr(intake, "CODE_GAP", timedelta(0))
    for n in range(2):
        shown = ask(visitor, queue)
        for k in range(5):
            email = "Direction@Ecole.fr" if (n + k) % 2 else "direction@ecole.fr"
            res = visitor.post(
                f"/client-requests/{shown['token']}/code", json=draft(shown, email=email)
            )
            assert res.status_code == 200, res.text
    before, shown = len(outbox.sent), ask(visitor, queue)
    page = f"/client-requests/{shown['token']}/code"
    full = visitor.post(page, json=draft(shown))
    assert (full.status_code, full.json()["error"]["code"]) == (429, "rate_limited")
    assert len(outbox.sent) == before
    other = visitor.post(page, json=draft(shown, email="mairie@exemple.fr"))
    assert other.status_code == 200, other.text


@pytest.mark.parametrize(
    ("over", "code"),
    [
        ({"need": {"trade": None}}, "no_trade"),
        ({"need": {"postal_code": "42000", "city": "Lyon"}}, "unknown_town"),
        ({"need": {"postal_code": None}}, "unknown_town"),
        ({"kind": "individual"}, "no_individuals"),
    ],
)
def test_what_is_missing_is_said_before_the_code(
    visitor: TestClient, queue: FakeQueue, model: Model, over: dict[str, Any], code: str
) -> None:
    shown = ask(visitor, queue)
    res = visitor.post(f"/client-requests/{shown['token']}/code", json=draft(shown, **over))
    assert (res.status_code, res.json()["error"]["code"]) == (422, code)


def test_private_people_when_the_administration_says_so(
    visitor: TestClient, queue: FakeQueue, model: Model, outbox: Outbox, db: Session
) -> None:
    setting(db, "requests.individuals", True)
    opened(visitor, queue, outbox, kind="individual", name="Marie Durand")
    assert latest_request(db).kind == "individual"


def test_a_page_never_opens_without_its_key(visitor: TestClient, model: Model) -> None:
    for path in ("x" * 43, "../admin"):
        assert visitor.get(f"/client-requests/{path}").status_code == 404


def test_the_towns_proposed_while_typing(visitor: TestClient) -> None:
    found = visitor.get("/client-requests/towns", params={"q": "42000"}).json()
    assert found == [{"postal_code": "42000", "name": "Saint-Étienne"}]


def test_no_more_requests_than_a_day_can_hold(
    visitor: TestClient, queue: FakeQueue, model: Model, db: Session, monkeypatch: Any
) -> None:
    monkeypatch.setattr(intake, "MAX_A_DAY", 1)
    ask(visitor, queue)
    res = visitor.post("/client-requests", data={"text": TEXT})
    assert (res.status_code, res.json()["error"]["code"]) == (429, "too_many_requests")
    assert db.scalar(select(func.count()).select_from(ClientRequest)) == 1


def test_one_address_cannot_send_request_after_request(
    visitor: TestClient, queue: FakeQueue, model: Model
) -> None:
    codes = [
        visitor.post("/client-requests", data={"text": TEXT}).status_code
        for _ in range(intake.PER_ADDRESS + 1)
    ]
    assert codes[-1] == 429 and set(codes[:-1]) == {201}


def test_a_request_says_something(visitor: TestClient, model: Model) -> None:
    res = visitor.post("/client-requests", data={"text": "  bof "})
    assert (res.status_code, res.json()["error"]["code"]) == (422, "too_short")
