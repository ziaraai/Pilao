"""ElevenLabs for the tests and the browser journey (ADR-073): its settings routes and its
conversations over a WebSocket, as their official libraries describe them (docs/07).

Alone: ``uv run uvicorn tests.fake_elevenlabs:app --port 5588``. A conversation listens to the
page's microphone: a sound then a silence is the next sentence of ``POST /script``. The question
goes to Pilao for real, with the key and the number, and the answer comes back as a tone.

Its ear and its voice alone, as Pilao's own voice service uses them (LiveKit, ADR-094): the same
script for the ear; without one, it hears what the voice said last.
"""

import asyncio
import base64
import contextlib
import json
import math
import struct
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

RATE = 16_000
LOUD = 0.02  # above: somebody speaks
PAUSE = 0.6  # seconds of silence that end a sentence
KEY = "sk_fake_elevenlabs"


def tone(seconds: float, rate: int = RATE) -> bytes:
    n = int(seconds * rate)
    return struct.pack(
        f"<{n}h", *(int(6000 * math.sin(2 * math.pi * 330 * i / rate)) for i in range(n))
    )


def loud(sound: bytes) -> tuple[bool, int]:
    """Whether somebody speaks in it, and its samples."""
    samples = struct.unpack(f"<{len(sound) // 2}h", sound)
    level = math.sqrt(sum(s * s for s in samples) / max(1, len(samples))) / 32768
    return level > LOUD, len(samples)


async def _over_the_network(
    url: str, headers: dict[str, str], body: dict[str, Any]
) -> AsyncIterator[str]:
    async with (
        httpx.AsyncClient(timeout=60) as client,
        client.stream("POST", url, headers=headers, json=body) as res,
    ):
        if res.status_code != 200:
            raise RuntimeError(f"{res.status_code}")
        async for line in res.aiter_lines():
            yield line


class ElevenLabs:
    def __init__(self, base: str = "ws://127.0.0.1:5588") -> None:
        self.base = base
        self.key = KEY
        self.agents: dict[str, dict[str, Any]] = {}
        self.secrets: dict[str, str] = {}
        self.numbers: list[str] = []
        self.voices: list[dict[str, Any]] = []
        self.shared: list[dict[str, Any]] = [
            {
                "voice_id": f"lib{n}",
                "public_owner_id": f"own{n}",
                "name": name,
                "usage_character_count_7d": n,
                "gender": "male" if name == "Paul" else "female",
                "age": "middle_aged",
                "accent": "parisian",
                "description": "Une voix posée.",
                "category": "professional",
                "language": "fr",
                "preview_url": f"https://storage.googleapis.com/voix/{name}.mp3",
            }
            for n, name in ((1, "Paul"), (3, "Claire"), (2, "Anne"))
        ]
        self.asked: list[tuple[str, str, Any]] = []  # method, path, body
        self.script: list[str] = []
        self.speed = 15  # characters said in a second
        self.down = False  # the conversations are refused
        self.without: set[str] = set()  # what the key may not do: « ear », « voice »
        self.last_said: list[str] = []  # by the voice alone, one answer
        self.senses: list[tuple[str, dict[str, str]]] = []  # how each was opened
        self.subscription: dict[str, Any] | None = {  # None: a key that may not read it
            "tier": "creator",
            "status": "active",
            "character_count": 16_000,
            "character_limit": 100_000,
            "next_character_count_reset_unix": 1_798_848_000,  # 2027-01-02, 00:00 UTC
            "current_overage": {"amount": "0", "currency": "usd"},
            "has_open_invoices": False,
        }
        self.ask: Callable[[str, dict[str, str], dict[str, Any]], AsyncIterator[str]] = (
            _over_the_network
        )
        self.tools = [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "parameters": {"type": "object", "properties": {}, "required": ["reason"]},
                },
            }
            for name in ("end_call", "skip_turn")
        ]

    # ---------- its settings routes -----------------------------------------------------------

    def _missing(self) -> tuple[int, Any]:
        return 404, {"detail": {"status": "not_found", "message": "Document not found."}}

    def answer(self, method: str, path: str, params: Any, body: Any) -> tuple[int, Any]:
        self.asked.append((method, path, body))
        what = path.removeprefix("/v1/")
        if what == "convai/agents":
            return 200, {"agents": [], "has_more": False}
        if what == "user/subscription":
            if self.subscription is None:
                about = "The API key you used is missing the permission user_read."
                return 401, {"detail": {"status": "missing_permissions", "message": about}}
            return 200, self.subscription
        if what == "voices":
            return 200, {"voices": self.voices}
        if what == "shared-voices":
            found = [
                v
                for v in self.shared
                if v["language"] == params["language"]
                and params.get("gender") in (None, v["gender"])
                and params.get("search", "").lower() in v["name"].lower()
                and "use_cases" not in params  # none is « conversational » here
            ]
            size, page = int(params.get("page_size", 30)), int(params.get("page", 0))
            more = len(found) > size * (page + 1)
            return 200, {"voices": found[size * page : size * (page + 1)], "has_more": more}
        if what.startswith("voices/add/"):
            source = what.rsplit("/", 1)[1]
            shared = next(v for v in self.shared if v["voice_id"] == source)
            self.voices.append(
                {
                    "voice_id": f"mine-{source}",
                    "name": body["new_name"],
                    "category": shared["category"],
                    "is_owner": False,
                    "labels": {k: shared[k] for k in ("language", "accent", "gender", "age")},
                    "description": shared["description"],
                    "preview_url": shared["preview_url"],
                    "sharing": {"original_voice_id": source},
                }
            )
            return 200, {"voice_id": f"mine-{source}"}
        if what == "convai/secrets":
            made = f"sec_{len(self.secrets) + 1}"
            self.secrets[made] = body["value"]
            return 200, {"type": "stored", "secret_id": made, "name": body["name"]}
        if what.startswith("convai/secrets/"):
            secret = what.rsplit("/", 1)[1]
            if secret not in self.secrets:
                return self._missing()
            self.secrets[secret] = body["value"]
            return 200, {"type": "stored", "secret_id": secret, "name": body["name"]}
        if what == "convai/agents/create":
            agent = f"agent_{len(self.agents) + 1}"
            self.agents[agent] = body
            return 200, {"agent_id": agent}
        if what.startswith("convai/agents/"):
            agent = what.rsplit("/", 1)[1]
            if agent not in self.agents:
                return self._missing()
            if body["conversation_config"]["tts"]["voice_id"] == "muette":
                return 422, {"detail": {"message": "This voice cannot be used."}}
            self.agents[agent] = body
            return 200, {"agent_id": agent}
        if what.startswith("convai/conversation/"):
            if self.down:
                return 503, {"detail": {"status": "unavailable", "message": "Try again later."}}
            if params.get("agent_id") not in self.agents:
                return self._missing()
            number = f"conv_{uuid.uuid4().hex}"
            self.numbers.append(number)
            if what.endswith("/token"):
                return 200, {"token": f"tok_{number}", "conversation_id": number}
            url = f"{self.base}/talk?agent_id={params['agent_id']}&conversation_signature=s"
            if params.get("include_conversation_id") == "true":
                url += f"&conversation_id={number}"
            return 200, {"signed_url": url}
        return self._missing()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """As the transport of the tests' ``httpx.Client``: no network."""
        if request.headers.get("xi-api-key") != self.key:
            return httpx.Response(401, json={"detail": {"message": "Invalid API key"}})
        body = json.loads(request.content) if request.content else None
        status, out = self.answer(request.method, request.url.path, request.url.params, body)
        return httpx.Response(status, json=out)


class Talk:
    """One conversation: what is said, asked to Pilao, and answered aloud."""

    def __init__(self, labs: ElevenLabs, agent: str, number: str, line: WebSocket) -> None:
        self.labs, self.agent, self.number, self.line = labs, labs.agents[agent], number, line
        self.messages: list[dict[str, str]] = [{"role": "system", "content": "…"}]
        self.event = 0
        self.answering: asyncio.Task[None] | None = None
        self.speaking, self.quiet = False, 0.0

    async def send(self, kind: str, **about: Any) -> None:
        name = "user_transcription" if kind == "user_transcript" else kind
        await self.line.send_text(json.dumps({"type": kind, f"{name}_event": about}))

    async def hang_up(self, code: int, reason: str) -> None:
        with contextlib.suppress(RuntimeError):
            await self.line.close(code, reason)

    async def heard(self, text: str) -> None:
        await self.interrupt()
        self.event += 1
        self.messages.append({"role": "user", "content": text})
        await self.send("user_transcript", user_transcript=text, event_id=self.event)
        self.answering = asyncio.create_task(self.answer())

    async def interrupt(self) -> None:
        if self.answering is not None and not self.answering.done():
            self.answering.cancel()
            await self.send("interruption", event_id=self.event)

    async def answer(self) -> None:
        prompt = self.agent["conversation_config"]["agent"]["prompt"]["custom_llm"]
        headers = {"Authorization": f"Bearer {self.labs.secrets[prompt['api_key']['secret_id']]}"}
        for name, value in prompt["request_headers"].items():
            assert value == {"variable_name": "system__conversation_id"}
            headers[name] = self.number
        body = {
            "model": prompt["model_id"],
            "messages": self.messages,
            "tools": self.labs.tools,
            "stream": True,
        }
        said, tool = "", ""
        try:
            async for line in self.labs.ask(f"{prompt['url']}/chat/completions", headers, body):
                if not line.startswith("data: ") or line == "data: [DONE]":
                    continue
                [choice] = json.loads(line[6:])["choices"]
                piece = choice["delta"].get("content") or ""
                if piece:
                    said += piece
                    await self.say(piece)
                for call in choice["delta"].get("tool_calls") or []:
                    tool = call["function"]["name"]
        except (RuntimeError, httpx.HTTPError) as exc:
            await self.hang_up(1011, f"custom_llm generation failed: {exc}")
            return
        if said:
            self.messages.append({"role": "assistant", "content": said})
            await self.send("agent_response", agent_response=said, event_id=self.event)
            await asyncio.sleep(len(said) / self.labs.speed)  # it is being said
        if tool == "end_call":
            await self.hang_up(1000, "")

    async def say(self, text: str) -> None:
        sound = base64.b64encode(tone(len(text) / self.labs.speed)).decode()
        await self.send("audio", audio_base_64=sound, event_id=self.event)

    async def listen(self, sound: bytes) -> None:
        """A page's microphone: a sound over Pilao's voice makes it stop."""
        speaks, samples = loud(sound)
        if speaks:
            if not self.speaking:
                await self.interrupt()
                await self.send("vad_score", vad_score=0.9)
            self.speaking, self.quiet = True, 0.0
        elif self.speaking:
            self.quiet += samples / RATE
            if self.quiet >= PAUSE:
                self.speaking = False
                await self.send("vad_score", vad_score=0.0)
                if self.labs.script:
                    await self.heard(self.labs.script.pop(0))


async def ear(labs: ElevenLabs, line: WebSocket) -> None:
    speaking, quiet, text = False, 0.0, ""
    await line.send_json({"message_type": "session_started", "session_id": "s"})
    while True:
        message = json.loads(await line.receive_text())
        speaks, samples = loud(base64.b64decode(message.get("audio_base_64") or ""))
        if speaks and not speaking:
            text = labs.script.pop(0) if labs.script else " ".join(labs.last_said)
            await line.send_json({"message_type": "partial_transcript", "text": text})
        if speaks:
            speaking, quiet = True, 0.0
        elif speaking:
            quiet += samples / message["sample_rate"]
            if quiet >= PAUSE:
                speaking = False
                await line.send_json({"message_type": "committed_transcript", "text": text})


async def voice(labs: ElevenLabs, line: WebSocket) -> None:
    rate = int(line.query_params["output_format"].removeprefix("pcm_"))
    heard: set[str] = set()
    while True:
        message = json.loads(await line.receive_text())
        number, text = message.get("context_id"), (message.get("text") or "").strip()
        if text:
            if number not in heard:
                labs.last_said = []
            heard.add(number)
            labs.last_said.append(text)
            sound = base64.b64encode(tone(len(text) / labs.speed, rate)).decode()
            await line.send_json({"audio": sound, "contextId": number})
        if message.get("close_context"):
            await line.send_json({"isFinal": True, "contextId": number})


def create_app(labs: ElevenLabs) -> FastAPI:
    app = FastAPI()

    async def alone(name: str, line: WebSocket) -> None:
        allowed = line.headers.get("xi-api-key") == labs.key and name not in labs.without
        if not allowed or labs.down:
            await line.close(1008)  # before it is opened: refused (403)
            return
        await line.accept()
        labs.senses.append((name, dict(line.query_params)))
        with contextlib.suppress(WebSocketDisconnect, RuntimeError):
            await (ear if name == "ear" else voice)(labs, line)

    @app.websocket("/v1/speech-to-text/realtime")
    async def hearing(line: WebSocket) -> None:
        await alone("ear", line)

    @app.websocket("/v1/text-to-speech/{voice_id}/multi-stream-input")
    async def speaking(voice_id: str, line: WebSocket) -> None:
        await alone("voice", line)

    @app.api_route("/v1/{path:path}", methods=["GET", "POST", "PATCH"])
    async def settings(path: str, request: Request) -> JSONResponse:
        if request.headers.get("xi-api-key") != labs.key:
            return JSONResponse({"detail": {"message": "Invalid API key"}}, 401)
        raw = await request.body()
        body = json.loads(raw) if raw else None
        status, out = labs.answer(request.method, f"/v1/{path}", request.query_params, body)
        return JSONResponse(out, status)

    @app.post("/script")
    async def script(request: Request) -> dict[str, int]:
        """What the next sounds will be understood as; « down »: no conversation any more."""
        body = await request.json()
        labs.script = list(body.get("sentences", []))
        labs.down = bool(body.get("down", False))
        return {"sentences": len(labs.script)}

    @app.websocket("/talk")
    async def talk(line: WebSocket) -> None:
        await line.accept(subprotocol="convai")
        number = line.query_params.get("conversation_id") or f"conv_{uuid.uuid4().hex}"
        about = Talk(labs, line.query_params["agent_id"], number, line)
        await about.send(
            "conversation_initiation_metadata",
            conversation_id=number,
            agent_output_audio_format="pcm_16000",
            user_input_audio_format="pcm_16000",
        )
        await about.send("ping", event_id=1, ping_ms=10)
        await about.send("vad_score", vad_score=0.0)
        try:
            while True:
                message = json.loads(await line.receive_text())
                if "user_audio_chunk" in message:
                    await about.listen(base64.b64decode(message["user_audio_chunk"]))
                elif message.get("type") == "user_message":
                    await about.heard(message["text"])
        except (WebSocketDisconnect, RuntimeError):
            if about.answering is not None:
                about.answering.cancel()

    return app


app = create_app(ElevenLabs())
