"""The assistant changes the memoir as the person says (ADR-078): one passage, everywhere, back."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.domain.passages import passages
from tests.api.crm_helpers import Factory, crm_company
from tests.api.test_assistant_tender_acts import told
from tests.api.test_assistant_tools import ALL, talk, use
from tests.api.test_memoir import analyzed_bid
from tests.api.test_memoir_comments import EditorModel, editor, number  # noqa: F401
from tests.api.test_memoir_drafting import latest
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


def written(c: TestClient, queue: FakeQueue) -> tuple[str, dict[str, Any]]:
    bid = analyzed_bid(c, queue)
    memoir = c.post(f"/bids/{bid}/memoir").json()
    assert c.post(f"/memoirs/{memoir['id']}/generate").status_code == 202
    queue.drain_memoir()
    return c.get("/bids").json()[0]["title"], latest(c, memoir["id"])


def test_the_words_said_change_one_passage_and_the_answer_comes_back(
    c: TestClient, queue: FakeQueue, editor: EditorModel  # noqa: F811
) -> None:
    what, memoir = written(c, queue)
    conversation = talk(c)
    editor.rewrites("2 heures", "Nous intervenons sous 1 heure.", "Le délai est de 1 heure.")
    order = {"what": what, "change": "mets 1 heure", "passage": "intervenir sous 2 heures"}
    which = use(c, "change_memoir", conversation, **order)  # the two chapters say it
    assert not which["ok"] and "Quel passage" in which["facts"]["a_demander"], which
    assert len(which["facts"]["passages"]) == 2
    going = use(c, "change_memoir", conversation, chapter="Moyens", **order)
    moyens = memoir["sections"][0]["id"]
    assert going["ok"] and going["open"].endswith(f"onglet=memoire&chapitre={moyens}"), going
    assert told(c, conversation) == ([], True)
    queue.drain_changes()
    (entry,), waiting = told(c, conversation)
    assert "Le délai est de 1 heure." in entry["text"] and not waiting
    first, second = latest(c, memoir["id"])["sections"][:2]
    assert "sous 1 heure" in first["content_md"] and "sous 2 heures" in second["content_md"]

    back = use(c, "change_memoir", conversation, what=what, undo=True)
    assert back["ok"] and "annulée" in back["facts"]["fait"], back
    assert (
        latest(c, memoir["id"])["sections"][0]["content_md"] == memoir["sections"][0]["content_md"]
    )
    assert not use(c, "change_memoir", conversation, what=what, undo=True)["ok"]


def test_everywhere_changes_each_chapter_that_says_it(
    c: TestClient, queue: FakeQueue, editor: EditorModel  # noqa: F811
) -> None:
    what, memoir = written(c, queue)
    editor.edit_reply = lambda user: {
        "changes": [{"passage": number(user, "4321"), "action": "remove"}],
        "answer": "La vitrerie est retirée.",
    }
    out = use(
        c,
        "change_memoir",
        what=what,
        change="retire la vitrerie",
        passage="vitrerie",
        everywhere=True,
    )
    assert out["ok"] and len(out["facts"]["chapitres"]) == len(memoir["sections"]), out
    queue.drain_changes()
    texts = [s["content_md"] for s in latest(c, memoir["id"])["sections"]]
    assert not any("vitrerie" in t for t in texts)
    assert all(len(passages(t)) == 4 for t in texts)  # nothing else is gone


def test_everywhere_goes_on_when_a_chapter_is_busy(
    c: TestClient, queue: FakeQueue, editor: EditorModel  # noqa: F811
) -> None:
    what, memoir = written(c, queue)
    order = {"what": what, "change": "retire la vitrerie"}
    assert use(c, "change_memoir", chapter="Moyens", **order)["ok"]
    out = use(c, "change_memoir", passage="vitrerie", everywhere=True, **order)
    titles = [s["title"] for s in memoir["sections"]]
    assert out["ok"] and out["facts"]["chapitres"] == titles[1:], out
    assert titles[0] in out["facts"]["a_savoir"] and "déjà en cours" in out["facts"]["a_savoir"]


def test_what_is_not_clear_is_asked(
    c: TestClient, queue: FakeQueue, editor: EditorModel  # noqa: F811
) -> None:
    analyzed_bid(c, queue)
    what = c.get("/bids").json()[0]["title"]
    early = use(c, "change_memoir", what=what, change="mets 1 heure", chapter="Moyens")
    assert not early["ok"] and "pas encore rédigé" in early["facts"]["a_demander"]


def test_a_chapter_or_a_passage_not_found_is_asked(
    c: TestClient, queue: FakeQueue, editor: EditorModel  # noqa: F811
) -> None:
    what, memoir = written(c, queue)
    asked = use(c, "change_memoir", what=what, chapter="Moyens")
    assert not asked["ok"] and "exactement" in asked["facts"]["a_demander"]
    lost = use(c, "change_memoir", what=what, change="enlève", passage="autolaveuse")
    assert not lost["ok"] and "quel chapitre" in lost["facts"]["a_demander"]
    assert lost["facts"]["chapitres"] == [s["title"] for s in memoir["sections"]]
    whole = use(c, "change_memoir", what=what, change="plus court", chapter="Moyens")
    assert whole["ok"], whole
    again = use(c, "change_memoir", what=what, change="plus court", chapter="Moyens")
    assert not again["ok"] and "déjà en cours" in str(again["facts"]), again
