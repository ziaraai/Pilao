"""Pilao in a LiveKit room (ADR-094): it hears with ElevenLabs, asks Pilao, and says the answer
with ElevenLabs. Run by the voice service (``app/workers/voice.py``), never by the API: this file
loads LiveKit's whole library.

It holds nothing of the company: the question goes to Pilao with the number of the room, and Pilao
knows whose it is (``app/routers/voice.py``). The words are written in no log, no recording.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass
from typing import Any

import httpx
from livekit.agents import (
    NOT_GIVEN,
    Agent,
    AgentServer,
    AgentSession,
    APIConnectOptions,
    CloseEvent,
    CloseReason,
    JobContext,
    TurnHandlingOptions,
    inference,
    llm,
    room_io,
)
from livekit.agents.types import FlushSentinel
from livekit.agents.voice import ModelSettings
from livekit.agents.voice.agent_session import SessionConnectOptions
from livekit.plugins import elevenlabs

from app.ai import realtime, rooms
from app.core import runtime
from app.core.config import get_settings
from app.domain.live import OWN_TONGUE, TONGUES
from app.platform_settings import LIVE_ANSWERS_KEY, LIVE_KEY

logger = logging.getLogger("pilao.voice")

SILENCES: dict[str, float] = {"eager": 0.4, "normal": 0.6, "patient": 1.0}  # seconds
WAITS: dict[str, tuple[float, float]] = {
    "eager": (0.3, 2.0),
    "normal": (0.5, 3.0),
    "patient": (0.9, 4.5),
}
PULSES_MISSED = 12  # seconds without a line from Pilao, which sends one each second
END_CALL = {
    "type": "function",
    "function": {"name": "end_call", "parameters": {"type": "object", "properties": {}}},
}


class Over:
    """Pilao says the conversation is over."""


OVER = Over()


class PilaoSilent(Exception):
    pass


@dataclass(frozen=True)
class About:
    """How to speak, as the ticket says it (``rooms.ticket``)."""

    voice: str
    language: str
    speed: float
    eagerness: str

    @classmethod
    def read(cls, raw: str) -> "About":
        try:
            found = json.loads(raw or "{}")
        except ValueError:
            found = {}
        found = found if isinstance(found, dict) else {}
        language, eagerness, speed = (found.get(k) for k in ("language", "eagerness", "speed"))
        return cls(
            voice=str(found.get("voice") or ""),
            language=language if language in TONGUES else OWN_TONGUE,
            speed=float(speed) if isinstance(speed, int | float) else 1.0,
            eagerness=eagerness if eagerness in SILENCES else "normal",
        )


def silence(eagerness: str) -> float:
    return SILENCES[eagerness]


def senses(about: About, key: str) -> tuple[elevenlabs.STT, elevenlabs.TTS]:
    s = get_settings()
    url = f"{s.elevenlabs_api_url.rstrip('/')}/v1"
    ear = elevenlabs.STT(
        api_key=key,
        base_url=url,
        model=s.livekit_hear_model,
        language_code=about.language,
        keyterms=realtime.KEYWORDS,
        server_vad={"vad_silence_threshold_secs": silence(about.eagerness)},
    )
    voice = elevenlabs.TTS(
        api_key=key,
        base_url=url,
        model=s.livekit_speak_model,
        voice_id=about.voice,
        language=about.language,
        voice_settings=elevenlabs.VoiceSettings(
            stability=0.5, similarity_boost=0.75, speed=about.speed
        ),
        encoding="pcm_24000",
    )
    return ear, voice


def turns(eagerness: str) -> TurnHandlingOptions:
    """When the person is done, and when they cut Pilao off: all decided on this machine."""
    shortest, longest = WAITS[eagerness]
    return {
        "turn_detection": inference.TurnDetector(version="v1-mini"),
        "endpointing": {"min_delay": shortest, "max_delay": longest},
        "preemptive_generation": {"enabled": False},
        "interruption": {"mode": "vad"},
    }


def said_so_far(talk: llm.ChatContext) -> list[dict[str, str]]:
    return [
        {"role": m.role, "content": m.text_content or ""}
        for m in talk.items
        if m.type == "message" and m.role in ("user", "assistant")
    ]


async def answers(
    http: httpx.AsyncClient, key: str, number: str, messages: Iterable[dict[str, str]]
) -> AsyncIterator[str | FlushSentinel | Over]:
    """What Pilao says to it, each piece to be spoken as soon as it is there."""
    url = f"{get_settings().voice_api_url.rstrip('/')}/voice/chat/completions"
    headers = {"Authorization": f"Bearer {key}", realtime.NUMBER_HEADER: number}
    body = {"stream": True, "messages": list(messages), "tools": [END_CALL]}
    try:
        async with http.stream("POST", url, headers=headers, json=body) as res:
            if res.status_code != 200:
                raise PilaoSilent(f"Pilao n'a pas répondu : erreur {res.status_code}")
            async for line in res.aiter_lines():
                if not line.startswith("data: {"):
                    continue
                delta = json.loads(line[6:])["choices"][0]["delta"]
                if delta.get("content"):
                    yield str(delta["content"])
                    yield FlushSentinel()
                if delta.get("tool_calls"):
                    yield OVER
    except (httpx.HTTPError, ValueError, LookupError) as exc:
        raise PilaoSilent(f"Pilao n'a pas répondu ({type(exc).__name__})") from None


def why(kind: str, raw: str) -> str:
    """ElevenLabs' refusal, for the operator's screen."""
    who = "l'oreille" if kind == "stt_error" else "la voix"
    if "quota_exceeded" in raw:
        return f"ElevenLabs n'a plus de crédits pour {who}."
    if any(sign in raw for sign in ("auth_error", "status_code=401", "status_code=403")):
        return f"ElevenLabs refuse la clé pour {who} : elle doit en avoir le droit."
    return f"ElevenLabs, {who} : {raw}"[:300]


class NoModel(llm.LLM[Any]):
    """LiveKit asks for a model of its own before it lets an answer be spoken; this one is never
    asked anything: Pilao answers (``Pilao.llm_node``)."""

    def chat(self, **_: Any) -> llm.LLMStream:
        raise NotImplementedError


class Pilao(Agent):
    def __init__(self, call: "Call") -> None:
        super().__init__(instructions="")
        self._call = call

    async def llm_node(
        self, chat_ctx: llm.ChatContext, tools: list[llm.Tool], model_settings: ModelSettings
    ) -> AsyncIterator[str | FlushSentinel]:
        call = self._call
        try:
            async for piece in answers(call.http, call.key, call.number, said_so_far(chat_ctx)):
                if isinstance(piece, Over):
                    call.finish()
                else:
                    yield piece
        except PilaoSilent as exc:
            call.failed(str(exc))


class Call:
    """One conversation, from the moment the service enters the room."""

    def __init__(self, job: JobContext, session: AgentSession[None], key: str) -> None:
        self.job, self.session, self.key = job, session, key
        self.number = job.room.name
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(PULSES_MISSED, connect=5))
        self._tasks: set[asyncio.Task[None]] = set()
        self._done = False

    def _soon(self, work: Any) -> None:
        task = asyncio.ensure_future(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def finish(self) -> None:
        """What is being said is said, then the room is closed: the page knows it is over."""

        async def last_words() -> None:
            speech = self.session.current_speech
            if speech is not None:
                await speech.wait_for_playout()
            await self.close()

        self._soon(last_words())

    async def close(self) -> None:
        if not self._done:
            self._done = True
            try:
                await self.job.delete_room()
            except Exception as exc:  # noqa: BLE001 - whatever cut it, the service must leave
                logger.warning("a room could not be closed: %s", type(exc).__name__)
            self.job.shutdown()

    def failed(self, reason: str) -> None:
        """Pilao leaves the room as it is: the page sees it alone, and calls ElevenLabs."""
        if not self._done:
            self._done = True
            logger.warning("a conversation by LiveKit failed: %s", reason)
            rooms.note(self.number, reason)
            self.job.shutdown(reason)

    def closed(self, event: CloseEvent) -> None:
        if event.reason == CloseReason.ERROR and event.error is not None:
            self.failed(why(event.error.type, str(event.error.error)))
        elif event.reason != CloseReason.JOB_SHUTDOWN:
            self._soon(self.close())

    async def leave(self) -> None:
        await self.http.aclose()


async def enter(job: JobContext) -> None:
    about = About.read(job.job.metadata)
    runtime.invalidate()  # this process may have waited for hours
    mine = await asyncio.to_thread(runtime.secret, LIVE_KEY)
    key = await asyncio.to_thread(runtime.secret, LIVE_ANSWERS_KEY)
    ear, voice = senses(about, mine)
    quickly = APIConnectOptions(max_retry=1, retry_interval=0.3, timeout=6)
    session: AgentSession[None] = AgentSession(
        llm=NoModel(),
        stt=ear,
        tts=voice,
        turn_handling=turns(about.eagerness),
        conn_options=SessionConnectOptions(quickly, quickly, quickly, max_unrecoverable_errors=0),
        user_away_timeout=None,  # the page ends a conversation where nobody speaks
        # by itself it hears nothing for the first three seconds of his voice, for fear of an
        # echo: words said then would be lost. The browser takes the echo away.
        aec_warmup_duration=None,
    )
    call = Call(job, session, key)
    session.on("close", call.closed)
    job.add_shutdown_callback(call.leave)
    asyncio.get_running_loop().call_later(realtime.LONGEST_SECONDS, call.finish)
    await session.start(
        Pilao(call),
        room=job.room,
        room_options=room_io.RoomOptions(video_input=False),
        record=False,  # nothing of it is kept at LiveKit
        session_host=False,  # nobody in the room drives it
    )


def server(here: rooms.Place, ready: int) -> AgentServer:
    """``ready``: how many wait for a conversation, to answer the next one at once."""
    made = AgentServer(
        ws_url=here.url,
        api_key=here.key,
        api_secret=here.secret,
        num_idle_processes=ready,
        load_fnc=lambda: 0.0,  # the conversations wait for others far more than they compute
        host="127.0.0.1",
        port=0,
        http_proxy=NOT_GIVEN,
        log_level="INFO",
    )
    made.rtc_session(enter, agent_name=rooms.AGENT)
    return made
