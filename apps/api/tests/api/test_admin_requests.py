"""Administration: « Demandes » (ADR-095): open the page, try it before, follow, stop one."""

import pytest
from sqlalchemy.orm import Session

from tests.api.crm_helpers import Factory
from tests.api.request_helpers import MATCHED, ask, cleaner, opened, the_offer, use_model
from tests.api.test_admin_accounts import admin, journal
from tests.conftest import FakeQueue, Outbox

HOME = "/admin/requests"


def test_closed_at_the_start_then_opened(make_client: Factory, db: Session) -> None:
    client, _, _ = admin(make_client, db)
    visitor = make_client()
    out = client.get(HOME).json()
    assert (out["open"], out["individuals"], out["items"], out["companies"]) == (
        False,
        False,
        [],
        0,
    )
    code = out["trial_url"].split("/demande?essai=")[1]
    assert visitor.get("/client-requests/access").json()["open"] is False
    trial = visitor.get("/client-requests/access", params={"trial": code}).json()
    assert (trial["open"], trial["individuals"]) == (True, True)

    res = client.put(f"{HOME}/settings", json={"open": True, "individuals": False})
    assert res.status_code == 200, res.text
    assert visitor.get("/client-requests/access").json()["open"] is True
    [line] = journal(db, "setting_changed")
    assert line.meta["setting"] == "requests.open" and line.meta["to"] is True


def test_the_requests_are_followed_and_one_is_stopped(
    make_client: Factory,
    db: Session,
    queue: FakeQueue,
    outbox: Outbox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_model(monkeypatch).matches = MATCHED
    client, _, _ = admin(make_client, db)
    client.put(f"{HOME}/settings", json={"open": True, "individuals": False})
    c = cleaner(make_client, outbox, db)
    visitor = make_client()
    opened(visitor, queue, outbox)
    queue.drain_requests()
    ask(visitor, queue)  # not confirmed: counted, never shown

    res = client.get(HOME)
    out = res.json()
    assert (out["companies"], out["drafts"]) == (1, 1)
    [item] = out["items"]
    assert (item["title"], item["city"], item["status"]) == (
        "Nettoyage d'une école",
        "Saint-Étienne",
        "open",
    )
    assert item["companies"] == [{"name": "Entreprise 1", "status": "invited"}]
    assert "direction@ecole.fr" not in res.text and "École Jules-Ferry" not in res.text

    outbox.sent.clear()
    stopped = client.post(f"{HOME}/{item['id']}/stop")
    assert stopped.status_code == 200, stopped.text
    assert (stopped.json()["status"], stopped.json()["end_reason"]) == ("closed", "admin")
    queue.drain_requests()
    assert the_offer(c)["status"] == "ended"
    assert [m.to for m in outbox.sent] == ["direction@ecole.fr"]
    assert journal(db, "request_stopped")
    assert client.post(f"{HOME}/{item['id']}/stop").status_code == 409


def test_only_the_administration(make_client: Factory, db: Session, outbox: Outbox) -> None:
    c = cleaner(make_client, outbox, db)
    assert c.get(HOME).status_code in (401, 403)
    assert make_client().put(f"{HOME}/settings", json={}).status_code in (401, 403)
