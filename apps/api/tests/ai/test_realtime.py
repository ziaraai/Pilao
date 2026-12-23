"""ElevenLabs behind the live conversation (ADR-073): what Pilao makes there, what it asks, and
what the operator reads when it refuses."""

import asyncio
import json
import threading
import time
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest
import uvicorn
from sqlalchemy.orm import Session

from app.ai import realtime
from app.core import crypto
from app.core.config import get_settings
from tests.core.test_runtime import put
from tests.fake_elevenlabs import KEY, ElevenLabs, create_app

ANSWERS = "la-cle-des-questions"


@pytest.fixture
def labs(monkeypatch: pytest.MonkeyPatch) -> ElevenLabs:
    fake = ElevenLabs()
    client = httpx.Client(transport=httpx.MockTransport(fake))
    monkeypatch.setattr(realtime, "_http", lambda: client)
    monkeypatch.setattr(get_settings(), "elevenlabs_api_key", KEY)
    monkeypatch.setattr(get_settings(), "api_public_url", "https://app.pilao.test/api")
    monkeypatch.setattr(get_settings(), "live_speak_model", "acme_voice")
    return fake


def prepared() -> dict[str, str]:
    """What a trial that works keeps."""
    kept: dict[str, str] = {}
    realtime.prepare(ANSWERS, kept.update)
    return {**kept, "settings": realtime.settings_now()}


def switched_on(db: Session, setup: dict[str, str]) -> None:
    put(db, "live.setup", value=setup)
    put(db, "live.answers_key", secret=crypto.encrypt(ANSWERS, "live.answers_key"))
    put(db, "live.enabled", value=True)


def test_the_agent_has_no_model_of_its_own_and_keeps_nothing(db: Session, labs: ElevenLabs) -> None:
    kept = prepared()
    assert labs.secrets == {"sec_1": ANSWERS}
    made = labs.agents[kept["agent"]]
    assert ANSWERS not in json.dumps(made)  # only the number of the secret
    talk = made["conversation_config"]
    prompt = talk["agent"]["prompt"]
    assert (prompt["llm"], prompt["backup_llm_config"]) == (
        "custom-llm",
        {"preference": "disabled"},
    )
    assert prompt["custom_llm"] == {
        "url": "https://app.pilao.test/api/voice",
        "model_id": "pilao",
        "api_type": "chat_completions",
        "api_key": {"secret_id": "sec_1"},
        "request_headers": {"x-pilao-conversation": {"variable_name": "system__conversation_id"}},
    }
    assert (talk["agent"]["language"], talk["agent"]["first_message"]) == ("fr", "")
    assert talk["tts"]["model_id"] == "acme_voice"
    assert made["platform_settings"]["auth"] == {"enable_auth": True}
    assert made["platform_settings"]["privacy"] == {
        "record_voice": False,
        "retention_days": 0,
        "delete_transcript_and_pii": True,
        "delete_audio": True,
    }


def test_a_french_voice_is_found(db: Session, labs: ElevenLabs) -> None:
    kept = prepared()  # none in the account: the most used of the library
    assert (kept["voice"], kept["voice_name"]) == ("mine-lib3", "Claire")
    labs.voices = [
        {"voice_id": "en", "category": "premade", "labels": {"language": "en"}},
        {"voice_id": "boss", "category": "cloned", "labels": {"language": "fr"}},
        {"voice_id": "fr", "name": "Léa", "category": "professional", "labels": {"language": "fr"}},
    ]
    assert realtime.french_voice() == realtime.Voice("fr", "Léa")  # never somebody's clone
    get_settings().live_voice_id = "boss"
    try:
        assert realtime.french_voice().id == "boss"  # unless the server names it
    finally:
        get_settings().live_voice_id = ""
    labs.voices, labs.shared = [], []
    with pytest.raises(realtime.RealtimeError, match="Aucune voix française"):
        realtime.french_voice()


def test_the_same_agent_is_updated(db: Session, labs: ElevenLabs) -> None:
    first = prepared()
    put(db, "live.setup", value=first)
    again: dict[str, str] = {}
    assert realtime.prepare("une-autre-cle", again.update) == first["agent"]
    assert (again["agent"], again["secret"]) == (first["agent"], first["secret"])
    assert labs.secrets == {"sec_1": "une-autre-cle"} and len(labs.agents) == 1
    labs.agents.clear()  # another account, or deleted by hand
    labs.secrets.clear()
    third = prepared()
    assert third["agent"] in labs.agents and labs.secrets[third["secret"]] == ANSWERS


def test_what_is_made_there_is_known_even_when_the_rest_fails(
    db: Session, labs: ElevenLabs
) -> None:
    labs.shared = []
    kept: list[dict[str, str]] = []
    with pytest.raises(realtime.RealtimeError):
        realtime.prepare(ANSWERS, lambda made: kept.append(dict(made)))
    assert kept == [{"secret": "sec_1"}]


def test_a_release_that_changes_the_agent_asks_for_a_new_trial(
    db: Session, labs: ElevenLabs, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert realtime.outdated() is False  # nothing made yet
    switched_on(db, prepared())
    assert (realtime.outdated(), realtime.available()) == (False, True)
    monkeypatch.setattr(realtime, "KEYWORDS", ["Pilao"])
    assert (realtime.outdated(), realtime.available()) == (True, True)  # it still works


def test_a_ticket_opens_one_conversation(
    db: Session, labs: ElevenLabs, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(realtime.RealtimeError):
        realtime.ticket()
    switched_on(db, prepared())
    ticket = realtime.ticket()
    assert ticket == realtime.Ticket("webrtc", f"tok_{labs.numbers[-1]}", labs.numbers[-1])
    monkeypatch.setattr(get_settings(), "live_transport", "websocket")
    ticket = realtime.ticket()
    assert ticket.transport == "websocket" and ticket.value.startswith("ws://")
    assert ticket.number == labs.numbers[-1]


def test_a_refusal_is_said_without_the_key(
    db: Session, labs: ElevenLabs, monkeypatch: pytest.MonkeyPatch
) -> None:
    realtime.check_key(KEY)
    with pytest.raises(realtime.KeyRefused, match="refuse la clé : Invalid API key"):
        realtime.check_key("sk_wrong")

    def refuse(_: httpx.Request) -> httpx.Response:
        detail = [{"loc": ["body", "tts"], "msg": f"bad {KEY}"}]
        return httpx.Response(422, json={"detail": detail})

    client = httpx.Client(transport=httpx.MockTransport(refuse))
    monkeypatch.setattr(realtime, "_http", lambda: client)
    with pytest.raises(realtime.RealtimeError) as said:
        realtime.prepare(ANSWERS, lambda _: None)
    assert str(said.value) == "ElevenLabs a répondu : bad ••• (body.tts)"

    def cut(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    client2 = httpx.Client(transport=httpx.MockTransport(cut))
    monkeypatch.setattr(realtime, "_http", lambda: client2)
    with pytest.raises(realtime.RealtimeError, match="ne répond pas"):
        realtime.check_key(KEY)


# ---------- the trial: a real conversation, over a real line ------------------------------------


@pytest.fixture
def line(labs: ElevenLabs) -> Iterator[ElevenLabs]:
    """The conversations of ``labs`` on a port of this machine."""
    server = uvicorn.Server(uvicorn.Config(create_app(labs), port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    labs.base = f"ws://127.0.0.1:{port}"
    labs.speed = 200
    yield labs
    server.should_exit = True
    thread.join(5)


def answering(*lines: str) -> Any:
    async def ask(_: str, __: dict[str, str], ___: dict[str, Any]) -> AsyncIterator[str]:
        await asyncio.sleep(0)
        for line in lines:
            yield line

    return ask


def test_a_trial_hears_the_answer(db: Session, line: ElevenLabs) -> None:
    kept = prepared()
    piece = {"choices": [{"delta": {"content": "Bonjour, ici Pilao."}}]}
    line.ask = answering(f"data: {json.dumps(piece)}", ": ", "data: [DONE]")
    asked: list[str] = []

    def question(number: str) -> str:
        asked.append(number)
        return "Essai"

    trial = realtime.try_talking(kept["agent"], question)
    assert trial.said == "Bonjour, ici Pilao." and asked[0].startswith("conv_")
    assert trial.sound is not None and trial.sound[:4] == b"RIFF" and len(trial.sound) > 1000
    assert 0 < trial.seconds < 10


def test_a_trial_says_why_it_failed(db: Session, line: ElevenLabs) -> None:
    kept = prepared()

    async def refused(*_: Any) -> AsyncIterator[str]:
        raise RuntimeError("401")
        yield ""

    line.ask = refused
    with pytest.raises(realtime.RealtimeError, match="custom_llm generation failed: 401"):
        realtime.try_talking(kept["agent"], lambda _: "Essai")
    line.base = "ws://127.0.0.1:9"
    with pytest.raises(realtime.RealtimeError, match="n'a pas pu avoir lieu"):
        realtime.try_talking(kept["agent"], lambda _: "Essai")
