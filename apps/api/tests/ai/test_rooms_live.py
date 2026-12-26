# ruff: noqa: F811 - the fixtures of the first choice, imported
"""Conversations in real rooms (ADR-094), with LiveKit's own server on this machine: ElevenLabs'
ear and voice alone are played (``tests/fake_elevenlabs.py``). Without that server, skipped:

    LIVEKIT_SERVER=/path/to/livekit-server uv run pytest tests/ai/test_rooms_live.py
"""

import asyncio
import contextlib
import json
import os
import socket
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
import uvicorn
from fakeredis import FakeRedis
from fastapi import FastAPI, Request, Response
from livekit import api, rtc
from livekit.agents import JobExecutorType
from sqlalchemy import Connection
from sqlalchemy.orm import Session

from app.ai import room_agent, room_trial, rooms
from app.core.config import get_settings
from app.domain.live import TONGUES, trial_words
from app.routers.voice import get_sessions
from tests.ai.test_realtime import ANSWERS, labs, line, prepared, switched_on  # noqa: F401
from tests.ai.test_rooms import installed, redis  # noqa: F401 - the fixture
from tests.api.crm_helpers import Factory
from tests.conftest import _new_session
from tests.fake_elevenlabs import ElevenLabs, tone

SERVER = os.environ.get("LIVEKIT_SERVER", "")
pytestmark = pytest.mark.skipif(not SERVER, reason="LIVEKIT_SERVER: no LiveKit server here")
FRENCH = TONGUES["fr"].trial


def open_rooms(here: rooms.Place) -> set[str]:
    async def ask() -> set[str]:
        async with api.LiveKitAPI(here.url, here.key, here.secret) as livekit:
            found = await livekit.room.list_rooms(api.ListRoomsRequest())
            return {room.name for room in found.rooms}

    return asyncio.run(ask())


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def place() -> Iterator[rooms.Place]:
    port, secret = free_port(), "un-secret-de-trente-deux-lettres-au-moins"
    settings = f"""
port: {port}
rtc:
  tcp_port: {free_port()}
  port_range_start: 50000
  port_range_end: 50100
keys:
  APIpilao: {secret}
logging:
  level: error
"""
    ours = ["--bind", "127.0.0.1", "--node-ip", "127.0.0.1", "--config-body", settings]
    quiet = subprocess.DEVNULL
    run = subprocess.Popen([SERVER, *ours], stdout=quiet, stderr=quiet)
    here = rooms.Place(f"ws://127.0.0.1:{port}", "APIpilao", secret)
    for _ in range(100):
        try:
            rooms.check(here)
            break
        except rooms.RoomsError:
            time.sleep(0.05)
    yield here
    run.terminate()
    run.wait(5)


@pytest.fixture
def pilao(
    make_client: Factory, conn: Connection, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """This very application, on a port: where the service asks its questions."""
    app = make_client().app
    app.dependency_overrides[get_sessions] = lambda: lambda: _new_session(conn)  # type: ignore[attr-defined]
    run = uvicorn.Server(uvicorn.Config(app, port=free_port(), log_level="error"))
    thread = threading.Thread(target=run.run, daemon=True)
    thread.start()
    while not run.started:
        time.sleep(0.01)
    monkeypatch.setattr(get_settings(), "voice_api_url", f"http://127.0.0.1:{run.config.port}")
    yield
    run.should_exit = True
    thread.join(5)


@pytest.fixture
def service(
    db: Session,
    line: ElevenLabs,
    place: rooms.Place,
    pilao: None,
    redis: FakeRedis,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[ElevenLabs]:
    """Pilao waiting for conversations, in this process: the settings are those of the test."""
    monkeypatch.setattr(get_settings(), "elevenlabs_api_url", line.base.replace("ws", "http"))
    switched_on(db, prepared())
    installed(db, place)
    line.speed = 15
    made = room_agent.server(place, 1)
    made._job_executor_type = JobExecutorType.THREAD
    ready, loop = threading.Event(), asyncio.new_event_loop()
    made.on("worker_registered", lambda *_: ready.set())
    thread = threading.Thread(target=lambda: loop.run_until_complete(made.run()), daemon=True)
    thread.start()
    assert ready.wait(20)
    yield line
    asyncio.run_coroutine_threadsafe(made.aclose(), loop).result(20)
    thread.join(5)


def test_pilao_calls_itself(service: ElevenLabs) -> None:
    ticket = rooms.ticket(types=True)
    trial = room_trial.hold(ticket, trial_words(ANSWERS, ticket.number), FRENCH)
    assert (trial.said, trial.heard) == (FRENCH, FRENCH)
    assert trial.sound is not None and trial.sound[:4] == b"RIFF" and len(trial.sound) > 50_000
    ear, voice = (dict(service.senses)[name] for name in ("ear", "voice"))
    assert (ear["language_code"], ear["model_id"]) == ("fr", "scribe_v2_realtime")
    assert voice["model_id"] == "eleven_flash_v2_5"


@pytest.mark.parametrize(
    ("without", "told"),
    [("ear", "refuse la clé pour l'oreille"), ("voice", "refuse la clé pour la voix")],
)
def test_a_key_that_may_not_do_it_is_told(service: ElevenLabs, without: str, told: str) -> None:
    service.without = {without}
    ticket = rooms.ticket(types=True)
    with pytest.raises(rooms.RoomsError, match=told):
        room_trial.hold(ticket, trial_words(ANSWERS, ticket.number), FRENCH)


def test_nobody_in_the_room(
    db: Session,
    labs: ElevenLabs,
    place: rooms.Place,
    redis: FakeRedis,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    switched_on(db, prepared())
    installed(db, place)
    monkeypatch.setattr(room_trial, "TO_ENTER_SECONDS", 0.5)
    with pytest.raises(rooms.RoomsError, match="n'est pas entré dans la salle"):
        room_trial.hold(rooms.ticket(types=True), "Essai", FRENCH)
    monkeypatch.setattr(rooms, "place", lambda: rooms.Place("ws://127.0.0.1:9", "k", "s" * 32))
    with pytest.raises(rooms.RoomsError, match="n'a pas ouvert la salle"):
        room_trial.hold(rooms.ticket(types=True), "Essai", FRENCH)


# ---------- a person ------------------------------------------------------------------------------


class Script:
    """What Pilao answers, in order, and what it was asked."""

    def __init__(self) -> None:
        self.answers: list[list[dict[str, Any]]] = []
        self.asked: list[list[dict[str, str]]] = []
        self.numbers: set[str] = set()

    def app(self) -> FastAPI:
        app = FastAPI()

        @app.post("/voice/chat/completions")
        async def answer(request: Request) -> Response:
            self.asked.append((await request.json())["messages"])
            self.numbers.add(request.headers["x-pilao-conversation"])
            if not self.answers:
                return Response(status_code=503)
            lines = [
                f"data: {json.dumps({'choices': [{'delta': d}]})}\n\n" for d in self.answers.pop(0)
            ]
            return Response("".join([": \n\n", *lines, "data: [DONE]\n\n"]))

        return app


@pytest.fixture
def script(service: ElevenLabs, monkeypatch: pytest.MonkeyPatch) -> Iterator[Script]:
    made = Script()
    run = uvicorn.Server(uvicorn.Config(made.app(), port=free_port(), log_level="error"))
    thread = threading.Thread(target=run.run, daemon=True)
    thread.start()
    while not run.started:
        time.sleep(0.01)
    monkeypatch.setattr(get_settings(), "voice_api_url", f"http://127.0.0.1:{run.config.port}")
    yield made
    run.should_exit = True
    thread.join(5)


class Person(room_trial._Room):
    """A page: it speaks and listens, and knows why the room ended."""

    def __init__(self, number: str) -> None:
        super().__init__(number)
        self.closed: list[int] = []
        self.words = b""
        self.room.on("disconnected", self.closed.append)
        self.source = rtc.AudioSource(room_trial.RATE, 1)

    async def come(self, ticket: Any) -> None:
        await self.room.connect(ticket.address, ticket.value)
        track = rtc.LocalAudioTrack.create_audio_track("micro", self.source)
        options = rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
        await self.room.local_participant.publish_track(track, options)
        await self.until(lambda: self.state() == "listening", 10, "personne")
        self._keep(asyncio.create_task(self.breathe()))

    async def breathe(self) -> None:
        """A microphone never stops: silence between two sentences."""
        step = room_trial.RATE // 50 * 2
        while True:
            now, self.words = self.words[:step], self.words[step:]
            sound = now.ljust(step, b"\0")
            await self.source.capture_frame(rtc.AudioFrame(sound, room_trial.RATE, 1, step // 2))

    def speak(self, seconds: float = 1.0) -> None:
        self.words = tone(seconds, room_trial.RATE)


def held(talk: Callable[[Person], Any]) -> Person:
    async def run() -> Person:
        ticket = rooms.ticket()
        person = Person(ticket.number)
        try:
            await person.come(ticket)
            await talk(person)
        finally:
            await person.close()
        return person

    return asyncio.run(run())


def test_somebody_speaks_cuts_pilao_off_and_says_goodbye(
    service: ElevenLabs, script: Script
) -> None:
    service.script = ["Combien de clients avons-nous ?", "Et de devis ?", "Merci, au revoir."]
    long = "Vous avez douze clients, et je vais vous les citer un par un jusqu'au dernier. "
    end = {"tool_calls": [{"function": {"name": "end_call", "arguments": "{}"}}]}
    script.answers = [[{"content": long * 4}], [{"content": "Trois devis."}], [end]]

    async def talk(person: Person) -> None:
        person.speak()
        await person.until(lambda: person.state() == "speaking", 10, "il ne répond pas")
        await asyncio.sleep(3.5)  # the first seconds are kept from an echo
        person.speak()
        await person.until(lambda: len(script.asked) == 2, 5, "il ne s'est pas tu")
        await person.until(lambda: person.state() == "speaking", 10, "il ne répond plus")
        await person.until(lambda: person.state() == "listening", 10, "il parle encore")
        person.speak()
        with contextlib.suppress(rooms.RoomsError):  # the room is closed by Pilao
            await person.until(lambda: bool(person.closed), 8, "la salle est ouverte")

    person = held(talk)
    assert person.closed == [rtc.DisconnectReason.ROOM_DELETED]
    assert script.numbers == {person.number} and rooms.noted(person.number) is None
    said = [m["content"] for m in script.asked[-1]]
    assert (said[0], said[2:]) == (
        "Combien de clients avons-nous ?",
        ["Et de devis ?", "Trois devis.", "Merci, au revoir."],
    )
    assert long.startswith(said[1][:40]) and len(said[1]) < len(long) * 3  # only what was heard
    assert next(iter(person.heard.values())) == "Combien de clients avons-nous ?"


def test_when_pilao_cannot_answer_it_leaves_and_says_why(
    service: ElevenLabs, script: Script
) -> None:
    service.script = ["Bonjour"]

    async def talk(person: Person) -> None:
        person.speak()
        with contextlib.suppress(rooms.RoomsError):
            await person.until(lambda: False, 8, "il est resté")
        assert not person.room.remote_participants  # alone: the page calls ElevenLabs

    person = held(talk)
    assert rooms.noted(person.number) == "Pilao n'a pas répondu : erreur 503"


def test_the_room_ends_with_the_page(
    service: ElevenLabs, script: Script, place: rooms.Place
) -> None:
    async def talk(_: Person) -> None: ...

    person = held(talk)
    for _ in range(40):
        if person.number not in open_rooms(place):
            return
        time.sleep(0.1)
    raise AssertionError("the room is still open")
