# ruff: noqa: F811 - the fixtures of the written assistant, imported
"""The live conversation (ADR-073): the page opens it, ElevenLabs asks, Pilao answers with the
rights the account has at that instant."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from sqlalchemy import Connection, select, update
from sqlalchemy.orm import Session

from app.ai import llm, realtime, rooms
from app.core.config import get_settings
from app.db.models import (
    AiCall,
    AssistantCall,
    AssistantConversation,
    AssistantEntry,
    Organization,
    Quote,
    User,
    UserSession,
)
from app.domain.live import TONGUES, trial_words
from app.routers.voice import get_sessions
from app.services.assistant import live
from app.services.stale_works import sweep_stale_works
from tests.ai.test_realtime import ANSWERS, labs, prepared, switched_on  # noqa: F401 - the fixture
from tests.ai.test_rooms import PLACE, installed, redis  # noqa: F401 - the fixture
from tests.api.crm_helpers import Factory, crm_company, new_client
from tests.api.test_assistant_drafts import quotes
from tests.api.test_assistant_talk import Model, c, model  # noqa: F401 - the fixtures
from tests.api.test_assistant_tools import ALL
from tests.api.test_crm_quotes import lump, new_quote
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox, _new_session
from tests.fake_elevenlabs import ElevenLabs

TOOLS = ElevenLabs().tools


@pytest.fixture
def on(db: Session, labs: ElevenLabs) -> ElevenLabs:
    switched_on(db, prepared())
    return labs


class Ears:
    """ElevenLabs' server: it asks what it heard, with the key and the number of the talk."""

    def __init__(self, http: TestClient) -> None:
        self.http, self.key, self.tools = http, ANSWERS, TOOLS
        self.said: list[dict[str, str]] = [{"role": "system", "content": "…"}]

    def ask(self, number: str, *said: str) -> tuple[str, str | None, str]:
        """What it is told to say, the tool it is told to use, and the raw stream."""
        self.said += [{"role": "user", "content": text} for text in said]
        res = self.http.post(
            "/voice/chat/completions",
            headers={"authorization": f"Bearer {self.key}", "x-pilao-conversation": number},
            json={"model": "pilao", "stream": True, "messages": self.said, "tools": self.tools},
        )
        assert res.status_code == 200, res.text
        text, tool, ends = "", None, []
        for line in res.text.splitlines():
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            [choice] = json.loads(line[6:])["choices"]
            text += choice["delta"].get("content") or ""
            for call in choice["delta"].get("tool_calls") or []:
                tool = call["function"]["name"]
                assert json.loads(call["function"]["arguments"]) == {"reason": "ok"}
            ends.append(choice["finish_reason"])
        assert res.text.endswith("data: [DONE]\n\n")
        assert ends[-1] == ("tool_calls" if tool else "stop") and set(ends[:-1]) <= {None}
        return text, tool, res.text

    def spoke(self, text: str) -> None:
        self.said.append({"role": "assistant", "content": text})


@pytest.fixture
def ears(c: TestClient, make_client: Factory, conn: Connection) -> Ears:
    """Its own client: no cookie of the person."""
    outside = make_client()
    outside.app.dependency_overrides[get_sessions] = lambda: lambda: _new_session(conn)  # type: ignore[attr-defined]
    return Ears(outside)


def opened(c: TestClient, **body: object) -> Any:
    res = c.post("/assistant/live", json=body)
    assert res.status_code == 201, res.text
    return res.json()


def state(c: TestClient, call: Any) -> Any:
    return c.get(f"/assistant/live/{call['id']}").json()


def call_of(db: Session, call: Any) -> AssistantCall:
    db.expire_all()
    return db.get_one(AssistantCall, call["id"])


# ---------- opening ------------------------------------------------------------------------------


def test_it_is_offered_only_when_switched_on(c: TestClient, db: Session, labs: ElevenLabs) -> None:
    assert c.get("/assistant/voice").json() == {"available": False, "live": False, "livekit": False}
    res = c.post("/assistant/live", json={})
    assert (res.status_code, res.json()["error"]["code"]) == (503, "live_unavailable")
    assert labs.asked == []
    switched_on(db, prepared())
    assert c.get("/assistant/voice").json() == {"available": False, "live": True, "livekit": False}


def test_the_page_gets_a_ticket_and_nothing_else(
    c: TestClient, on: ElevenLabs, db: Session
) -> None:
    call = opened(c, page="/crm")
    number = on.numbers[-1]
    assert (call["transport"], call["ticket"]) == ("webrtc", f"tok_{number}")
    kept = call_of(db, call)
    assert (kept.number, kept.page, str(kept.conversation_id)) == (
        number,
        "/crm",
        call["conversation_id"],
    )
    assert db.get_one(AssistantConversation, kept.conversation_id).channel == "voice"
    assert state(c, call) == {
        "turn": 0,
        "entries": [],
        "answer": None,
        "pending": False,
        "problem": None,
        "ended": False,
    }


def test_a_new_one_closes_the_one_before(c: TestClient, on: ElevenLabs, db: Session) -> None:
    first = opened(c)
    second = opened(c, conversation_id=first["conversation_id"])  # the talk goes on
    assert second["conversation_id"] == first["conversation_id"]
    assert (state(c, first)["ended"], state(c, second)["ended"]) == (True, False)
    third = opened(c, conversation_id="00000000-0000-4000-8000-000000000000")  # erased since
    assert third["conversation_id"] != first["conversation_id"]


def test_it_cannot_open_without_the_provider_nor_the_budget(
    c: TestClient, on: ElevenLabs, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    on.down = True
    assert c.post("/assistant/live", json={}).status_code == 503
    [refused] = db.scalars(select(AiCall).where(AiCall.task == realtime.TASK)).all()
    assert (refused.success, float(refused.cost_eur)) == (False, 0)  # shown to the operator
    assert "Try again later" in (refused.error or "")
    on.down = False

    def spent(*_: object) -> None:
        raise llm.LlmBudgetExceeded("Le budget d'IA du mois est atteint.")

    monkeypatch.setattr(llm, "ensure_budget", spent)
    res = c.post("/assistant/live", json={})
    assert res.json()["error"]["message"] == "Le budget d'IA du mois est atteint."
    assert db.scalars(select(AssistantCall)).all() == []


def test_the_page_asks_for_the_other_way_in_and_says_why(
    c: TestClient, on: ElevenLabs, db: Session
) -> None:
    """A network that blocks the sound of the first one (WebRTC): the page tries a plain line."""
    first = opened(c)
    why = {"problem": "webrtc : could not establish  pc connection"}
    assert c.post(f"/assistant/live/{first['id']}/end", json=why).status_code == 204
    [failed] = db.scalars(select(AiCall).where(AiCall.task == realtime.TASK)).all()
    assert (failed.success, failed.error) == (False, "webrtc : could not establish pc connection")
    assert float(failed.cost_eur) == 0
    second = opened(c, conversation_id=first["conversation_id"], transport="websocket")
    assert second["transport"] == "websocket" and second["ticket"].startswith("ws")
    too_long = {"problem": "x" * 301}
    assert c.post(f"/assistant/live/{second['id']}/end", json=too_long).status_code == 422
    assert c.post(f"/assistant/live/{second['id']}/end").status_code == 204
    db.expire_all()
    assert sum(a.success for a in db.scalars(select(AiCall))) == 1


# ---------- by LiveKit, the second choice (ADR-094) ------------------------------------------------


def test_by_livekit_the_page_gets_a_room_and_pilao_answers_there(
    c: TestClient, on: ElevenLabs, ears: Ears, model: Model, db: Session, redis: FakeRedis
) -> None:
    installed(db)
    rooms.beat(PLACE)
    assert c.get("/assistant/voice").json()["livekit"] is True  # what the screen says of the sound
    call = opened(c, page="/crm")
    assert (call["transport"], call["address"]) == ("room", PLACE.url)
    number = call_of(db, call).number
    assert rooms.ours(number) and on.numbers == []  # ElevenLabs' agent was not asked
    model.steps = [{"answer": "Vous avez 3 clients."}]
    said, _, _ = ears.ask(number, "Combien de clients avons-nous ?")
    assert said == "Vous avez 3 clients." and state(c, call)["turn"] == 1
    assert c.post(f"/assistant/live/{call['id']}/end").status_code == 204
    [paid] = db.scalars(select(AiCall).where(AiCall.task == realtime.TASK)).all()
    assert (paid.model, paid.success) == ("livekit/room", True)


def test_without_its_service_or_after_a_failure_it_is_elevenlabs(
    c: TestClient, on: ElevenLabs, db: Session, redis: FakeRedis
) -> None:
    installed(db)
    call = opened(c)  # nobody would come into the room
    assert (call["transport"], call["address"]) == ("webrtc", "")
    rooms.beat(PLACE)
    first = opened(c)
    assert first["transport"] == "room"
    why = {"problem": "room : rien après 8 secondes"}
    assert c.post(f"/assistant/live/{first['id']}/end", json=why).status_code == 204
    second = opened(c, conversation_id=first["conversation_id"], transport="elevenlabs")
    assert (second["transport"], second["conversation_id"]) == ("webrtc", first["conversation_id"])
    failed = db.scalar(select(AiCall).where(AiCall.success.is_(False)))
    assert failed is not None
    assert (failed.model, failed.error, float(failed.cost_eur)) == (rooms.MODEL, why["problem"], 0)


def test_livekit_cut_in_the_middle_is_paid_and_told(
    c: TestClient, on: ElevenLabs, ears: Ears, model: Model, db: Session, redis: FakeRedis
) -> None:
    installed(db)
    rooms.beat(PLACE)
    call = opened(c)
    model.steps = [{"answer": "Oui."}]
    ears.ask(call_of(db, call).number, "On en est où ?")
    long_ago = datetime.now(UTC) - timedelta(minutes=4)
    db.execute(update(AssistantCall).values(created_at=long_ago))
    db.commit()
    rooms.note(call_of(db, call).number, "ElevenLabs n'a plus de crédits pour la voix.")
    c.post(f"/assistant/live/{call['id']}/end", json={"problem": "room : coupé"})
    [cut] = db.scalars(select(AiCall).where(AiCall.model == rooms.MODEL)).all()
    assert (cut.success, cut.error) == (
        False,
        "room : coupé. ElevenLabs n'a plus de crédits pour la voix.",
    )
    assert 0.10 < float(cut.cost_eur) < 0.11  # 4 minutes at 0.03 $


def test_livekit_alone_is_not_enough(
    c: TestClient, labs: ElevenLabs, db: Session, redis: FakeRedis
) -> None:
    """ElevenLabs, set up and switched on, is what it falls back on."""
    installed(db)
    rooms.beat(PLACE)
    assert c.post("/assistant/live", json={}).status_code == 503


# ---------- the questions ------------------------------------------------------------------------


def test_a_question_is_answered_aloud_and_written_down(
    c: TestClient, on: ElevenLabs, ears: Ears, model: Model, db: Session
) -> None:
    quote = new_quote(c, new_client(c, "Dupont SA"), lump(93_600), title="Vitres")
    call = opened(c)
    model.steps = [
        {"tool": "find", "args": {"what": "Dupont", "kind": "quote"}},
        {"answer": "Voici le devis de Dupont SA, 936,00 € HT."},
    ]
    said, tool, raw = ears.ask(on.numbers[-1], "Ouvre le devis Dupont.")
    assert said.startswith("Je regarde. Voici le devis de Dupont SA, ") and tool is None
    assert "936" in said and "€" not in said and "HT" not in said  # as one says it
    assert raw.index("Je regarde") < raw.index("Voici")
    shown = state(c, call)
    assert [(e["kind"], e["text"]) for e in shown["entries"]] == [
        ("user", "Ouvre le devis Dupont."),
        ("assistant", "Voici le devis de Dupont SA, 936,00 € HT."),
    ]
    assert shown["answer"] == {
        "id": shown["entries"][1]["id"],
        "open": f"/crm/devis/{quote['id']}",
        "changed": False,  # looked at, not written
    }
    assert (shown["turn"], shown["problem"]) == (1, None)
    assert shown["entries"][1]["cards"][0]["title"] == "Vitres"


def test_it_answers_in_the_language_the_operator_chose(
    c: TestClient, labs: ElevenLabs, ears: Ears, model: Model, db: Session
) -> None:
    labs.shared[0]["language"] = "ar"
    switched_on(db, prepared(realtime.Choice(language="ar")))
    new_quote(c, new_client(c, "Dupont SA"), lump(93_600), title="Vitres")
    opened(c)
    answer = "هاو الدوفي تاع Dupont SA، 936,00 € HT."
    model.steps = [
        {"tool": "find", "args": {"what": "Dupont", "kind": "quote"}},
        {"answer": answer},
    ]
    said, _, _ = ears.ask(labs.numbers[-1], "حل الدوفي تاع Dupont")
    assert said == TONGUES["ar"].looking + answer  # the voice reads the figures itself
    assert "Tu parles arabe" in str(model.given[0][0]["content"])
    model.steps = [{"answer": "Oui."}]
    c.post("/assistant/messages", json={"text": "bonjour"})  # in writing: French, as the screens
    assert "Tu parles français" in str(model.given[-1][0]["content"])


def test_the_open_screen_is_the_one_of_now(
    c: TestClient, on: ElevenLabs, ears: Ears, model: Model
) -> None:
    quote = new_quote(c, new_client(c, "Dupont SA"), lump(93_600), title="Vitres")
    call = opened(c, page="/crm")
    page = {"page": f"/crm/devis/{quote['id']}"}
    assert c.put(f"/assistant/live/{call['id']}/page", json=page).status_code == 204
    model.steps = [{"answer": "Oui."}]
    ears.ask(on.numbers[-1], "Ce devis est parti ?")
    assert "Vitres (" in model.last


def test_a_sentence_completed_is_one_question(
    c: TestClient, on: ElevenLabs, ears: Ears, model: Model, db: Session
) -> None:
    """« Fais un devis… » (a breath) « … pour Dupont »: nothing was spoken in between."""
    call = opened(c)
    model.steps = [{"answer": "Pour quel client ?"}]
    ears.ask(on.numbers[-1], "Fais un devis")
    model.steps = [{"answer": "Quel est le prix ?"}]
    said, _, _ = ears.ask(on.numbers[-1], "pour Dupont")
    assert said == "Quel est le prix ?"
    question = model.last[model.last.rindex("<question>") :]
    assert "pour Dupont" in question and "Fais un devis" not in question  # answered already
    assert "La personne : Fais un devis" in model.last
    texts = [e["text"] for e in state(c, call)["entries"]]
    assert texts == ["Fais un devis", "Pour quel client ?", "pour Dupont", "Quel est le prix ?"]


def test_the_same_question_asked_twice_is_answered_once(
    c: TestClient, on: ElevenLabs, ears: Ears, model: Model, db: Session
) -> None:
    """Their side may call again for the same words (a retry): never a second draft."""
    new_client(c, "Dupont SA")
    call = opened(c)
    line = {"service": "Lavage des vitres", "unit": "forfait", "price_euros": 250}
    model.steps = [
        {"tool": "draft_quote", "args": {"client": "Dupont", "lines": [line]}},
        {"answer": "Le brouillon est prêt."},
    ]
    first, _, _ = ears.ask(
        on.numbers[-1], "Un devis pour Dupont, lavage des vitres, 250 euros le forfait"
    )
    again, _, _ = ears.ask(on.numbers[-1])
    assert first == "Je regarde. Le brouillon est prêt." and again == "Le brouillon est prêt."
    assert len(quotes(c)) == 1 and db.scalar(select(Quote.stage)) == "draft"
    assert state(c, call)["answer"]["changed"]  # the page beside reads itself again


def test_a_failure_is_said_and_shown_then_tried_again(
    c: TestClient, on: ElevenLabs, ears: Ears, model: Model
) -> None:
    call = opened(c)
    model.steps = [llm.LlmError("panne")]
    said, _, _ = ears.ask(on.numbers[-1], "Bonjour, où en est-on ?")
    assert "ne répond pas" in said or "indisponible" in said
    shown = state(c, call)
    assert shown["problem"] and shown["answer"] is None and shown["turn"] == 1
    model.steps = [{"answer": "Bonjour."}]
    said, _, _ = ears.ask(on.numbers[-1])
    shown = state(c, call)
    assert said == "Bonjour." and shown["problem"] is None
    assert [e["kind"] for e in shown["entries"]] == ["user", "assistant"]


def test_silence_and_goodbye(
    c: TestClient, on: ElevenLabs, ears: Ears, model: Model, db: Session
) -> None:
    call = opened(c)
    assert ears.ask(on.numbers[-1], "...")[:2] == ("", "skip_turn")
    assert ears.ask(on.numbers[-1], "Merci, au revoir.")[:2] == ("", "end_call")
    ears.tools = []
    assert ears.ask(on.numbers[-1])[:2] == ("", None)
    assert model.given == [] and state(c, call)["entries"] == []


# ---------- whose conversation it is ----------------------------------------------------------------


def test_only_elevenlabs_may_ask(
    c: TestClient, on: ElevenLabs, ears: Ears, model: Model, make_client: Factory
) -> None:
    opened(c)
    ask = {"messages": [{"role": "user", "content": "Bonjour"}]}
    for headers in ({}, {"authorization": "Bearer faux"}, {"authorization": f"Basic {ANSWERS}"}):
        headers = {**headers, "x-pilao-conversation": on.numbers[-1]}
        res = c.post("/voice/chat/completions", json=ask, headers=headers)
        assert res.status_code == 401, headers
    assert model.given == []


def test_the_trial_is_answered_without_an_account(on: ElevenLabs, ears: Ears) -> None:
    words = trial_words(ANSWERS, "conv_essai")
    assert ears.ask("conv_essai", words)[:2] == (TONGUES["fr"].trial, None)
    ears.said.pop()
    said, tool, _ = ears.ask("conv_autre", words)  # those words are for one conversation
    assert (said, tool) == (live.OVER, "end_call")


@pytest.mark.parametrize("why", ["ended", "signed out", "expired", "suspended", "module", "off"])
def test_nothing_is_answered_any_more(
    why: str,
    c: TestClient,
    on: ElevenLabs,
    ears: Ears,
    model: Model,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call = opened(c)
    now = datetime.now(UTC)
    if why == "ended":
        assert c.post(f"/assistant/live/{call['id']}/end").status_code == 204
    elif why == "signed out":
        assert c.post("/auth/logout").status_code in (200, 204)
    elif why == "expired":
        db.execute(update(UserSession).values(expires_at=now))
    elif why == "suspended":
        db.execute(update(Organization).values(suspended_at=now))
    elif why == "module":
        db.execute(update(Organization).values(modules=["crm"]))
    else:
        monkeypatch.setattr(realtime, "available", lambda: False)
    db.commit()
    said, tool, _ = ears.ask(on.numbers[-1], "Ouvre le devis Dupont")
    assert (said, tool) == (live.OVER, "end_call")
    assert model.given == [] and db.scalars(select(AssistantEntry)).all() == []
    assert call_of(db, call).ended_at is not None


def test_the_right_to_the_prices_is_read_at_each_question(
    c: TestClient, on: ElevenLabs, ears: Ears, model: Model, db: Session
) -> None:
    opened(c)
    model.steps = [{"answer": "Oui."}]
    ears.ask(on.numbers[-1], "Tu vois les devis ?")
    assert "\n- draft_quote : " in model.last
    ears.spoke("Oui.")
    db.execute(update(User).values(role="org_member", sees_prices=False))
    db.commit()
    model.steps = [{"answer": "Non."}]
    ears.ask(on.numbers[-1], "Et maintenant ?")
    assert "\n- draft_quote : " not in model.last


def test_a_conversation_is_one_person_s(
    c: TestClient, on: ElevenLabs, make_client: Factory, outbox: Outbox, db: Session
) -> None:
    call = opened(c)
    colleague = colleague_of(c, make_client, outbox)
    stranger = crm_company(make_client, outbox, db, n=2, modules=ALL)
    for other in (colleague, stranger):
        for ask in (
            other.get(f"/assistant/live/{call['id']}"),
            other.put(f"/assistant/live/{call['id']}/page", json={"page": "/crm"}),
            other.post(f"/assistant/live/{call['id']}/end"),
        ):
            assert ask.status_code == 404
    assert state(c, call)["ended"] is False


# ---------- the end, and its cost -------------------------------------------------------------------


def costs(db: Session) -> list[AiCall]:
    query = select(AiCall).where(AiCall.task == realtime.TASK).order_by(AiCall.created_at)
    return list(db.scalars(query))


def test_its_minutes_are_counted_once(
    c: TestClient, on: ElevenLabs, ears: Ears, model: Model, db: Session
) -> None:
    call = opened(c)
    model.steps = [{"answer": "Bonjour."}]
    ears.ask(on.numbers[-1], "Bonjour, un secret")
    began = datetime.now(UTC) - timedelta(minutes=3)
    db.execute(update(AssistantCall).values(created_at=began))
    db.commit()
    for _ in range(2):
        assert c.post(f"/assistant/live/{call['id']}/end").status_code == 204
    [cost] = costs(db)
    each = get_settings().live_usd_per_minute * get_settings().usd_eur_rate
    assert float(cost.cost_eur) == pytest.approx(3 * each, rel=0.02)
    assert (cost.model, cost.error) == (realtime.MODEL, None)
    assert 175_000 < cost.latency_ms < 185_000
    assert call_of(db, call).heard is None  # the words are in the journal, not here


def test_a_page_that_is_gone_is_closed(
    c: TestClient, on: ElevenLabs, db: Session, queue: FakeQueue
) -> None:
    call = opened(c)
    assert sweep_stale_works(db, queue) == 0
    now = datetime.now(UTC)
    db.execute(
        update(AssistantCall).values(
            created_at=now - timedelta(minutes=9), last_at=now - timedelta(minutes=7)
        )
    )
    db.commit()
    assert sweep_stale_works(db, queue) == 1
    assert call_of(db, call).ended_at is not None
    [cost] = costs(db)
    assert 130_000 < cost.latency_ms < 150_000  # to its last question, not to the sweep


def test_a_long_answer_keeps_the_line_alive(
    c: TestClient,
    on: ElevenLabs,
    ears: Ears,
    model: Model,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    from app.routers import voice

    monkeypatch.setattr(voice, "PULSE", 0.05)
    monkeypatch.setattr(voice, "PATIENCE", 0.1)
    opened(c)
    real: Callable[..., Any] = llm._call_provider

    def slow(*args: Any, **kwargs: Any) -> Any:
        time.sleep(0.4)
        return real(*args, **kwargs)

    monkeypatch.setattr(llm, "_call_provider", slow)
    model.steps = [{"answer": "Bonjour."}]
    said, _, raw = ears.ask(on.numbers[-1], "Bonjour ?")
    assert said == "Je regarde. Bonjour." and raw.count(": \n\n") >= 3
