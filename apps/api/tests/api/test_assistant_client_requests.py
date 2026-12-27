"""« Demandes », by the assistant (ADR-097): read, answered, declined, on the person's yes."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Quote
from tests.api.assistant_helpers import says
from tests.api.crm_helpers import Factory
from tests.api.request_helpers import (
    EVERYTHING,
    MATCHED,
    Model,
    cleaner,
    opened,
    setting,
    the_offer,
)
from tests.api.request_helpers import use_model as made_up
from tests.api.test_assistant_crm_acts import sure
from tests.api.test_assistant_tools import offered, talk, use
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Model:
    fake = made_up(monkeypatch)
    fake.matches = MATCHED
    return fake


@pytest.fixture
def c(
    make_client: Factory, queue: FakeQueue, outbox: Outbox, db: Session, model: Model
) -> TestClient:
    """A cleaning company, invited by a school."""
    setting(db, "requests.open", True)
    company = cleaner(make_client, outbox, db, modules=(*EVERYTHING, "assistant"))
    opened(make_client(), queue, outbox)
    queue.drain_requests()
    return company


def test_the_requests_are_listed_and_read(c: TestClient) -> None:
    listed = use(c, "client_requests", step="list")
    assert listed["ok"] and listed["open"] == "/crm/demandes", listed
    (row,) = listed["facts"]["demandes"]
    assert row["ville"] == "Saint-Étienne" and "Nettoyage" in row["objet"]
    read = use(c, "client_requests", step="read", what="école")
    assert read["open"] == f"/crm/demandes/{the_offer(c)['id']}"
    assert len(read["facts"]["devis_prepare"]) == 2 and "€" in str(read["facts"]["devis_prepare"])


def test_a_request_is_answered_after_the_yes(c: TestClient, db: Session, queue: FakeQueue) -> None:
    no_day = use(c, "client_requests", step="send", what="école")
    assert not no_day["ok"] and "commencer" in no_day["facts"]["a_demander"]
    answer = {
        "step": "send",
        "what": "école",
        "day": "2027-03-01",
        "message": "Nous connaissons bien les écoles.",
        "lines": [{"service": "vitres", "price_euros": 200}],
    }
    conversation = talk(c)
    says(db, conversation, "Envoie-le, les vitres à 200 euros, on commence le 1er mars")
    asked = use(c, "client_requests", conversation, **answer)
    question = asked["facts"]["a_demander"]
    assert not asked["ok"] and "€ HT" in question and "1er mars 2027" in question
    assert db.scalars(select(Quote)).first() is None
    says(db, conversation)
    done = use(c, "client_requests", conversation, **answer)
    assert done["ok"], done
    queue.drain_quotes(FakeConverter())
    quote = db.scalars(select(Quote)).one()
    assert quote.total_ht_cents == 208000 * 12 + 20000 * 2
    assert the_offer(c)["status"] == "sent"
    again = use(c, "client_requests", step="send", what="école", day="2027-03-01")
    assert not again["ok"] and "déjà" in str(again["facts"])


def test_a_price_nobody_said_is_asked(c: TestClient, db: Session) -> None:
    conversation = talk(c)
    says(db, conversation, "Envoie-le, baisse un peu les vitres, on commence le 1er mars")
    lines = [{"service": "vitres", "price_euros": 170}]
    out = use(
        c,
        "client_requests",
        conversation,
        step="send",
        what="école",
        day="2027-03-01",
        lines=lines,
    )
    assert not out["ok"] and "quel prix HT" in str(out["facts"]["a_demander"]), out


def test_a_request_is_declined_and_the_settings_change(c: TestClient, db: Session) -> None:
    sure(c, db, "client_requests", step="decline", what="école")
    assert the_offer(c)["status"] == "declined"
    out = use(c, "client_requests", step="settings", radius_km=40, paused=True)
    assert out["ok"], out
    now = c.get("/crm/requests/settings").json()
    assert (now["radius_km"], now["paused"]) == (40, True)
    use(c, "client_requests", step="settings", paused=False)
    now = c.get("/crm/requests/settings").json()
    assert (now["radius_km"], now["paused"]) == (40, False)


def test_who_has_this_tool(c: TestClient, make_client: Factory, outbox: Outbox) -> None:
    assert "client_requests" in offered(c)
    assert "client_requests" not in offered(colleague_of(c, make_client, outbox, sees_prices=False))
