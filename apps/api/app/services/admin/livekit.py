"""LiveKit in the administration (ADR-094): the second choice of the live conversation. The
operator sets their project, holds a real conversation of one sentence there, then chooses it;
ElevenLabs stays set up, and takes over whenever LiveKit fails."""

import base64
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm, realtime, rooms
from app.core import crypto, runtime
from app.core.admin_deps import AdminContext
from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import AiCall, PlatformAdmin, PlatformSetting
from app.domain.live import TONGUES, minutes_cost, trial_words
from app.domain.speech import same_words
from app.platform_settings import (
    BY_NAME,
    LIVE_ANSWERS_KEY,
    LIVEKIT,
    LIVEKIT_SECRET,
    LIVEKIT_SERVER,
)
from app.schemas.admin import LiveKitIn, LiveKitOut, LiveLastOut
from app.services.admin import audit
from app.services.admin import auth as admin_auth
from app.services.admin.settings import done, store

NO_PROJECT = "Enregistrez d'abord votre projet LiveKit."
NO_VOICE = "Essayez d'abord la conversation avec ElevenLabs : LiveKit prend sa voix."
NO_SERVICE = (
    "Le service de voix de Pilao ne s'est pas relié à LiveKit. Réessayez dans une minute ; "
    "si cela continue, il est arrêté sur le serveur."
)
TO_COME_SECONDS = 10.0  # the service reads the settings every few seconds


def _eur_per_minute() -> float:
    s = get_settings()
    return s.livekit_usd_per_minute * s.usd_eur_rate


def last(db: Session, model: str) -> LiveLastOut | None:
    """The last time somebody opened a conversation there: whether it went well. Never who."""
    call = db.scalars(
        select(AiCall)
        .where(AiCall.task == realtime.TASK, AiCall.model == model)
        .order_by(AiCall.created_at.desc())
        .limit(1)
    ).first()
    if call is None:
        return None
    return LiveLastOut(at=call.created_at, ok=call.success, problem=call.error)


def livekit_out(db: Session) -> LiveKitOut:
    here, tried = rooms.place(), rooms.tried()
    updated = runtime.snapshot().updated
    return LiveKitOut(
        enabled=bool(runtime.effective(LIVEKIT)) and tried,
        url=here.url if here else None,
        key=here.key if here else None,
        tried_at=updated[LIVEKIT_SERVER][0] if tried else None,
        service=here is not None and rooms.alive(here),
        eur_per_minute=round(_eur_per_minute(), 4),
        last=last(db, rooms.MODEL),
    )


def to_be_tried(db: Session, admin: PlatformAdmin) -> None:
    """Another key, here or at ElevenLabs: ElevenLabs alone until a trial works again."""
    kept = runtime.effective(LIVEKIT_SERVER)
    if isinstance(kept, dict) and "tried" in kept:
        store(db, LIVEKIT_SERVER, admin, value={k: v for k, v in kept.items() if k != "tried"})
    if runtime.effective(LIVEKIT):
        store(db, LIVEKIT, admin, value=False)


def set_project(db: Session, ctx: AdminContext, data: LiveKitIn, ip: str | None) -> None:
    """Checked with LiveKit, then the authenticator code asked again (whoever sets it hears
    every company), then kept, the secret encrypted."""
    url = rooms.address(data.url)
    if url is None:
        message = "Collez l'adresse du projet, du genre wss://mon-projet.livekit.cloud."
        raise ApiError(422, "bad_address", message)
    here = rooms.Place(url, data.key, data.secret)
    try:
        rooms.check(here)
    except rooms.PlaceRefused as exc:
        raise ApiError(422, "key_refused", str(exc)) from None
    except rooms.RoomsError as exc:
        raise ApiError(503, "livekit_unavailable", f"{exc} Rien n'est changé.") from None
    admin_auth.confirm_code(db, ctx.admin, ctx.session, data.code, ip)
    to_be_tried(db, ctx.admin)
    store(db, LIVEKIT_SERVER, ctx.admin, value={"url": here.url, "key": here.key})
    store(db, LIVEKIT_SECRET, ctx.admin, secret=crypto.encrypt(here.secret, LIVEKIT_SECRET))
    meta = {"url": here.url, "key": here.key}
    audit.record(db, "livekit_set", admin=ctx.admin, ip=ip, meta=meta)
    done(db)


def remove_project(db: Session, admin: PlatformAdmin, ip: str | None) -> None:
    rows = [db.get(PlatformSetting, name) for name in (LIVEKIT, LIVEKIT_SERVER, LIVEKIT_SECRET)]
    if not any(rows):
        return
    for row in rows:
        if row is not None:
            db.delete(row)
    audit.record(db, "livekit_removed", admin=admin, ip=ip, meta={})
    done(db)


def choose(db: Session, admin: PlatformAdmin, enabled: bool, ip: str | None) -> None:
    if enabled and not (rooms.tried() and realtime.setup() is not None):
        raise ApiError(409, "livekit_untried", "Essayez d'abord LiveKit.")
    before = bool(runtime.effective(LIVEKIT))
    store(db, LIVEKIT, admin, value=enabled)
    meta = {"setting": LIVEKIT, "label": BY_NAME[LIVEKIT].label, "from": before, "to": enabled}
    audit.record(db, "setting_changed", admin=admin, ip=ip, meta=meta)
    done(db)


def _there(here: rooms.Place) -> bool:
    end = time.monotonic() + TO_COME_SECONDS
    while not rooms.alive(here):
        if time.monotonic() >= end:
            return False
        time.sleep(0.5)
    return True


def _refusal(said: str, sound: bytes | None, heard: str, expected: str) -> str | None:
    if not same_words(expected, said):
        return f"La réponse reçue n'est pas celle de Pilao : « {said[:200]} »"
    if not sound:
        return "Pilao a répondu, mais la voix n'a rien dit."
    if not same_words(expected, heard):
        return f"La voix marche, mais l'oreille a compris « {heard[:200]} »."
    return None


def try_it(db: Session, admin: PlatformAdmin, ip: str | None) -> dict[str, Any]:
    """A room, the service, Pilao's answer, the voice, then the ear: kept when all of it works."""
    out: dict[str, Any] = {"ok": False, "said": None, "heard": None, "sound": None}
    here = rooms.place()
    if here is None:
        return {**out, "error": NO_PROJECT}
    if realtime.setup() is None:
        return {**out, "error": NO_VOICE}
    if not _there(here):
        return {**out, "error": NO_SERVICE}
    from app.ai import room_trial  # LiveKit's library for a page: only when it is used

    language = realtime.chosen().language
    expected, began, seconds = TONGUES[language].trial, time.monotonic(), 0.0
    try:
        ticket = rooms.ticket(types=True)
        words = trial_words(runtime.secret(LIVE_ANSWERS_KEY), ticket.number, language)
        # nothing is held here while the service asks Pilao
        trial = room_trial.hold(ticket, words, expected)
        seconds = trial.seconds
        error = _refusal(trial.said, trial.sound, trial.heard, expected)
        out |= {"said": trial.said, "heard": trial.heard}
        out["sound"] = base64.b64encode(trial.sound).decode() if trial.sound else None
    except rooms.RoomsError as exc:
        error = str(exc)
    cost = minutes_cost(seconds, _eur_per_minute())
    llm.journal(db, None, None, realtime.CHECK, rooms.MODEL, None, 0, 0, cost, began, error)
    if error is None:
        kept = {"url": here.url, "key": here.key, "tried": here.mark}
        store(db, LIVEKIT_SERVER, admin, value=kept)
        audit.record(db, "livekit_tried", admin=admin, ip=ip, meta={"url": here.url})
        done(db)
    return {**out, "ok": error is None, "error": error}
