"""The client's side once the quotes come (ADR-095): ranked by what matters to them, one accepted
at most, the others told; then stopped, too old, or erased."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, select
from sqlalchemy.orm import Session

from app.db.models import ClientRequest, ClientRequestFile, CrmClient, Quote, RequestOffer
from app.services.requests import dispatch
from tests.api.crm_helpers import Factory
from tests.api.request_helpers import (
    MATCHED,
    Model,
    answer,
    cleaner,
    code_of,
    draft,
    latest_request,
    opened,
    org_of,
    sent_quote,
    setting,
    the_offer,
    use_model,
)
from tests.api.request_helpers import ask as written
from tests.api.test_client_requests import photo
from tests.api.test_quote_page import YES
from tests.conftest import FakeQueue, MemoryStorage, Outbox, _new_session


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
    token = opened(visitor, queue, outbox, **over)
    queue.drain_requests()
    return token


def sweep(conn: Connection, queue: FakeQueue, outbox: Outbox, later: timedelta) -> None:
    with _new_session(conn) as session:
        dispatch.sweep(session, outbox, queue, queue._storage, datetime.now(UTC) + later)
    queue.drain_requests()


def quoted(c: TestClient, queue: FakeQueue, monthly: int, **over: Any) -> str:
    """The company sends its quote at this price a month, the windows at 180 €."""
    shown = the_offer(c)
    lines = answer(shown)["lines"]
    lines[0]["price_cents"] = monthly
    return sent_quote(c, queue, lines=lines, **over)


def page(visitor: TestClient, token: str) -> dict[str, Any]:
    res = visitor.get(f"/client-requests/{token}")
    assert res.status_code == 200, res.text
    out: dict[str, Any] = res.json()
    return out


def quote_page(offer: dict[str, Any]) -> str:
    return f"/quote-page/{offer['url'].rsplit('/', 1)[1]}"


def test_the_quotes_come_in_the_order_that_matters(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    dear = cleaner(make_client, outbox, db, 1, town=("42000", "Saint-Étienne"))
    cheap = cleaner(make_client, outbox, db, 2)
    token = ask(visitor, queue, outbox, priorities=["price", "date"])
    before = page(visitor, token)
    assert (before["offers"], before["asked"], before["waiting"]) == ([], 2, 2)

    quoted(dear, queue, 250000, message="Nous connaissons les écoles.")
    quoted(cheap, queue, 200000, starts_on="2027-03-15")
    shown = page(visitor, token)
    assert (shown["asked"], shown["waiting"]) == (2, 0)
    first, second = shown["offers"]
    assert (first["company"], second["company"]) == ("Entreprise 2", "Entreprise 1")
    assert first["total_ht_cents"] == 200000 * 12 + 36000
    assert first["total_ttc_cents"] == round(first["total_ht_cents"] * 1.2)
    assert first["monthly_ht_cents"] == round(first["total_ht_cents"] / 12)
    assert first["reason"].startswith("Le prix le plus bas, commence 14 jours après")
    assert second["message"] == "Nous connaissons les écoles."
    assert second["reason"].startswith("25 % de plus") or "% de plus" in second["reason"]
    assert {s["key"] for s in first["scores"]} == {
        "price",
        "experience",
        "date",
        "distance",
        "papers",
    }
    assert first["is_new"] is True and first["state"] == "open"
    assert visitor.get(quote_page(first)).json()["state"] == "open"

    # what matters changes: so does the order
    res = visitor.put(
        f"/client-requests/{token}/priorities", json={"priorities": ["date", "distance"]}
    )
    assert res.status_code == 200, res.text
    assert [o["company"] for o in res.json()["offers"]] == ["Entreprise 1", "Entreprise 2"]


def test_one_month_is_not_cheaper_than_a_year(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    fair = cleaner(make_client, outbox, db, 1)
    short = cleaner(make_client, outbox, db, 2)
    token = ask(visitor, queue, outbox, priorities=["price"])
    quoted(fair, queue, 200000)
    lines = answer(the_offer(short))["lines"]
    lines[0].update(price_cents=210000, quantity="1")
    sent_quote(short, queue, lines=lines)
    offers = page(visitor, token)["offers"]
    assert [o["company"] for o in offers] == ["Entreprise 1", "Entreprise 2"]
    assert offers[1]["monthly_ht_cents"] == round((210000 * 12 + 36000) / 12)


def test_accepting_one_gives_the_contacts_and_ends_the_request(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    winner = cleaner(make_client, outbox, db, 1)
    other = cleaner(make_client, outbox, db, 2)
    late = cleaner(make_client, outbox, db, 3)
    token = ask(visitor, queue, outbox, priorities=["price"])
    quoted(winner, queue, 200000)
    quoted(other, queue, 230000)
    first, second = page(visitor, token)["offers"]
    assert the_offer(winner)["contact"] is None
    outbox.sent.clear()

    res = visitor.post(f"{quote_page(first)}/accept", json=YES)
    assert res.status_code == 200, res.text
    queue.drain_answers()
    queue.drain_requests()

    mine = the_offer(winner)
    assert mine["status"] == "chosen"
    assert mine["contact"] == {
        "name": "École Jules-Ferry",
        "email": "direction@ecole.fr",
        "phone": "04 77 00 00 00",
        "address": "4 rue Jules-Ferry",
    }
    client = db.scalar(select(CrmClient).where(CrmClient.org_id == org_of(db, 1).id))
    assert client is not None
    assert (client.email, client.phone) == ("direction@ecole.fr", "04 77 00 00 00")
    assert client.address_line == "4 rue Jules-Ferry"
    told = next(m for m in outbox.sent if "accepté" in m.subject and "Entreprise" not in m.subject)
    assert "04 77 00 00 00" in told.body and "direction@ecole.fr" in told.body
    assert any(m.to == "direction@ecole.fr" and m.attachments for m in outbox.sent)

    lost = the_offer(other)
    assert (lost["status"], lost["contact"]) == ("not_chosen", None)
    assert {(p["key"], p["place"], p["among"]) for p in lost["places"]} >= {("price", 2, 2)}
    quote = db.scalar(select(Quote).where(Quote.org_id == org_of(db, 2).id))
    assert quote is not None
    db.refresh(quote)
    assert (quote.stage, quote.lost_reason) == ("lost", "competitor")
    mail = next(m for m in outbox.sent if m.to == "contact2@exemple.fr")
    assert "une autre entreprise" in mail.subject and "Le prix : 2e sur 2" in mail.body
    assert "Entreprise 1" not in mail.body and "2 000" not in mail.body
    assert the_offer(late)["status"] == "ended"  # invited, it had not answered: no e-mail
    assert not [m for m in outbox.sent if m.to == "contact3@exemple.fr"]

    shown = page(visitor, token)
    assert shown["status"] == "chosen"
    assert [(o["company"], o["state"]) for o in shown["offers"]] == [
        ("Entreprise 1", "accepted"),
        ("Entreprise 2", "over"),
    ]
    again = visitor.post(f"{quote_page(second)}/accept", json=YES)
    assert again.status_code == 409


def test_two_quotes_are_never_both_accepted(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    one, two = cleaner(make_client, outbox, db, 1), cleaner(make_client, outbox, db, 2)
    token = ask(visitor, queue, outbox)
    quoted(one, queue, 200000)
    quoted(two, queue, 230000)
    first, second = page(visitor, token)["offers"]
    assert visitor.post(f"{quote_page(first)}/accept", json=YES).status_code == 200
    # before the worker closed the others
    res = visitor.post(f"{quote_page(second)}/accept", json=YES)
    assert (res.status_code, res.json()["error"]["code"]) == (409, "request_over")
    db.expire_all()
    assert sorted(db.scalars(select(Quote.stage))) == ["accepted", "sent"]


def test_refusing_one_calls_the_next_company(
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
    token = ask(visitor, queue, outbox)
    quoted(first, queue, 200000)
    [offer] = page(visitor, token)["offers"]
    res = visitor.post(f"{quote_page(offer)}/refuse", json={"reason": "price", "comment": ""})
    assert res.status_code == 200, res.text
    queue.drain_requests()
    assert the_offer(first)["status"] == "refused"
    assert the_offer(second)["status"] == "invited"
    shown = page(visitor, token)
    assert [o["state"] for o in shown["offers"]] == ["refused"]
    assert (shown["asked"], shown["waiting"]) == (2, 1)


def test_a_question_gives_the_company_where_to_answer(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    token = ask(visitor, queue, outbox)
    quoted(c, queue, 200000)
    [offer] = page(visitor, token)["offers"]
    res = visitor.post(f"{quote_page(offer)}/questions", json={"text": "Et les vitres hautes ?"})
    assert res.status_code == 201, res.text
    queue.drain_answers()
    mail = outbox.sent[-1]
    assert mail.to != "direction@ecole.fr" and "direction@ecole.fr" in mail.body


def test_a_quote_being_changed_says_so(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    token = ask(visitor, queue, outbox)
    quoted(c, queue, 200000)
    quote = db.scalars(select(Quote)).one()
    assert c.put(f"/crm/quotes/{quote.id}/stage", json={"stage": "draft"}).status_code == 200
    [offer] = page(visitor, token)["offers"]
    assert (offer["state"], offer["url"]) == ("updating", None)


def test_the_client_stops(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    token = ask(visitor, queue, outbox)
    quoted(c, queue, 200000)
    outbox.sent.clear()
    res = visitor.post(f"/client-requests/{token}/stop")
    assert (res.json()["status"], res.json()["end_reason"]) == ("closed", "client")
    queue.drain_requests()
    assert the_offer(c)["status"] == "ended"
    [mail] = outbox.sent
    assert mail.to == "contact1@exemple.fr" and "arrêté sa demande" in mail.body
    quote = db.scalars(select(Quote)).one()
    db.refresh(quote)
    assert (quote.stage, quote.lost_reason) == ("lost", "no_follow_up")
    assert visitor.post(f"/client-requests/{token}/stop").status_code == 200  # pressed twice
    [offer] = page(visitor, token)["offers"]
    assert offer["state"] == "over"


def test_thirty_days_end_it(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    conn: Connection,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    token = ask(visitor, queue, outbox)
    quoted(c, queue, 200000)
    outbox.sent.clear()
    sweep(conn, queue, outbox, timedelta(days=29))
    assert page(visitor, token)["status"] == "open"
    sweep(conn, queue, outbox, timedelta(days=32))
    shown = page(visitor, token)
    assert (shown["status"], shown["end_reason"]) == ("closed", "expired")
    assert sorted(m.to for m in outbox.sent) == ["contact1@exemple.fr", "direction@ecole.fr"]
    sweep(conn, queue, outbox, timedelta(days=33))
    assert len(outbox.sent) == 2  # told once


def test_an_e_mail_that_does_not_leave_is_tried_again(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    conn: Connection,
    model: Model,
) -> None:
    class Down:
        def send(self, email: Any) -> None:
            raise OSError("smtp down")

    c = cleaner(make_client, outbox, db)
    token = ask(visitor, queue, outbox)
    quoted(c, queue, 200000)
    outbox.sent.clear()
    visitor.post(f"/client-requests/{token}/stop")
    queue.drain_requests(Down())
    assert outbox.sent == [] and the_offer(c)["status"] == "ended"
    sweep(conn, queue, outbox, timedelta(minutes=15))
    assert [m.to for m in outbox.sent] == ["contact1@exemple.fr"]


def test_erasing_leaves_nothing_of_the_client(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    storage: MemoryStorage,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    res = visitor.post(
        "/client-requests",
        data={"text": "Nettoyage de notre école à Saint-Étienne, 1 200 m²."},
        files=[("files", ("classe.jpg", photo(), "image/jpeg"))],
    )
    queue.drain_request_reads()
    token = res.json()["token"]
    shown = {"token": token, **page(visitor, token)}
    visitor.post(f"/client-requests/{token}/code", json=draft(shown))
    visitor.post(f"/client-requests/{token}/confirm", json={"code": code_of(outbox)})
    queue.drain_requests()
    offer = the_offer(c)
    [given] = offer["files"]
    link = c.get(f"/crm/requests/{offer['id']}/files/{given['id']}")
    assert link.status_code == 200 and link.json()["url"]
    key = db.scalars(select(ClientRequestFile.storage_key)).one()

    assert visitor.delete(f"/client-requests/{token}").status_code == 204
    assert visitor.get(f"/client-requests/{token}").status_code == 404
    queue.drain_requests()
    left = latest_request(db)
    assert (left.text, left.name, left.email, left.phone, left.address_line) == (
        "",
        None,
        None,
        None,
        None,
    )
    assert left.status == "closed" and key not in storage.objects
    assert the_offer(c)["status"] == "ended"


def test_a_draft_erased_is_gone_at_once(
    visitor: TestClient, queue: FakeQueue, db: Session, model: Model
) -> None:
    shown = written(visitor, queue)
    assert visitor.delete(f"/client-requests/{shown['token']}").status_code == 204
    assert db.scalars(select(ClientRequest)).all() == []


def test_the_purge(
    make_client: Factory,
    visitor: TestClient,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    conn: Connection,
    model: Model,
) -> None:
    c = cleaner(make_client, outbox, db)
    written(visitor, queue)  # never confirmed
    token = ask(visitor, queue, outbox)
    quoted(c, queue, 200000)
    visitor.post(f"/client-requests/{token}/stop")
    sweep(conn, queue, outbox, timedelta(hours=25))
    db.expire_all()
    assert [r.status for r in db.scalars(select(ClientRequest))] == ["closed"]
    sweep(conn, queue, outbox, timedelta(days=91))
    db.expire_all()
    assert db.scalars(select(ClientRequest)).all() == []
    assert db.scalars(select(RequestOffer)).all() == []
    assert len(db.scalars(select(Quote)).all()) == 1  # the company keeps its quote
