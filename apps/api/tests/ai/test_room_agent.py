"""Pilao in a LiveKit room (ADR-094): how it hears and speaks, what it asks Pilao, when it hangs
up. The conversation itself is held in ``test_rooms_live.py``, with a real LiveKit server."""

import asyncio
import json
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest
from livekit.agents import llm
from livekit.agents.types import FlushSentinel

from app.ai import room_agent
from app.ai.realtime import NUMBER_HEADER
from app.ai.room_agent import OVER, About, PilaoSilent, answers, said_so_far, senses, turns


def test_what_the_ticket_says_is_read() -> None:
    about = About.read('{"voice": "v1", "language": "ar", "speed": 1.1, "eagerness": "patient"}')
    assert about == About("v1", "ar", 1.1, "patient")
    for odd in ("", "[]", "non", '{"language": "xx", "speed": "vite", "eagerness": "?"}'):
        assert About.read(odd) == About("", "fr", 1.0, "normal")


def test_it_hears_and_speaks_as_the_operator_chose(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: dict[str, dict[str, Any]] = {}

    def made(name: str) -> Callable[..., str]:
        def make(**how: Any) -> str:
            asked[name] = how
            return name

        return make

    monkeypatch.setattr(room_agent.elevenlabs, "STT", made("ear"))
    monkeypatch.setattr(room_agent.elevenlabs, "TTS", made("voice"))
    assert senses(About("v1", "fr", 1.1, "eager"), "sk_une_cle") == ("ear", "voice")
    ear, voice = asked["ear"], asked["voice"]
    assert (ear["api_key"], ear["language_code"]) == ("sk_une_cle", "fr")
    assert "DPGF" in ear["keyterms"]
    assert (voice["voice_id"], voice["language"], voice["voice_settings"].speed) == (
        "v1",
        "fr",
        1.1,
    )
    assert voice["encoding"].startswith("pcm_")  # its default cannot be read back (MP3)


def test_a_patient_ear_waits_longer() -> None:
    waits = [
        (room_agent.silence(e), turns(e)["endpointing"]["min_delay"])
        for e in ("eager", "normal", "patient")
    ]
    assert waits == sorted(waits) and len(set(waits)) == 3
    # its own ways to guess an answer before the end of the question, or to ask LiveKit's
    # servers whether somebody interrupts: neither
    assert turns("normal")["preemptive_generation"] == {"enabled": False}
    assert turns("normal")["interruption"]["mode"] == "vad"


def test_what_was_said_is_given_back_in_order() -> None:
    talk = llm.ChatContext()
    talk.add_message(role="system", content="Rien")
    talk.add_message(role="user", content="Combien de clients ?")
    talk.add_message(role="assistant", content="Vous en avez 12.")
    talk.add_message(role="user", content=["Et de ", "devis ?"])
    assert [(m["role"], m["content"].replace("\n", "")) for m in said_so_far(talk)] == [
        ("user", "Combien de clients ?"),
        ("assistant", "Vous en avez 12."),
        ("user", "Et de devis ?"),
    ]


def pieces(reply: Callable[[httpx.Request], httpx.Response]) -> list[Any]:
    async def run() -> list[Any]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as http:
            return [p async for p in answers(http, "la-cle", "pilao-1", [])]

    return asyncio.run(run())


def stream(*deltas: dict[str, Any]) -> httpx.Response:
    lines = [": \n\n"]
    lines += [f"data: {json.dumps({'choices': [{'delta': d}]})}\n\n" for d in deltas]
    return httpx.Response(200, text="".join([*lines, "data: [DONE]\n\n"]))


def test_each_piece_of_the_answer_is_said_at_once() -> None:
    asked: list[httpx.Request] = []

    def pilao(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return stream({"content": ""}, {"content": "Je regarde. "}, {"content": "Vous en avez 12."})

    first, cut, second, end = pieces(pilao)
    assert (first, second) == ("Je regarde. ", "Vous en avez 12.")
    assert isinstance(cut, FlushSentinel) and isinstance(end, FlushSentinel)
    [request] = asked
    assert str(request.url) == "http://localhost:8000/voice/chat/completions"
    assert request.headers["authorization"] == "Bearer la-cle"
    assert request.headers[NUMBER_HEADER] == "pilao-1"
    tools = json.loads(request.content)["tools"]
    assert [t["function"]["name"] for t in tools] == ["end_call"]


def test_it_hangs_up_when_pilao_says_so() -> None:
    call = {"tool_calls": [{"function": {"name": "end_call", "arguments": "{}"}}]}
    assert pieces(lambda _: stream({"content": ""}, call)) == [OVER]
    assert pieces(lambda _: stream({"content": ""})) == []  # nothing to say: it listens


def test_without_an_answer_the_page_will_go_elsewhere() -> None:
    def cut(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no")

    for down in (cut, lambda _: httpx.Response(502), lambda _: httpx.Response(401)):
        with pytest.raises(PilaoSilent):
            pieces(down)


@pytest.mark.parametrize(
    ("raw", "told"),
    [
        ("ElevenLabs STT error [quota_exceeded]", "crédits"),
        ("message='Invalid response status', status_code=401", "refuse la clé"),
        ("ElevenLabs STT error [auth_error]", "refuse la clé"),
        ("message='x', status_code=403", "refuse la clé"),
        ("could not connect to ElevenLabs", "could not connect to ElevenLabs"),
    ],
)
def test_why_it_stopped_is_told_to_the_operator(raw: str, told: str) -> None:
    assert told in room_agent.why("tts_error", raw)
    assert "voix" in room_agent.why("tts_error", raw)
    assert "oreille" in room_agent.why("stt_error", raw)


def test_a_room_that_cannot_be_closed_is_left_all_the_same() -> None:
    """LiveKit is cut at the last word: the service must not stay there, paid by the minute."""

    class Job:
        room = SimpleNamespace(name="pilao-1")
        left = 0

        async def delete_room(self) -> None:
            raise ConnectionError("cut")

        def shutdown(self, reason: str = "") -> None:
            self.left += 1

    job = Job()

    async def end() -> None:
        call = room_agent.Call(cast(Any, job), cast(Any, None), "clé")
        await call.close()
        await call.close()
        await call.leave()

    asyncio.run(end())
    assert job.left == 1
