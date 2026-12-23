"""« Voix de l'assistant » in the administration (ADR-071): the operator tries the voice, hears
it, reads what was understood, then switches it on for every company that has the assistant."""

import base64
import time
from datetime import datetime

from sqlalchemy.orm import Session

from app.ai import llm, speech
from app.ai.openrouter import KeyRefused, OpenRouter, OpenRouterUnavailable, SpeechModel
from app.core import runtime
from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import PlatformAdmin
from app.domain.speech import TRIAL, TRIAL_SECONDS, models_to_try, same_words, voices_to_try
from app.platform_settings import BY_NAME, VOICE, VOICE_SETUP
from app.schemas.admin import VoiceSettingOut, VoiceTestOut
from app.services.admin import audit
from app.services.admin.settings import done, store

PATIENCE_SECONDS = 75  # no other voice is tried after that: the operator is waiting


def voice_out() -> VoiceSettingOut:
    kept = speech.setup()
    tried = runtime.snapshot().updated.get(VOICE_SETUP)
    at: datetime | None = tried[0] if tried is not None and kept is not None else None
    return VoiceSettingOut(
        enabled=speech.available(),
        listen_model=kept["listen"] if kept else None,
        speak_model=kept["speak"] if kept else None,
        voice=kept["voice"] if kept else None,
        tried_at=at,
    )


def set_voice(db: Session, admin: PlatformAdmin, enabled: bool, ip: str | None) -> VoiceSettingOut:
    if enabled and speech.setup() is None:
        raise ApiError(409, "voice_untried", "Essayez d'abord la voix.")
    before = bool(runtime.effective(VOICE))
    store(db, VOICE, admin, value=enabled)
    meta = {"setting": VOICE, "label": BY_NAME[VOICE].label, "from": before, "to": enabled}
    audit.record(db, "setting_changed", admin=admin, ip=ip, meta=meta)
    done(db)
    return voice_out()


def _listed(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def _catalogue(client: OpenRouter) -> tuple[list[str] | None, list[SpeechModel] | None]:
    try:
        return client.listening_models(), client.speaking_models()
    except (OpenRouterUnavailable, KeyRefused):
        return None, None


class _Trial:
    """One sentence said by a voice, then written down again: the first pair that gives it
    back is kept. Nothing outside the server's list is ever asked."""

    def __init__(self, db: Session, client: OpenRouter) -> None:
        s = get_settings()
        ears, voices = _catalogue(client)
        self.db = db
        self.ears = models_to_try(ears, _listed(s.voice_listen_models))
        by_id = {m.id: m.voices for m in voices or []}
        known = None if voices is None else list(by_id)
        names = _listed(s.voice_names)
        self.voices = [
            (model, voice)
            for model in models_to_try(known, _listed(s.voice_speak_models))
            for voice in voices_to_try(by_id.get(model, ()), names)
        ]
        self.until = time.monotonic() + PATIENCE_SECONDS
        self.sound: bytes | None = None
        self.heard: str | None = None
        self.error = "Aucune voix n'est prévue sur ce serveur."

    def found(self) -> dict[str, str] | None:
        for model, voice in self.voices if self.ears else ():
            if time.monotonic() > self.until:
                break
            try:
                sound = speech.try_speaking(self.db, model, voice, TRIAL)
            except llm.LlmError as exc:
                if self.sound is None:
                    self.error = f"La voix n'a pas répondu : {exc}"
                continue
            self.sound = sound
            for ear in self.ears:
                try:
                    heard = speech.try_listening(self.db, ear, sound, TRIAL_SECONDS)
                except llm.LlmError as exc:
                    if self.heard is None:
                        self.error = f"L'écoute n'a pas répondu : {exc}"
                    continue
                self.heard = heard
                if same_words(TRIAL, heard):
                    return {"listen": ear, "speak": model, "voice": voice}
                self.error = "La phrase n'a pas été bien comprise."
        return None


def try_voice(
    db: Session, admin: PlatformAdmin, client: OpenRouter, ip: str | None
) -> VoiceTestOut:
    if not runtime.api_key():
        error = "Enregistrez d'abord la clé OpenRouter."
        return VoiceTestOut(
            ok=False, said=TRIAL, heard=None, sound=None, error=error, voice=voice_out()
        )
    trial = _Trial(db, client)
    kept = trial.found()
    if kept is not None:
        store(db, VOICE_SETUP, admin, value=kept)
        audit.record(db, "voice_tried", admin=admin, ip=ip, meta=dict(kept))
        done(db)
    return VoiceTestOut(
        ok=kept is not None,
        said=TRIAL,
        heard=trial.heard,
        sound=base64.b64encode(trial.sound).decode() if trial.sound else None,
        error=None if kept is not None else trial.error,
        voice=voice_out(),
    )
