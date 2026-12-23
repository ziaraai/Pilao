"""Two questions of one live conversation at the same instant (ADR-073): the person went on
speaking while Pilao was looking. Real commits on real connections."""

import json
import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from app.ai import llm, realtime
from app.core.config import get_settings
from app.db.models import (
    AssistantCall,
    AssistantConversation,
    AssistantEntry,
    Organization,
    User,
    UserSession,
)
from app.services.assistant import live
from app.services.assistant.asker import Means, Next
from tests.api.test_credits_race import NullQueue

NUMBER = "conv_course"
MEANS: Any = Means(NullQueue(), None, None, None, None)  # type: ignore[arg-type]


@pytest.fixture
def org(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[uuid.UUID]:
    monkeypatch.setattr(realtime, "available", lambda: True)
    monkeypatch.setattr(get_settings(), "llm_model_generation", "test/assistant")
    with Session(engine) as db:
        siret = f"9{uuid.uuid4().int % 10**13:013d}"
        company = Organization(
            siren=siret[:9], siret=siret, name="Course", modules=["crm", "assistant"]
        )
        db.add(company)
        db.flush()
        user = User(
            org_id=company.id, email=f"course-{uuid.uuid4().hex[:8]}@example.fr", role="org_admin"
        )
        db.add(user)
        db.flush()
        session = UserSession(
            org_id=company.id,
            user_id=user.id,
            token_hash=uuid.uuid4().hex,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
        talk = AssistantConversation(org_id=company.id, user_id=user.id, channel="voice")
        db.add_all([session, talk])
        db.flush()
        db.add(
            AssistantCall(
                org_id=company.id,
                user_id=user.id,
                session_id=session.id,
                conversation_id=talk.id,
                number=NUMBER,
            )
        )
        db.commit()
        made = company.id
    yield made
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM organizations WHERE id = :id"), {"id": made})


def messages(*said: str) -> list[object]:
    return [{"role": "user", "content": text} for text in said]


def sessions(engine: Engine) -> Callable[[], Session]:
    return lambda: Session(engine, expire_on_commit=False)


def silent(_: Next) -> None:
    pass


class Slow:
    """A model that answers when the test says so."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.called, self.go = threading.Event(), threading.Event()

    def __call__(self, _model: str, given: list[dict[str, Any]], *_: Any, **__: Any) -> Any:
        self.asked.append(str(given[1]["content"]))
        if len(self.asked) == 1:
            self.called.set()
            assert self.go.wait(5)
        return json.dumps({"answer": f"Réponse {'ab'[len(self.asked) - 1]}."}), 1, 1, 0.0


def test_the_sentence_completed_takes_over(
    engine: Engine, org: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = Slow()
    monkeypatch.setattr(llm, "_call_provider", model)
    ends: list[object] = []

    def first() -> None:
        try:
            ends.append(
                live.reply(sessions(engine), MEANS, NUMBER, messages("Ouvre le devis"), silent)
            )
        except live.Interrupted as exc:
            ends.append(exc)

    one = threading.Thread(target=first)
    one.start()
    assert model.called.wait(5)
    waiting = threading.Event()

    def told(_: Next) -> None:
        waiting.set()

    second: list[live.Reply] = []
    two = threading.Thread(
        target=lambda: second.append(
            live.reply(
                sessions(engine),
                MEANS,
                NUMBER,
                messages("Ouvre le devis", "de Dupont"),
                told,
            )
        )
    )
    two.start()
    assert waiting.wait(5)  # held by the first
    model.go.set()
    one.join(10)
    two.join(10)
    assert isinstance(ends[0], live.Interrupted)
    assert second == [live.Reply("Réponse b.")]
    assert "Ouvre le devis de Dupont" in model.asked[1]
    with Session(engine) as db:
        query = select(AssistantEntry).where(AssistantEntry.org_id == org)
        kept = [(e.kind, e.text) for e in db.scalars(query.order_by(AssistantEntry.seq))]
    assert kept == [("user", "Ouvre le devis de Dupont"), ("assistant", "Réponse b.")]


def test_nobody_waits_any_more(
    engine: Engine, org: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The line was cut: no tool runs after that, and the next question is not held."""

    def gone(step: Next) -> None:
        if step == "answer":
            raise live.Interrupted

    said = json.dumps({"answer": "Oui."}), 1, 1, 0.0
    monkeypatch.setattr(llm, "_call_provider", lambda *_, **__: said)
    with pytest.raises(live.Interrupted):
        live.reply(sessions(engine), MEANS, NUMBER, messages("Bonjour ?"), gone)
    again = live.reply(sessions(engine), MEANS, NUMBER, messages("Bonjour ?"), silent)
    assert again == live.Reply("Oui.")
    with Session(engine) as db:
        query = select(AssistantEntry.kind).where(AssistantEntry.org_id == org)
        assert db.scalars(query.order_by(AssistantEntry.seq)).all() == ["user", "assistant"]
