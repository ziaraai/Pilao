"""The voice of the assistant (ADR-071): what is asked of the provider, what it costs, and what
happens when it refuses. The provider is played by a transport: no network."""

import base64
import json
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm, speech
from app.core.config import get_settings
from app.db.models import AiCall, Organization
from tests.core.test_runtime import put
from tests.domain.test_speech import sound

SETUP = {"listen": "acme/ear", "speak": "acme/voice", "voice": "fr_marie"}


class Provider:
    """OpenRouter's audio routes: what they were sent, and what they answer."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, dict[str, Any], httpx.Headers]] = []
        self.heard = httpx.Response(
            200, json={"text": " Ouvre le devis Dupont. ", "usage": {"cost": 0.0005, "seconds": 4}}
        )
        self.said = httpx.Response(200, content=b"ID3sound", headers={"content-type": "audio/mpeg"})

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append((request.url.path, json.loads(request.content), request.headers))
        return self.heard if request.url.path.endswith("transcriptions") else self.said


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> Provider:
    fake = Provider()
    client = httpx.Client(transport=httpx.MockTransport(fake))
    monkeypatch.setattr(speech, "_http", lambda: client)
    monkeypatch.setattr(get_settings(), "openrouter_api_key", "sk-srv")
    monkeypatch.setattr(get_settings(), "openrouter_api_url", "https://or.test/api/v1")
    return fake


@pytest.fixture
def org(db: Session) -> Organization:
    company = Organization(siren="123456789", siret="12345678900019", name="ACME")
    db.add(company)
    db.commit()
    return company


@pytest.fixture
def ready(db: Session) -> None:
    put(db, "voice.setup", value=SETUP)
    put(db, "voice.enabled", value=True)


def test_the_voice_is_off_at_the_start(db: Session, provider: Provider, org: Organization) -> None:
    assert speech.available() is False
    put(db, "voice.enabled", value=True)
    assert speech.available() is False  # never tried: no model, no voice
    with pytest.raises(llm.LlmNotConfigured):
        speech.listen(db, org.id, sound(1), 1)
    assert provider.asked == []


def test_a_question_is_written_down(
    db: Session, provider: Provider, org: Organization, ready: None
) -> None:
    assert speech.available() is True
    said = sound(2)
    assert speech.listen(db, org.id, said, 2) == "Ouvre le devis Dupont."
    [(path, body, headers)] = provider.asked
    assert path == "/api/v1/audio/transcriptions"
    assert headers["authorization"] == "Bearer sk-srv"
    assert base64.b64decode(body["input_audio"]["data"]) == said
    assert (body["input_audio"]["format"], body["language"]) == ("wav", "fr")
    assert body["provider"] == {"data_collection": "deny"}  # nobody keeps the sound
    [call] = db.scalars(select(AiCall)).all()
    assert (call.task, call.model, call.org_id) == ("assistant_listen", "acme/ear", org.id)
    assert float(call.cost_eur) == round(0.0005 * get_settings().usd_eur_rate, 5)
    assert call.success


def test_an_answer_is_read_aloud(
    db: Session, provider: Provider, org: Organization, ready: None
) -> None:
    assert speech.speak(db, org.id, "Le devis est à 936,00 € HT.") == b"ID3sound"
    [(path, body, _)] = provider.asked
    assert path == "/api/v1/audio/speech"
    assert body == {
        "model": "acme/voice",
        "input": "Le devis est à 936 euros hors taxes.",
        "voice": "fr_marie",
        "response_format": "mp3",
        "provider": {"data_collection": "deny"},
    }
    [call] = db.scalars(select(AiCall)).all()
    dollars = len(body["input"]) * get_settings().voice_speak_usd_per_million_chars / 1e6
    assert call.task == "assistant_speak"
    assert float(call.cost_eur) == round(dollars * get_settings().usd_eur_rate, 5)


def test_without_a_cost_the_minutes_are_counted(
    db: Session, provider: Provider, org: Organization, ready: None
) -> None:
    provider.heard = httpx.Response(200, json={"text": "Bonjour"})
    speech.listen(db, org.id, sound(30), 30)
    [call] = db.scalars(select(AiCall)).all()
    half = get_settings().voice_listen_usd_per_minute / 2 * get_settings().usd_eur_rate
    assert float(call.cost_eur) == round(half, 5)


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(500, text="oops"),
        httpx.Response(404, json={"error": {"message": "No endpoints found matching sk-srv"}}),
        httpx.Response(200, text="pas du json"),
        httpx.Response(200, json={"text": None}),
    ],
)
def test_a_refusal_is_journaled_without_the_key(
    db: Session, provider: Provider, org: Organization, ready: None, answer: httpx.Response
) -> None:
    provider.heard = answer
    with pytest.raises(llm.LlmProviderError) as told:
        speech.listen(db, org.id, sound(1), 1)
    [call] = db.scalars(select(AiCall)).all()
    assert not call.success and call.error
    assert "sk-srv" not in call.error and "sk-srv" not in str(told.value)


def test_a_sound_that_is_not_one_is_refused(
    db: Session, provider: Provider, org: Organization, ready: None
) -> None:
    provider.said = httpx.Response(200, json={"error": "nope"})
    with pytest.raises(llm.LlmProviderError):
        speech.speak(db, org.id, "Bonjour")
    provider.said = httpx.Response(200, content=b"", headers={"content-type": "audio/mpeg"})
    with pytest.raises(llm.LlmProviderError):
        speech.speak(db, org.id, "Bonjour")


def test_an_unreachable_provider(
    db: Session, org: Organization, ready: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    monkeypatch.setattr(speech, "_http", lambda: httpx.Client(transport=httpx.MockTransport(down)))
    monkeypatch.setattr(get_settings(), "openrouter_api_key", "sk-srv")
    with pytest.raises(llm.LlmProviderError):
        speech.speak(db, org.id, "Bonjour")


def test_the_budget_of_the_month_holds(
    db: Session, provider: Provider, org: Organization, ready: None
) -> None:
    db.add(
        AiCall(
            org_id=org.id, task="assistant", model="x", cost_eur=10_000, success=True, latency_ms=1
        )
    )
    db.commit()
    with pytest.raises(llm.LlmBudgetExceeded):
        speech.listen(db, org.id, sound(1), 1)
    with pytest.raises(llm.LlmBudgetExceeded):
        speech.speak(db, org.id, "Bonjour")
    assert provider.asked == []


def test_zero_retention_is_asked_when_the_server_wants_it(
    db: Session,
    provider: Provider,
    org: Organization,
    ready: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "llm_zero_data_retention", True)
    speech.speak(db, org.id, "Bonjour")
    assert provider.asked[0][1]["provider"] == {"data_collection": "deny", "zdr": True}
