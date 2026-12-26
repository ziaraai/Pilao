"""A quote sent by e-mail (ADR-077): the text is proposed, the PDF goes with it, and nothing
leaves without its file."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog
from tests.api.crm_helpers import Factory, crm_company, new_client
from tests.api.test_crm_quotes import consultation_quote, lump, new_quote, stage
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db)


MAIL = {"to": "syndic@tilleuls.example", "subject": "Devis", "message": "Bonjour"}


def test_a_quote_leaves_with_its_pdf(
    c: TestClient, outbox: Outbox, queue: FakeQueue, converter: FakeConverter, db: Session
) -> None:
    client = new_client(c, "Résidence Les Tilleuls", email="syndic@tilleuls.example")
    quote = new_quote(c, client, lump(93_600), title="Vitres")
    before = len(outbox.sent)
    res = c.post(f"/crm/quotes/{quote['id']}/send", json=MAIL)
    assert res.status_code == 409 and len(outbox.sent) == before  # its PDF is being made
    queue.drain_quotes(converter)
    draft = c.get(f"/crm/quotes/{quote['id']}/email").json()
    assert draft["to"] == "syndic@tilleuls.example"
    assert draft["subject"] == f"Devis {quote['number']} — Entreprise 1"
    assert "« Vitres », d'un montant de 936,00 € HT" in draft["message"]
    assert "valable jusqu'au" in draft["message"]
    body = {k: draft[k] for k in ("to", "subject", "message")}
    res = c.post(f"/crm/quotes/{quote['id']}/send", json=body)
    assert res.status_code == 200, res.text
    assert (res.json()["stage"], res.json()["sent_to"]) == ("sent", "syndic@tilleuls.example")
    mail = outbox.sent[-1]
    assert mail.to == "syndic@tilleuls.example"
    before_link, after_link = draft["message"].split("[lien du devis]")  # ADR-093
    assert mail.body.startswith(before_link) and mail.body.endswith(after_link)
    assert mail.body.removeprefix(before_link).startswith("http://localhost:3000/d/")
    assert [a.filename for a in mail.attachments] == [f"Devis {quote['number']}.pdf"]
    assert mail.reply_to == mail.bcc == "user1@example.fr"
    assert mail.sender_name == "Entreprise 1 via Pilao"
    log = db.scalars(select(AuditLog).where(AuditLog.action == "send")).one()
    assert log.meta["to"] == "syndic@tilleuls.example"


def test_sent_again_an_accepted_quote_stays_accepted(
    c: TestClient, queue: FakeQueue, converter: FakeConverter
) -> None:
    quote = new_quote(c, new_client(c, "Dupont"), lump(10_000))
    queue.drain_quotes(converter)
    assert stage(c, quote["id"], "accepted").status_code == 200
    res = c.post(f"/crm/quotes/{quote['id']}/send", json=MAIL)
    assert res.json()["stage"] == "accepted" and res.json()["sent_to"] == MAIL["to"]


def test_the_quote_of_a_consultation_goes_to_its_contact(
    c: TestClient, queue: FakeQueue, converter: FakeConverter, outbox: Outbox
) -> None:
    bid = consultation_quote(c, queue, converter, "Bâtisseurs du Rhône")
    fields = {"contact_name": "Léa Martin", "contact_email": "lea@batisseurs.example"}
    assert c.patch(f"/bids/{bid}", json=fields).status_code == 200
    quote = c.get("/crm/quotes").json()["items"][0]
    draft = c.get(f"/crm/quotes/{quote['id']}/email").json()
    assert draft["to"] == "lea@batisseurs.example"
    assert c.post(f"/crm/quotes/{quote['id']}/send", json={**MAIL, "to": draft["to"]}).is_success
    assert outbox.sent[-1].attachments[0].filename.endswith(".pdf")


def test_only_the_company_and_only_with_the_prices(
    c: TestClient, make_client: Factory, outbox: Outbox, db: Session
) -> None:
    quote = new_quote(c, new_client(c, "Dupont"), lump(10_000))
    other = crm_company(make_client, outbox, db, 2)
    assert other.get(f"/crm/quotes/{quote['id']}/email").status_code == 404
    assert other.post(f"/crm/quotes/{quote['id']}/send", json=MAIL).status_code == 404
    colleague = colleague_of(c, make_client, outbox, sees_prices=False)
    assert colleague.post(f"/crm/quotes/{quote['id']}/send", json=MAIL).status_code == 403
