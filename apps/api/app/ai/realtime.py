"""The live conversation (ADR-073): ElevenLabs listens, finds the end of a sentence and speaks;
Pilao answers. Their agent has no model of its own: at each question it calls Pilao
(``app/routers/voice.py``) with the key Pilao gave it and the number of the conversation.

Nothing of the person's account is ever sent to them; they keep neither the sound nor the words
(``platform_settings`` below). Formats read in their official libraries (docs/07).
"""

import base64
import binascii
import io
import json
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from secrets import token_hex
from typing import Any, Literal
from urllib.parse import parse_qs, urlsplit

import httpx
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect
from websockets.typing import Subprotocol

from app.core import runtime
from app.core.config import get_settings
from app.domain.live import fingerprint
from app.platform_settings import LIVE, LIVE_ANSWERS_KEY, LIVE_KEY, LIVE_SETUP

TASK = "assistant_live"
CHECK = "voice_check"  # the trial from the administration: no company
MODEL = "elevenlabs/agent"  # in the AI costs
NUMBER_HEADER = "x-pilao-conversation"
LONGEST_SECONDS = 900  # the page ends it as well
TIMEOUT_SECONDS = 15
TRIAL_SECONDS = 40  # for a whole trial: the operator is waiting
SILENCE_SECONDS = 1.5  # after the last piece of sound of the trial
# words of the trade the transcription would not guess
KEYWORDS = ["Pilao", "DCE", "BPU", "DPGF", "DQE", "CCTP", "BOAMP", "vitrerie", "autolaveuse"]


class RealtimeError(Exception):
    """What went wrong, in French, ready for the operator's screen. Never the key."""


class KeyRefused(RealtimeError):
    pass


class Gone(RealtimeError):
    """What was made there is not there any more (another account, deleted by hand)."""


@dataclass(frozen=True)
class Ticket:
    """What the page needs to open one conversation, once."""

    transport: Literal["webrtc", "websocket"]
    value: str
    number: str  # of the conversation at ElevenLabs


@dataclass(frozen=True)
class Voice:
    id: str
    name: str


@dataclass(frozen=True)
class Trial:
    said: str
    sound: bytes | None  # WAV
    seconds: float


@lru_cache
def _http() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT_SECONDS)


def _reason(res: httpx.Response) -> str:
    try:
        detail = res.json().get("detail")
    except (ValueError, AttributeError):
        return f"erreur {res.status_code}"
    if isinstance(detail, dict):
        detail = detail.get("message") or detail.get("status")
    elif isinstance(detail, list) and detail and isinstance(detail[0], dict):
        detail = f"{detail[0].get('msg')} ({'.'.join(map(str, detail[0].get('loc') or []))})"
    return " ".join(str(detail or f"erreur {res.status_code}").split())[:300]


def _call(method: str, path: str, *, key: str | None = None, **more: Any) -> dict[str, Any]:
    key = key or runtime.secret(LIVE_KEY)
    if not key:
        raise KeyRefused("La clé ElevenLabs n'est pas enregistrée.")
    url = f"{get_settings().elevenlabs_api_url.rstrip('/')}{path}"
    try:
        res = _http().request(method, url, headers={"xi-api-key": key}, **more)
    except httpx.HTTPError:
        raise RealtimeError("ElevenLabs ne répond pas. Réessayez dans un instant.") from None
    if res.status_code >= 400:
        reason = _reason(res).replace(key, "•••")
        if res.status_code in (401, 403):
            raise KeyRefused(f"ElevenLabs refuse la clé : {reason}")
        kind = Gone if res.status_code == 404 else RealtimeError
        raise kind(f"ElevenLabs a répondu : {reason}")
    try:
        body = res.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise RealtimeError("La réponse d'ElevenLabs est illisible.")
    return body


def _text(body: dict[str, Any], name: str) -> str:
    value = body.get(name)
    if not isinstance(value, str) or not value:
        raise RealtimeError("La réponse d'ElevenLabs est illisible.")
    return value


# ---------- what was set up -------------------------------------------------------------------


def made() -> dict[str, str]:
    """What the trials made at ElevenLabs so far, that it worked or not: used again."""
    found = runtime.effective(LIVE_SETUP)
    return {k: str(v) for k, v in found.items()} if isinstance(found, dict) else {}


def setup() -> dict[str, str] | None:
    """The same, once a trial worked: « settings » says with which settings."""
    kept = made()
    return kept if all(kept.get(k) for k in ("agent", "secret", "voice", "settings")) else None


def available() -> bool:
    return bool(
        runtime.effective(LIVE)
        and setup() is not None
        and runtime.secret(LIVE_KEY)
        and runtime.secret(LIVE_ANSWERS_KEY)
    )


def answers_url() -> str:
    """Where ElevenLabs asks its questions; it adds « /chat/completions »."""
    return f"{(get_settings().api_public_url or 'http://localhost:8000').rstrip('/')}/voice"


def _tool(name: str, **params: Any) -> dict[str, Any]:
    return {
        "type": "system",
        "name": name,
        "description": "",
        "params": {"system_tool_type": name, **params},
    }


def agent_settings(secret_id: str, voice_id: str) -> dict[str, Any]:
    speak: dict[str, Any] = {"voice_id": voice_id, "agent_output_audio_format": "pcm_16000"}
    if get_settings().live_speak_model:
        speak["model_id"] = get_settings().live_speak_model
    return {
        "name": "Pilao",
        "conversation_config": {
            "agent": {
                "first_message": "",  # Pilao speaks when spoken to
                "language": "fr",
                "prompt": {
                    "prompt": "Les réponses viennent de Pilao.",
                    "ignore_default_personality": True,
                    "llm": "custom-llm",
                    "custom_llm": {
                        "url": answers_url(),
                        "model_id": "pilao",
                        "api_type": "chat_completions",
                        "api_key": {"secret_id": secret_id},
                        "request_headers": {
                            NUMBER_HEADER: {"variable_name": "system__conversation_id"}
                        },
                    },
                    # nobody else ever answers in Pilao's place
                    "backup_llm_config": {"preference": "disabled"},
                    "cascade_timeout_seconds": 15,
                    "built_in_tools": {
                        "end_call": _tool("end_call"),
                        "skip_turn": _tool("skip_turn", wait_timeout_secs=-1),
                    },
                },
            },
            "asr": {"keywords": KEYWORDS},
            # the page ends a conversation where nobody speaks after 20 seconds; these are for a
            # page that is gone. The second counts from the person's last word, answers included.
            "turn": {
                "turn_timeout": 30,
                "silence_end_call_timeout": 120,
                "turn_eagerness": "normal",
                "speculative_turn": False,
            },
            "tts": speak,
            "conversation": {
                "max_duration_seconds": LONGEST_SECONDS,
                "client_events": [
                    "conversation_initiation_metadata",
                    "ping",
                    "audio",
                    "interruption",
                    "user_transcript",
                    "agent_response",
                    "agent_response_correction",
                    "vad_score",  # somebody is speaking: the page never cuts a long sentence
                    "client_error",
                ],
            },
        },
        "platform_settings": {
            "auth": {"enable_auth": True},
            "privacy": {
                "record_voice": False,
                "retention_days": 0,
                "delete_transcript_and_pii": True,
                "delete_audio": True,
            },
            "call_limits": {"bursting_enabled": False},  # charged double
        },
    }


def settings_now() -> str:
    return fingerprint(agent_settings("", ""))


def outdated() -> bool:
    """A release of Pilao changed the settings of the agent since the last good trial."""
    kept = setup()
    return kept is not None and kept["settings"] != settings_now()


# ---------- made by the trial -------------------------------------------------------------------


def check_key(key: str) -> None:
    _call("GET", "/v1/convai/agents", key=key, params={"page_size": 1})


def _voices(path: str, **params: Any) -> list[dict[str, Any]]:
    found = _call("GET", path, params=params).get("voices")
    return [v for v in found if isinstance(v, dict)] if isinstance(found, list) else []


def french_voice() -> Voice:
    """The server's voice, else the first French one of the account, else the most used of their
    library. Never a voice someone cloned: it may be somebody's."""
    wanted = get_settings().live_voice_id
    mine = _voices("/v1/voices")
    for voice in mine:
        labels = voice.get("labels") or {}
        ours = voice.get("category") in ("premade", "professional", "high_quality")
        if voice.get("voice_id") == wanted or (
            not wanted and ours and str(labels.get("language", "")).lower().startswith("fr")
        ):
            return Voice(_text(voice, "voice_id"), str(voice.get("name") or "Voix française"))
    if wanted:
        return Voice(wanted, "Voix choisie sur le serveur")
    shared = [
        v
        for v in _voices(
            "/v1/shared-voices",
            page_size=50,
            language="fr",
            use_cases="conversational",
            include_custom_rates="false",
        )
        or _voices("/v1/shared-voices", page_size=50, language="fr", include_custom_rates="false")
        if v.get("voice_id") and v.get("public_owner_id")
    ]
    if not shared:
        raise RealtimeError("Aucune voix française n'a été trouvée chez ElevenLabs.")
    best = max(shared, key=lambda v: v.get("usage_character_count_7d") or 0)
    name = str(best.get("name") or "Voix française")
    added = _call(
        "POST",
        f"/v1/voices/add/{best['public_owner_id']}/{best['voice_id']}",
        json={"new_name": name},
    )
    return Voice(_text(added, "voice_id"), name)


def _secret(kept: str | None, value: str) -> str:
    """Our key, kept at ElevenLabs as a « secret »: it is never shown there either."""
    body = {"name": f"pilao-{token_hex(3)}", "value": value}
    if kept:
        try:
            _call("PATCH", f"/v1/convai/secrets/{kept}", json={"type": "update", **body})
            return kept
        except Gone:
            pass
    made = _call("POST", "/v1/convai/secrets", json={"type": "new", **body})
    return _text(made, "secret_id")


def prepare(answers_key: str, keep: Callable[[dict[str, str]], None]) -> str:
    """The agent as this version of Pilao wants it: updated when it exists, made otherwise.
    ``keep`` is given what exists there after each step: a failure leaves nothing behind."""
    kept = made()
    kept["secret"] = _secret(kept.get("secret"), answers_key)
    keep(kept)
    voice = french_voice()
    settings = agent_settings(kept["secret"], voice.id)
    agent = kept.get("agent")
    if agent:
        try:
            _call("PATCH", f"/v1/convai/agents/{agent}", json=settings)
        except Gone:
            agent = None
    if not agent:
        agent = _text(_call("POST", "/v1/convai/agents/create", json=settings), "agent_id")
    keep({**kept, "agent": agent, "voice": voice.id, "voice_name": voice.name})
    return agent


# ---------- a conversation ----------------------------------------------------------------------


def _signed_url(agent: str, *, numbered: bool) -> str:
    params: dict[str, Any] = {"agent_id": agent}
    if numbered:
        params["include_conversation_id"] = "true"
    return _text(
        _call("GET", "/v1/convai/conversation/get-signed-url", params=params), "signed_url"
    )


def ticket() -> Ticket:
    kept = setup()
    if kept is None:
        raise RealtimeError("La conversation en temps réel n'a pas été essayée.")
    if get_settings().live_transport == "websocket":
        url = _signed_url(kept["agent"], numbered=True)
        number = parse_qs(urlsplit(url).query).get("conversation_id", [""])[0]
        if not number:
            raise RealtimeError("La réponse d'ElevenLabs est illisible.")
        return Ticket("websocket", url, number)
    body = _call("GET", "/v1/convai/conversation/token", params={"agent_id": kept["agent"]})
    return Ticket("webrtc", _text(body, "token"), _text(body, "conversation_id"))


def _wav(sound: bytes, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(sound)
    return out.getvalue()


def try_talking(agent: str, question: Callable[[str], str]) -> Trial:
    """A real conversation held by the server: ``question`` gives the words to ask, from the
    number of the conversation. Raises when nothing is answered."""
    began = time.monotonic()
    said, sound, rate = "", b"", 16_000
    try:
        with connect(
            _signed_url(agent, numbered=False),
            subprotocols=[Subprotocol("convai")],
            open_timeout=TIMEOUT_SECONDS,
            close_timeout=2,
        ) as line:
            line.send(json.dumps({"type": "conversation_initiation_client_data"}))
            while (left := began + TRIAL_SECONDS - time.monotonic()) > 0:
                try:
                    raw = line.recv(timeout=min(left, SILENCE_SECONDS) if said and sound else left)
                except TimeoutError:
                    break
                message = json.loads(raw)
                kind = message.get("type")
                if kind == "conversation_initiation_metadata":
                    about = message["conversation_initiation_metadata_event"]
                    fmt = str(about.get("agent_output_audio_format") or "pcm_16000")
                    rate = int(fmt.removeprefix("pcm_")) if fmt.startswith("pcm_") else 0
                    words = question(str(about["conversation_id"]))
                    line.send(json.dumps({"type": "user_message", "text": words}))
                elif kind == "agent_response":
                    said += str(message["agent_response_event"]["agent_response"])
                elif kind == "audio":
                    sound += base64.b64decode(message["audio_event"].get("audio_base_64") or "")
                elif kind == "ping":
                    pong = {"type": "pong", "event_id": message["ping_event"]["event_id"]}
                    line.send(json.dumps(pong))
                elif kind == "client_error":
                    raise RealtimeError(f"ElevenLabs a répondu : {_said_error(message)}")
    except WebSocketException as exc:
        raise RealtimeError(f"ElevenLabs a coupé la conversation : {_closed(exc)}") from None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, binascii.Error):
        raise RealtimeError("La conversation avec ElevenLabs n'a pas pu avoir lieu.") from None
    wav = _wav(sound, rate) if sound and rate else None
    return Trial(" ".join(said.split()), wav, time.monotonic() - began)


def _said_error(message: dict[str, Any]) -> str:
    about = next((v for k, v in message.items() if k != "type" and isinstance(v, dict)), {})
    return str(about.get("message") or about.get("reason") or "erreur")[:300]


def _closed(exc: WebSocketException) -> str:
    received = getattr(exc, "rcvd", None)
    return str(getattr(received, "reason", "") or "sans raison donnée")[:300]
