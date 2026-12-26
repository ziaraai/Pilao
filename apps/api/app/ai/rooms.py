"""LiveKit, the second choice for the live conversation (ADR-094): each conversation has a room,
where the page and Pilao's own voice service (``app/workers/voice.py``) meet. LiveKit carries the
sound; ElevenLabs hears and speaks, Pilao answers, as for the first choice (``realtime.py``).

The same for LiveKit Cloud and for a LiveKit of our own: another address, other keys. Nothing of
the person's account is ever given to them.
"""

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache
from secrets import token_hex
from urllib.parse import urlsplit

import httpx
from redis import Redis
from redis.exceptions import RedisError

from app.ai import realtime
from app.core import runtime
from app.core.config import get_settings
from app.platform_settings import LIVEKIT, LIVEKIT_SECRET, LIVEKIT_SERVER

logger = logging.getLogger("pilao.live")

MODEL = "livekit/room"  # in the AI costs
AGENT = "pilao"  # the name our service answers to at LiveKit
PREFIX = "pilao-"  # of our rooms: the number of the conversation
TO_ENTER = timedelta(minutes=2)  # to use a ticket; the conversation goes on after it
TIMEOUT_SECONDS = 10
BEAT = "pilao:voice"  # where the service says it is there, and at which project
BEAT_SECONDS = 20  # without a word: it is gone


class RoomsError(Exception):
    """What went wrong, in French, ready for the operator's screen. Never the secret."""


class PlaceRefused(RoomsError):
    pass


@dataclass(frozen=True)
class Place:
    """A LiveKit project, or a LiveKit server of our own."""

    url: str
    key: str
    secret: str

    @property
    def mark(self) -> str:
        """Tells this project and these keys from any others, without saying them."""
        about = f"{self.url}\n{self.key}\n{self.secret}"
        return hashlib.sha256(about.encode()).hexdigest()[:16]


@lru_cache
def _http() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT_SECONDS)


@lru_cache
def _redis() -> Redis:
    return Redis.from_url(get_settings().redis_url, socket_timeout=2, socket_connect_timeout=2)


def address(typed: str) -> str | None:
    """« wss://projet.livekit.cloud », however it was copied; None when it is no address. In
    clear only on this very machine."""
    text = typed.strip()
    try:
        parts = urlsplit(text if "://" in text else f"wss://{text}")
        host, port = parts.hostname or "", parts.port
    except ValueError:
        return None
    local = host in ("127.0.0.1", "localhost")
    clear = parts.scheme in ("ws", "http")
    if (
        parts.scheme not in ("ws", "wss", "http", "https")
        or (clear and not local)
        or not host.replace("-", "").replace(".", "").isalnum()
        or not host.isascii()
        or parts.path.strip("/")
        or parts.query
        or "@" in parts.netloc
    ):
        return None
    return f"{'ws' if clear else 'wss'}://{host}{f':{port}' if port else ''}"


def place() -> Place | None:
    kept = runtime.effective(LIVEKIT_SERVER)
    secret = runtime.secret(LIVEKIT_SECRET)
    if not isinstance(kept, dict) or not secret:
        return None
    url, key = str(kept.get("url") or ""), str(kept.get("key") or "")
    return Place(url, key, secret) if url and key else None


def tried() -> bool:
    """A conversation went through with this very project and these very keys."""
    kept, here = runtime.effective(LIVEKIT_SERVER), place()
    return here is not None and isinstance(kept, dict) and kept.get("tried") == here.mark


def ready() -> bool:
    """Whether the next conversation goes through LiveKit; else it is ElevenLabs."""
    here = place()
    return bool(here is not None and runtime.effective(LIVEKIT) and tried() and alive(here))


# ---------- the service, seen from the API --------------------------------------------------------


def beat(here: Place) -> None:
    """The service is registered at this project, and waits for conversations."""
    _redis().set(BEAT, here.mark, ex=BEAT_SECONDS)


def gone() -> None:
    _redis().delete(BEAT)


def alive(here: Place) -> bool:
    try:
        said = _redis().get(BEAT)
    except RedisError:
        logger.warning("whether the voice service is there is unknown")
        return False
    return said is not None and bytes(said).decode() == here.mark  # type: ignore[arg-type]


def note(number: str, reason: str) -> None:
    """Why the service left this room: the page only saw it leave."""
    try:
        _redis().set(f"{BEAT}:{number}", reason, ex=3600)
    except RedisError:
        logger.warning("the reason is lost: %s", reason)


def noted(number: str) -> str | None:
    try:
        said = _redis().get(f"{BEAT}:{number}")
    except RedisError:
        return None
    return bytes(said).decode() if said else None  # type: ignore[arg-type]


# ---------- LiveKit -----------------------------------------------------------------------------


def check(here: Place) -> None:
    """The keys, by asking for the list of the rooms: nothing is made there."""
    from livekit import api  # heavy: only when it is used

    token = (
        api.AccessToken(here.key, here.secret)
        .with_ttl(TO_ENTER)
        .with_grants(api.VideoGrants(room_list=True))
        .to_jwt()
    )
    url = f"{here.url.replace('ws', 'http', 1)}/twirp/livekit.RoomService/ListRooms"
    try:
        res = _http().post(url, headers={"Authorization": f"Bearer {token}"}, json={})
    except httpx.HTTPError:
        raise RoomsError("LiveKit ne répond pas à cette adresse.") from None
    if res.status_code in (401, 403):
        raise PlaceRefused("LiveKit refuse la clé ou le secret.")
    if res.status_code != 200:
        raise RoomsError(f"LiveKit a répondu : erreur {res.status_code}.")
    try:
        found = isinstance(res.json(), dict)
    except ValueError:
        found = False
    if not found:
        raise RoomsError("Cette adresse n'est pas celle d'un projet LiveKit.")


def ours(number: str) -> bool:
    return number.startswith(PREFIX)


def carrier(number: str) -> tuple[str, float]:
    """Who carried this conversation, in the AI costs, and its price for a minute in dollars."""
    s = get_settings()
    if ours(number):
        return MODEL, s.livekit_usd_per_minute
    return realtime.MODEL, s.live_usd_per_minute


def ticket(choice: realtime.Choice | None = None, *, types: bool = False) -> realtime.Ticket:
    """A new room, for one person and our service. ``types``: the trial writes its question."""
    from livekit import api

    here = place()
    if here is None:
        raise RoomsError("LiveKit n'est pas réglé.")
    choice = choice or realtime.chosen()
    number = f"{PREFIX}{token_hex(16)}"
    about = {
        "voice": choice.voice.id if choice.voice else "",
        "language": choice.language,
        "speed": choice.speed,
        "eagerness": choice.eagerness,
    }
    token = (
        api.AccessToken(here.key, here.secret)
        .with_identity(f"personne-{token_hex(4)}")
        .with_ttl(TO_ENTER)
        .with_grants(
            api.VideoGrants(
                room_join=True,
                room=number,
                can_subscribe=True,
                can_publish=True,
                can_publish_sources=["microphone"],
                can_publish_data=types,
            )
        )
        .with_room_config(
            api.RoomConfiguration(
                agents=[api.RoomAgentDispatch(agent_name=AGENT, metadata=json.dumps(about))],
                empty_timeout=30,
                departure_timeout=5,
                max_participants=2,
            )
        )
        .to_jwt()
    )
    return realtime.Ticket("room", token, number, here.url)
