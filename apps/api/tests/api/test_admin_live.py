"""Administration: « Conversation en temps réel » (ADR-073): the key, a real conversation of one
sentence, then the switch."""

import asyncio
import base64
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, select
from sqlalchemy.orm import Session

from app.ai import llm, realtime
from app.core import crypto, runtime
from app.core.config import get_settings
from app.db.models import AiCall, PlatformSetting
from app.domain.live import TONGUES
from app.routers.voice import get_sessions
from tests.ai.test_realtime import line as line_of
from tests.api.crm_helpers import Factory
from tests.api.test_admin_accounts import admin, journal
from tests.conftest import _new_session
from tests.fake_elevenlabs import KEY, ElevenLabs

URL = "/admin/settings/live"
OFF = {
    "enabled": False,
    "key_source": "none",
    "key_last4": None,
    "voice": None,
    "voice_id": None,
    "language": "fr",
    "speed": 1.0,
    "eagerness": "normal",
    "languages": {code: tongue.label for code, tongue in TONGUES.items()},
    "tried_at": None,
    "outdated": False,
    "eur_per_minute": 0.0688,
    "last": None,
    "livekit": {
        "enabled": False,
        "url": None,
        "key": None,
        "tried_at": None,
        "service": False,
        "eur_per_minute": 0.0258,
        "last": None,
    },
}


@pytest.fixture
def labs(monkeypatch: pytest.MonkeyPatch, make_client: Factory, conn: Connection) -> ElevenLabs:
    """ElevenLabs with no key on the server; it asks its questions to this very application."""
    fake = ElevenLabs()
    client = httpx.Client(transport=httpx.MockTransport(fake))
    monkeypatch.setattr(realtime, "_http", lambda: client)
    monkeypatch.setattr(get_settings(), "api_public_url", "https://app.pilao.test/api")
    pilao = make_client()
    pilao.app.dependency_overrides[get_sessions] = lambda: lambda: _new_session(conn)  # type: ignore[attr-defined]

    async def ask(url: str, headers: dict[str, str], body: dict[str, Any]) -> AsyncIterator[str]:
        assert url == "https://app.pilao.test/api/voice/chat/completions"

        def post() -> httpx.Response:
            return pilao.post("/voice/chat/completions", headers=headers, json=body)

        res = await asyncio.to_thread(post)
        if res.status_code != 200:
            raise RuntimeError(str(res.status_code))
        for text in res.text.splitlines():
            yield text

    fake.ask = ask
    return fake


line = line_of  # its conversations on a port of this machine


@pytest.fixture
def operator(make_client: Factory, db: Session) -> tuple[TestClient, list[str]]:
    client, _, codes = admin(make_client, db)
    return client, codes


def with_key(operator: tuple[TestClient, list[str]]) -> TestClient:
    client, codes = operator
    res = client.put(f"{URL}/key", json={"key": KEY, "code": codes.pop(0)})
    assert res.status_code == 200, res.text
    return client


def state(client: TestClient) -> Any:
    return client.get("/admin/settings").json()["live"]


def test_the_key_is_checked_then_kept_encrypted(
    operator: tuple[TestClient, list[str]], labs: ElevenLabs, db: Session
) -> None:
    client, codes = operator
    assert state(client) == OFF
    res = client.put(f"{URL}/key", json={"key": "sk_wrong_key", "code": codes[0]})
    assert res.status_code == 422
    assert res.json()["error"]["message"] == "ElevenLabs refuse la clé : Invalid API key"
    res = client.put(f"{URL}/key", json={"key": KEY, "code": "000000"})
    assert res.status_code == 400
    assert db.get(PlatformSetting, "live.key") is None
    client = with_key(operator)
    row = db.get_one(PlatformSetting, "live.key")
    assert KEY not in str(row.secret) and crypto.decrypt(row.secret or "", "live.key") == KEY
    out = state(client)
    assert out == {**OFF, "key_source": "admin", "key_last4": KEY[-4:]}
    assert [e.meta for e in journal(db, "live_key_replaced")] == [{"last4": KEY[-4:]}]


def test_a_conversation_is_held_then_it_can_be_switched_on(
    operator: tuple[TestClient, list[str]], line: ElevenLabs, db: Session
) -> None:
    client, _ = operator
    res = client.post(f"{URL}/test")
    assert (res.json()["ok"], res.json()["error"]) == (
        False,
        "Enregistrez d'abord la clé ElevenLabs.",
    )
    assert client.put(URL, json={"enabled": True}).json()["error"]["code"] == "no_key"
    client = with_key(operator)
    refused = client.put(URL, json={"enabled": True})
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "live_untried")

    res = client.post(f"{URL}/test")
    assert res.status_code == 200, res.text
    out = res.json()
    assert (out["ok"], out["said"], out["error"]) == (True, TONGUES["fr"].trial, None)
    assert base64.b64decode(out["sound"])[:4] == b"RIFF"
    assert (out["live"]["enabled"], out["live"]["voice"]) == (False, "Claire")
    assert out["live"]["tried_at"] is not None
    answers = runtime.secret("live.answers_key")
    assert len(answers) > 30 and answers in line.secrets.values() and answers not in res.text
    [cost] = db.scalars(select(AiCall).where(AiCall.task == realtime.CHECK)).all()
    assert cost.org_id is None and cost.success
    assert [e.meta for e in journal(db, "live_tried")] == [
        {"voice": "Claire", "language": "Français"}
    ]

    on = client.put(URL, json={"enabled": True})
    assert on.status_code == 200 and on.json()["enabled"] is True and realtime.available()
    assert client.put(URL, json={"enabled": False}).json()["enabled"] is False


def test_a_failed_trial_says_why(
    operator: tuple[TestClient, list[str]], line: ElevenLabs, db: Session
) -> None:
    client = with_key(operator)
    pilao = line.ask

    async def elsewhere(*_: Any) -> AsyncIterator[str]:
        raise RuntimeError("404")
        yield ""

    line.ask = elsewhere
    out = client.post(f"{URL}/test").json()
    assert out["ok"] is False and "custom_llm generation failed: 404" in out["error"]

    async def another(*_: Any) -> AsyncIterator[str]:
        yield f"data: {json.dumps({'choices': [{'delta': {'content': 'Hello there.'}}]})}"

    line.ask = another
    out = client.post(f"{URL}/test").json()
    assert out["error"] == "La réponse reçue n'est pas celle de Pilao : « Hello there. »"
    assert out["live"]["tried_at"] is None and out["sound"]
    line.ask = pilao
    assert client.post(f"{URL}/test").json()["ok"] is True
    assert len(line.agents) == len(line.secrets) == 1  # the same agent all along
    line.ask = another
    out = client.post(f"{URL}/test").json()
    assert out["ok"] is False and out["live"]["tried_at"] is not None  # what worked is kept


def test_the_voice_is_chosen_heard_then_kept(
    operator: tuple[TestClient, list[str]], line: ElevenLabs, db: Session
) -> None:
    client, _ = operator
    assert client.get(f"{URL}/voices").json()["error"]["code"] == "no_key"
    client = with_key(operator)
    out = client.get(f"{URL}/voices", params={"language": "fr", "gender": "female"}).json()
    assert [v["name"] for v in out["voices"]] == ["Claire", "Anne"] and out["more"] is False
    anne = out["voices"][1]
    assert anne["sample"].startswith("https://") and (anne["mine"], anne["owner"]) == (
        False,
        "own2",
    )
    picked = {k: anne[k] for k in ("id", "owner", "name")}
    wanted = {"voice": picked, "language": "ar", "speed": 1.1, "eagerness": "patient"}
    out = client.post(f"{URL}/test", json=wanted).json()
    assert (out["ok"], out["said"]) == (True, TONGUES["ar"].trial)
    kept = {"voice": "Anne", "voice_id": "mine-lib2", "language": "ar", "speed": 1.1}
    assert {k: out["live"][k] for k in kept} == kept and out["live"]["eagerness"] == "patient"
    assert client.put(URL, json={"enabled": True}).status_code == 200

    # another one that cannot speak: the former goes on, and says so
    mute = {**wanted, "voice": {"id": "muette", "owner": "", "name": "Muette"}, "language": "fr"}
    line.voices.append({"voice_id": "muette", "name": "Muette", "category": "premade"})
    out = client.post(f"{URL}/test", json=mute).json()
    assert out["ok"] is False and "This voice cannot be used" in out["error"]
    assert {k: out["live"][k] for k in kept} == kept and out["live"]["enabled"] is True

    async def another(*_: Any) -> AsyncIterator[str]:
        yield f"data: {json.dumps({'choices': [{'delta': {'content': 'Hello there.'}}]})}"

    line.ask = another
    paul = {"id": "lib1", "owner": "own1", "name": "Paul"}
    assert client.post(f"{URL}/test", json={**wanted, "voice": paul}).json()["ok"] is False
    [agent] = line.agents.values()
    assert agent["conversation_config"]["tts"]["voice_id"] == "mine-lib2"  # put back
    for wrong in ({"language": "xx"}, {"speed": 3}, {"voice": {"id": "../x", "name": "X"}}):
        assert client.post(f"{URL}/test", json={**wanted, **wrong}).status_code == 422


def test_the_last_conversation_is_told_to_the_operator(
    operator: tuple[TestClient, list[str]], labs: ElevenLabs, db: Session
) -> None:
    client, _ = operator
    llm.journal(db, None, None, realtime.TASK, realtime.MODEL, None, 0, 0, 0.0, 0.0, "coupé")
    last = state(client)["last"]
    assert (last["ok"], last["problem"]) == (False, "coupé") and last["at"]


def test_another_key_asks_for_another_trial(
    operator: tuple[TestClient, list[str]], line: ElevenLabs, db: Session
) -> None:
    client = with_key(operator)
    client.post(f"{URL}/test")
    client.put(URL, json={"enabled": True})
    with_key(operator)
    out = state(client)
    assert (out["enabled"], out["tried_at"], out["key_source"]) == (False, None, "admin")
    client.post(f"{URL}/test")
    client.put(URL, json={"enabled": True})
    assert client.delete(f"{URL}/key").status_code == 204
    # the voice stays chosen, for the next key
    assert state(client) == {**OFF, "voice": "Claire", "voice_id": "mine-lib3"}
    assert not realtime.available()
    assert client.delete(f"{URL}/key").status_code == 204
    assert len(journal(db, "live_key_removed")) == 1


def test_the_administration_only(make_client: Factory, labs: ElevenLabs) -> None:
    client: TestClient = make_client()
    assert client.post(f"{URL}/test").status_code == 401
    assert client.get(f"{URL}/voices").status_code == 401
    assert client.put(URL, json={"enabled": True}).status_code == 401
    assert client.put(f"{URL}/key", json={"key": KEY, "code": "1"}).status_code == 401
    assert client.delete(f"{URL}/key").status_code == 401


# ---------- what is left on the account ------------------------------------------------------


def balance(client: TestClient, service: str = "elevenlabs") -> Any:
    res = client.get(f"/admin/settings/balances/{service}")
    assert res.status_code == 200, res.text
    return res.json()


def test_the_credits_left_at_elevenlabs(
    operator: tuple[TestClient, list[str]], labs: ElevenLabs
) -> None:
    nothing = {"left": None, "total": None, "renews_at": None, "problem": None, "notes": []}
    assert balance(operator[0]) == {"unit": "credits", "has_key": False, **nothing}
    client = with_key(operator)
    assert balance(client) == {
        "unit": "credits",
        "has_key": True,
        "left": 84_000,
        "total": 100_000,
        "renews_at": "2027-01-02T00:00:00Z",
        "problem": None,
        "notes": [],
    }


def test_more_than_the_plan_was_used_and_a_bill_waits(
    operator: tuple[TestClient, list[str]], labs: ElevenLabs
) -> None:
    client = with_key(operator)
    assert labs.subscription is not None
    labs.subscription |= {
        "character_count": 104_000,
        "current_overage": {"amount": "1.2", "currency": "usd"},
        "has_open_invoices": True,
        "next_character_count_reset_unix": None,
    }
    out = balance(client)
    assert (out["left"], out["total"], out["renews_at"]) == (0, 100_000, None)
    assert out["notes"] == [
        "Dépassement en cours : 1,20 $, en plus du forfait.",
        "Une facture ElevenLabs attend son paiement.",
    ]


def test_a_key_that_may_not_read_the_account(
    operator: tuple[TestClient, list[str]], labs: ElevenLabs
) -> None:
    client = with_key(operator)
    labs.subscription = None
    out = balance(client)
    assert out["left"] is None and "« User »" in out["problem"]
    labs.subscription = {"character_count": "?"}  # not what is documented
    assert balance(client)["problem"] == "La réponse d'ElevenLabs est illisible."


def test_openrouter_s_balance_and_who_reads_them(
    operator: tuple[TestClient, list[str]], openrouter: Any, make_client: Factory
) -> None:
    client, _ = operator
    assert balance(client, "openrouter")["has_key"] is False
    get_settings().openrouter_api_key = "sk-or-v1-good"
    try:
        out = balance(client, "openrouter")
        openrouter.down = True
        assert balance(client, "openrouter")["problem"] == "OpenRouter ne répond pas."
    finally:
        get_settings().openrouter_api_key = ""
    assert (out["unit"], out["left"], out["total"]) == ("usd", 3.68, 5.0)
    assert client.get("/admin/settings/balances/autre").status_code == 422
    assert make_client().get("/admin/settings/balances/openrouter").status_code == 401
