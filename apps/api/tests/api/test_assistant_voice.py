# ruff: noqa: F811 - the fixtures of the written assistant, imported
"""The voice of the assistant through the API (ADR-071): a question said, an answer read."""

import uuid
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AiCall, AssistantEntry, User
from tests.ai.test_speech import SETUP, Provider, provider  # noqa: F401 - the fixture
from tests.api.crm_helpers import Factory, crm_company, new_client
from tests.api.test_assistant_talk import Model, c, model, say  # noqa: F401 - the fixtures
from tests.api.test_assistant_tools import ALL
from tests.api.test_crm_quotes import lump, new_quote
from tests.api.test_price_right import colleague_of
from tests.conftest import Outbox
from tests.core.test_runtime import put
from tests.domain.test_speech import sound

WAV = {"content-type": "audio/wav"}


@pytest.fixture
def voice(db: Session, provider: Provider) -> Provider:
    put(db, "voice.setup", value=SETUP)
    put(db, "voice.enabled", value=True)
    return provider


def listen(c: TestClient, said: bytes) -> Any:
    return c.post("/assistant/listen", content=said, headers=WAV)


def test_the_microphone_shows_only_when_the_voice_is_on(
    c: TestClient, db: Session, provider: Provider
) -> None:
    assert c.get("/assistant/voice").json() == {"available": False, "live": False, "livekit": False}
    assert listen(c, sound(1)).status_code == 503
    assert provider.asked == []
    put(db, "voice.setup", value=SETUP)
    put(db, "voice.enabled", value=True)
    assert c.get("/assistant/voice").json() == {"available": True, "live": False, "livekit": False}


def test_a_question_said_then_an_answer_read(
    c: TestClient, voice: Provider, model: Model, db: Session
) -> None:
    new_quote(c, new_client(c, "Dupont SA"), lump(93_600), title="Vitres")
    heard = listen(c, sound(2))
    assert (heard.status_code, heard.json()) == (200, {"text": "Ouvre le devis Dupont."})
    model.steps = [
        {"tool": "find", "args": {"what": "Dupont", "kind": "quote"}},
        {"answer": "Voici le devis de Dupont SA, 936,00 € HT."},
    ]
    talk = c.post("/assistant/conversations", json={"channel": "voice"}).json()["id"]
    out = say(c, heard.json()["text"], conversation_id=talk)
    read = c.post(f"/assistant/entries/{out['id']}/speech")
    assert (read.status_code, read.content) == (200, b"ID3sound")
    assert read.headers["content-type"] == "audio/mpeg"
    assert read.headers["cache-control"] == "private, no-store"
    assert voice.asked[-1][1]["input"] == "Voici le devis de Dupont SA, 936 euros hors taxes."
    history = c.get(f"/assistant/conversations/{out['conversation_id']}").json()
    assert history["entries"][-1]["id"] == out["id"]  # an earlier answer may be heard as well


def test_the_sound_is_kept_nowhere(c: TestClient, voice: Provider, db: Session) -> None:
    listen(c, sound(2))
    assert db.scalars(select(AssistantEntry)).all() == []  # the page sends the words after
    [call] = db.scalars(select(AiCall)).all()
    assert call.error is None and "Dupont" not in str(vars(call))


def test_what_is_not_a_question_is_refused(c: TestClient, voice: Provider) -> None:
    for wrong in (b"", b"RIFFnothing", sound(0.1), sound(63), sound(1, rate=44_100)):
        res = listen(c, wrong)
        assert res.status_code == 422, res.text
    assert voice.asked == []


def test_nothing_was_heard(c: TestClient, voice: Provider) -> None:
    voice.heard = httpx.Response(200, json={"text": "  ", "usage": {"cost": 0.0001}})
    res = listen(c, sound(1))
    assert res.status_code == 422
    assert res.json()["error"]["message"] == "Je n'ai rien entendu. Réessayez plus près du micro."


def test_only_ones_own_answers_are_read(
    make_client: Factory, outbox: Outbox, db: Session, voice: Provider, model: Model
) -> None:
    owner = crm_company(make_client, outbox, db, modules=ALL)
    model.steps = [{"answer": "Bonjour."}]
    out = say(owner, "bonjour")
    question = db.scalars(select(AssistantEntry).where(AssistantEntry.kind == "user")).one()
    assert owner.post(f"/assistant/entries/{question.id}/speech").status_code == 404
    assert owner.post(f"/assistant/entries/{uuid.uuid4()}/speech").status_code == 404
    colleague = colleague_of(owner, make_client, outbox)
    assert colleague.post(f"/assistant/entries/{out['id']}/speech").status_code == 404
    stranger = crm_company(make_client, outbox, db, n=2, modules=ALL)
    assert stranger.post(f"/assistant/entries/{out['id']}/speech").status_code == 404
    assert voice.asked == []


def test_an_account_without_the_prices_does_not_hear_an_old_one(
    c: TestClient, voice: Provider, model: Model, db: Session
) -> None:
    new_quote(c, new_client(c, "Dupont SA"), lump(93_600), title="Vitres")
    model.steps = [
        {"tool": "find", "args": {"what": "Dupont", "kind": "quote"}},
        {"answer": "Il est à 936,00 € HT."},
    ]
    out = say(c, "le devis Dupont")
    person = db.scalars(select(User)).one()
    person.role, person.sees_prices = "org_member", False
    db.commit()
    c.post(f"/assistant/entries/{out['id']}/speech")
    assert voice.asked[-1][1]["input"].startswith("Cette réponse parlait de prix")


def test_without_the_module_nothing_answers(
    make_client: Factory, outbox: Outbox, db: Session, voice: Provider
) -> None:
    none = crm_company(make_client, outbox, db)
    assert none.get("/assistant/voice").status_code == 403
    assert listen(none, sound(1)).status_code == 403


def test_a_provider_that_refuses_says_it_simply(c: TestClient, voice: Provider) -> None:
    voice.heard = httpx.Response(500, text="oops")
    res = listen(c, sound(1))
    assert res.status_code == 503
    assert res.json()["error"]["message"] == speech_down()


def speech_down() -> str:
    from app.ai.speech import UNAVAILABLE

    return UNAVAILABLE


def test_a_price_said_in_words_makes_the_quote(c: TestClient, model: Model, db: Session) -> None:
    new_client(c, "Dupont SA")
    line = {"service": "vitres", "quantity": 120, "unit": "m²", "price_euros": 2.5}
    model.steps = [
        {"tool": "draft_quote", "args": {"client": "Dupont", "lines": [line]}},
        {"answer": "Le brouillon est prêt."},
    ]
    out = say(c, "un devis pour Dupont, cent vingt mètres carrés de vitres à deux euros cinquante")
    [card] = out["cards"]
    assert card["draft"]
    page = c.get(f"/crm/quotes/{card['id']}").json()
    assert page["total_ht_cents"] == 120 * 250
