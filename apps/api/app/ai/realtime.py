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
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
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
from app.domain.live import OWN_TONGUE, TONGUES, fingerprint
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


Transport = Literal["webrtc", "websocket"]
Eagerness = Literal["patient", "normal", "eager"]


UNREADABLE = "La réponse d'ElevenLabs est illisible."


class RealtimeError(Exception):
    """What went wrong, in French, ready for the operator's screen. Never the key."""


class KeyRefused(RealtimeError):
    pass


class Gone(RealtimeError):
    """What was made there is not there any more (another account, deleted by hand)."""


@dataclass(frozen=True)
class Ticket:
    """What the page needs to open one conversation, once."""

    transport: Transport | Literal["room"]  # a room: LiveKit (``rooms.py``)
    value: str
    number: str  # of the conversation at ElevenLabs, or of the room
    address: str = ""  # of LiveKit


@dataclass(frozen=True)
class Voice:
    id: str  # in the account; in their library while it has not been added
    name: str
    owner: str = ""  # of a voice of their library: it is added to the account once
    source: str = ""  # its number in the library


@dataclass(frozen=True)
class Choice:
    """How Pilao speaks, as the operator wants it."""

    voice: Voice | None = None  # None: found by Pilao
    language: str = OWN_TONGUE
    speed: float = 1.0
    eagerness: Eagerness = "normal"

    def kept(self) -> dict[str, str]:
        voice = self.voice or Voice("", "")
        return {
            "voice": voice.id,
            "voice_name": voice.name,
            "voice_owner": voice.owner,
            "voice_source": voice.source,
            "language": self.language,
            "speed": str(self.speed),
            "eagerness": self.eagerness,
        }


@dataclass(frozen=True)
class Offered:
    """A voice the operator can listen to, then choose."""

    voice: Voice
    gender: str
    age: str
    accent: str
    about: str
    sample: str | None  # the address of a sentence it says
    mine: bool  # in the account already


@dataclass(frozen=True)
class Balance:
    left: int  # credits
    total: int  # those of the plan, for a month
    renews_at: datetime | None
    over: Decimal  # spent beyond the plan since, in money
    currency: str
    unpaid: bool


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
        raise RealtimeError(UNREADABLE)
    return body


def _text(body: dict[str, Any], name: str) -> str:
    value = body.get(name)
    if not isinstance(value, str) or not value:
        raise RealtimeError(UNREADABLE)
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


def chosen() -> Choice:
    """How Pilao speaks now, or spoke before the key was replaced."""
    kept = made()
    voice = Voice(
        kept.get("voice", ""),
        kept.get("voice_name", ""),
        kept.get("voice_owner", ""),
        kept.get("voice_source", ""),
    )
    language, eagerness = kept.get("language", ""), kept.get("eagerness")
    try:
        speed = float(kept.get("speed", ""))
    except ValueError:
        speed = 1.0
    return Choice(
        voice=voice if voice.id else None,
        language=language if language in TONGUES else OWN_TONGUE,
        speed=speed,
        eagerness=(
            "patient" if eagerness == "patient" else "eager" if eagerness == "eager" else "normal"
        ),
    )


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


def agent_settings(secret_id: str, choice: Choice) -> dict[str, Any]:
    speak: dict[str, Any] = {
        "voice_id": choice.voice.id if choice.voice else "",
        "agent_output_audio_format": "pcm_16000",
        "speed": choice.speed,
    }
    if get_settings().live_speak_model:
        speak["model_id"] = get_settings().live_speak_model
    return {
        "name": "Pilao",
        "conversation_config": {
            "agent": {
                "first_message": "",  # Pilao speaks when spoken to
                "language": choice.language,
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
                "turn_eagerness": choice.eagerness,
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


def settings_now(choice: Choice | None = None) -> str:
    return fingerprint(agent_settings("", replace(choice or chosen(), voice=None)))


def outdated() -> bool:
    """A release of Pilao changed the settings of the agent since the last good trial."""
    kept = setup()
    return kept is not None and kept["settings"] != settings_now()


# ---------- made by the trial -------------------------------------------------------------------


def check_key(key: str) -> None:
    _call("GET", "/v1/convai/agents", key=key, params={"page_size": 1})


def balance() -> Balance:
    """What is left on the account this month: their « characters » are now called credits."""
    body = _call("GET", "/v1/user/subscription")
    used, limit = body.get("character_count"), body.get("character_limit")
    if not isinstance(used, int) or not isinstance(limit, int):
        raise RealtimeError(UNREADABLE)
    renews = body.get("next_character_count_reset_unix")
    over = body.get("current_overage")
    amount = _amount(over.get("amount")) if isinstance(over, dict) else Decimal(0)
    return Balance(
        left=max(limit - used, 0),
        total=limit,
        renews_at=datetime.fromtimestamp(renews, UTC) if isinstance(renews, int) else None,
        over=amount,
        currency=str(over.get("currency") or "") if isinstance(over, dict) else "",
        unpaid=body.get("has_open_invoices") is True,
    )


def _amount(value: object) -> Decimal:
    try:
        found = Decimal(str(value or 0))
    except InvalidOperation:
        return Decimal(0)
    return found if found.is_finite() else Decimal(0)


def _listed(path: str, **params: Any) -> tuple[list[dict[str, Any]], bool]:
    body = _call("GET", path, params={k: v for k, v in params.items() if v not in (None, "")})
    found = body.get("voices")
    voices = [v for v in found if isinstance(v, dict)] if isinstance(found, list) else []
    return voices, bool(body.get("has_more"))


def _account() -> list[dict[str, Any]]:
    return _listed("/v1/voices")[0]


def _library(language: str, **params: Any) -> tuple[list[dict[str, Any]], bool]:
    """Those of their library that cost nothing more, and that anybody may add."""
    found, more = _listed(
        "/v1/shared-voices",
        language=language,
        include_custom_rates="false",
        **params,
    )
    return [
        v
        for v in found
        if v.get("voice_id") and v.get("public_owner_id") and v.get("category") != "famous"
    ], more


def _cloned(voice: dict[str, Any]) -> bool:
    """A voice the account's owner made from a person's: never used, it may be somebody's. One
    of their library is « professional » too, but the account does not own it."""
    kind = voice.get("category")
    return kind == "cloned" or (kind == "professional" and voice.get("is_owner") is True)


def _word(about: dict[str, Any], name: str) -> str:
    value = about.get(name)
    return " ".join(value.split())[:300] if isinstance(value, str) else ""


def _speaks(voice: dict[str, Any], language: str) -> tuple[bool, dict[str, Any] | None]:
    """Whether it is its own language, and what ElevenLabs checked when it only speaks it."""
    if _word(voice.get("labels") or {}, "language").lower().startswith(language):
        return True, None
    checked = [v for v in voice.get("verified_languages") or [] if isinstance(v, dict)]
    return False, next((v for v in checked if v.get("language") == language), None)


def voice_in(language: str) -> Voice:
    """When the operator chose none: the server's, else the first of the account in that
    language, else the most used of their library."""
    wanted = get_settings().live_voice_id
    for voice in _account():
        if voice.get("voice_id") == wanted or (
            not wanted
            and not _cloned(voice)
            and voice.get("category") != "generated"
            and _speaks(voice, language)[0]
        ):
            return Voice(_text(voice, "voice_id"), _word(voice, "name") or "Voix du compte")
    if wanted:
        return Voice(wanted, "Voix choisie sur le serveur")
    shared = (
        _library(language, page_size=50, use_cases="conversational")[0]
        or _library(language, page_size=50)[0]
    )
    if not shared:
        raise RealtimeError("Aucune voix n'a été trouvée chez ElevenLabs dans cette langue.")
    best = max(shared, key=lambda v: v.get("usage_character_count_7d") or 0)
    return _added(_shared(best))


def _shared(voice: dict[str, Any]) -> Voice:
    number = _text(voice, "voice_id")
    return Voice(number, _word(voice, "name") or "Voix", _text(voice, "public_owner_id"), number)


def _added(voice: Voice) -> Voice:
    """The same in the account, where a voice of the library has to be before it speaks."""
    for mine in _account():
        original = (mine.get("sharing") or {}).get("original_voice_id")
        if mine.get("voice_id") == voice.id or (voice.source and original == voice.source):
            if _cloned(mine):
                raise RealtimeError(
                    "Pilao ne parle pas avec une voix clonée. Choisissez-en une autre."
                )
            return replace(voice, id=_text(mine, "voice_id"))
    if not voice.owner:
        raise RealtimeError(
            f"La voix « {voice.name} » n'est plus dans le compte ElevenLabs. Choisissez-en une autre."
        )
    body = _call(
        "POST", f"/v1/voices/add/{voice.owner}/{voice.source}", json={"new_name": voice.name}
    )
    return replace(voice, id=_text(body, "voice_id"))


def _sample(address: object) -> str | None:
    return address if isinstance(address, str) and address.startswith("https://") else None


def offered(language: str, gender: str, words: str, page: int) -> tuple[list[Offered], bool]:
    """The voices to choose from: the account's on the first page, then their library's."""
    out: list[Offered] = []
    here = [v for v in _account() if not _cloned(v)]
    if page == 0:
        for voice in here:
            own, checked = _speaks(voice, language)
            labels = voice.get("labels") or {}
            text = f"{_word(voice, 'name')} {_word(voice, 'description')}".casefold()
            if (
                not (own or checked)
                or (gender and _word(labels, "gender") != gender)
                or words.casefold() not in text
            ):
                continue
            about = checked or labels
            out.append(
                Offered(
                    voice=Voice(_text(voice, "voice_id"), _word(voice, "name") or "Voix"),
                    gender=_word(labels, "gender"),
                    age=_word(labels, "age"),
                    accent=_word(about, "accent"),
                    about=_word(voice, "description"),
                    sample=_sample((checked or {}).get("preview_url") or voice.get("preview_url")),
                    mine=True,
                )
            )
        out.sort(key=lambda o: not o.accent)
    known = {v.get("voice_id") for v in here}
    known |= {(v.get("sharing") or {}).get("original_voice_id") for v in here}
    shared, more = _library(
        language, page_size=20, page=page or None, sort="trending", gender=gender, search=words
    )
    out += [
        Offered(
            voice=_shared(v),
            gender=_word(v, "gender"),
            age=_word(v, "age"),
            accent=_word(v, "accent"),
            about=_word(v, "description"),
            sample=_sample(v.get("preview_url")),
            mine=False,
        )
        for v in shared
        if v["voice_id"] not in known
    ]
    return out, more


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


def _agent(kept: dict[str, str], choice: Choice) -> str:
    settings = agent_settings(kept["secret"], choice)
    agent = kept.get("agent")
    if agent:
        try:
            _call("PATCH", f"/v1/convai/agents/{agent}", json=settings)
            return agent
        except Gone:
            pass
    return _text(_call("POST", "/v1/convai/agents/create", json=settings), "agent_id")


def prepare(
    answers_key: str, keep: Callable[[dict[str, str]], None], wanted: Choice
) -> tuple[str, Choice]:
    """The agent as this version of Pilao and the operator want it: updated when it exists, made
    otherwise. ``keep`` is given what exists there after each step: a failure leaves nothing
    behind. What the operator wants is kept by the caller, once the agent has spoken."""
    kept = made()
    kept["secret"] = _secret(kept.get("secret"), answers_key)
    keep(kept)
    voice = _added(wanted.voice) if wanted.voice else voice_in(wanted.language)
    wanted = replace(wanted, voice=voice)
    kept["agent"] = _agent(kept, wanted)
    keep(kept)
    return kept["agent"], wanted


def restore() -> None:
    """After a trial that failed: the agent speaks again as it did when it worked."""
    if (kept := setup()) is not None:
        _agent(kept, chosen())


# ---------- a conversation ----------------------------------------------------------------------


def _signed_url(agent: str, *, numbered: bool) -> str:
    params: dict[str, Any] = {"agent_id": agent}
    if numbered:
        params["include_conversation_id"] = "true"
    return _text(
        _call("GET", "/v1/convai/conversation/get-signed-url", params=params), "signed_url"
    )


def ticket(transport: Transport | None = None) -> Ticket:
    """``transport``: the page asks for the other way in when a network blocks the first."""
    kept = setup()
    if kept is None:
        raise RealtimeError("La conversation en temps réel n'a pas été essayée.")
    if (transport or get_settings().live_transport) == "websocket":
        url = _signed_url(kept["agent"], numbered=True)
        number = parse_qs(urlsplit(url).query).get("conversation_id", [""])[0]
        if not number:
            raise RealtimeError(UNREADABLE)
        return Ticket("websocket", url, number)
    body = _call("GET", "/v1/convai/conversation/token", params={"agent_id": kept["agent"]})
    return Ticket("webrtc", _text(body, "token"), _text(body, "conversation_id"))


def to_wav(sound: bytes, rate: int) -> bytes:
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
    wav = to_wav(sound, rate) if sound and rate else None
    return Trial(" ".join(said.split()), wav, time.monotonic() - began)


def _said_error(message: dict[str, Any]) -> str:
    about = next((v for k, v in message.items() if k != "type" and isinstance(v, dict)), {})
    return str(about.get("message") or about.get("reason") or "erreur")[:300]


def _closed(exc: WebSocketException) -> str:
    received = getattr(exc, "rcvd", None)
    return str(getattr(received, "reason", "") or "sans raison donnée")[:300]
