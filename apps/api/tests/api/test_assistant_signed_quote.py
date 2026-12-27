"""« Affiche-moi le devis signé » (ADR-097): the copy the client signed online opens, or Pilao
says why there is none; the link for the client and their questions, from the conversation."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Quote
from app.domain import assistant
from tests.api.crm_helpers import Factory, crm_company, new_client, public_client
from tests.api.test_assistant_tools import ALL, talk, use
from tests.api.test_crm_quotes import lump, new_quote, stage
from tests.api.test_price_right import colleague_of
from tests.api.test_quote_page import CLIENT, YES, RealPdf, mailed
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


def sent(c: TestClient, queue: FakeQueue, outbox: Outbox, name: str) -> tuple[str, str]:
    """A quote of this client sent by e-mail: its id, and the client's page."""
    client = new_client(c, name, email=CLIENT)
    quote = str(new_quote(c, client, lump(93_600), title="Vitres")["id"])
    queue.drain_quotes(RealPdf())
    return quote, f"/quote-page/{mailed(c, quote, outbox)}"


def signed_file(c: TestClient, quote: str) -> str:
    return str(c.get(f"/crm/quotes/{quote}").json()["client"]["signed_file_id"])


def pdf(db: Session, quote: str) -> str:
    return f"/fichier/{db.scalars(select(Quote.file_id).where(Quote.id == uuid.UUID(quote))).one()}"


@pytest.mark.parametrize(
    ("said", "wanted"),
    [
        ("le devis signé", True),
        ("le devis signé par le client Dupont", True),
        ("la copie signée de Dupont", True),
        ("Dupont signe", True),  # as speech may be written
        ("le devis Dupont", False),
        ("le devis non signé de Dupont", False),
        ("le devis pas encore signé", False),
        ("Signature Conseil", False),
    ],
)
def test_the_signed_copy_is_heard_in_the_words(said: str, wanted: bool) -> None:
    assert assistant.signed_said(said) is wanted


def test_the_name_is_left_when_the_signature_is_taken_off() -> None:
    assert assistant.unsigned("le devis signé par le client Dupont") == "le devis Dupont"
    assert assistant.unsigned("la copie signée du devis D-2026-0001") == "du devis D-2026-0001"
    assert assistant.unsigned("r-1a2b3c4d") == "r-1a2b3c4d"


def test_the_signed_quote_opens(
    c: TestClient, make_client: Factory, queue: FakeQueue, outbox: Outbox, db: Session
) -> None:
    quote, page = sent(c, queue, outbox, "Dupont SA")
    phone = public_client(make_client)
    assert phone.post(f"{page}/accept", json=YES).status_code == 200
    making = use(c, "find", what="le devis signé Dupont")
    assert making["ok"] and making["open"] == f"/crm/devis/{quote}"
    assert "copie signée se prépare" in making["facts"]["a_savoir"]
    queue.drain_answers()
    copy = f"/fichier/{signed_file(c, quote)}"
    ways: list[tuple[str, dict[str, Any]]] = [
        ("find", {"what": "le devis signé Dupont"}),
        ("find", {"what": "Dupont", "kind": "quote", "signed": True}),
        ("open_file", {"what": "le devis signé par le client Dupont"}),
        ("open_file", {"what": "Dupont", "signed": True}),
        ("open_file", {"what": "Dupont", "kind": "quote", "piece": "la copie signée"}),
        ("find", {"what": "le devis signé"}),  # the only one signed
    ]
    for tool, args in ways:
        out = use(c, tool, **args)
        assert out["ok"] and out["open"] == copy, (tool, args, out)
        assert "Amélie Lefèvre" in out["facts"]["signature"]
        assert out["cards"][0]["href"] == f"/crm/devis/{quote}"
    # without « signé », the quote as it was sent
    assert use(c, "find", what="le devis Dupont")["open"] == pdf(db, quote)


def test_among_several_quotes_the_signed_one(
    c: TestClient, make_client: Factory, queue: FakeQueue, outbox: Outbox
) -> None:
    phone = public_client(make_client)
    first, page = sent(c, queue, outbox, "Dupont SA")
    client = c.get(f"/crm/quotes/{first}").json()["client_id"]
    new_quote(c, client, lump(50_000), title="Remise en état")
    phone.post(f"{page}/accept", json=YES)
    queue.drain_answers()
    out = use(c, "find", what="le devis signé de Dupont")
    assert out["open"] == f"/fichier/{signed_file(c, first)}"
    other, page = sent(c, queue, outbox, "Martin")
    phone.post(f"{page}/accept", json=YES)
    queue.drain_answers()
    which = use(c, "find", what="le devis signé")
    assert not which["ok"] and which["open"] is None
    assert {card["href"] for card in which["cards"]} == {
        f"/crm/devis/{first}",
        f"/crm/devis/{other}",
    }


def test_no_signed_copy_opens_the_quote_and_says_why(
    c: TestClient, queue: FakeQueue, outbox: Outbox, db: Session
) -> None:
    none = use(c, "find", what="le devis signé")
    assert not none["ok"] and "Aucun devis" in none["facts"]["a_demander"]
    quote, _ = sent(c, queue, outbox, "Dupont SA")
    waiting = use(c, "find", what="le devis signé Dupont")
    assert waiting["ok"] and waiting["open"] == pdf(db, quote)
    assert "n'a pas encore signé" in waiting["facts"]["a_savoir"]
    assert stage(c, quote, "accepted").status_code == 200
    by_hand = use(c, "find", what="le devis signé Dupont")
    assert by_hand["open"] == pdf(db, quote)
    assert "sans signature en ligne" in by_hand["facts"]["a_savoir"]


def test_the_link_of_the_client_is_a_card_and_never_written(
    c: TestClient, make_client: Factory, queue: FakeQueue, outbox: Outbox
) -> None:
    quote = str(new_quote(c, new_client(c, "Dupont"), lump(10_000), title="Vitres")["id"])
    early = use(c, "change_quote", what="Dupont", step="link")
    assert not early["ok"], early  # its PDF is not made yet
    queue.drain_quotes(RealPdf())
    out = use(c, "change_quote", what="Dupont", step="link")
    assert out["ok"], out
    (card,) = [x for x in out["cards"] if x["kind"] == "share"]
    assert (card["id"], card["href"]) == (quote, f"/crm/devis/{quote}")
    assert "/d/" not in str(out)  # the address is made when the person touches the button
    assert c.get(f"/crm/quotes/{quote}").json()["stage"] == "draft"


def test_the_questions_of_the_client_are_noted_answered(
    c: TestClient, make_client: Factory, queue: FakeQueue, outbox: Outbox
) -> None:
    quote, page = sent(c, queue, outbox, "Dupont SA")
    nothing = use(c, "change_quote", what="Dupont", step="answered")
    assert not nothing["ok"] and "aucune question" in nothing["facts"]["a_demander"]
    public_client(make_client).post(f"{page}/questions", json={"text": "Quand commencez-vous ?"})
    out = use(c, "change_quote", what="Dupont", step="answered")
    assert out["ok"], out
    (asked,) = c.get(f"/crm/quotes/{quote}").json()["client"]["questions"]
    assert asked["answered_at"]


def test_without_the_prices_no_signed_quote(
    c: TestClient, make_client: Factory, queue: FakeQueue, outbox: Outbox
) -> None:
    sent(c, queue, outbox, "Dupont SA")
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    refused = use(office, "open_file", what="le devis signé Dupont")
    assert (refused["ok"], refused["open"], refused["cards"]) == (False, None, [])
    found = use(office, "find", what="le devis signé Dupont")  # the client, as without « signé »
    assert found["open"].startswith("/crm/clients/") and "€" not in str(found)
