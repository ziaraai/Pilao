"""The assistant beside the memoir (ADR-106): it knows the open chapter and the passage touched,
« raccourcis-le » needs no title; a file given with the question goes into the chapter."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.core.config import get_settings
from app.db.models import AssistantEntry, MemoirComment
from tests.api.crm_helpers import Factory, crm_company
from tests.api.helpers import signed_in_client
from tests.api.test_assistant_joined import give, ref
from tests.api.test_assistant_tools import ALL, use
from tests.api.test_memoir import analyzed_bid
from tests.api.test_memoir_comments import DELAY, EditorModel, number
from tests.api.test_memoir_drafting import latest
from tests.conftest import FakeQueue, Outbox
from tests.documents_helpers import make_pdf

SHEET = make_pdf([["Autolaveuse BR 40/10", "Rendement : 1650 m2 par heure"]])


class Beside(EditorModel):
    """The assistant answers what the test says; the memoir is changed as ``edit_reply`` says."""

    def __init__(self) -> None:
        super().__init__()
        self.steps: list[object] = []
        self.asked: list[str] = []

    def __call__(self, model: str, messages: list[dict[str, Any]], *a: Any, **k: Any) -> Any:
        user = str(messages[-1]["content"])
        if "<question>" not in user and "<donnees outil=" not in user:
            return super().__call__(model, messages)
        self.asked.append("\n".join(str(m["content"]) for m in messages))
        return json.dumps(self.steps.pop(0), ensure_ascii=False), 100, 20, 0.001


@pytest.fixture
def beside(monkeypatch: pytest.MonkeyPatch) -> Beside:
    fake = Beside()
    monkeypatch.setattr(get_settings(), "llm_model_extraction", "test/extraction")
    monkeypatch.setattr(get_settings(), "llm_model_generation", "test/generation")
    monkeypatch.setattr(llm, "_call_provider", fake)
    return fake


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


def written(c: TestClient, queue: FakeQueue) -> tuple[str, dict[str, Any]]:
    bid = analyzed_bid(c, queue)
    memoir = c.post(f"/bids/{bid}/memoir").json()
    assert c.post(f"/memoirs/{memoir['id']}/generate").status_code == 202
    queue.drain_memoir()
    return bid, latest(c, memoir["id"])


def screen(bid: str, chapter: dict[str, Any]) -> str:
    return f"/dossiers/{bid}?onglet=memoire&chapitre={chapter['id']}"


def say(c: TestClient, text: str, **more: object) -> Any:
    res = c.post("/assistant/messages", json={"text": text, **more})
    assert res.status_code == 200, res.text
    return res.json()


def change(what: str, words: str, **more: object) -> dict[str, object]:
    args = {"what": f"r-{what.replace('-', '')[:8]}", "change": words, **more}
    return {"tool": "change_memoir", "args": args, "last": True}


def test_the_open_chapter_needs_no_name(
    c: TestClient, queue: FakeQueue, beside: Beside, db: Session
) -> None:
    bid, memoir = written(c, queue)
    second = memoir["sections"][1]
    beside.steps = [change(bid, "raccourcis")]
    out = say(c, "raccourcis ce chapitre", page=screen(bid, second))
    assert "Chapitre ouvert à l'écran : « 2. Méthodologie »" in beside.asked[0]
    assert "Nous entretenons 4321 m²" in beside.asked[0]  # its text, as it is now
    assert out["open"] == screen(bid, second) and out["pending"]
    comment = db.scalars(select(MemoirComment)).one()
    assert (str(comment.section_id), comment.passage) == (second["id"], None)


def test_the_passage_touched_is_the_one_changed(
    c: TestClient, queue: FakeQueue, beside: Beside, db: Session
) -> None:
    bid, memoir = written(c, queue)
    first = memoir["sections"][0]
    beside.steps = [change(bid, "mets 1 heure")]
    out = say(c, "mets 1 heure", page=screen(bid, first), about=DELAY)
    assert f"Ce que la personne montre : « {DELAY} »" in beside.asked[0]
    comment = db.scalars(select(MemoirComment)).one()
    assert (str(comment.section_id), comment.passage) == (first["id"], DELAY)
    beside.rewrites("2 heures", "Nous intervenons sous 1 heure.")
    queue.drain_changes()
    # the next question, about nothing in particular: what was shown is still known
    beside.steps = [{"answer": "Oui, c'est écrit."}]
    talk = out["conversation_id"]
    say(c, "c'est fait ?", page=screen(bid, first), conversation_id=talk)
    assert f"La personne (à propos de « {DELAY} ») : mets 1 heure" in beside.asked[-1]
    assert "Ce que la personne montre" not in beside.asked[-1].split("Aujourd'hui :")[-1]


def test_a_named_chapter_is_the_whole_chapter(
    c: TestClient, queue: FakeQueue, beside: Beside, db: Session
) -> None:
    bid, memoir = written(c, queue)
    beside.steps = [change(bid, "raccourcis", chapter="Méthodologie")]
    page = screen(bid, memoir["sections"][0])
    say(c, "raccourcis tout le chapitre méthodologie", page=page, about=DELAY)
    comment = db.scalars(select(MemoirComment)).one()
    assert (comment.chapter, comment.passage) == ("2. Méthodologie", None)


def test_words_said_in_two_chapters_are_those_of_the_open_one(
    c: TestClient, queue: FakeQueue, beside: Beside, db: Session
) -> None:
    bid, memoir = written(c, queue)
    second = memoir["sections"][1]
    beside.steps = [
        change(bid, "mets 1 heure", passage="intervenir sous 2 heures") | {"last": False},
        {"answer": "C'est en cours. Le chapitre Moyens le dit aussi : je le change ?"},
    ]
    say(c, "mets 1 heure au lieu de 2", page=screen(bid, second))
    comment = db.scalars(select(MemoirComment)).one()
    assert str(comment.section_id) == second["id"] and comment.passage == DELAY
    assert "Aussi écrit dans : « 1. Moyens »" in beside.asked[-1]


def test_a_chapter_of_another_dossier_is_not_the_open_one(
    c: TestClient,
    queue: FakeQueue,
    beside: Beside,
    db: Session,
    make_client: Factory,
    outbox: Outbox,
) -> None:
    bid, memoir = written(c, queue)
    beside.steps = [change(bid, "raccourcis"), {"answer": "Quel chapitre ?"}]
    lost = f"/dossiers/{bid}?onglet=memoire&chapitre={bid}"
    say(c, "raccourcis", page=lost)
    assert "Chapitre ouvert" not in beside.asked[0].split("Aujourd'hui :")[-1]
    other = signed_in_client(make_client, outbox, n=2)
    theirs = analyzed_bid(other, queue)
    beside.steps = [{"answer": "Aucun chapitre ouvert."}]
    res = c.post(
        "/assistant/messages",
        json={"text": "lis", "page": f"/dossiers/{theirs}?chapitre={memoir['sections'][0]['id']}"},
    )
    assert res.status_code == 200 and "4321 m²" not in beside.asked[-1]
    assert not db.scalars(select(MemoirComment)).all()


def test_a_file_given_goes_into_the_open_chapter(
    c: TestClient, queue: FakeQueue, beside: Beside, db: Session
) -> None:
    bid, memoir = written(c, queue)
    first = memoir["sections"][0]
    sheet = give(c, ("fiche-autolaveuse.pdf", SHEET))
    beside.steps = [change(bid, "ajoute cette machine", file=ref(sheet))]
    out = say(c, "ajoute cette machine", page=screen(bid, first), files=[sheet])
    assert "ranger" not in out["text"], out  # the file has served: nothing more to say of it
    beside.edit_reply = lambda user: {
        "changes": [
            {
                "passage": number(user, "4321"),
                "action": "add_after",
                "text": "Notre autolaveuse BR 40/10 traite 1650 m² par heure.",
            }
        ],
        "answer": "La machine est ajoutée.",
    }
    queue.drain_changes()
    asked = beside.edit_prompts[-1]
    assert "Rendement : 1650 m2 par heure" in asked and "fiche-autolaveuse.pdf" in asked
    after = latest(c, memoir["id"])["sections"][0]
    assert "1650 m²" in after["content_md"]
    assert "1650" not in [f.get("term") for f in after["flags"]]  # the company gave it
    comment = after["comments"][0]
    assert comment["old_text"][0] in after["content_md"]
    # a new draft of the chapter still knows what the file said
    assert c.post(f"/memoir-sections/{first['id']}/regenerate", json={}).status_code == 202
    queue.drain_memoir()
    assert "Rendement : 1650 m2 par heure" in beside.chapter_prompts[-1]


def test_a_file_not_given_or_not_readable_is_said(
    c: TestClient, queue: FakeQueue, beside: Beside, db: Session
) -> None:
    bid, memoir = written(c, queue)
    page = screen(bid, memoir["sections"][0])
    step = change(bid, "ajoute-la", file="la fiche")
    beside.steps = [step, {"answer": "Joignez la fiche."}]
    say(c, "ajoute la fiche", page=page)
    assert "Joignez le fichier" in beside.asked[-1]
    blank = give(c, ("vide.pdf", make_pdf([[""]])))
    beside.steps = [change(bid, "ajoute-la", file=ref(blank)), {"answer": "Rien de lisible."}]
    say(c, "ajoute-la", page=page, files=[blank])
    assert "Rien de lisible" in beside.asked[-1]
    assert not db.scalars(select(MemoirComment)).all()


def test_read_right_and_kept_are_said_to_the_assistant_too(
    c: TestClient, queue: FakeQueue, beside: Beside
) -> None:
    bid, memoir = written(c, queue)
    what = f"r-{bid.replace('-', '')[:8]}"
    read = use(c, "memoir_plan", what=what, step="read", chapter="Moyens")
    assert read["ok"], read
    assert latest(c, memoir["id"])["sections"][0]["read"] is True
    right = use(c, "memoir_plan", what=what, step="right", chapter="Moyens", right=["4321"])
    assert right["ok"], right
    assert not [f for f in latest(c, memoir["id"])["sections"][0]["flags"] if f["type"] == "number"]
    lost = use(c, "memoir_plan", what=what, step="right", chapter="Moyens", right=["777"])
    assert not lost["ok"] and "4321" not in str(lost["facts"])
    assert not use(c, "memoir_plan", what=what, step="keep", chapter="Moyens")["ok"]
    beside.rewrites("2 heures", "Sous 1 heure.")
    use(c, "change_memoir", what=what, change="1 heure", passage="2 heures", chapter="Moyens")
    queue.drain_changes()
    kept = use(c, "memoir_plan", what=what, step="keep", chapter="Moyens")
    assert kept["ok"], kept
    assert latest(c, memoir["id"])["sections"][0]["comments"][0]["kept"] is True


def test_what_is_shown_is_only_for_this_question(
    c: TestClient, queue: FakeQueue, beside: Beside, db: Session
) -> None:
    bid, _ = written(c, queue)
    beside.steps = [{"answer": "C'est une pénalité de retard."}]
    out = say(
        c,
        "explique-moi",
        page=f"/dossiers/{bid}?onglet=analyse",
        about="Pénalités <script> : 100 € par jour",
    )
    asked = beside.asked[-1].split("Aujourd'hui :")[-1]
    assert "Pénalités ‹script> : 100 € par jour" in asked
    entry = db.scalars(select(AssistantEntry).where(AssistantEntry.kind == "user")).one()
    assert entry.facts == {"about": "Pénalités <script> : 100 € par jour"}
    shown = c.get(f"/assistant/conversations/{out['conversation_id']}").json()["entries"][0]
    assert shown["about"] == "Pénalités <script> : 100 € par jour"
