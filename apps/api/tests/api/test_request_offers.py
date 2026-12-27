"""A request reaches the companies that fit, each with a quote prepared from its own prices; it
validates, or leaves its place (ADR-095)."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, select
from sqlalchemy.orm import Session

from app.db.models import CrmClient, Quote, RequestOffer
from app.services.requests import dispatch
from tests.api.crm_helpers import Factory, crm_company, new_client
from tests.api.request_helpers import (
    EVERYTHING,
    MATCHED,
    Model,
    answer,
    cleaner,
    code_of,
    draft,
    opened,
    org_of,
    sent_quote,
    setting,
    the_offer,
    use_model,
)
from tests.api.request_helpers import ask as written
from tests.api.test_crm_quotes import lump, new_quote, stage
from tests.api.test_exports import FakeConverter
from tests.api.test_modules import set_modules
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox, _new_session


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Model:
    fake = use_model(monkeypatch)
    fake.matches = MATCHED
    return fake


@pytest.fixture
def visitor(make_client: Factory, db: Session) -> TestClient:
    setting(db, "requests.open", True)
    return make_client()


def ask(visitor: TestClient, queue: FakeQueue, outbox: Outbox, **over: Any) -> str:
    """A request sent, and every company told."""
    token = opened(visitor, queue, outbox, **over)
    queue.drain_requests()
    return token


def sweep(conn: Connection, queue: FakeQueue, outbox: Outbox, later: timedelta) -> None:
    with _new_session(conn) as session:
        dispatch.sweep(session, outbox, queue, queue._storage, datetime.now(UTC) + later)
    queue.drain_requests()


def test_only_the_companies_that_fit_receive_it(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    near = cleaner(make_client, outbox, db, 1)
    far = cleaner(make_client, outbox, db, 2, town=("69003", "Lyon"))
    windows = cleaner(make_client, outbox, db, 3, trades=("vitrerie",))
    without = cleaner(make_client, outbox, db, 4, modules=("veille", "reponse", "crm"))
    closed = cleaner(make_client, outbox, db, 5)
    org_of(db, 5).suspended_at = datetime.now(UTC)
    db.commit()
    ask(visitor, queue, outbox)

    offers = db.scalars(select(RequestOffer)).all()
    assert [o.org_id for o in offers] == [org_of(db, 1).id]
    assert far.get("/crm/requests").json()["items"] == []
    assert windows.get("/crm/requests").json()["items"] == []
    refused = without.get("/crm/requests")
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "module_disabled")
    assert closed.get("/crm/requests").status_code in (401, 403)

    mail = next(m for m in outbox.sent if m.to == "contact1@exemple.fr")
    assert mail.subject == "Une demande pour vous : Nettoyage d'une école à Saint-Étienne"
    shown = the_offer(near)
    assert f"/crm/demandes/{shown['id']}" in mail.body and "Rien ne part sans vous" in mail.body
    todo = near.get("/crm/dashboard").json()["todo"]
    assert [t["kind"] for t in todo] == ["client_request"]
    assert todo[0]["href"] == f"/crm/demandes/{shown['id']}"


def test_the_quote_is_prepared_with_the_companys_own_prices(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    ask(visitor, queue, outbox)
    shown = the_offer(c)
    first, second = shown["lines"]
    assert (first["unit"], first["quantity"], first["price_cents"]) == ("mois", "12", 208000)
    assert first["source"].startswith("Votre cadence « Salles de classe »")
    assert (second["unit"], second["quantity"], second["price_cents"]) == ("passage", "2", 18000)
    asked = next(sent for name, sent in model.sent if name == "test/match")
    assert "C1 · Salles de classe" in asked and "P1 · Vitrerie · passage" in asked
    assert "180" not in asked and "24,00" not in asked  # never a price to the model


def test_past_quotes_help_and_never_those_of_another_company(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db, 1, priced=False)
    other = cleaner(make_client, outbox, db, 2, priced=False)
    line = lump(95000, "Entretien des classes", unit="mois", quantity="12")
    mine = new_quote(c, new_client(c, "Mairie"), line, title="Entretien de l'école Pasteur")
    assert stage(c, mine["id"], "accepted").status_code == 200
    model.matches = {"lines": [{"id": "1", "past": "D1"}]}
    ask(visitor, queue, outbox)

    shown = the_offer(c)
    first = shown["lines"][0]
    assert (first["price_cents"], first["to_check"]) == (95000, True)
    assert mine["number"] in first["source"]
    assert "1 école déjà faite" in shown["reasons"]
    theirs = the_offer(other)
    assert [ln["price_cents"] for ln in theirs["lines"]] == [None, None]
    assert all("Entretien des classes" not in str(s) for _, s in model.sent[2:])


def test_nothing_known_nothing_asked_to_the_model(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db, priced=False)
    ask(visitor, queue, outbox)
    assert [name for name, _ in model.sent] == ["test/vision"]
    assert [ln["price_cents"] for ln in the_offer(c)["lines"]] == [None, None]
    mail = next(m for m in outbox.sent if m.to == "contact1@exemple.fr")
    assert "il vous reste des prix à donner" in mail.body


def test_the_model_down_leaves_the_prices_to_the_company(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    opened(visitor, queue, outbox)
    model.fail = True
    queue.drain_requests()
    assert [ln["price_cents"] for ln in the_offer(c)["lines"]] == [None, None]


def test_the_clients_contacts_stay_hidden(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    ask(visitor, queue, outbox)
    res = c.get(f"/crm/requests/{the_offer(c)['id']}")
    for secret in ("06 12 34 56 78", "direction@ecole.fr", "04 77 00 00 00", "4 rue Jules-Ferry"):
        assert secret not in res.text
    shown = res.json()
    assert "[masqué]" in shown["text"] and shown["contact"] is None
    assert (shown["city"], shown["postal_code"]) == ("Saint-Étienne", "42000")


def test_validating_sends_a_real_quote_and_tells_the_client(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    token = ask(visitor, queue, outbox)
    shown = the_offer(c)
    body = answer(shown, message="Nous connaissons bien les écoles.")
    body["lines"][0]["price_cents"] = 200000
    res = c.post(f"/crm/requests/{shown['id']}/send", json=body)
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "sending" and res.json()["quote_number"]
    twice = c.post(f"/crm/requests/{shown['id']}/send", json=body)
    assert twice.status_code == 200  # pressed twice: one quote
    before = len(outbox.sent)
    queue.drain_quotes(FakeConverter())

    after = the_offer(c)
    assert after["status"] == "sent"
    quote = db.scalars(select(Quote)).one()
    assert (quote.stage, quote.title) == ("sent", "Nettoyage d'une école")
    assert quote.total_ht_cents == 200000 * 12 + 18000 * 2
    assert quote.sent_to is None  # the client's address is not given yet
    client = db.scalars(select(CrmClient)).one()
    assert (client.name, client.kind, client.city) == (
        "École Jules-Ferry",
        "public",
        "Saint-Étienne",
    )
    assert (client.phone, client.email, client.address_line) == (None, None, None)
    mail = outbox.sent[before]
    assert mail.to == "direction@ecole.fr" and "Entreprise 1" in mail.subject
    assert f"/demande/{token}" in mail.body
    assert len(outbox.sent) == before + 1


@pytest.mark.parametrize(
    ("over", "status"),
    [({"lines": []}, 422), ({"starts_on": None}, 422), ({"starts_on": "2020-01-01"}, 422)],
)
def test_what_a_quote_needs(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
    over: dict[str, Any],
    status: int,
) -> None:
    c = cleaner(make_client, outbox, db)
    ask(visitor, queue, outbox)
    shown = the_offer(c)
    res = c.post(f"/crm/requests/{shown['id']}/send", json=answer(shown, **over))
    assert res.status_code == status


def test_who_declines_leaves_its_place(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.domain.request_fit.MAX_OFFERS", 1)
    first = cleaner(make_client, outbox, db, 1, town=("42000", "Saint-Étienne"))
    second = cleaner(make_client, outbox, db, 2)
    ask(visitor, queue, outbox)
    assert second.get("/crm/requests").json()["items"] == []
    shown = the_offer(first)
    res = first.post(f"/crm/requests/{shown['id']}/decline")
    assert res.status_code == 200 and res.json()["status"] == "declined"
    queue.drain_requests()
    assert the_offer(second)["status"] == "invited"
    late = first.post(f"/crm/requests/{shown['id']}/send", json=answer(shown))
    assert (late.status_code, late.json()["error"]["code"]) == (409, "request_answered")


def test_three_days_without_an_answer_pass_the_turn(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    conn: Connection,
    model: Model,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.domain.request_fit.MAX_OFFERS", 1)
    first = cleaner(make_client, outbox, db, 1, town=("42000", "Saint-Étienne"))
    second = cleaner(make_client, outbox, db, 2)
    ask(visitor, queue, outbox)
    sweep(conn, queue, outbox, timedelta(hours=71))
    assert the_offer(first)["status"] == "invited"
    sweep(conn, queue, outbox, timedelta(hours=73))
    assert the_offer(first)["status"] == "expired"
    assert the_offer(second)["status"] == "invited"
    assert first.get("/crm/dashboard").json()["todo"] == []


def test_a_company_that_comes_later_is_found(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    conn: Connection,
    model: Model,
) -> None:
    ask(visitor, queue, outbox)
    assert db.scalars(select(RequestOffer)).all() == []
    c = cleaner(make_client, outbox, db)
    sweep(conn, queue, outbox, timedelta(minutes=15))
    assert the_offer(c)["status"] == "invited"


def test_the_queue_down_the_next_pass_goes_on(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    conn: Connection,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    shown = written(visitor, queue)
    visitor.post(f"/client-requests/{shown['token']}/code", json=draft(shown))
    queue.down = True
    res = visitor.post(f"/client-requests/{shown['token']}/confirm", json={"code": code_of(outbox)})
    assert res.status_code == 200 and res.json()["status"] == "open"
    queue.down = False
    sweep(conn, queue, outbox, timedelta(minutes=15))
    assert the_offer(c)["status"] == "invited"


def test_how_far_and_a_pause(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    paused = cleaner(make_client, outbox, db, 1)
    lyon = cleaner(make_client, outbox, db, 2, town=("69003", "Lyon"))
    settings = lyon.get("/crm/requests/settings").json()
    assert (settings["radius_km"], settings["paused"], settings["town"]) == (30, False, "Lyon")
    assert settings["trades"] == ["Nettoyage de locaux (bureaux, écoles, bâtiments)"]
    assert paused.put("/crm/requests/settings", json={"radius_km": 30, "paused": True}).json()[
        "paused"
    ]
    assert (
        lyon.put("/crm/requests/settings", json={"radius_km": 80, "paused": False}).status_code
        == 200
    )
    assert (
        lyon.put("/crm/requests/settings", json={"radius_km": 900, "paused": False}).status_code
        == 422
    )
    ask(visitor, queue, outbox)
    assert paused.get("/crm/requests").json()["items"] == []
    assert the_offer(lyon)["km"] > 30


def test_an_account_without_the_prices_never_sees_them(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    colleague = colleague_of(c, make_client, outbox, sees_prices=False)
    ask(visitor, queue, outbox)
    refused = colleague.get("/crm/requests")
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "prices_hidden")
    assert colleague.get("/crm/dashboard").json()["todo"] == []


def test_a_company_opens_only_its_own_invitation(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db, 1)
    other = crm_company(make_client, outbox, db, 2, EVERYTHING)
    ask(visitor, queue, outbox)
    offer = the_offer(c)
    for method, path in (("get", ""), ("post", "/decline"), ("get", f"/files/{offer['id']}")):
        assert getattr(other, method)(f"/crm/requests/{offer['id']}{path}").status_code == 404


def test_without_the_module_nothing_is_reachable(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = cleaner(make_client, outbox, db)
    set_modules(db, "user1@example.fr", ["demandes"])  # it works on the CRM: not without it
    assert c.get("/crm/requests").status_code == 403


def test_a_quote_deleted_or_lost_by_the_company_frees_its_place(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    conn: Connection,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    ask(visitor, queue, outbox)
    sent_quote(c, queue)
    quote = db.scalars(select(Quote)).one()
    assert stage(c, str(quote.id), "lost", "other").status_code == 200
    sweep(conn, queue, outbox, timedelta(minutes=15))
    assert the_offer(c)["status"] == "declined"


def test_a_quote_that_cannot_be_made_does_not_keep_its_place(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    conn: Connection,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    ask(visitor, queue, outbox)
    broken = FakeConverter()
    broken.error = RuntimeError("no PDF")
    sent_quote(c, queue, broken)
    shown = the_offer(c)
    assert shown["status"] == "sending" and shown["quote_error"]
    sweep(conn, queue, outbox, timedelta(hours=72, minutes=30))
    assert the_offer(c)["status"] == "sending"
    sweep(conn, queue, outbox, timedelta(hours=74))
    assert the_offer(c)["status"] == "expired"


def test_contacts_are_hidden_wherever_the_client_wrote_them(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    need = {
        "title": "Nettoyage, appelez le 06 11 22 33 44",
        "services": [{"label": "Classes (chef@ecole.fr)", "times": 5, "per": "week"}],
        "details": ["clés : 06 11 22 33 44"],
    }
    ask(visitor, queue, outbox, need=need)
    shown = the_offer(c)
    sent_quote(c, queue)
    for text in (str(shown), str(model.sent[1:]), str(db.scalars(select(Quote.title)).all())):
        assert "06 11 22 33 44" not in text and "chef@ecole.fr" not in text
    told = [m for m in outbox.sent if m.to == "contact1@exemple.fr"]
    assert told and all("06 11" not in m.subject + m.body for m in told)
