"""An e-mail sent by the assistant (ADR-077): the exact document and address are asked, only the
person's own « oui » lets it go, once; a document without its file leaves with it."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import AssistantEntry, Quote
from tests.api.assistant_helpers import says
from tests.api.crm_helpers import (
    ArchiveFake,
    Factory,
    PdfFake,
    billing_ready,
    crm_company,
    invoice_client,
    new_client,
    new_invoice,
    new_supplier,
    ready_invoice,
)
from tests.api.test_assistant_tools import ALL, offered, talk, use
from tests.api.test_crm_quotes import lump, new_quote
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox

SYNDIC = "syndic@tilleuls.example"


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


def mails(outbox: Outbox) -> list[Any]:
    return [m for m in outbox.sent if m.attachments]


def ready_quote(c: TestClient, queue: FakeQueue, converter: FakeConverter, **client: Any) -> Any:
    quote = new_quote(c, new_client(c, "Tilleuls", **client), lump(93_600), title="Vitres")
    queue.drain_quotes(converter)
    return quote


def test_a_quote_leaves_after_the_yes_and_once(
    c: TestClient, outbox: Outbox, queue: FakeQueue, converter: FakeConverter, db: Session
) -> None:
    quote = ready_quote(c, queue, converter, email=SYNDIC)
    talk_id = talk(c)
    says(db, talk_id, "oui envoie le devis des Tilleuls")  # an order is not yet the yes
    asked = use(c, "send_document", talk_id, what="Tilleuls", kind="quote")
    assert not asked["ok"] and asked["open"] is None
    question = asked["facts"]["a_demander"]
    assert quote["number"] in question and "936,00 € HT" in question and SYNDIC in question
    assert not use(c, "send_document", talk_id, what="Tilleuls", kind="quote")["ok"]
    assert mails(outbox) == []  # the model cannot say yes by itself
    says(db, talk_id, "Oui vas-y")
    out = use(c, "send_document", talk_id, what="Tilleuls", kind="quote")
    assert out["ok"], out
    assert (out["facts"]["envoye_a"], out["open"]) == (SYNDIC, f"/crm/devis/{quote['id']}")
    (mail,) = mails(outbox)
    assert mail.to == SYNDIC and quote["number"] in mail.subject
    assert c.get(f"/crm/quotes/{quote['id']}").json()["stage"] == "sent"
    again = use(c, "send_document", talk_id, what="Tilleuls", kind="quote")
    assert not again["ok"] and "déjà envoyé" in again["facts"]["a_demander"]
    assert len(mails(outbox)) == 1


def test_a_yes_is_for_one_address_and_one_amount(
    c: TestClient, outbox: Outbox, queue: FakeQueue, converter: FakeConverter, db: Session
) -> None:
    ready_quote(c, queue, converter, email=SYNDIC)
    talk_id = talk(c)
    use(c, "send_document", talk_id, what="Tilleuls", kind="quote")
    says(db, talk_id, "oui")
    other = use(c, "send_document", talk_id, what="Tilleuls", kind="quote", to="x@autre.example")
    assert not other["ok"] and "x@autre.example" in other["facts"]["a_demander"]
    said = {"what": "Tilleuls", "kind": "quote", "note": "Je passe vous voir jeudi."}
    assert not use(c, "send_document", talk_id, **said)["ok"] and mails(outbox) == []
    says(db, talk_id, "ok")
    assert use(c, "send_document", talk_id, **said)["ok"]
    assert "Je passe vous voir jeudi.\n\nCordialement," in mails(outbox)[0].body


def test_no_address_is_asked_then_kept(
    c: TestClient, outbox: Outbox, queue: FakeQueue, converter: FakeConverter, db: Session
) -> None:
    ready_quote(c, queue, converter)
    talk_id = talk(c)
    out = use(c, "send_document", talk_id, what="Tilleuls", kind="quote")
    assert not out["ok"] and "adresse" in out["facts"]["a_demander"]
    said = {"what": "Tilleuls", "kind": "quote", "to": SYNDIC}
    use(c, "send_document", talk_id, **said)
    says(db, talk_id)
    assert use(c, "send_document", talk_id, **said)["ok"]
    (client,) = c.get("/crm/clients").json()
    assert c.get(f"/crm/clients/{client['id']}").json()["email"] == SYNDIC
    wrong = use(c, "send_document", talk_id, what="Tilleuls", kind="quote", to="Madame Inconnue")
    assert not wrong["ok"] and "Madame Inconnue" in wrong["facts"]["a_demander"]


def test_a_quote_just_drafted_leaves_with_its_file(
    c: TestClient, outbox: Outbox, queue: FakeQueue, converter: FakeConverter, db: Session
) -> None:
    quote = new_quote(c, new_client(c, "Tilleuls", email=SYNDIC), lump(93_600), title="Vitres")
    talk_id = talk(c)
    use(c, "send_document", talk_id, what="Tilleuls", kind="quote")
    says(db, talk_id)
    out = use(c, "send_document", talk_id, what="Tilleuls", kind="quote")
    assert out["ok"] and mails(outbox) == [] and "se prépare" in out["facts"]["fait"]
    assert c.get(f"/assistant/conversations/{talk_id}").json()["pending"] is True
    queue.drain_quotes(converter)
    assert [m.to for m in mails(outbox)] == [SYNDIC]
    history = c.get(f"/assistant/conversations/{talk_id}").json()
    assert history["pending"] is False
    assert history["entries"][-1]["text"] == f"Le devis {quote['number']} est parti à {SYNDIC}."
    assert history["entries"][-1]["follow"] is True


def test_a_quote_changed_meanwhile_does_not_leave(
    c: TestClient, outbox: Outbox, queue: FakeQueue, converter: FakeConverter, db: Session
) -> None:
    client = new_client(c, "Tilleuls", email=SYNDIC)
    quote = new_quote(c, client, lump(93_600), title="Vitres")
    talk_id = talk(c)
    use(c, "send_document", talk_id, what="Tilleuls", kind="quote")
    says(db, talk_id)
    use(c, "send_document", talk_id, what="Tilleuls", kind="quote")
    db.execute(Quote.__table__.update().values(status="ready"))
    body = {"client_id": client, "title": "Vitres", "lines": [lump(50_000)]}
    assert c.put(f"/crm/quotes/{quote['id']}", json=body).status_code == 200
    queue.drain_quotes(converter)
    assert mails(outbox) == []
    entries = c.get(f"/assistant/conversations/{talk_id}").json()["entries"]
    assert "n'est pas parti" in entries[-1]["text"]


def test_a_draft_invoice_is_issued_then_leaves(
    c: TestClient, outbox: Outbox, queue: FakeQueue, db: Session
) -> None:
    billing_ready(c)
    invoice = new_invoice(c, invoice_client(c, email=SYNDIC))
    talk_id = talk(c)
    asked = use(c, "send_document", talk_id, what="Tilleuls", kind="invoice")
    assert "J'émets la facture" in asked["facts"]["a_demander"]
    assert "175,00 € TTC" in asked["facts"]["a_demander"]
    assert c.get(f"/crm/invoices/{invoice}").json()["status"] == "draft"
    says(db, talk_id, "نعم")
    out = use(c, "send_document", talk_id, what="Tilleuls", kind="invoice")
    assert out["ok"], out
    assert c.get(f"/crm/invoices/{invoice}").json()["status"] == "issued"
    queue.drain_invoice_files(ArchiveFake())
    (mail,) = mails(outbox)
    number = c.get(f"/crm/invoices/{invoice}").json()["number"]
    assert mail.to == SYNDIC and number in mail.subject
    assert c.get(f"/crm/invoices/{invoice}").json()["sent_to"] == SYNDIC


def test_what_an_invoice_lacks_is_told(c: TestClient) -> None:
    new_invoice(c, invoice_client(c, email=SYNDIC))  # no billing settings
    out = use(c, "send_document", what="Tilleuls", kind="invoice")
    assert not out["ok"] and "il manque" in out["facts"]["a_demander"]


def test_a_late_invoice_is_reminded(
    c: TestClient, outbox: Outbox, queue: FakeQueue, db: Session
) -> None:
    billing_ready(c)
    invoice = ready_invoice(c, queue)
    talk_id = talk(c)
    said = {"what": invoice["number"], "reminder": True, "to": SYNDIC}
    asked = use(c, "send_document", talk_id, **said)
    assert "relance numéro 1" in asked["facts"]["a_demander"]
    says(db, talk_id)
    assert use(c, "send_document", talk_id, **said)["ok"]
    assert mails(outbox)[0].subject.startswith("Rappel")
    assert len(c.get(f"/crm/invoices/{invoice['id']}").json()["reminders"]) == 1


def test_the_mail_server_fails_the_yes_still_holds(
    c: TestClient,
    outbox: Outbox,
    queue: FakeQueue,
    converter: FakeConverter,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    quote = ready_quote(c, queue, converter, email=SYNDIC)
    talk_id = talk(c)
    use(c, "send_document", talk_id, what="Tilleuls", kind="quote")
    says(db, talk_id)
    send = outbox.send

    def down(_: object) -> None:
        raise ApiError(503, "email_unavailable", "L'e-mail n'a pas pu être envoyé : réessayez.")

    monkeypatch.setattr(outbox, "send", down)
    out = use(c, "send_document", talk_id, what="Tilleuls", kind="quote")
    assert not out["ok"] and "n'a pas pu" in out["facts"]["probleme"]
    assert c.get(f"/crm/quotes/{quote['id']}").json()["stage"] == "draft"
    monkeypatch.setattr(outbox, "send", send)
    assert use(c, "send_document", talk_id, what="Tilleuls", kind="quote")["ok"]


def test_an_order_is_placed_then_leaves(
    c: TestClient, outbox: Outbox, queue: FakeQueue, db: Session
) -> None:
    supplier = new_supplier(c)
    line = {"label": "Gants", "unit": "boîte", "quantity": "4", "unit_cost_cents": 500}
    order = c.post("/crm/orders", json={"supplier_id": supplier}).json()["id"]
    res = c.put(f"/crm/orders/{order}", json={"supplier_id": supplier, "lines": [line]})
    assert res.status_code == 200, res.text
    talk_id = talk(c)
    asked = use(c, "send_document", talk_id, what="Hygiène Pro", kind="order")
    assert "Je passe la commande" in asked["facts"]["a_demander"]
    assert "20,00 € HT" in asked["facts"]["a_demander"]
    says(db, talk_id)
    assert use(c, "send_document", talk_id, what="Hygiène Pro", kind="order")["ok"]
    queue.drain_order_files(PdfFake())
    assert [m.to for m in mails(outbox)] == ["commandes@hygiene-pro.fr"]


def test_the_question_forgets_nothing_in_the_journal(
    c: TestClient, queue: FakeQueue, converter: FakeConverter, db: Session
) -> None:
    ready_quote(c, queue, converter, email=SYNDIC)
    talk_id = talk(c)
    use(c, "send_document", talk_id, what="Tilleuls", kind="quote")
    says(db, talk_id)
    use(c, "send_document", talk_id, what="Tilleuls", kind="quote")
    rows = db.scalars(select(AssistantEntry).order_by(AssistantEntry.seq)).all()
    assert [(r.kind, r.ok) for r in rows] == [("tool", False), ("user", True), ("tool", True)]


def test_not_without_the_prices(
    c: TestClient, make_client: Factory, outbox: Outbox, db: Session
) -> None:
    assert "send_document" in offered(c)
    colleague = colleague_of(c, make_client, outbox, sees_prices=False)
    assert "send_document" not in offered(colleague)
