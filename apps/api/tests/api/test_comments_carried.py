# ruff: noqa: F811 (the fixtures of the comments are shared)
"""ADR-074: a new analysis takes every comment into account, and says what became of each."""

import json
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.db.models import Requirement
from tests.api.test_analysis import CCTP, SRC_CCTP, SRC_RC, full_answer
from tests.api.test_analysis_comments import (  # noqa: F401
    P1,
    P2,
    Reviewer,
    analysed,
    model,
    say,
    shown,
)
from tests.api.test_bids import deposit, zipped
from tests.api.test_pricing import credits_left
from tests.conftest import FakeQueue
from tests.documents_helpers import make_pdf

Analysed = tuple[TestClient, str]
C1, C2 = {"file": SRC_CCTP, "page": 1}, {"file": SRC_CCTP, "page": 2}


def again(client: TestClient, bid: str, queue: FakeQueue, comment: str | None = None) -> Any:
    res = client.post(f"/bids/{bid}/analysis", json={"comment": comment})
    assert res.status_code == 202, res.text
    queue.drain_analyses()
    body = shown(client, bid)
    assert body["status"] == "ready", body["error"]
    return body


def reviewed(client: TestClient, bid: str, queue: FakeQueue, *said: str) -> dict[str, Any]:
    res = say(client, bid, *said)
    assert res.status_code == 202, res.text
    queue.drain_reviews()
    comment: dict[str, Any] = shown(client, bid)["comments"][-1]
    return comment


def note(client: TestClient, bid: str, point: str, text: str, item: str | None = None) -> None:
    """« Noter »: free, for the next analysis."""
    res = client.post(
        f"/bids/{bid}/analysis/comments",
        json={"point": point, "item": item, "text": text, "later": True},
    )
    assert res.status_code == 202, res.text


def requirement(text: str, source: dict[str, Any], ref: str = "CCTP-1") -> dict[str, Any]:
    return {
        "ref": ref,
        "text": text,
        "category": "schedule",
        "importance": "mandatory",
        "source": source,
    }


def texts(body: dict[str, Any]) -> list[str]:
    return [r["text"] for r in body["requirements"]]


# ---------- what the company corrected stays corrected --------------------------------------


def test_a_requirement_set_aside_does_not_come_back(
    analysed: Analysed, queue: FakeQueue, model: Reviewer, db: Session
) -> None:
    client, bid = analysed
    model.review = {"source": C2, "set_aside": True}
    reviewed(client, bid, queue, "requirements", "pas notre lot", "CCTP-2")
    # the new analysis reads it again, in other words, and numbers it otherwise
    model.extra["requirements"] = [
        requirement("Vitrerie intérieure, une fois par trimestre (trimestrielle)", C2, "CCTP-1"),
        requirement("Nettoyage quotidien des bureaux avant 8h", C1, "CCTP-2"),
    ]
    body = again(client, bid, queue)
    assert texts(body) == ["Nettoyage quotidien des bureaux avant 8h"]
    [comment] = body["comments"]
    assert (comment["follow_up"], comment["set_aside"], comment["undoable"]) == (
        "carried",
        True,
        True,
    )
    rows = db.scalars(select(Requirement).order_by(Requirement.created_at.desc())).all()
    assert rows[0].text == "Nettoyage quotidien des bureaux avant 8h"
    # « Annuler » gives back what the new analysis had read
    back = client.delete(f"/bids/{bid}/analysis/comments/{comment['id']}").json()
    assert any(t.startswith("Vitrerie") for t in texts(back))


def test_a_corrected_requirement_stays_corrected_and_its_comment_follows_it(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {
        "source": C1,
        "value": requirement("Nettoyage quotidien des bureaux avant 7h", C1),
    }
    reviewed(client, bid, queue, "requirements", "c'est 7h", "CCTP-1")
    model.extra["requirements"] = [
        requirement("Produits écolabellisés", C2, "CCTP-1"),
        requirement("Nettoyage quotidien des bureaux avant 8h", C1, "CCTP-2"),  # wrong again
        requirement("Vitrerie intérieure trimestrielle", C2, "CCTP-3"),
    ]
    body = again(client, bid, queue)
    assert texts(body) == [
        "Produits écolabellisés",
        "Nettoyage quotidien des bureaux avant 7h",
        "Vitrerie intérieure trimestrielle",
    ]
    assert body["requirements"][1]["source"]["page"] == 1
    [comment] = body["comments"]
    assert (comment["shown_item"], comment["follow_up"]) == ("CCTP-2", "carried")
    # twice in a row: still there, still under its line
    body = again(client, bid, queue)
    assert "Nettoyage quotidien des bureaux avant 7h" in texts(body)
    assert body["comments"][0]["shown_item"] == "CCTP-2"


def test_the_line_named_by_the_analysis_is_the_one_corrected(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    """Said in quite other words: the analysis says itself which line the comment is about."""
    client, bid = analysed
    model.review = {
        "source": C1,
        "value": requirement("Nettoyage quotidien des bureaux avant 7h", C1),
    }
    reviewed(client, bid, queue, "requirements", "c'est 7h", "CCTP-1")
    reworded = "Les locaux administratifs sont faits chaque matin, avant l'arrivée du personnel"
    model.extra["requirements"] = [
        requirement("Nettoyage quotidien des sanitaires avant 8h", C1, "CCTP-1"),
        requirement(reworded, C1, "CCTP-2"),
    ]
    model.extra["comment_answers"] = [
        {"ref": "C1", "status": "applied", "answer": "Fait.", "item": reworded, "source": C1}
    ]
    body = again(client, bid, queue)
    assert texts(body) == [
        "Nettoyage quotidien des sanitaires avant 8h",
        "Nettoyage quotidien des bureaux avant 7h",
    ]


def test_another_line_is_never_taken_for_the_commented_one(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {"source": C2, "set_aside": True}
    reviewed(client, bid, queue, "requirements", "pas notre lot", "CCTP-2")
    kept = [
        requirement("Nettoyage quotidien des bureaux avant 8h", C1, "CCTP-1"),
        requirement("Vitrerie extérieure et stores : deux fois par an", C2, "CCTP-2"),
    ]
    model.extra["requirements"] = kept
    model.extra["comment_answers"] = [
        {"ref": "C1", "status": "applied", "answer": "Laissée de côté.", "item": None}
    ]
    assert texts(again(client, bid, queue)) == [r["text"] for r in kept]


def test_a_document_and_a_watch_point_set_aside_stay_aside_and_a_forgotten_point_stays(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {"source": P1, "set_aside": True}
    reviewed(client, bid, queue, "required_documents", "lot toiture", "Qualibat 2111")
    watch = "Visite obligatoire sous peine de rejet"
    reviewed(client, bid, queue, "watch_points", "lot toiture", watch)
    model.review = {
        "source": C2,
        "value": {
            "title": "Produits écolabellisés",
            "text": "Les produits doivent être écolabellisés.",
            "severity": "warning",
            "source": C2,
        },
    }
    reviewed(client, bid, queue, "watch_points", "il manque les produits")
    body = again(client, bid, queue)  # the same answer as the first time
    assert [d["name"] for d in body["data"]["required_documents"]] == ["Planning"]
    assert [w["title"] for w in body["data"]["watch_points"]] == ["Produits écolabellisés"]
    assert [c["follow_up"] for c in body["comments"]] == ["carried"] * 3


def test_a_rubric_corrected_with_its_page_is_not_misread_again(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {
        "source": P2,
        "wider": True,
        "value": {"mandatory": False, "dates": [], "details": "Lot 1 seulement", "source": P2},
    }
    assert reviewed(client, bid, queue, "site_visit", "lot 1 seulement")["wider"] is True
    body = again(client, bid, queue)  # the model still reads « mandatory »
    assert body["data"]["site_visit"]["mandatory"] is False
    assert body["data"]["site_visit"]["source"]["page"] == 2
    [comment] = body["comments"]
    assert (comment["verdict"], comment["follow_up"]) == ("fixed", "carried")
    assert comment["wider"] is False  # the whole analysis ran with it: nothing left to relaunch


def test_a_requirement_left_out_by_the_analysis_can_still_come_back(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {"source": C2, "set_aside": True}
    reviewed(client, bid, queue, "requirements", "pas notre lot", "CCTP-2")
    model.extra["requirements"] = [requirement("Nettoyage quotidien des bureaux avant 8h", C1)]
    body = again(client, bid, queue)
    body = again(client, bid, queue)
    [comment] = body["comments"]
    assert (comment["follow_up"], comment["shown_item"]) == ("carried", None)
    assert comment["label"] == "Vitrerie intérieure trimestrielle"  # no number any more
    back = client.delete(f"/bids/{bid}/analysis/comments/{comment['id']}").json()
    assert sorted((r["ref"], r["text"]) for r in back["requirements"]) == [
        ("CCTP-1", "Nettoyage quotidien des bureaux avant 8h"),
        ("CCTP-2", "Vitrerie intérieure trimestrielle"),
    ]
    assert back["requirements"][-1]["source"]["page"] in (1, 2)
    assert back["comments"] == []


def test_the_company_s_own_requirement_is_added_when_the_analysis_forgets_it(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    """On its word only: no page of the DCE is cited."""
    client, bid = analysed
    model.review = {
        "verdict": "silent",
        "answer": "Le DCE ne le dit pas.",
        "value": requirement("Bureaux ouverts à 6h par le gardien", C1),
    }
    reviewed(client, bid, queue, "requirements", "le gardien ouvre à 6h", "CCTP-1")
    model.extra["requirements"] = [requirement("Vitrerie intérieure trimestrielle", C2)]
    body = again(client, bid, queue)
    assert [(r["ref"], r["text"], r["source"]) for r in body["requirements"]][1:] == [
        ("CCTP-2", "Bureaux ouverts à 6h par le gardien", None)
    ]
    [comment] = body["comments"]
    assert (comment["shown_item"], comment["verdict"]) == ("CCTP-2", "company")


def test_a_correction_undone_after_a_new_analysis_gives_back_the_reading_before_it(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    right = {"mandatory": False, "dates": [], "details": "Lot 1 seulement", "source": P2}
    model.review = {"source": P2, "value": right}
    reviewed(client, bid, queue, "site_visit", "lot 1 seulement")
    model.extra["site_visit"] = right  # this time the analysis agrees
    [comment] = again(client, bid, queue)["comments"]
    assert comment["follow_up"] == "carried"
    back = client.delete(f"/bids/{bid}/analysis/comments/{comment['id']}").json()
    assert back["data"]["site_visit"]["mandatory"] is True


def test_the_company_can_insist_on_a_requirement_numbered_again(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {"verdict": "contradicted", "answer": "C'est demandé.", "source": C2}
    model.review["set_aside"] = True
    assert (
        reviewed(client, bid, queue, "requirements", "pas pour nous", "CCTP-2")["verdict"] == "kept"
    )
    model.extra["requirements"] = [
        requirement("Produits écolabellisés", C2, "CCTP-1"),
        requirement("Nettoyage quotidien des bureaux avant 8h", C1, "CCTP-2"),
        requirement("Vitrerie intérieure trimestrielle", C2, "CCTP-3"),
    ]
    [comment] = again(client, bid, queue)["comments"]
    assert (comment["shown_item"], comment["can_keep"], comment["follow_up"]) == (
        "CCTP-3",
        True,
        "contradicted",
    )
    kept = client.post(f"/bids/{bid}/analysis/comments/{comment['id']}/keep").json()
    assert texts(kept) == ["Produits écolabellisés", "Nettoyage quotidien des bureaux avant 8h"]


def test_when_the_new_analysis_agrees_nothing_is_left_to_insist_on(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {
        "verdict": "contradicted",
        "answer": "Le RC exige la visite.",
        "source": P1,
        "value": {"mandatory": False, "dates": [], "details": None},
    }
    reviewed(client, bid, queue, "site_visit", "elle est facultative")
    model.extra["site_visit"] = {"mandatory": False, "dates": [], "source": P2}
    [comment] = again(client, bid, queue)["comments"]
    assert (comment["verdict"], comment["follow_up"], comment["can_keep"]) == (
        "noted",
        "applied",
        False,
    )
    assert comment["answer"] == "La nouvelle analyse vous donne raison."


def test_a_later_comment_can_undo_what_an_earlier_one_set_aside(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    """« pas notre lot », then « finalement nous répondons au lot 1 »: a mandatory visit must
    not stay hidden."""
    client, bid = analysed
    model.review = {"source": P2, "set_aside": True}
    reviewed(client, bid, queue, "site_visit", "la visite est pour le lot 1, pas pour nous")
    model.extra["comment_answers"] = [
        {"ref": "C1", "status": "replaced", "answer": "Vous répondez maintenant au lot 1."},
        {"ref": "C2", "status": "applied", "answer": "La visite du lot 1 est reprise."},
    ]
    body = again(client, bid, queue, "finalement nous répondons au lot 1")
    assert body["data"]["site_visit"]["mandatory"] is True
    first, second = body["comments"]
    assert (first["follow_up"], first["undoable"], first["set_aside"]) == ("replaced", False, False)
    assert first["answer"] == "Vous répondez maintenant au lot 1."
    assert second["follow_up"] == "applied"


def test_nothing_is_replaced_without_a_later_comment(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    """The AI alone never undoes what the company said."""
    client, bid = analysed
    model.review = {"source": P2, "set_aside": True}
    reviewed(client, bid, queue, "requirements", "pas notre lot", "CCTP-2")
    reviewed(client, bid, queue, "site_visit", "pas pour nous")
    model.extra["comment_answers"] = [
        {"ref": "C1", "status": "applied", "answer": "C'est fait."},
        {"ref": "C2", "status": "replaced", "answer": "Remplacé."},
    ]
    body = again(client, bid, queue)
    assert [c["follow_up"] for c in body["comments"]] == ["carried", "carried"]
    assert body["data"]["site_visit"]["mandatory"] is None


def test_a_later_note_on_the_same_point_wins_over_the_first_correction(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {"source": C1, "value": requirement("Bureaux avant 7h", C1)}
    reviewed(client, bid, queue, "requirements", "c'est avant 7h", "CCTP-1")
    note(client, bid, "requirements", "non, avant 6h", "CCTP-1")
    model.extra["requirements"] = [
        requirement("Bureaux avant 6h", C1),
        requirement("Vitrerie intérieure trimestrielle", C2, "CCTP-2"),
    ]
    model.extra["comment_answers"] = [
        {"ref": "C2", "status": "applied", "answer": "Avant 6h.", "item": "Bureaux avant 6h"}
    ]
    body = again(client, bid, queue)
    assert texts(body) == ["Bureaux avant 6h", "Vitrerie intérieure trimestrielle"]
    assert [c["follow_up"] for c in body["comments"]] == ["replaced", "applied"]
    assert [c["shown_item"] for c in body["comments"]] == ["CCTP-1", "CCTP-1"]


def test_a_line_corrected_twice_is_not_doubled(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {"source": C1, "value": requirement("Bureaux avant 7h", C1)}
    reviewed(client, bid, queue, "requirements", "c'est avant 7h", "CCTP-1")
    model.review = {"source": C1, "value": requirement("Désinfection des poignées le soir", C1)}
    reviewed(client, bid, queue, "requirements", "il s'agit des poignées", "CCTP-1")
    # this time the analysis reads it as the second comment says
    model.extra["requirements"] = [
        requirement("Vitrerie intérieure trimestrielle", C2),
        requirement("Désinfection des poignées, le soir", C1, "CCTP-2"),
    ]
    body = again(client, bid, queue)
    assert texts(body) == [
        "Vitrerie intérieure trimestrielle",
        "Désinfection des poignées le soir",
    ]
    assert [c["follow_up"] for c in body["comments"]] == ["replaced", "carried"]


def test_a_note_on_the_whole_analysis_waits_too(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    before = credits_left(client)
    note(client, bid, "all", "nous répondons seulement au lot 2")
    [waiting] = shown(client, bid)["comments"]
    assert (waiting["waiting"], waiting["label"]) == (True, "Toute l'analyse")
    assert credits_left(client) == before
    again(client, bid, queue)
    assert "C1 · Toute l'analyse : « nous répondons seulement au lot 2 »" in model.prompts[-1]
    # read now, a comment on the whole analysis is the analysis itself: not here
    res = client.post(f"/bids/{bid}/analysis/comments", json={"point": "all", "text": "non"})
    assert res.status_code == 422


def test_what_waits_for_the_next_analysis_is_said(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    note(client, bid, "duration", "4 ans en tout")
    assert [c["waiting"] for c in shown(client, bid)["comments"]] == [True]
    model.error = llm.LlmProviderError("down")  # the review fails: its comment waits too
    failed = reviewed(client, bid, queue, "site_visit", "elle est facultative")
    model.error = None
    assert (failed["status"], failed["waiting"]) == ("error", True)
    body = again(client, bid, queue)
    assert [c["waiting"] for c in body["comments"]] == [False, False]


# ---------- every comment is given, and answered --------------------------------------------


def test_a_failed_and_a_contradicted_comment_are_given_too(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.error = llm.LlmProviderError("down")
    assert reviewed(client, bid, queue, "duration", "reconductible trois fois")["status"] == "error"
    model.error = None
    model.review = {
        "verdict": "contradicted",
        "answer": "Le RC exige la visite.",
        "source": P1,
        "value": {"mandatory": False, "dates": [], "details": None},
    }
    reviewed(client, bid, queue, "site_visit", "visite facultative d'après l'acheteur")
    model.extra["comment_answers"] = [
        {"ref": "C1", "status": "contradicted", "answer": "Le RC fixe un an ferme.", "source": P2},
        {"ref": "C2", "status": "contradicted", "answer": "Le RC l'exige.", "source": P1},
        {"ref": "C9", "status": "applied", "answer": "Inventé.", "source": P1},
    ]
    body = again(client, bid, queue)
    prompt = model.prompts[-1]
    assert "C1 · Durée : « reconductible trois fois »" in prompt
    assert "C2 · Visite : « visite facultative d'après l'acheteur »" in prompt
    assert "(DCE/RC.pdf, page 1)" in prompt  # what the DCE answered the first time
    failed, visit = body["comments"]
    assert (failed["status"], failed["error"], failed["verdict"]) == ("done", None, "noted")
    assert (failed["follow_up"], failed["answer"]) == ("contradicted", "Le RC fixe un an ferme.")
    assert failed["source"]["page"] == 2
    assert (visit["verdict"], visit["can_keep"]) == ("kept", True)
    # the company can still insist, on the new analysis
    kept = client.post(f"/bids/{bid}/analysis/comments/{visit['id']}/keep")
    assert kept.status_code == 200, kept.text
    assert kept.json()["data"]["site_visit"]["mandatory"] is False
    assert again(client, bid, queue)["data"]["site_visit"]["mandatory"] is False


def test_the_analysis_is_told_what_was_settled(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {
        "source": C1,
        "value": requirement("Nettoyage quotidien des bureaux avant 7h", C1),
    }
    reviewed(client, bid, queue, "requirements", "c'est 7h", "CCTP-1")
    model.review = {"source": P1, "set_aside": True}
    reviewed(client, bid, queue, "site_visit", "c'est pour la toiture")
    again(client, bid, queue, "Nous répondons seulement\n\nau lot 2")  # one line each
    said = model.prompts[-1].split("<comments>")[1].split("</comments>")[0]
    assert "C1 · Exigence" in said and "CCTP-1" not in said  # a number means nothing any more
    assert '"text": "Nettoyage quotidien des bureaux avant 7h"' in said
    assert '"page": 1' in said and "dce_file_id" not in said
    assert "C2 · Visite" in said and "ne concerne pas l'entreprise" in said
    assert "C3 · Toute l'analyse : « Nous répondons seulement au lot 2 »" in said


def test_a_note_is_free_and_waits_for_the_next_analysis(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    before = credits_left(client)
    for point, text, item in (
        ("site_visit", "seulement pour la toiture", None),
        ("requirements", "à vérifier : 7h plutôt", "CCTP-1"),
        ("watch_points", "il manque les pénalités", None),
    ):
        note(client, bid, point, text, item)
    assert credits_left(client) == before
    notes = shown(client, bid)["comments"]
    assert [(n["status"], n["verdict"], n["follow_up"]) for n in notes] == [
        ("done", "noted", None)
    ] * 3
    model.extra["comment_answers"] = [
        {"ref": "C1", "status": "applied", "answer": "La visite est au lot 1.", "source": P1},
        {
            "ref": "C2",
            "status": "applied",
            "answer": "Corrigé.",
            "item": "Vitrerie intérieure trimestrielle",
        },
        {"ref": "C3", "status": "contradicted", "answer": "Rien trouvé.", "source": None},
    ]
    body = again(client, bid, queue)
    prompt = model.prompts[-1]
    assert all(
        t in prompt for t in ("seulement pour la toiture", "7h plutôt", "manque les pénalités")
    )
    visit, line, forgotten = body["comments"]
    assert (visit["follow_up"], visit["answer"]) == ("applied", "La visite est au lot 1.")
    assert line["shown_item"] == "CCTP-1"  # the line named does not look like it at all
    assert forgotten["follow_up"] == "not_found"  # contradicted by no page: nothing is proved


def test_a_comment_left_without_answer_says_so(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    body = again(client, bid, queue, "Nous répondons seulement au lot 2")
    assert body["comments"][0]["follow_up"] == "silent"


# ---------- a new DCE -----------------------------------------------------------------------

NEW_RC = make_pdf(
    [
        [
            "REGLEMENT DE LA CONSULTATION",
            "Acheteur : Ville de Lyon",
            "Date limite : 22 decembre 2026 a 12h00",
            "Visite obligatoire pour tous les lots",
        ],
        [
            "Criteres : valeur technique 60 %, prix 40 %",
            "Plan impose du memoire : 1. Moyens 2. Methodologie",
        ],
    ]
)


def new_dce(client: TestClient, bid: str, queue: FakeQueue) -> dict[str, Any]:
    """A new version of the DCE, analysed by itself: its page 1 changed, not its page 2."""
    deposit(client, bid, ("dce2.zip", zipped({SRC_RC: NEW_RC, SRC_CCTP: CCTP})))
    queue.drain_dce()
    queue.drain_analyses()
    body = shown(client, bid)
    assert (body["status"], body["dce_version"]) == ("ready", 2), body["error"]
    return body


def test_a_newer_page_wins_over_a_correction_read_in_the_old_dce(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {"source": P1, "value": {"value": "2026-12-15T12:00:00+01:00", "source": P1}}
    reviewed(client, bid, queue, "submission_deadline", "c'est le 15 à midi")
    info = {**full_answer()["key_info"]}
    info["submission_deadline"] = {"value": "2026-12-22T12:00:00+01:00", "source": P1}
    model.extra["key_info"] = info
    body = new_dce(client, bid, queue)
    assert body["data"]["key_info"]["submission_deadline"]["value"].startswith("2026-12-22")
    [comment] = body["comments"]
    assert (comment["verdict"], comment["follow_up"]) == ("kept", "newer")
    assert comment["can_keep"] is True and comment["source"]["page"] == 1
    # the company insists: its word, without a page the new DCE no longer has
    kept = client.post(f"/bids/{bid}/analysis/comments/{comment['id']}/keep").json()
    deadline = kept["data"]["key_info"]["submission_deadline"]
    assert deadline["value"].startswith("2026-12-15") and deadline["source"] is None


def test_the_same_page_in_a_new_dce_changes_nothing(
    analysed: Analysed, queue: FakeQueue, model: Reviewer, db: Session
) -> None:
    """Page 2 did not move in the new RC: the correction read there still holds, and cites the
    new file."""
    client, bid = analysed
    value = [
        {"name": "Valeur technique", "weight_pct": 55, "source": P2},
        {"name": "Prix", "weight_pct": 45, "source": P2},
    ]
    model.review = {"source": P2, "value": value}
    reviewed(client, bid, queue, "award_criteria", "55 et 45")
    old = shown(client, bid)["data"]["award_criteria"][0]["source"]["dce_file_id"]
    body = new_dce(client, bid, queue)
    rows = body["data"]["award_criteria"]
    assert [r["weight_pct"] for r in rows] == [55, 45]
    assert rows[0]["source"]["page"] == 2 and rows[0]["source"]["dce_file_id"] != old
    assert body["comments"][0]["follow_up"] == "carried"


def test_the_company_s_word_is_kept_against_a_newer_page_but_said(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {"source": P1, "set_aside": True}
    reviewed(client, bid, queue, "site_visit", "c'est pour la toiture")
    body = new_dce(client, bid, queue)  # page 1 is new, and says « obligatoire »
    assert body["data"]["site_visit"]["mandatory"] is None
    [comment] = body["comments"]
    assert (comment["follow_up"], comment["undoable"]) == ("conflict", True)
    assert comment["source"]["page"] == 1


def test_insisting_after_the_new_page_settles_it(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {"source": P1, "value": {"value": "2026-12-15T12:00:00+01:00", "source": P1}}
    reviewed(client, bid, queue, "submission_deadline", "c'est le 15 à midi")
    info = {**full_answer()["key_info"]}
    info["submission_deadline"] = {"value": "2026-12-22T12:00:00+01:00", "source": P1}
    model.extra["key_info"] = info
    [comment] = new_dce(client, bid, queue)["comments"]
    client.post(f"/bids/{bid}/analysis/comments/{comment['id']}/keep")
    body = again(client, bid, queue)  # it has seen that page: no warning a second time
    assert body["data"]["key_info"]["submission_deadline"]["value"].startswith("2026-12-15")
    assert body["comments"][0]["follow_up"] == "carried"


def test_a_correction_whose_page_left_the_dce_says_so(
    analysed: Analysed, queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {
        "source": P1,
        "value": {
            "title": "Un seul bordereau",
            "text": "Un seul bordereau est accepté.",
            "severity": "warning",
            "source": P1,
        },
    }
    reviewed(client, bid, queue, "watch_points", "il manque le bordereau")
    body = new_dce(client, bid, queue)
    assert [w["title"] for w in body["data"]["watch_points"]] == ["Visite obligatoire"]
    [comment] = body["comments"]
    assert (comment["follow_up"], comment["can_keep"], comment["undoable"]) == (
        "gone",
        False,
        False,
    )


def test_a_very_big_dce_still_gives_the_pages_the_comments_cite() -> None:
    from app.services.dce_analysis import plan_calls
    from tests.ai.test_dce_analysis import doc

    rc = doc("RC.pdf", "rc", ["a" * 400] * 5)
    annex = doc("Annexe.pdf", "annex", ["b" * 300] * 3)
    cctp = doc("CCTP.pdf", "cctp", ["c" * 900] * 4)
    near = {("RC.pdf", 5), ("Annexe.pdf", 3), ("CCTP.pdf", 4)}
    calls, warnings = plan_calls([rc, annex, cctp], budget=1500, max_calls=3, near=near)
    assert ("RC.pdf", 5) in calls[0].sent and ("Annexe.pdf", 3) in calls[0].sent
    assert ("RC.pdf", 1) in calls[0].sent  # and still its first pages
    assert ("CCTP.pdf", 4) in set().union(*(c.sent for c in calls))
    assert len(calls) == 3 and sum(len(t) for t in warnings) > 0
    assert json.dumps(sorted(calls[0].sent))  # each page once
    plain, _ = plan_calls([rc, annex, cctp], budget=1500, max_calls=3)
    assert ("CCTP.pdf", 4) not in set().union(*(c.sent for c in plain))
