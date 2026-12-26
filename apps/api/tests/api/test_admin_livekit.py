# ruff: noqa: F811 - the fixtures of the first choice, imported
"""Administration: LiveKit, the second choice of the live conversation (ADR-094): the project, a
trial, then the choice. ElevenLabs stays what it falls back on."""

from typing import Any

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm, realtime, room_trial, rooms
from app.core import crypto, runtime
from app.db.models import AiCall, PlatformSetting
from app.domain.live import TONGUES, trial_words
from app.services.admin import livekit
from tests.ai.test_rooms import PLACE, SECRET, redis  # noqa: F401 - the fixture
from tests.api.test_admin_accounts import journal
from tests.api.test_admin_live import OFF, URL, labs, line, operator, state, with_key  # noqa: F401
from tests.fake_elevenlabs import ElevenLabs

LIVEKIT = "/admin/settings/livekit"
TYPED = {"url": "https://pilao-test.livekit.cloud/", "key": PLACE.key, "secret": SECRET}
SAID = TONGUES["fr"].trial


@pytest.fixture
def held(monkeypatch: pytest.MonkeyPatch, redis: FakeRedis) -> list[Any]:
    """The rooms of the trials, and LiveKit's own answer to the keys: « refused » or not."""
    seen: list[Any] = []

    def check(here: rooms.Place) -> None:
        if here.secret != SECRET:
            raise rooms.PlaceRefused("LiveKit refuse la clé ou le secret.")

    def hold(ticket: realtime.Ticket, words: str, expected: str) -> room_trial.RoomTrial:
        seen.append((ticket, words, expected))
        return room_trial.RoomTrial(SAID, b"RIFF", SAID, 12.0)

    monkeypatch.setattr(rooms, "check", check)
    monkeypatch.setattr(room_trial, "hold", hold)
    monkeypatch.setattr(livekit, "TO_COME_SECONDS", 0.0)
    return seen


@pytest.fixture
def ready(operator: tuple[TestClient, list[str]], line: ElevenLabs, held: list[Any]) -> TestClient:
    """ElevenLabs works and is on; LiveKit's project is set; the service is there."""
    client = with_key(operator)
    assert client.post(f"{URL}/test").json()["ok"]
    assert client.put(URL, json={"enabled": True}).status_code == 200
    res = client.put(LIVEKIT, json={**TYPED, "code": operator[1].pop(0)})
    assert res.status_code == 200, res.text
    rooms.beat(PLACE)
    return client


def test_the_project_is_checked_then_kept_encrypted(
    operator: tuple[TestClient, list[str]], labs: ElevenLabs, held: list[Any], db: Session
) -> None:
    client, codes = operator
    wrong = {**TYPED, "secret": "un-autre-secret-assez-long"}
    res = client.put(LIVEKIT, json={**wrong, "code": codes[0]})
    assert (res.status_code, res.json()["error"]["message"]) == (
        422,
        "LiveKit refuse la clé ou le secret.",
    )
    res = client.put(LIVEKIT, json={**TYPED, "url": "ws://ailleurs.fr", "code": codes[0]})
    assert (res.status_code, res.json()["error"]["code"]) == (422, "bad_address")
    assert client.put(LIVEKIT, json={**TYPED, "code": "000000"}).status_code == 400
    assert db.get(PlatformSetting, "livekit.server") is None

    res = client.put(LIVEKIT, json={**TYPED, "code": codes.pop(0)})
    assert res.status_code == 200 and SECRET not in res.text
    row = db.get_one(PlatformSetting, "livekit.secret")
    assert SECRET not in str(row.secret)
    assert crypto.decrypt(row.secret or "", "livekit.secret") == SECRET
    kept = {"url": PLACE.url, "key": PLACE.key, "tried_at": None, "enabled": False}
    assert state(client) == {**OFF, "livekit": {**OFF["livekit"], **kept}}  # type: ignore[dict-item]
    assert [e.meta for e in journal(db, "livekit_set")] == [{"url": PLACE.url, "key": PLACE.key}]


def test_it_is_tried_then_chosen(ready: TestClient, held: list[Any], db: Session) -> None:
    refused = ready.put(f"{LIVEKIT}/choice", json={"enabled": True})
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "livekit_untried")

    res = ready.post(f"{LIVEKIT}/test")
    assert res.status_code == 200, res.text
    out = res.json()
    assert (out["ok"], out["said"], out["heard"], out["error"]) == (True, SAID, SAID, None)
    assert out["sound"] and out["live"]["livekit"]["tried_at"] and not rooms.ready()
    [(ticket, words, expected)] = held
    assert rooms.ours(ticket.number) and expected == SAID
    assert words == trial_words(runtime.secret("live.answers_key"), ticket.number)
    checks = db.scalars(select(AiCall).where(AiCall.task == realtime.CHECK)).all()
    [cost] = [c for c in checks if c.model == rooms.MODEL]
    assert cost.org_id is None and cost.success and float(cost.cost_eur) > 0
    assert [e.meta for e in journal(db, "livekit_tried")] == [{"url": PLACE.url}]

    on = ready.put(f"{LIVEKIT}/choice", json={"enabled": True})
    assert on.status_code == 200 and on.json()["livekit"]["enabled"] is True
    assert on.json()["livekit"]["service"] is True and rooms.ready()
    ready.put(f"{LIVEKIT}/choice", json={"enabled": False})
    assert not rooms.ready() and realtime.available()  # ElevenLabs goes on


@pytest.mark.parametrize(
    ("trial", "told"),
    [
        (rooms.RoomsError("LiveKit n'a pas ouvert la salle."), "n'a pas ouvert la salle"),
        (room_trial.RoomTrial("Bonjour.", b"RIFF", "", 3.0), "n'est pas celle de Pilao"),
        (room_trial.RoomTrial(SAID, None, "", 3.0), "la voix n'a rien dit"),
        (room_trial.RoomTrial(SAID, b"RIFF", "Il pleut", 3.0), "a compris « Il pleut »"),
    ],
)
def test_a_failed_trial_says_why(
    ready: TestClient, monkeypatch: pytest.MonkeyPatch, trial: Any, told: str
) -> None:
    def hold(*_: Any) -> room_trial.RoomTrial:
        if isinstance(trial, Exception):
            raise trial
        return trial  # type: ignore[no-any-return]

    monkeypatch.setattr(room_trial, "hold", hold)
    out = ready.post(f"{LIVEKIT}/test").json()
    assert out["ok"] is False and told in out["error"]
    assert out["live"]["livekit"]["tried_at"] is None


def test_what_is_missing_is_told_before_any_trial(
    operator: tuple[TestClient, list[str]], labs: ElevenLabs, held: list[Any]
) -> None:
    client, codes = operator
    assert "projet LiveKit" in client.post(f"{LIVEKIT}/test").json()["error"]
    client.put(LIVEKIT, json={**TYPED, "code": codes.pop(0)})
    assert "ElevenLabs" in client.post(f"{LIVEKIT}/test").json()["error"]
    assert held == []


def test_the_service_that_is_not_there_is_told(ready: TestClient, held: list[Any]) -> None:
    rooms.gone()
    out = ready.post(f"{LIVEKIT}/test").json()
    assert out["ok"] is False and "service de voix" in out["error"] and held == []


def test_another_key_asks_for_another_trial(
    ready: TestClient, operator: tuple[TestClient, list[str]], db: Session
) -> None:
    ready.post(f"{LIVEKIT}/test")
    ready.put(f"{LIVEKIT}/choice", json={"enabled": True})
    with_key(operator)  # ElevenLabs': another account, that may not hear nor speak alone
    out = state(ready)["livekit"]
    assert (out["enabled"], out["tried_at"], out["key"]) == (False, None, PLACE.key)
    ready.post(f"{URL}/test")
    ready.put(URL, json={"enabled": True})
    ready.post(f"{LIVEKIT}/test")
    assert ready.put(f"{LIVEKIT}/choice", json={"enabled": True}).status_code == 200
    ready.put(LIVEKIT, json={**TYPED, "code": operator[1].pop(0)})
    out = state(ready)["livekit"]
    assert (out["enabled"], out["tried_at"]) == (False, None)
    assert ready.delete(LIVEKIT).status_code == 204
    assert state(ready)["livekit"]["url"] is None and rooms.place() is None
    assert ready.delete(LIVEKIT).status_code == 204
    assert len(journal(db, "livekit_removed")) == 1


def test_each_way_shows_its_own_last_conversation(
    operator: tuple[TestClient, list[str]], labs: ElevenLabs, redis: FakeRedis, db: Session
) -> None:
    """LiveKit failed, ElevenLabs took over: the operator still reads why."""
    client, _ = operator
    for model, problem in ((rooms.MODEL, "room : coupé"), (realtime.MODEL, None)):
        llm.journal(db, None, None, realtime.TASK, model, None, 0, 0, 0.0, 0.0, problem)
    out = state(client)
    assert (out["last"]["ok"], out["last"]["problem"]) == (True, None)
    assert (out["livekit"]["last"]["ok"], out["livekit"]["last"]["problem"]) == (
        False,
        "room : coupé",
    )


def test_the_administration_only(make_client: Any, labs: ElevenLabs) -> None:
    client: TestClient = make_client()
    assert client.put(LIVEKIT, json={**TYPED, "code": "1"}).status_code == 401
    assert client.post(f"{LIVEKIT}/test").status_code == 401
    assert client.put(f"{LIVEKIT}/choice", json={"enabled": True}).status_code == 401
    assert client.delete(LIVEKIT).status_code == 401
