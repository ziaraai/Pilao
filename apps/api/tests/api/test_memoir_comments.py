"""Comments on the memoir (ADR-078): one passage changed as the company says, taken back."""

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai import llm
from app.core.config import get_settings
from app.db.models import AuditLog, CreditEntry, CreditPrice, MemoirComment, MemoirSection
from app.domain.passages import passages
from app.services.stale_works import sweep_stale_works
from tests.api.helpers import signed_in_client
from tests.api.test_memoir import Factory
from tests.api.test_memoir_drafting import WriterModel, _user, latest
from tests.api.test_missing import drafted_bid, missing
from tests.conftest import FakeQueue, Outbox

MARK = "[À COMPLÉTER : nombre d'agents affectés au site]"
DELAY = "Nous nous engageons à intervenir sous 2 heures."
Reply = dict[str, Any] | Callable[[str], dict[str, Any]]


def number(user: str, words: str) -> int:
    """The number the prompt gives to the passage holding these words."""
    shown = re.findall(r'<passage n="(\d+)">\n(.*?)\n</passage>', user, re.DOTALL)
    return next(int(n) for n, text in shown if words in text)


class EditorModel(WriterModel):
    def __init__(self) -> None:
        super().__init__()
        self.edit_prompts: list[str] = []
        self.down = False
        self.edit_reply: Reply = {"changes": [], "answer": ""}

    def __call__(
        self, model: str, messages: list[dict[str, Any]], max_tokens: int | None = None
    ) -> tuple[str, int, int, float]:
        user = _user(messages)
        if "Ce que l'entreprise demande" not in user:
            return super().__call__(model, messages, max_tokens)
        if self.down:
            raise ConnectionError("provider down")
        self.edit_prompts.append(str(messages[0]["content"]) + "\n" + user)
        out = self.edit_reply(user) if callable(self.edit_reply) else self.edit_reply
        return json.dumps(out, ensure_ascii=False), 300, 40, 0.001

    def rewrites(self, words: str, text: str, answer: str = "C'est corrigé.") -> None:
        self.edit_reply = lambda user: {
            "changes": [{"passage": number(user, words), "action": "replace", "text": text}],
            "answer": answer,
        }


@pytest.fixture
def editor(monkeypatch: pytest.MonkeyPatch) -> EditorModel:
    fake = EditorModel()
    monkeypatch.setattr(get_settings(), "llm_model_extraction", "test/extraction")
    monkeypatch.setattr(get_settings(), "llm_model_generation", "test/generation")
    monkeypatch.setattr(llm, "_call_provider", fake)
    return fake


def ask(
    c: TestClient, section: dict[str, Any], text: str, words: str | None = None
) -> dict[str, Any]:
    """Comment the passage holding ``words`` (none: the whole chapter); the chapter after."""
    body: dict[str, Any] = {"text": text}
    if words is not None:
        found = passages(section["content_md"])
        place = next(i for i, p in enumerate(found) if words in p.text)
        body |= {"passage": found[place].text, "place": place}
    res = c.post(f"/memoir-sections/{section['id']}/comments", json=body)
    assert res.status_code == 202, res.text
    return next(s for s in res.json()["sections"] if s["id"] == section["id"])


def first(c: TestClient, memoir: dict[str, Any]) -> dict[str, Any]:
    return dict(latest(c, memoir["id"])["sections"][0])


def test_a_comment_changes_its_passage_and_nothing_else(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    bid, memoir = drafted_bid(c, queue)
    before = memoir["sections"][0]
    editor.rewrites("COMPLÉTER", "12 agents affectés au site.", "J'ai écrit vos 12 agents.")
    working = ask(c, before, "Nous avons 12 agents sur ce site", "COMPLÉTER")
    assert [k["status"] for k in working["comments"]] == ["working"]
    queue.drain_changes()

    after = first(c, memoir)
    assert after["content_md"] == before["content_md"].replace(MARK, "12 agents affectés au site.")
    assert after["revision"] == before["revision"] + 1
    comment = after["comments"][0]
    assert (comment["status"], comment["outcome"]) == ("done", "changed")
    assert comment["answer"] == "J'ai écrit vos 12 agents."
    assert comment["new_text"] == ["12 agents affectés au site."] and comment["can_undo"]
    # the company said 12: it is not a figure to check, and nothing is missing there any more
    assert not [f for f in after["flags"] if f["type"] == "to_complete" or f.get("term") == "12"]
    assert [f["term"] for f in after["flags"] if f["type"] == "number"] == [
        "4321"
    ]  # still to check
    assert all(s["id"] != after["id"] for i in missing(c, bid)["items"] for s in i["sections"])
    history = c.get(f"/memoir-sections/{after['id']}/revisions").json()
    assert history[0]["instruction"] == "Commentaire : Nous avons 12 agents sur ce site"
    assert "Ne change que le passage 5" in editor.edit_prompts[0]
    assert db.scalar(select(AuditLog).where(AuditLog.action == "comment")) is not None


def test_only_the_touched_passage_may_change(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    before = memoir["sections"][0]
    editor.rewrites("4321", "Nous entretenons 5000 m² de vitrerie.")  # not the one touched
    ask(c, before, "Sous 1 heure", "sous 2 heures")
    queue.drain_changes()
    after = first(c, memoir)
    assert after["content_md"] == before["content_md"] and after["revision"] == before["revision"]
    comment = after["comments"][0]
    assert comment["outcome"] == "unchanged" and "Rien n'a été changé" in comment["answer"]


def test_a_comment_on_the_chapter_changes_what_it_speaks_of(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    before = memoir["sections"][0]
    editor.edit_reply = lambda user: {
        "changes": [
            {"passage": 1, "action": "replace", "text": "## Un titre à moi"},
            {"passage": number(user, "4321"), "action": "remove"},
            {
                "passage": number(user, "2 heures"),
                "action": "add_after",
                "text": "Nos 40 véhicules sont électriques.",
            },
        ],
        "answer": "La vitrerie est retirée.",
    }
    ask(c, before, "Pas de vitrerie chez nous ; parlez des véhicules électriques")
    queue.drain_changes()
    after = first(c, memoir)
    title = before["content_md"].split("\n")[0]
    assert after["content_md"].startswith(title)  # the planned title stays
    assert "vitrerie" not in after["content_md"]
    assert f"{DELAY}\n\nNos 40 véhicules sont électriques." in after["content_md"]
    # nobody gave the number 40: it is to check
    assert "40" in [f.get("term") for f in after["flags"] if f["type"] == "number"]
    assert "Change seulement les passages concernés" in editor.edit_prompts[0]


def test_a_change_is_taken_back(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    before = memoir["sections"][0]
    editor.rewrites("2 heures", "Nous intervenons sous 1 heure.")
    ask(c, before, "C'est 1 heure", "2 heures")
    queue.drain_changes()
    comment = first(c, memoir)["comments"][0]
    res = c.post(f"/memoir-comments/{comment['id']}/undo")
    assert res.status_code == 200, res.text
    after = res.json()["sections"][0]
    assert after["content_md"] == before["content_md"] and after["flags"] == before["flags"]
    assert after["comments"][0]["undone"] and not after["comments"][0]["can_undo"]
    assert c.post(f"/memoir-comments/{comment['id']}/undo").status_code == 409


def test_taking_back_keeps_what_changed_since(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    editor.rewrites("2 heures", "Nous intervenons sous 1 heure.")
    ask(c, memoir["sections"][0], "C'est 1 heure", "2 heures")
    queue.drain_changes()
    now = first(c, memoir)
    body = now["content_md"].split("\n", 1)[1].replace("4321", "4000")
    edit = {"body_md": body, "base_revision": now["revision"]}
    assert c.put(f"/memoir-sections/{now['id']}", json=edit).status_code == 200
    undo = f"/memoir-comments/{now['comments'][0]['id']}/undo"
    after = c.post(undo).json()["sections"][0]["content_md"]
    assert DELAY in after and "4000 m²" in after

    editor.rewrites("2 heures", "Nous intervenons sous 3 heures.")
    ask(c, first(c, memoir), "C'est 3 heures", "2 heures")
    queue.drain_changes()
    now = first(c, memoir)
    body = now["content_md"].split("\n", 1)[1].replace("sous 3 heures", "le jour même")
    edit = {"body_md": body, "base_revision": now["revision"]}
    assert c.put(f"/memoir-sections/{now['id']}", json=edit).status_code == 200
    res = c.post(f"/memoir-comments/{now['comments'][1]['id']}/undo")
    assert res.status_code == 409 and "Historique" in res.json()["error"]["message"]


def test_a_text_edited_meanwhile_wins(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    before = memoir["sections"][0]
    editor.rewrites("2 heures", "Nous intervenons sous 1 heure.")
    ask(c, before, "C'est 1 heure", "2 heures")
    edit = {"body_md": "Mon texte à moi.", "base_revision": before["revision"]}
    assert c.put(f"/memoir-sections/{before['id']}", json=edit).status_code == 200
    queue.drain_changes()
    after = first(c, memoir)
    assert after["content_md"].endswith("Mon texte à moi.")
    assert after["comments"][0]["status"] == "error"
    assert "a changé entre-temps" in after["comments"][0]["error"]
    old = {"text": "x", "passage": DELAY, "place": 2}
    res = c.post(f"/memoir-sections/{before['id']}/comments", json=old)
    assert res.status_code == 409 and res.json()["error"]["code"] == "passage_changed"


def test_a_new_draft_of_the_chapter_is_given_the_comments(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    section = memoir["sections"][0]
    editor.rewrites("2 heures", "Nous intervenons sous 1 heure.")
    ask(c, section, "C'est 1 heure", "2 heures")
    queue.drain_changes()
    editor.rewrites("4321", "Nous entretenons 4000 m² de vitrerie.")
    ask(c, first(c, memoir), "4000 m²", "4321")
    queue.drain_changes()
    undone = first(c, memoir)["comments"][1]["id"]
    assert c.post(f"/memoir-comments/{undone}/undo").status_code == 200
    assert c.post(f"/memoir-sections/{section['id']}/regenerate", json={}).status_code == 202
    queue.drain_memoir()
    prompt = editor.chapter_prompts[-1]
    assert f"Sur ce chapitre (« {DELAY} ») : « C'est 1 heure »" in prompt
    assert "4000 m²" not in prompt  # taken back: not said again
    other = memoir["sections"][1]
    assert c.post(f"/memoir-sections/{other['id']}/regenerate", json={}).status_code == 202
    queue.drain_memoir()
    assert "C'est 1 heure" not in editor.chapter_prompts[-1]


def test_refused_while_drafting_twice_or_empty(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    section = memoir["sections"][0]
    url = f"/memoir-sections/{section['id']}/comments"
    assert c.post(url, json={"text": "   "}).status_code == 422
    ask(c, section, "C'est 1 heure", "2 heures")
    res = c.post(url, json={"text": "Encore", "passage": DELAY, "place": 2})
    assert res.status_code == 409 and res.json()["error"]["code"] == "passage_busy"
    ask(c, section, "Autre chose", "4321")  # another passage: at the same time
    db.execute(
        update(MemoirSection).where(MemoirSection.id == section["id"]).values(status="pending")
    )
    db.commit()
    res = c.post(url, json={"text": "Encore"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "section_busy"


def _charges(db: Session) -> list[tuple[str, int]]:
    db.expire_all()
    rows = (
        select(CreditEntry).where(CreditEntry.action == "passage_change").order_by(CreditEntry.at)
    )
    return [(e.kind, e.monthly + e.extra) for e in db.scalars(rows)]


def test_a_failure_leaves_the_text_and_gives_the_credits_back(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    db.add(CreditPrice(action="passage_change", credits=1))
    db.commit()
    before = memoir["sections"][0]
    editor.down = True
    ask(c, before, "C'est 1 heure", "2 heures")
    queue.drain_changes()
    after = first(c, memoir)
    assert after["content_md"] == before["content_md"]
    assert "Service d'IA indisponible" in after["comments"][0]["error"]
    assert _charges(db) == [("charge", -1), ("refund", 1)]

    ask(c, after, "C'est 1 heure", "2 heures")
    queue.pending_changes.clear()  # the worker died with it
    old = datetime.now(UTC) - timedelta(hours=1)
    db.execute(
        update(MemoirComment).where(MemoirComment.status == "working").values(updated_at=old)
    )
    db.commit()
    assert sweep_stale_works(db, queue) == 1
    assert first(c, memoir)["comments"][1]["status"] == "error"
    assert _charges(db)[2:] == [("charge", -1), ("refund", 1)]

    queue.down = True
    failed = ask(c, after, "C'est 1 heure", "2 heures")
    assert "File d'attente indisponible" in failed["comments"][2]["error"]


def test_another_company_never_reaches_it(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    section = memoir["sections"][0]
    editor.rewrites("2 heures", "Nous intervenons sous 1 heure.")
    ask(c, section, "C'est 1 heure", "2 heures")
    queue.drain_changes()
    comment = first(c, memoir)["comments"][0]["id"]
    other = signed_in_client(make_client, outbox, 2)
    assert other.post(f"/memoir-comments/{comment}/undo").status_code == 404
    url = f"/memoir-sections/{section['id']}/comments"
    assert other.post(url, json={"text": "x"}).status_code == 404
