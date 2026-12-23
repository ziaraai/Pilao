"""« Conversation en temps réel » in the administration (ADR-073): the operator sets their
ElevenLabs key, tries a real conversation of one sentence, hears it, then switches it on."""

import base64
import logging
import time
from datetime import datetime
from secrets import token_urlsafe
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm, realtime
from app.core import crypto, runtime
from app.core.admin_deps import AdminContext
from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import AiCall, PlatformAdmin, PlatformSetting
from app.domain.live import TONGUES, minutes_cost, trial_words
from app.domain.speech import same_words
from app.platform_settings import BY_NAME, LIVE, LIVE_ANSWERS_KEY, LIVE_KEY, LIVE_SETUP
from app.schemas.admin import (
    LiveChoiceIn,
    LiveLastOut,
    LiveSettingOut,
    LiveTestOut,
    LiveVoiceOut,
    LiveVoicesOut,
)
from app.services.admin import audit
from app.services.admin import auth as admin_auth
from app.services.admin.settings import done, store

NO_KEY = "Enregistrez d'abord la clé ElevenLabs."
logger = logging.getLogger("pilao.live")


def _eur_per_minute() -> float:
    s = get_settings()
    return s.live_usd_per_minute * s.usd_eur_rate


def _last(db: Session) -> LiveLastOut | None:
    """The last time somebody opened a conversation: whether it did open. Never who."""
    call = db.scalars(
        select(AiCall)
        .where(AiCall.task == realtime.TASK)
        .order_by(AiCall.created_at.desc())
        .limit(1)
    ).first()
    if call is None:
        return None
    return LiveLastOut(at=call.created_at, ok=call.success, problem=call.error)


def live_out(db: Session) -> LiveSettingOut:
    snap = runtime.snapshot()
    server = get_settings().elevenlabs_api_key
    source: Literal["admin", "server", "none"] = "server" if server else "none"
    last4 = server[-4:] or None
    if LIVE_KEY in snap.secrets:
        source, last4 = "admin", snap.secrets_last4.get(LIVE_KEY)
    kept, speaks = realtime.setup(), realtime.chosen()
    tried: datetime | None = None
    if kept is not None and LIVE_SETUP in snap.updated:
        tried = snap.updated[LIVE_SETUP][0]
    return LiveSettingOut(
        enabled=realtime.available(),
        key_source=source,
        key_last4=last4,
        voice=speaks.voice.name if speaks.voice else None,
        voice_id=speaks.voice.id if speaks.voice else None,
        language=speaks.language,
        speed=speaks.speed,
        eagerness=speaks.eagerness,
        languages={code: tongue.label for code, tongue in TONGUES.items()},
        tried_at=tried,
        outdated=realtime.outdated(),
        eur_per_minute=round(_eur_per_minute(), 4),
        last=_last(db),
    )


def voices(language: str, gender: str, words: str, page: int) -> LiveVoicesOut:
    """Those ElevenLabs has in that language, to be listened to before one is chosen."""
    if not runtime.secret(LIVE_KEY):
        raise ApiError(409, "no_key", NO_KEY)
    try:
        found, more = realtime.offered(language, gender, " ".join(words.split()), page)
    except realtime.RealtimeError as exc:
        raise ApiError(503, "elevenlabs_unavailable", str(exc)) from None
    return LiveVoicesOut(
        voices=[
            LiveVoiceOut(
                id=v.voice.id,
                owner=v.voice.owner,
                name=v.voice.name,
                gender=v.gender,
                age=v.age,
                accent=v.accent,
                about=v.about,
                sample=v.sample,
                mine=v.mine,
            )
            for v in found
        ],
        more=more,
    )


def set_live(db: Session, admin: PlatformAdmin, enabled: bool, ip: str | None) -> LiveSettingOut:
    if enabled and not runtime.secret(LIVE_KEY):
        raise ApiError(409, "no_key", NO_KEY)
    if enabled and realtime.setup() is None:
        raise ApiError(409, "live_untried", "Essayez d'abord la conversation.")
    before = bool(runtime.effective(LIVE))
    store(db, LIVE, admin, value=enabled)
    meta = {"setting": LIVE, "label": BY_NAME[LIVE].label, "from": before, "to": enabled}
    audit.record(db, "setting_changed", admin=admin, ip=ip, meta=meta)
    done(db)
    return live_out(db)


def _to_be_tried(db: Session, admin: PlatformAdmin) -> None:
    """Another key may be another account: off until a trial works. What was made is kept, and
    used again when it is still there."""
    kept = realtime.made()
    if kept:
        store(db, LIVE_SETUP, admin, value={k: v for k, v in kept.items() if k != "settings"})
    if runtime.effective(LIVE):
        store(db, LIVE, admin, value=False)


def set_key(db: Session, ctx: AdminContext, key: str, code: str, ip: str | None) -> LiveSettingOut:
    """Checked with ElevenLabs, then the authenticator code asked again (whoever sets it hears
    every company), then stored encrypted."""
    try:
        realtime.check_key(key)
    except realtime.KeyRefused as exc:
        raise ApiError(422, "key_refused", str(exc)) from None
    except realtime.RealtimeError as exc:
        raise ApiError(503, "elevenlabs_unavailable", f"{exc} Rien n'est changé.") from None
    admin_auth.confirm_code(db, ctx.admin, ctx.session, code, ip)  # 400 « Code incorrect. »
    last4 = key[-4:]
    store(db, LIVE_KEY, ctx.admin, secret=crypto.encrypt(key, LIVE_KEY), last4=last4)
    _to_be_tried(db, ctx.admin)
    audit.record(db, "live_key_replaced", admin=ctx.admin, ip=ip, meta={"last4": last4})
    done(db)
    return live_out(db)


def remove_key(db: Session, admin: PlatformAdmin, ip: str | None) -> None:
    row = db.get(PlatformSetting, LIVE_KEY)
    if row is None:
        return
    db.delete(row)
    _to_be_tried(db, admin)
    audit.record(db, "live_key_removed", admin=admin, ip=ip, meta={})
    done(db)


def _answers_key(db: Session, admin: PlatformAdmin) -> str:
    """Ours, given to ElevenLabs: made once, never shown to anybody."""
    key = runtime.secret(LIVE_ANSWERS_KEY)
    if not key:
        key = token_urlsafe(32)
        store(db, LIVE_ANSWERS_KEY, admin, secret=crypto.encrypt(key, LIVE_ANSWERS_KEY))
        done(db)
    return key


def _refusal(trial: realtime.Trial, language: str) -> str | None:
    if not trial.said:
        return (
            "ElevenLabs n'a pas obtenu de réponse de Pilao "
            f"(adresse appelée : {realtime.answers_url()})."
        )
    asked = TONGUES[language].trial
    if trial.said != asked and not same_words(asked, trial.said):
        return f"La réponse reçue n'est pas celle de Pilao : « {trial.said[:200]} »"
    return None if trial.sound else "Pilao a répondu, mais la voix n'a rien dit."


def _wanted(choice: LiveChoiceIn | None) -> realtime.Choice:
    now = realtime.chosen()
    if choice is None:
        return now
    voice = None
    if choice.voice is not None:
        picked = choice.voice
        voice = realtime.Voice(
            picked.id, picked.name, picked.owner, picked.id if picked.owner else ""
        )
        if now.voice is not None and now.voice.id == voice.id:
            voice = now.voice  # it knows where it comes from
    return realtime.Choice(voice, choice.language, choice.speed, choice.eagerness)


def try_live(
    db: Session, admin: PlatformAdmin, choice: LiveChoiceIn | None, ip: str | None
) -> LiveTestOut:
    """What is wanted is kept when the conversation worked; else what worked before goes on."""
    if not runtime.secret(LIVE_KEY):
        return LiveTestOut(ok=False, said=None, sound=None, error=NO_KEY, live=live_out(db))
    wanted = _wanted(choice)

    def keep(made: dict[str, str]) -> None:
        store(db, LIVE_SETUP, admin, value=made)
        done(db)

    answers_key = _answers_key(db, admin)
    trial: realtime.Trial | None = None
    began = time.monotonic()
    try:
        agent, wanted = realtime.prepare(answers_key, keep, wanted)
        began = time.monotonic()
        # nothing is held here while ElevenLabs calls Pilao back
        trial = realtime.try_talking(
            agent, lambda number: trial_words(answers_key, number, wanted.language)
        )
        error = _refusal(trial, wanted.language)
    except realtime.RealtimeError as exc:
        error = str(exc)
    cost = minutes_cost(trial.seconds, _eur_per_minute()) if trial else 0.0
    llm.journal(db, None, None, realtime.CHECK, realtime.MODEL, None, 0, 0, cost, began, error)
    if error is None:
        kept = {**realtime.made(), **wanted.kept()}
        keep({**kept, "settings": realtime.settings_now(wanted)})
        meta = {"voice": kept["voice_name"], "language": TONGUES[wanted.language].label}
        audit.record(db, "live_tried", admin=admin, ip=ip, meta=meta)
        done(db)
    else:
        try:
            realtime.restore()
        except realtime.RealtimeError as exc:
            logger.warning("the former voice could not be put back: %s", exc)
    return LiveTestOut(
        ok=error is None,
        said=trial.said if trial else None,
        sound=base64.b64encode(trial.sound).decode() if trial and trial.sound else None,
        error=error,
        live=live_out(db),
    )
