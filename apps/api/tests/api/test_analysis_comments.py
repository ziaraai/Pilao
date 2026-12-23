"""Comments on the analysis (ADR-068): the AI reads one point again, the company decides."""

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai import llm
from app.core.config import get_settings
from app.db.models import AiCall, AnalysisComment, AuditLog, Bid, CreditEntry, DceAnalysis
from tests.api.helpers import signed_in_client
from tests.api.test_analysis import CCTP, DEADLINE, RC, SRC_CCTP, SRC_RC, FakeModel
from tests.api.test_bids import deposit, new_bid, zipped
from tests.api.test_pricing import credits_left
from tests.conftest import FakeQueue, Outbox

Factory = Callable[[], TestClient]
P1, P2 = {"file": SRC_RC, "page": 1}, {"file": SRC_RC, "page": 2}


class Reviewer(FakeModel):
    """The analysis as usual, then the review configured in ``review``."""

    def __init__(self) -> None:
        super().__init__()
        self.review: dict[str, Any] = {}

    def __call__(self, model, messages, max_tokens=None):  # type: ignore[no-untyped-def]
        user = messages[1]["content"]
        if "<commentaire>" not in user:
            return super().__call__(model, messages, max_tokens)
        if self.error is not None:
            raise self.error
        self.prompts.append(user)
        answer = {"verdict": "confirmed", "answer": "C'est corrigé.", **self.review}
        return json.dumps(answer), 900, 80, 0.01


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Reviewer:
    fake = Reviewer()
    monkeypatch.setattr(get_settings(), "llm_model_extraction", "test/extraction")
    fake.extra = {
        "site_visit": {"mandatory": True, "dates": ["2026-12-20"], "source": P1},
        "required_documents": [
            {"name": "Qualibat 2111", "phase": "candidature", "source": P1},
            {"name": "Planning", "phase": "offre", "source": P1},
        ],
        "watch_points": [
            {
                "text": "Visite obligatoire sous peine de rejet",
                "title": "Visite obligatoire",
                "severity": "blocking",
                "source": P1,
            }
        ],
    }
    monkeypatch.setattr(llm, "_call_provider", fake)
    return fake


@pytest.fixture
def analysed(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: Reviewer
) -> tuple[TestClient, str]:
    client = signed_in_client(make_client, outbox)
    bid = new_bid(client)
    deposit(client, bid, ("dce.zip", zipped({SRC_RC: RC, SRC_CCTP: CCTP})))
    queue.drain_dce()
    queue.drain_analyses()
    return client, bid


def say(client: TestClient, bid: str, point: str, text: str, item: str | None = None) -> Any:
    return client.post(
        f"/bids/{bid}/analysis/comments", json={"point": point, "item": item, "text": text}
    )


def shown(client: TestClient, bid: str) -> dict[str, Any]:
    body: dict[str, Any] = client.get(f"/bids/{bid}/analysis").json()
    return body


def test_a_comment_sends_the_point_back_and_corrects_it(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer, db: Session
) -> None:
    client, bid = analysed
    before = credits_left(client)
    model.review = {
        "answer": "Le règlement ne rend la visite obligatoire que pour le lot 1.",
        "source": P2,
        "value": {"mandatory": False, "dates": [], "details": "Lot 1 seulement", "source": P2},
    }
    sent = say(client, bid, "site_visit", "  Non : la visite est seulement pour la toiture  ")
    assert sent.status_code == 202, sent.text
    [comment] = sent.json()["comments"]
    assert (comment["status"], comment["label"]) == ("reading", "Visite")
    assert comment["text"] == "Non : la visite est seulement pour la toiture"
    assert sent.json()["data"]["site_visit"]["mandatory"] is True  # nothing moves before
    assert credits_left(client) == before - 1

    queue.drain_reviews()
    body = shown(client, bid)
    visit = body["data"]["site_visit"]
    assert (visit["mandatory"], visit["details"]) == (False, "Lot 1 seulement")
    assert visit["source"]["page"] == 2 and visit["source"]["dce_file_id"]
    [comment] = body["comments"]
    assert (comment["status"], comment["verdict"], comment["undoable"]) == ("done", "fixed", True)
    assert comment["answer"].startswith("Le règlement ne rend")
    assert comment["source"]["page"] == 2
    prompt = model.prompts[-1]
    assert "Non : la visite est seulement pour la toiture" in prompt
    assert '"mandatory": true' in prompt and "dce_file_id" not in prompt  # the point as it was
    assert '<document name="DCE/RC.pdf"' in prompt and "[[PAGE 2]]" in prompt
    call = db.scalars(select(AiCall).where(AiCall.task == "point_review")).one()
    assert (str(call.bid_id), call.prompt_version) == (bid, "0.2.0")
    assert db.scalar(select(AuditLog).where(AuditLog.action == "comment_analysis")) is not None


def test_a_point_that_is_not_ours_is_set_aside_then_put_back(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    first = shown(client, bid)
    assert first["go_no_go"]["score"] < 100
    model.review = {"source": P1, "set_aside": True, "wider": True, "value": None}
    say(client, bid, "watch_points", "pas notre lot", "Visite obligatoire sous peine de rejet")
    queue.drain_reviews()
    body = shown(client, bid)
    assert body["data"]["watch_points"] == []
    assert body["go_no_go"]["score"] > first["go_no_go"]["score"]  # the opinion follows
    [comment] = body["comments"]
    assert (comment["set_aside"], comment["wider"], comment["shown_item"]) == (True, True, None)
    assert comment["label"] == "Visite obligatoire"

    back = client.delete(f"/bids/{bid}/analysis/comments/{comment['id']}")
    assert back.status_code == 200, back.text
    assert back.json()["comments"] == []
    assert back.json()["data"] == first["data"]
    assert back.json()["go_no_go"]["score"] == first["go_no_go"]["score"]


def test_a_requirement_is_corrected_in_the_table_the_memoir_reads(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    first = shown(client, bid)
    assert [r["ref"] for r in first["requirements"]] == ["CCTP-1", "CCTP-2"]
    model.review = {
        "source": {"file": SRC_CCTP, "page": 1},
        "value": {
            "text": "Nettoyage avant 7h",
            "category": "schedule",
            "importance": "mandatory",
            "source": {"file": SRC_CCTP, "page": 1},
        },
    }
    say(client, bid, "requirements", "c'est 7h", "CCTP-1")
    queue.drain_reviews()
    body = shown(client, bid)
    assert [(r["ref"], r["text"]) for r in body["requirements"]] == [
        ("CCTP-1", "Nettoyage avant 7h"),
        ("CCTP-2", "Vitrerie intérieure trimestrielle"),
    ]
    model.review = {"source": P1, "set_aside": True}
    say(client, bid, "requirements", "pas notre lot", "CCTP-1")
    queue.drain_reviews()
    body = shown(client, bid)
    assert [r["ref"] for r in body["requirements"]] == ["CCTP-2"]  # its number is not given again
    early, late = body["comments"]
    # the first correction cannot be undone under the second one
    refused = client.delete(f"/bids/{bid}/analysis/comments/{early['id']}")
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "changed_since")
    assert client.delete(f"/bids/{bid}/analysis/comments/{late['id']}").status_code == 200
    done = client.delete(f"/bids/{bid}/analysis/comments/{early['id']}")
    assert [(r["ref"], r["text"]) for r in done.json()["requirements"]] == [
        (r["ref"], r["text"]) for r in first["requirements"]
    ]


def test_when_the_dce_says_otherwise_the_company_decides(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {
        "verdict": "contradicted",
        "answer": "Le règlement rend la visite obligatoire pour tous les lots.",
        "source": P1,
        "value": {"mandatory": False, "dates": [], "details": None, "source": P1},
    }
    say(client, bid, "site_visit", "elle est facultative")
    queue.drain_reviews()
    body = shown(client, bid)
    assert body["data"]["site_visit"]["mandatory"] is True  # nothing changed by itself
    [comment] = body["comments"]
    assert (comment["verdict"], comment["can_keep"], comment["undoable"]) == ("kept", True, False)

    mine = client.post(f"/bids/{bid}/analysis/comments/{comment['id']}/keep")
    assert mine.status_code == 200, mine.text
    visit = mine.json()["data"]["site_visit"]
    assert (visit["mandatory"], visit["source"]) == (False, None)  # the company says it, no page
    [comment] = mine.json()["comments"]
    assert (comment["verdict"], comment["can_keep"], comment["undoable"]) == (
        "company",
        False,
        True,
    )
    again = client.post(f"/bids/{bid}/analysis/comments/{comment['id']}/keep")
    assert again.status_code == 409


def test_what_the_dce_does_not_say_is_kept_on_the_company_s_word(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer, db: Session
) -> None:
    client, bid = analysed
    later = DEADLINE + timedelta(days=7)
    model.review = {
        "verdict": "silent",
        "answer": "Le DCE donne une autre date ; la vôtre est retenue.",
        "value": {"value": later.isoformat()},
    }
    say(client, bid, "submission_deadline", "l'acheteur a repoussé d'une semaine")
    queue.drain_reviews()
    body = shown(client, bid)
    assert body["data"]["key_info"]["submission_deadline"] == {
        "value": later.isoformat(),
        "source": None,
    }
    assert body["comments"][0]["verdict"] == "company"
    # the dossier's own date came from the analysis: it follows
    assert datetime.fromisoformat(client.get(f"/bids/{bid}").json()["deadline_at"]) == later


def test_a_confirmation_without_its_page_is_only_the_company_s_word(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {
        "verdict": "confirmed",
        "answer": "Le règlement le dit bien.",
        "source": {"file": "autre.pdf", "page": 3},
        "value": {"value": "2 ans", "source": {"file": "autre.pdf", "page": 3}},
    }
    say(client, bid, "duration", "c'est 2 ans")
    queue.drain_reviews()
    body = shown(client, bid)
    assert body["data"]["key_info"]["duration"] == {"value": "2 ans", "source": None}
    [comment] = body["comments"]
    assert (comment["verdict"], comment["source"]) == ("company", None)
    assert "n'a pas retrouvé la page" in comment["answer"]  # never « le règlement le dit »


def test_a_question_is_answered_and_nothing_moves(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    first = shown(client, bid)["data"]
    model.review = {
        "verdict": "answer_only",
        "answer": "La note technique compte pour 60 %.",
        "source": P2,
        "value": [{"name": "Inventé", "weight_pct": 100}],
    }
    say(client, bid, "award_criteria", "combien pour la technique ?")
    queue.drain_reviews()
    body = shown(client, bid)
    assert body["data"] == first
    [comment] = body["comments"]
    assert (comment["verdict"], comment["undoable"], comment["can_keep"]) == (
        "answered",
        False,
        False,
    )
    assert client.delete(f"/bids/{bid}/analysis/comments/{comment['id']}").json()["comments"] == []


def test_something_forgotten_is_added_only_when_the_dce_says_it(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    clause = {"text": "Plan imposé en deux parties", "severity": "warning", "source": P2}
    model.review = {"source": P2, "value": clause}
    say(client, bid, "watch_points", "il manque le plan imposé")
    queue.drain_reviews()
    body = shown(client, bid)
    assert [w["text"] for w in body["data"]["watch_points"]][1:] == ["Plan imposé en deux parties"]
    assert body["comments"][0]["shown_item"] == "Plan imposé en deux parties"
    assert body["comments"][0]["label"] == "Point oublié"

    model.review = {"verdict": "silent", "answer": "Rien trouvé.", "value": {"text": "Parking"}}
    say(client, bid, "watch_points", "il manque le parking")
    queue.drain_reviews()
    body = shown(client, bid)
    assert len(body["data"]["watch_points"]) == 2
    assert (body["comments"][1]["verdict"], body["comments"][1]["can_keep"]) == ("kept", True)


def test_a_failed_review_gives_the_credit_back(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer, db: Session
) -> None:
    client, bid = analysed
    before = credits_left(client)
    model.error = llm.LlmProviderError("down")
    say(client, bid, "site_visit", "elle est facultative")
    queue.drain_reviews()
    [comment] = shown(client, bid)["comments"]
    assert comment["status"] == "error" and "indisponible" in comment["error"]
    assert credits_left(client) == before
    refund = db.scalars(select(CreditEntry).order_by(CreditEntry.at.desc())).first()
    assert refund is not None and "relecture" in (refund.reason or "")
    # sent again after the failure: the first try goes away
    model.error = None
    model.review = {"verdict": "answer_only"}
    say(client, bid, "site_visit", "elle est facultative")
    assert len(shown(client, bid)["comments"]) == 1


def test_a_queue_that_is_down_says_so_and_costs_nothing(
    analysed: tuple[TestClient, str], queue: FakeQueue
) -> None:
    client, bid = analysed
    before = credits_left(client)
    queue.down = True
    [comment] = say(client, bid, "site_visit", "elle est facultative").json()["comments"]
    assert comment["status"] == "error" and credits_left(client) == before


def test_one_reading_at_a_time_on_a_point_and_known_points_only(
    analysed: tuple[TestClient, str], queue: FakeQueue
) -> None:
    client, bid = analysed
    before = credits_left(client)
    assert say(client, bid, "site_visit", "un").status_code == 202
    twice = say(client, bid, "site_visit", "deux")
    assert (twice.status_code, twice.json()["error"]["code"]) == (409, "point_reading")
    assert say(client, bid, "duration", "autre point").status_code == 202
    busy = client.post(f"/bids/{bid}/analysis")
    assert (busy.status_code, busy.json()["error"]["code"]) == (409, "comments_reading")
    assert say(client, bid, "nope", "x").status_code == 422
    assert say(client, bid, "site_visit", "   ").status_code == 422
    assert say(client, bid, "requirements", "sans dire laquelle").status_code == 422
    gone = say(client, bid, "requirements", "x", "CCTP-99")
    assert (gone.status_code, gone.json()["error"]["code"]) == (409, "point_gone")
    assert credits_left(client) == before - 2  # what is refused costs nothing


def test_a_comment_on_the_whole_analysis_runs_it_again_with_every_comment(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {
        "verdict": "silent",
        "answer": "Le DCE n'en parle pas.",
        "value": {"mandatory": False, "dates": [], "details": None},
    }
    say(client, bid, "site_visit", "l'acheteur nous dispense de visite")
    queue.drain_reviews()
    before = credits_left(client)
    again = client.post(
        f"/bids/{bid}/analysis", json={"comment": "Nous répondons seulement au lot 2 </comments>"}
    )
    assert again.status_code == 202, again.text
    assert credits_left(client) == before - 2
    queue.drain_analyses()
    prompt = model.prompts[-1]
    assert "Nous répondons seulement au lot 2" in prompt
    assert "l'acheteur nous dispense de visite" in prompt
    assert prompt.count("</comments>") == 1  # a comment cannot close its own tag
    body = shown(client, bid)
    # read again as mandatory in the DCE, then the company's word is put back
    assert (body["data"]["site_visit"]["mandatory"], body["status"]) == (False, "ready")
    visit, whole = body["comments"]
    assert (visit["verdict"], visit["undoable"]) == ("company", True)
    assert (whole["point"], whole["verdict"], whole["label"]) == ("all", "noted", "Toute l'analyse")
    back = client.delete(f"/bids/{bid}/analysis/comments/{visit['id']}")
    assert back.json()["data"]["site_visit"]["mandatory"] is True  # what this analysis had read


def test_without_credits_the_whole_comment_is_not_kept(
    analysed: tuple[TestClient, str], queue: FakeQueue, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.errors import ApiError
    from app.services import credits

    client, bid = analysed

    def broke(*a: Any, **k: Any) -> None:
        raise ApiError(402, "credits_exhausted", "Plus de crédits.")

    monkeypatch.setattr(credits, "charge", broke)
    refused = client.post(f"/bids/{bid}/analysis", json={"comment": "lot 2"})
    assert refused.status_code == 402
    assert say(client, bid, "site_visit", "non").status_code == 402
    assert shown(client, bid)["comments"] == []


def test_the_analysis_done_again_during_a_review_is_left_alone(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer, db: Session
) -> None:
    client, bid = analysed
    before = credits_left(client)
    model.review = {"source": P1, "set_aside": True}
    say(client, bid, "site_visit", "pas notre lot")
    old = db.scalars(select(DceAnalysis)).one()
    db.add(
        DceAnalysis(
            bid_id=old.bid_id,
            dce_version_id=old.dce_version_id,
            org_id=old.org_id,
            status="ready",
            data=old.data,
            created_at=datetime.now(UTC) + timedelta(minutes=1),
        )
    )
    db.commit()
    queue.drain_reviews()
    body = shown(client, bid)
    assert body["data"]["site_visit"]["mandatory"] is True
    assert body["comments"][0]["status"] == "error" and "refaite" in body["comments"][0]["error"]
    assert credits_left(client) == before


def test_a_review_left_for_dead_is_closed_and_refunded(
    analysed: tuple[TestClient, str], queue: FakeQueue, db: Session
) -> None:
    from app.services.stale_works import sweep_stale_works

    client, bid = analysed
    before = credits_left(client)
    say(client, bid, "site_visit", "pas notre lot")
    db.execute(update(AnalysisComment).values(updated_at=datetime.now(UTC) - timedelta(hours=2)))
    db.commit()
    assert sweep_stale_works(db, queue) == 1
    assert shown(client, bid)["comments"][0]["status"] == "error"
    assert credits_left(client) == before


def test_another_company_sees_and_touches_nothing(
    analysed: tuple[TestClient, str],
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    model: Reviewer,
    db: Session,
) -> None:
    client, bid = analysed
    model.review = {"source": P1, "set_aside": True}
    say(client, bid, "site_visit", "pas notre lot")
    queue.drain_reviews()
    comment = shown(client, bid)["comments"][0]["id"]
    other = signed_in_client(make_client, outbox, 2)
    assert say(other, bid, "site_visit", "x").status_code == 404
    assert other.post(f"/bids/{bid}/analysis/comments/{comment}/keep").status_code == 404
    assert other.delete(f"/bids/{bid}/analysis/comments/{comment}").status_code == 404
    theirs = new_bid(other)
    assert other.delete(f"/bids/{theirs}/analysis/comments/{comment}").status_code == 404
    # a comment is reached through its own dossier only
    mine = new_bid(client)
    assert client.delete(f"/bids/{mine}/analysis/comments/{comment}").status_code == 404
    assert client.delete(f"/bids/{bid}/analysis/comments/{uuid.uuid4()}").status_code == 404
    assert db.get(Bid, uuid.UUID(bid)) is not None


def test_requires_authentication(make_client: Factory) -> None:
    anonymous, bid, comment = make_client(), uuid.uuid4(), uuid.uuid4()
    base = f"/bids/{bid}/analysis/comments"
    assert anonymous.post(base, json={"point": "site_visit", "text": "x"}).status_code == 401
    assert anonymous.post(f"{base}/{comment}/keep").status_code == 401
    assert anonymous.delete(f"{base}/{comment}").status_code == 401


def test_a_requirement_set_aside_leaves_the_plan_of_the_memoir(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer
) -> None:
    """Else « Enregistrer le plan » refuses a requirement that no longer exists."""
    client, bid = analysed
    memoir = client.post(f"/bids/{bid}/memoir").json()
    assert "CCTP-1" in {ref for s in memoir["sections"] for ref in s["requirement_refs"]}
    model.review = {"source": P1, "set_aside": True}
    say(client, bid, "requirements", "pas notre lot", "CCTP-1")
    queue.drain_reviews()
    memoir = client.get(f"/bids/{bid}/memoir").json()
    assert "CCTP-1" not in {ref for s in memoir["sections"] for ref in s["requirement_refs"]}
    keys = ("id", "title", "requirement_refs", "word_budget")
    body = {"sections": [{k: s[k] for k in keys} for s in memoir["sections"]]}
    saved = client.put(f"/memoirs/{memoir['id']}/outline", json=body)
    assert saved.status_code == 200, saved.text


def test_a_visit_set_aside_stays_aside_and_a_comment_follows_its_requirement(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer
) -> None:
    client, bid = analysed
    model.review = {"source": P1, "set_aside": True}
    say(client, bid, "site_visit", "c'est pour la toiture")
    queue.drain_reviews()
    model.review = {
        "source": {"file": SRC_CCTP, "page": 1},
        "value": {"text": "Avant 7h", "category": "schedule", "importance": "mandatory"},
    }
    say(client, bid, "requirements", "c'est 7h", "CCTP-1")
    queue.drain_reviews()
    visit, requirement = shown(client, bid)["comments"]
    assert (visit["verdict"], requirement["shown_item"]) == ("fixed", "CCTP-1")
    client.post(f"/bids/{bid}/analysis", json={})
    queue.drain_analyses()
    body = shown(client, bid)
    assert body["data"]["site_visit"]["mandatory"] is None  # the DCE still says « obligatoire »
    visit, requirement = body["comments"]
    assert (visit["undoable"], visit["set_aside"]) == (True, True)
    assert (requirement["item"], requirement["shown_item"]) == ("CCTP-1", "CCTP-1")
    assert body["requirements"][0]["text"] == "Avant 7h"  # ADR-074


@pytest.mark.parametrize("verdict", ["contradicted", "silent"])
def test_a_row_changed_on_the_company_s_word_cites_no_page(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer, verdict: str
) -> None:
    """In a list, the rows it did not touch keep their page; the changed one has none."""
    client, bid = analysed
    technical, price = shown(client, bid)["data"]["award_criteria"]
    assert (technical["weight_pct"], price["source"]["page"]) == (60, 2)
    model.review = {
        "verdict": verdict,
        "source": P2,
        "value": [
            {"name": "Valeur technique", "weight_pct": 50, "source": P2},
            {"name": "Prix", "weight_pct": 40, "source": P2},
        ],
    }
    say(client, bid, "award_criteria", "la technique compte pour 50")
    queue.drain_reviews()
    [comment] = shown(client, bid)["comments"]
    if verdict == "contradicted":
        client.post(f"/bids/{bid}/analysis/comments/{comment['id']}/keep")
    rows = shown(client, bid)["data"]["award_criteria"]
    assert [(r["weight_pct"], r["source"]) for r in rows] == [(50, None), (40, price["source"])]


def test_a_note_is_validated_from_the_screen(
    analysed: tuple[TestClient, str], queue: FakeQueue, model: Reviewer, make_client: Factory
) -> None:
    """« Valider » under a note: read now, for the price of a comment (ADR-077)."""
    client, bid = analysed
    before = credits_left(client)
    url = f"/bids/{bid}/analysis/comments"
    text = "Seulement le lot 1"
    client.post(url, json={"point": "site_visit", "text": text, "later": True})
    [note] = shown(client, bid)["comments"]
    assert (note["can_validate"], credits_left(client)) == (True, before)
    assert make_client().post(f"{url}/{note['id']}/validate").status_code == 401
    sent = client.post(f"{url}/{note['id']}/validate")
    assert sent.status_code == 202, sent.text
    [reading] = sent.json()["comments"]
    assert (reading["status"], reading["text"], reading["can_validate"]) == ("reading", text, False)
    assert credits_left(client) == before - 1
    again = client.post(f"{url}/{reading['id']}/validate")
    assert again.status_code == 409 and credits_left(client) == before - 1
    model.review = {
        "source": P2,
        "value": {"mandatory": False, "dates": [], "details": "Lot 1", "source": P2},
    }
    queue.drain_reviews()
    body = shown(client, bid)
    assert body["data"]["site_visit"]["details"] == "Lot 1"
    assert [(x["verdict"], x["can_validate"]) for x in body["comments"]] == [("fixed", False)]


def test_a_comment_on_the_whole_analysis_is_not_validated_alone(
    analysed: tuple[TestClient, str],
) -> None:
    client, bid = analysed
    url = f"/bids/{bid}/analysis/comments"
    client.post(url, json={"point": "all", "text": "Nous répondons au lot 2", "later": True})
    [note] = shown(client, bid)["comments"]
    assert note["can_validate"] is False
    assert client.post(f"{url}/{note['id']}/validate").status_code == 409


def test_without_credits_the_note_stays(
    analysed: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.errors import ApiError
    from app.services import credits

    client, bid = analysed

    def broke(*a: Any, **k: Any) -> None:
        raise ApiError(402, "credits_exhausted", "Plus de crédits.")

    url = f"/bids/{bid}/analysis/comments"
    client.post(url, json={"point": "site_visit", "text": "Lot 1", "later": True})
    [note] = shown(client, bid)["comments"]
    monkeypatch.setattr(credits, "charge", broke)
    assert client.post(f"{url}/{note['id']}/validate").status_code == 402
    assert [x["text"] for x in shown(client, bid)["comments"]] == ["Lot 1"]
