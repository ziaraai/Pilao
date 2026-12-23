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
from app.ai.realtime import Choice, Voice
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


def prepared(wanted: Choice | None = None) -> dict[str, str]:
    """What a trial that works keeps."""
    kept: dict[str, str] = {}
    _, wanted = realtime.prepare(ANSWERS, kept.update, wanted or Choice())
    return {**kept, **wanted.kept(), "settings": realtime.settings_now(wanted)}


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


# the voice of the account's owner, cloned with ElevenLabs' best quality
CLONED = {"name": "Moi", "category": "professional", "is_owner": True, "labels": {"language": "fr"}}


def test_a_french_voice_is_found(db: Session, labs: ElevenLabs) -> None:
    kept = prepared()  # none in the account: the most used of the library
    assert (kept["voice"], kept["voice_name"]) == ("mine-lib3", "Claire")
    labs.voices = [
        {"voice_id": "en", "category": "premade", "labels": {"language": "en"}},
        {"voice_id": "boss", "category": "cloned", "labels": {"language": "fr"}},
        {**CLONED, "voice_id": "boss2"},
        {"voice_id": "fr", "name": "Léa", "category": "professional", "labels": {"language": "fr"}},
    ]
    assert realtime.voice_in("fr") == Voice("fr", "Léa")  # never somebody's clone
    get_settings().live_voice_id = "boss"
    try:
        assert realtime.voice_in("fr").id == "boss"  # unless the server names it
    finally:
        get_settings().live_voice_id = ""
    labs.voices, labs.shared = [], []
    with pytest.raises(realtime.RealtimeError, match="Aucune voix n'a été trouvée"):
        realtime.voice_in("fr")


def test_the_same_agent_is_updated(db: Session, labs: ElevenLabs) -> None:
    first = prepared()
    put(db, "live.setup", value=first)
    again: dict[str, str] = {}
    assert realtime.prepare("une-autre-cle", again.update, Choice())[0] == first["agent"]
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
        realtime.prepare(ANSWERS, lambda made: kept.append(dict(made)), Choice())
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
    assert realtime.ticket("webrtc").transport == "webrtc"  # the page asks for the other one


def test_the_operator_s_choice_is_the_agent_s(db: Session, labs: ElevenLabs) -> None:
    wanted = Choice(Voice("lib2", "Anne", "own2", "lib2"), "ar", 1.1, "eager")
    kept = prepared(wanted)
    assert kept["voice"] == "mine-lib2"  # added to the account
    talk = labs.agents[kept["agent"]]["conversation_config"]
    assert (talk["tts"]["voice_id"], talk["tts"]["speed"]) == ("mine-lib2", 1.1)
    assert talk["agent"]["language"] == "ar" and talk["turn"]["turn_eagerness"] == "eager"
    switched_on(db, kept)
    assert realtime.outdated() is False
    now = realtime.chosen()
    assert now == Choice(Voice("mine-lib2", "Anne", "own2", "lib2"), "ar", 1.1, "eager")
    added = [path for _, path, _ in labs.asked if "voices/add" in path]
    prepared(now)  # the same again: it is in the account
    prepared(wanted)
    assert added == [path for _, path, _ in labs.asked if "voices/add" in path]
    labs.voices.clear()  # another account: taken from the library again
    assert prepared(now)["voice"] == "mine-lib2" and len(labs.voices) == 1
    with pytest.raises(realtime.RealtimeError, match="Léa » n'est plus dans le compte"):
        prepared(Choice(Voice("gone", "Léa")))


def test_a_former_setup_speaks_french_as_before(db: Session, labs: ElevenLabs) -> None:
    kept = prepared()
    switched_on(db, {k: kept[k] for k in ("agent", "secret", "voice", "voice_name", "settings")})
    assert realtime.chosen() == Choice(Voice("mine-lib3", "Claire"))
    assert realtime.available() and realtime.outdated() is False


def test_the_voices_to_choose_from(db: Session, labs: ElevenLabs) -> None:
    labs.voices = [
        {"voice_id": "boss", "name": "Chef", "category": "cloned", "labels": {"language": "fr"}},
        {
            "voice_id": "sarah",
            "name": "Sarah",
            "category": "premade",
            "labels": {"language": "en", "gender": "female"},
            "preview_url": "https://voix/sarah-en.mp3",
            "verified_languages": [
                {"language": "fr", "accent": "standard", "preview_url": "https://voix/sarah.mp3"}
            ],
        },
        {"voice_id": "bill", "name": "Bill", "category": "premade", "labels": {"language": "en"}},
        {
            "voice_id": "mine-lib3",
            "name": "Claire",
            "category": "professional",
            "labels": {"language": "fr"},
            "sharing": {"original_voice_id": "lib3"},
            "preview_url": "javascript:alert(1)",
        },
    ]
    labs.voices += [
        {**CLONED, "voice_id": "boss2"},
        {
            "voice_id": "mine-lib1",
            "name": "Paul",
            "category": "generated",  # as some of their library are
            "labels": {"language": "fr", "gender": "male", "accent": "parisian"},
            "sharing": {"original_voice_id": "lib1"},
        },
    ]
    found, more = realtime.offered("fr", "", "", 0)
    assert [(v.voice.name, v.mine) for v in found] == [
        ("Sarah", True),
        ("Paul", True),
        ("Claire", True),
        ("Anne", False),
    ]  # never somebody's clone, nor twice the same
    assert (found[0].sample, found[2].sample, more) == ("https://voix/sarah.mp3", None, False)
    assert found[3].voice.owner and found[3].voice.id == found[3].voice.source
    with pytest.raises(realtime.RealtimeError, match="voix clonée"):
        realtime.prepare(ANSWERS, lambda _: None, Choice(Voice("boss2", "Moi")))
    assert [v.voice.name for v in realtime.offered("fr", "male", "", 0)[0]] == ["Paul"]
    assert [v.voice.name for v in realtime.offered("fr", "", "clai", 0)[0]] == ["Claire"]
    assert realtime.offered("tr", "", "", 0) == ([], False)
    labs.shared = [{**labs.shared[1], "voice_id": f"v{n}"} for n in range(25)]
    assert realtime.offered("fr", "", "", 0)[1] is True
    second, more = realtime.offered("fr", "", "", 1)
    assert (len(second), more) == (5, False)  # the account's are on the first page only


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
        realtime.prepare(ANSWERS, lambda _: None, Choice())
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
