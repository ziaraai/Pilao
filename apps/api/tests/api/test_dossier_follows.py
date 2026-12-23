"""What the DCE and the comments change is applied to the dossier (ADR-075)."""

import importlib.util
import json
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models import AuditLog, Bid, DceAnalysis
from tests.api.helpers import signed_in_client
from tests.api.test_analysis import CCTP, DEADLINE, RC, SRC_CCTP, SRC_RC, full_answer
from tests.api.test_analysis_comments import P1, P2, Reviewer, model, say, shown
from tests.api.test_bids import deposit, new_bid, zipped
from tests.conftest import FakeQueue, Outbox

__all__ = ["model"]
Factory = Callable[[], TestClient]
FIRST = DEADLINE - timedelta(days=22)  # the notice, before the postponement


def noticed(client: TestClient, db: Session, at: datetime, **more: Any) -> str:
    """A dossier whose date comes from its notice: nobody typed it."""
    bid = new_bid(client, deadline_at=at.isoformat(), **more)
    db.execute(update(Bid).where(Bid.id == uuid.UUID(bid)).values(facts_sources={}))
    db.commit()
    return bid


def read(client: TestClient, queue: FakeQueue, bid: str) -> dict[str, Any]:
    deposit(client, bid, ("dce.zip", zipped({SRC_RC: RC, SRC_CCTP: CCTP})))
    queue.drain_dce()
    queue.drain_analyses()
    return dossier(client, bid)


def dossier(client: TestClient, bid: str) -> dict[str, Any]:
    body: dict[str, Any] = client.get(f"/bids/{bid}").json()
    return body


def when(body: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(body["deadline_at"])


def dates(value: datetime) -> dict[str, Any]:
    info = full_answer()["key_info"]
    info["submission_deadline"] = {"value": value.isoformat(), "source": P2}
    return {"key_info": info}


def take(client: TestClient, bid: str, which: str) -> Any:
    return client.post(f"/bids/{bid}/deadline", json={"take": which})


def test_a_postponement_read_in_the_dce_is_applied_to_the_dossier(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: Reviewer, db: Session
) -> None:
    client = signed_in_client(make_client, outbox)
    bid = noticed(client, db, FIRST)
    body = read(client, queue, bid)
    assert when(body) == DEADLINE
    note = body["deadline"]
    assert (note["state"], note["by"]) == ("moved", "dce")
    assert datetime.fromisoformat(note["former"]) == FIRST
    assert (note["source"]["file"], note["source"]["page"]) == (SRC_RC, 1)
    assert not any("date limite" in w.lower() for w in shown(client, bid)["warnings"])
    # everything that shows the date shows this one
    [listed] = client.get("/bids").json()
    assert when(listed) == DEADLINE

    back = take(client, bid, "former")
    assert back.status_code == 200, back.text
    assert when(back.json()) == FIRST and back.json()["deadline"] is None
    # a new analysis that reads the same date does not ask again
    client.post(f"/bids/{bid}/analysis", json={})
    queue.drain_analyses()
    assert when(dossier(client, bid)) == FIRST and dossier(client, bid)["deadline"] is None
    # another postponement does, and the date they chose stays until they say so
    model.extra |= dates(DEADLINE + timedelta(days=9))
    client.post(f"/bids/{bid}/analysis", json={})
    queue.drain_analyses()
    again = dossier(client, bid)
    assert when(again) == FIRST and again["deadline"]["state"] == "differs"
    assert datetime.fromisoformat(again["deadline"]["read"]) == DEADLINE + timedelta(days=9)
    taken = take(client, bid, "dce").json()
    assert when(taken) == DEADLINE + timedelta(days=9)
    assert datetime.fromisoformat(taken["deadline"]["former"]) == FIRST


def test_a_date_typed_by_hand_waits_for_the_user(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: Reviewer
) -> None:
    client = signed_in_client(make_client, outbox)
    bid = new_bid(client, deadline_at=FIRST.isoformat())  # on the form of a new dossier
    body = read(client, queue, bid)
    assert when(body) == FIRST and body["deadline"]["state"] == "differs"
    assert when(take(client, bid, "dce").json()) == DEADLINE


def test_an_earlier_date_is_proposed_never_applied_alone(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: Reviewer, db: Session
) -> None:
    client = signed_in_client(make_client, outbox)
    later = DEADLINE + timedelta(days=5)
    bid = noticed(client, db, later)
    body = read(client, queue, bid)
    assert when(body) == later
    assert body["deadline"]["state"] == "differs"
    assert datetime.fromisoformat(body["deadline"]["read"]) == DEADLINE
    assert body["deadline"]["source"]["page"] == 1

    kept = take(client, bid, "current").json()
    assert when(kept) == later and kept["deadline"] is None
    assert take(client, bid, "dce").status_code == 200  # they may still change their mind
    assert when(dossier(client, bid)) == DEADLINE
    fields = [
        a.meta for a in db.scalars(select(AuditLog).where(AuditLog.entity == "bid")) if a.meta
    ]
    assert {"fields": ["deadline_at"], "take": "dce"} in fields


def test_nothing_to_take_is_said(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: Reviewer, db: Session
) -> None:
    client = signed_in_client(make_client, outbox)
    bid = noticed(client, db, FIRST)
    assert take(client, bid, "dce").status_code == 409
    assert take(client, bid, "former").status_code == 409
    assert take(client, bid, "autre").status_code == 422
    other = signed_in_client(make_client, outbox, 2)
    assert take(other, bid, "dce").status_code == 404
    assert take(make_client(), bid, "dce").status_code == 401


def test_a_comment_on_the_date_moves_the_dossier_and_undoing_it_too(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: Reviewer
) -> None:
    client = signed_in_client(make_client, outbox)
    bid = new_bid(client)
    read(client, queue, bid)
    typed = DEADLINE + timedelta(days=2)
    client.patch(f"/bids/{bid}", json={"deadline_at": typed.isoformat()})
    said = DEADLINE + timedelta(days=12)
    model.review = {"verdict": "silent", "value": {"value": said.isoformat()}}
    say(client, bid, "submission_deadline", "reportée, voir le message de l'acheteur")
    queue.drain_reviews()
    body = dossier(client, bid)
    assert when(body) == said  # their last word
    assert (body["deadline"]["state"], body["deadline"]["by"]) == ("moved", "comment")
    assert datetime.fromisoformat(body["deadline"]["former"]) == typed

    [comment] = shown(client, bid)["comments"]
    assert client.delete(f"/bids/{bid}/analysis/comments/{comment['id']}").status_code == 200
    assert when(dossier(client, bid)) == typed


def test_a_comment_on_the_buyer_or_the_title_changes_the_dossier(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: Reviewer
) -> None:
    client = signed_in_client(make_client, outbox)
    bid = new_bid(client, buyer_name="GHT", title="Avis n° 26-1187")
    body = read(client, queue, bid)
    assert (body["buyer_name"], body["title"]) == ("GHT", "Avis n° 26-1187")
    for point, value in (("buyer_name", "CHU de Lyon"), ("title", "Nettoyage du CHU")):
        model.review = {"source": P1, "value": {"value": value, "source": P1}}
        say(client, bid, point, "ce n'est pas le bon")
        queue.drain_reviews()
    body = dossier(client, bid)
    assert (body["buyer_name"], body["title"]) == ("CHU de Lyon", "Nettoyage du CHU")
    for comment in shown(client, bid)["comments"]:
        client.delete(f"/bids/{bid}/analysis/comments/{comment['id']}")
    body = dossier(client, bid)
    assert (body["buyer_name"], body["title"]) == ("GHT", "Avis n° 26-1187")


def test_a_comment_on_something_else_leaves_the_date_alone(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: Reviewer
) -> None:
    client = signed_in_client(make_client, outbox)
    bid = new_bid(client)
    read(client, queue, bid)
    model.review = {"source": P1, "value": {"value": 120000, "source": P1}}
    say(client, bid, "amount", "le montant est faux")
    queue.drain_reviews()
    body = dossier(client, bid)
    assert when(body) == DEADLINE and body["deadline"] is None


def _migration() -> Any:
    path = next((Path(__file__).parents[2] / "alembic" / "versions").glob("0052_*.py"))
    spec = importlib.util.spec_from_file_location("migration_0052", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_dossiers_already_analysed_are_put_right(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: Reviewer, db: Session
) -> None:
    client = signed_in_client(make_client, outbox)
    old, watched, done, early = (new_bid(client, title=f"Dossier {n}") for n in range(4))
    for bid in (old, watched, done, early):
        read(client, queue, bid)
    warning = "La date limite du DCE (15/01/2027 12:00) diffère de celle du dossier (24/12) : vérifiez-la."
    db.execute(update(Bid).values(deadline_at=FIRST, facts_sources={}))
    db.execute(update(DceAnalysis).values(warnings=[warning, "Autre avertissement"]))
    db.execute(
        update(Bid)
        .where(Bid.id == watched)
        .values(dce_watch={"deadline_at": FIRST.isoformat(), "stopped": False})
    )
    db.execute(update(Bid).where(Bid.id == done).values(status="submitted"))
    db.execute(update(Bid).where(Bid.id == early).values(deadline_at=DEADLINE + timedelta(days=3)))
    db.commit()

    _migration().apply_postponements(db.connection())
    db.commit()
    db.expire_all()

    body = dossier(client, old)
    assert when(body) == DEADLINE
    assert (body["deadline"]["state"], body["deadline"]["by"]) == ("moved", "dce")
    assert datetime.fromisoformat(body["deadline"]["former"]) == FIRST
    assert body["deadline"]["source"]["file"] == SRC_RC
    assert shown(client, old)["warnings"] == ["Autre avertissement"]
    # the platform showed this date: only proposed
    assert when(dossier(client, watched)) == FIRST
    assert dossier(client, watched)["deadline"]["state"] == "differs"
    assert when(dossier(client, done)) == FIRST  # deposited: history does not move
    assert when(dossier(client, early)) == DEADLINE + timedelta(days=3)
    assert dossier(client, early)["deadline"]["state"] == "differs"


def test_the_prompt_says_which_piece_wins() -> None:
    from app.ai.prompts import load_prompt

    prompt = load_prompt("extraction_dce")
    system, _ = prompt.render(
        company_summary="", company_comments="", documents="", scope="", json_schema=json.dumps({})
    )
    assert "report" in system and "la plus récente l'emporte" in system
