"""Administration: « Voix de l'assistant » (ADR-071): tried before it is switched on."""

import base64
import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import speech
from app.ai.openrouter import SpeechModel
from app.core.config import get_settings
from app.db.models import AiCall, PlatformSetting
from app.domain.speech import TRIAL
from tests.api.crm_helpers import Factory
from tests.api.test_admin_accounts import admin, journal
from tests.conftest import FakeOpenRouter


class Voices:
    """OpenRouter's audio routes for the trial: which models refuse, what each one hears."""

    def __init__(self) -> None:
        self.refused: set[str] = set()
        self.hears: dict[str, str] = {}
        self.asked: list[tuple[str, str | None]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = json.loads(request.content)
        model = body["model"]
        self.asked.append((model, body.get("voice")))
        if model in self.refused:
            message = "No endpoints found matching your data policy"
            return httpx.Response(404, json={"error": {"message": message}})
        if request.url.path.endswith("speech"):
            sound = f"ID3 {model}".encode()
            return httpx.Response(200, content=sound, headers={"content-type": "audio/mpeg"})
        assert body["input_audio"]["format"] == "mp3"
        return httpx.Response(200, json={"text": self.hears.get(model, TRIAL)})


@pytest.fixture
def voices(monkeypatch: pytest.MonkeyPatch, openrouter: FakeOpenRouter) -> Voices:
    fake = Voices()
    client = httpx.Client(transport=httpx.MockTransport(fake))
    monkeypatch.setattr(speech, "_http", lambda: client)
    s = get_settings()
    monkeypatch.setattr(s, "openrouter_api_key", "sk-srv")
    monkeypatch.setattr(s, "voice_listen_models", "acme/ear, acme/*transcribe*")
    monkeypatch.setattr(s, "voice_speak_models", "acme/voice, acme/*tts*")
    monkeypatch.setattr(s, "voice_names", "marie, camille")
    openrouter.listening = ["acme/ear", "acme/mini-transcribe", "other/transcribe"]
    openrouter.speaking = [
        SpeechModel("acme/voice", ("jane", "camille", "marie")),
        SpeechModel("acme/small-tts", ("jane", "fr_louis")),
        SpeechModel("other/tts", ("marie",)),
    ]
    return fake


def test_the_voice_is_off_and_cannot_be_switched_on_untried(
    make_client: Factory, db: Session, voices: Voices
) -> None:
    client, _, _ = admin(make_client, db)
    out = client.get("/admin/settings").json()["voice"]
    assert out == {
        "enabled": False,
        "listen_model": None,
        "speak_model": None,
        "voice": None,
        "tried_at": None,
    }
    res = client.put("/admin/settings/voice", json={"enabled": True})
    assert res.status_code == 409
    assert res.json()["error"]["message"] == "Essayez d'abord la voix."


def test_the_trial_then_the_switch(make_client: Factory, db: Session, voices: Voices) -> None:
    client, _, _ = admin(make_client, db)
    res = client.post("/admin/settings/voice/test")
    assert res.status_code == 200, res.text
    out = res.json()
    assert (out["ok"], out["said"], out["heard"], out["error"]) == (True, TRIAL, TRIAL, None)
    assert base64.b64decode(out["sound"]) == b"ID3 acme/voice"
    kept = out["voice"]
    assert (kept["listen_model"], kept["speak_model"], kept["voice"]) == (
        "acme/ear",
        "acme/voice",
        "marie",  # the first of the server's voices that this model has
    )
    assert kept["tried_at"] and kept["enabled"] is False  # a trial switches nothing on
    assert speech.available() is False
    calls = db.scalars(select(AiCall)).all()
    assert {(c.task, c.org_id) for c in calls} == {("voice_check", None)}

    on = client.put("/admin/settings/voice", json={"enabled": True})
    assert on.status_code == 200 and on.json()["enabled"] is True
    assert speech.available() is True
    [line] = journal(db, "setting_changed")
    assert line.meta["setting"] == "voice.enabled" and line.meta["to"] is True
    [tried] = journal(db, "voice_tried")
    assert tried.meta == {"listen": "acme/ear", "speak": "acme/voice", "voice": "marie"}
    client.put("/admin/settings/voice", json={"enabled": False})
    assert speech.available() is False


def test_a_model_that_keeps_the_sounds_is_passed_over(
    make_client: Factory, db: Session, voices: Voices
) -> None:
    client, _, _ = admin(make_client, db)
    voices.refused = {"acme/voice"}
    voices.hears = {"acme/ear": "Merci d'avoir regardé cette vidéo !"}
    kept = client.post("/admin/settings/voice/test").json()["voice"]
    assert (kept["listen_model"], kept["speak_model"], kept["voice"]) == (
        "acme/mini-transcribe",
        "acme/small-tts",
        "fr_louis",  # none of the server's voices: the first that says it is French
    )
    assert "other/tts" not in {m for m, _ in voices.asked}  # never outside the server's list


def test_a_failed_trial_says_why_and_keeps_the_former_setup(
    make_client: Factory, db: Session, voices: Voices
) -> None:
    client, _, _ = admin(make_client, db)
    before = client.post("/admin/settings/voice/test").json()["voice"]
    voices.refused = {"acme/voice", "acme/small-tts"}
    out = client.post("/admin/settings/voice/test").json()
    assert (out["ok"], out["sound"], out["heard"]) == (False, None, None)
    assert "No endpoints found matching your data policy" in out["error"]
    assert out["voice"] == before
    voices.refused = set()
    voices.hears = {"acme/ear": "Merci !", "acme/mini-transcribe": "Merci !"}
    out = client.post("/admin/settings/voice/test").json()
    assert (out["ok"], out["heard"]) == (False, "Merci !")
    assert out["sound"]  # the operator hears what was not understood
    assert out["error"] == "La phrase n'a pas été bien comprise."


def test_without_the_catalogue_the_named_models_are_tried(
    make_client: Factory, db: Session, voices: Voices, openrouter: FakeOpenRouter
) -> None:
    client, _, _ = admin(make_client, db)
    openrouter.down = True
    kept = client.post("/admin/settings/voice/test").json()["voice"]
    assert (kept["speak_model"], kept["voice"]) == ("acme/voice", "marie")


def test_without_a_model_on_the_server(
    make_client: Factory, db: Session, voices: Voices, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = admin(make_client, db)
    monkeypatch.setattr(get_settings(), "voice_speak_models", "")
    out = client.post("/admin/settings/voice/test").json()
    assert (out["ok"], out["error"]) == (False, "Aucune voix n'est prévue sur ce serveur.")
    monkeypatch.setattr(get_settings(), "openrouter_api_key", "")
    out = client.post("/admin/settings/voice/test").json()
    assert (out["ok"], out["error"]) == (False, "Enregistrez d'abord la clé OpenRouter.")
    assert db.get(PlatformSetting, "voice.setup") is None


def test_the_administration_only(make_client: Factory, voices: Voices) -> None:
    client: TestClient = make_client()
    assert client.post("/admin/settings/voice/test").status_code == 401
    assert client.put("/admin/settings/voice", json={"enabled": True}).status_code == 401
