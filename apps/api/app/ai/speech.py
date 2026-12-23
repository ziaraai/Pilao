"""The voice of the assistant (ADR-071): a question said becomes text, an answer becomes sound.

Both go through OpenRouter's audio routes (docs/07), with the key, the choice of providers that
keep nothing and the monthly budget of every other AI call; each is journaled in ``ai_calls``.
The models and the voice are those the administration tried (``voice.setup``). A sound is never
written anywhere: it goes from the browser to the provider, and is forgotten.
"""

import base64
import time
import uuid
from collections.abc import Callable
from functools import lru_cache
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.routing import provider_choice
from app.core import runtime
from app.core.config import get_settings
from app.domain.speech import aloud
from app.platform_settings import VOICE, VOICE_SETUP

LISTEN = "assistant_listen"
SPEAK = "assistant_speak"
CHECK = "voice_check"  # the trial from the administration: no company
TIMEOUT_SECONDS = 30  # a question of one minute at most: longer, the person has given up
UNAVAILABLE = "La voix est momentanément indisponible. Vous pouvez écrire votre question."


class _Refused(Exception):
    """The provider's reason, for the journal and the operator."""


@lru_cache
def _http() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT_SECONDS)


def setup() -> dict[str, str] | None:
    """What the administration tried with success: the two models and the voice."""
    found = runtime.effective(VOICE_SETUP)
    if isinstance(found, dict) and all(found.get(k) for k in ("listen", "speak", "voice")):
        return {k: str(found[k]) for k in ("listen", "speak", "voice")}
    return None


def available() -> bool:
    return bool(runtime.effective(VOICE)) and setup() is not None


def _ready() -> dict[str, str]:
    chosen = setup()
    if chosen is None or not runtime.effective(VOICE):
        raise llm.LlmNotConfigured("La voix de l'assistant n'est pas activée.")
    return chosen


def _post(path: str, body: dict[str, Any]) -> httpx.Response:
    choice = provider_choice()
    try:
        res = _http().post(
            f"{get_settings().openrouter_api_url.rstrip('/')}{path}",
            headers={"Authorization": f"Bearer {runtime.api_key() or ''}"},
            json={**body, **({"provider": choice} if choice else {})},
        )
    except httpx.HTTPError as exc:
        raise _Refused(f"injoignable ({type(exc).__name__})") from None
    if res.status_code != 200:
        raise _Refused(f"{res.status_code} {_reason(res)}".strip())
    return res


def _reason(res: httpx.Response) -> str:
    try:
        return str(res.json()["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return res.text


def _heard(model: str, sound: bytes, fmt: str, seconds: float) -> tuple[str, float]:
    """The words and the price in US dollars."""
    res = _post(
        "/audio/transcriptions",
        {
            "model": model,
            "input_audio": {"data": base64.b64encode(sound).decode(), "format": fmt},
            "language": "fr",
            "response_format": "json",
        },
    )
    try:
        body = res.json()
        text = body["text"]
        cost = (body.get("usage") or {}).get("cost")
    except (ValueError, KeyError, TypeError, AttributeError):
        text = cost = None
    if not isinstance(text, str):
        raise _Refused("réponse illisible")
    if not isinstance(cost, int | float) or cost < 0:
        cost = seconds / 60 * get_settings().voice_listen_usd_per_minute
    return " ".join(text.split()), float(cost)


def _said(model: str, voice: str, text: str) -> tuple[bytes, float]:
    """The sound (MP3) and the price in US dollars, which the answer does not give."""
    body = {"model": model, "input": text, "voice": voice, "response_format": "mp3"}
    res = _post("/audio/speech", body)
    if not res.content or not res.headers.get("content-type", "").startswith("audio/"):
        raise _Refused("la réponse n'est pas un son")
    return res.content, len(text) * get_settings().voice_speak_usd_per_million_chars / 1_000_000


def _journaled[T](
    db: Session,
    org_id: uuid.UUID | None,
    task: str,
    model: str,
    call: Callable[[], tuple[T, float]],
) -> T:
    began = time.monotonic()
    try:
        out, dollars = call()
    except _Refused as exc:
        reason = str(exc)[:300]
        key = runtime.api_key()
        if key:
            reason = reason.replace(key, "•••")  # never a key on the screen or in the journal
        llm.journal(db, org_id, None, task, model, None, 0, 0, 0.0, began, reason)
        raise llm.LlmProviderError(reason if task == CHECK else UNAVAILABLE) from None
    euros = dollars * get_settings().usd_eur_rate
    llm.journal(db, org_id, None, task, model, None, 0, 0, euros, began, None)
    return out


def listen(db: Session, org_id: uuid.UUID, sound: bytes, seconds: float) -> str:
    """What was said, in French; empty when nothing was. Raises ``llm.LlmError``."""
    model = _ready()["listen"]
    llm.ensure_budget(db, org_id)
    return _journaled(db, org_id, LISTEN, model, lambda: _heard(model, sound, "wav", seconds))


def speak(db: Session, org_id: uuid.UUID, text: str) -> bytes:
    """An answer read by the French voice (MP3). Raises ``llm.LlmError``."""
    chosen = _ready()
    llm.ensure_budget(db, org_id)
    said = aloud(text)
    model = chosen["speak"]
    return _journaled(db, org_id, SPEAK, model, lambda: _said(model, chosen["voice"], said))


def try_speaking(db: Session, model: str, voice: str, text: str) -> bytes:
    return _journaled(db, None, CHECK, model, lambda: _said(model, voice, text))


def try_listening(db: Session, model: str, sound: bytes, seconds: float) -> str:
    return _journaled(db, None, CHECK, model, lambda: _heard(model, sound, "mp3", seconds))
