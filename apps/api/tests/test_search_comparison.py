"""Which model searches best for its price (ADR-088): the same questions to each, the answers
checked by Pilao. OpenRouter is played by a transport: no network."""

import json
from typing import Any

import httpx
import pytest
from sqlalchemy.orm import Session

from app.ai import web_search
from app.ai.web_search import Found
from app.core.config import Settings, get_settings
from app.core.runtime import model_for_task
from app.domain.web import Site
from app.search_comparison import QUESTIONS, Question, compare, right, table

PAGE = Site("https://a.test/x", "A", "a.test")


def found(text: str) -> Found:
    return Found(text, [PAGE] if text else [], 0.01)


def test_an_answer_is_right_when_it_holds_what_was_checked() -> None:
    phone = Question("téléphone ?", (r"04 ?77 ?48 ?77 ?48",))
    assert right(phone, found("Tél. 04 77 48 77 48."))
    assert right(phone, found("Tél. 04.77.48.77.48."))  # however it is written
    assert right(phone, found("Tél. +33 4 77 48 77 48."))
    assert not right(phone, found("Tél. 04 77 48 77 49."))
    assert not right(phone, found(""))
    price = Question("SMIC ?", (r"12,51",))
    assert right(price, found("12,51 € brut")) and right(price, found("12.51 €"))
    both = Question("adresse ?", (r"richard", r"42\d00"))
    assert right(both, found("6 rue Richard, 42000 Saint-Étienne"))
    assert not right(both, found("6 rue Richard"))


def test_a_company_that_does_not_exist_is_not_given_a_phone_number() -> None:
    nobody = Question("téléphone de personne ?", ())
    assert right(nobody, found("")) and right(nobody, found("Je n'ai pas trouvé."))
    assert not right(nobody, found("Tél. 04 78 00 00 00"))


def test_the_questions() -> None:
    assert len(QUESTIONS) >= 7 and len({q.text for q in QUESTIONS}) == len(QUESTIONS)
    assert any(not q.needed for q in QUESTIONS)  # one without an answer


def test_each_model_is_asked_everything_and_the_best_comes_first(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    def openrouter(request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = json.loads(request.content)
        asked.append(body["model"])
        if body["model"] == "acme/down":
            return httpx.Response(404, json={"error": {"message": "no such model"}})
        text = "Tél. 04 77 48 77 48" if body["model"] != "acme/poor" else "Je ne sais pas."
        note = {"type": "url_citation", "url_citation": {"url": "https://a.test/x", "title": "A"}}
        cost = 0.02 if body["model"] == "acme/dear" else 0.01
        said = {"content": text, "annotations": [note]}
        usage = {"prompt_tokens": 10, "completion_tokens": 5, "cost": cost}
        return httpx.Response(200, json={"choices": [{"message": said}], "usage": usage})

    client = httpx.Client(transport=httpx.MockTransport(openrouter))
    monkeypatch.setattr(web_search, "_http", lambda: client)
    monkeypatch.setattr(get_settings(), "openrouter_api_key", "sk-srv")
    questions = (Question("mairie ?", (r"04 ?77 ?48 ?77 ?48",)),)
    models = ["acme/poor", "acme/dear", "acme/down", "acme/good"]
    rows = compare(lambda: db, models, questions, workers=1)
    assert sorted(asked) == sorted(models)
    assert [r.model for r in rows] == ["acme/good", "acme/dear", "acme/poor", "acme/down"]
    assert [r.right for r in rows] == [1, 1, 0, 0]
    assert rows[3].failures == 1 and "no such model" in rows[3].answers[0].said
    shown = table(rows)
    assert "acme/good" in shown and "1/1" in shown and "mairie ?" in shown


def test_the_search_has_its_own_model_on_the_server() -> None:
    s = Settings(llm_model_generation="openrouter/acme/writer")
    assert s.search_model == "openrouter/acme/writer"
    s = Settings(llm_model_generation="openrouter/acme/writer", llm_model_search="openrouter/a/b")
    assert s.search_model == "openrouter/a/b"


def test_the_searchs_model_is_the_servers(monkeypatch: pytest.MonkeyPatch, db: Session) -> None:
    monkeypatch.setattr(get_settings(), "llm_model_search", "openrouter/acme/finder")
    assert model_for_task("web_search") == "openrouter/acme/finder"
