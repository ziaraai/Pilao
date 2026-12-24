"""CRM lot 4 (ADR-061): the bon de commande (Word, PDF) and sending it on a click."""

from datetime import timedelta

from sqlalchemy.orm import Session

from tests.api.crm_helpers import (
    Factory,
    PdfFake,
    crm_company,
    new_product,
    new_supplier,
    paris_today,
    placed_order,
)
from tests.conftest import FakeQueue, MemoryStorage, Outbox

COMPANY = {
    "name": "Entreprise 1",
    "address_line": "12 rue des Lilas",
    "postal_code": "69003",
    "city": "Lyon",
    "signatory_name": "Karim Benali",
}


def test_order_file_then_email(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue, storage: MemoryStorage
) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/profile/company", json=COMPANY)
    oid = placed_order(c, [(new_product(c), "12", 1860)])
    queue.drain_order_files(PdfFake())
    order = c.get(f"/crm/orders/{oid}").json()
    assert order["file_status"] == "ready"
    number = order["number"]
    res = c.post(f"/crm/orders/{oid}/download", json={"format": "pdf"})
    assert res.status_code == 200 and res.json()["url"]
    assert c.get(f"/files/{res.json()['file_id']}/view").json()["shown"] == "pages"
    assert c.post(f"/crm/orders/{oid}/download", json={"format": "docx"}).status_code == 200
    draft = c.get(f"/crm/orders/{oid}/email").json()
    wished = (paris_today() + timedelta(days=3)).strftime("%d/%m/%Y")
    assert draft["to"] == "commandes@hygiene-pro.fr"
    assert draft["subject"] == f"Commande {number} — Entreprise 1"
    assert draft["message"] == (
        f"Bonjour,\n\nVeuillez trouver ci-joint notre bon de commande {number}, à livrer le "
        f"{wished} à l'adresse : 12 rue des Lilas, 69003 Lyon.\nMerci de rappeler ce numéro "
        "sur le bon de livraison et la facture.\n\nCordialement,\nKarim Benali\nEntreprise 1"
    )
    before = len(outbox.sent)
    res = c.post(
        f"/crm/orders/{oid}/send",
        json={"to": "achats@hygiene-pro.fr", "subject": draft["subject"], "message": "Merci"},
    )
    assert res.status_code == 200, res.text
    assert (res.json()["sent_how"], res.json()["sent_to"]) == ("email", "achats@hygiene-pro.fr")
    assert res.json()["sent_at"]
    mail = outbox.sent[before]
    assert mail.to == "achats@hygiene-pro.fr" and mail.body == "Merci"
    assert mail.attachments[0].filename == f"Bon de commande {number} - Hygiène Pro.pdf"
    assert mail.sender_name == "Entreprise 1 via Pilao"
    assert mail.reply_to == "user1@example.fr" and mail.bcc == "user1@example.fr"


def test_without_a_date_the_message_says_only_the_address(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/profile/company", json=COMPANY)
    oid = placed_order(c, [(new_product(c), "12", 1860)])
    c.put(f"/crm/orders/{oid}/terms", json={"expected_on": None, "note": None})
    message = c.get(f"/crm/orders/{oid}/email").json()["message"]
    assert "à livrer à l'adresse : 12 rue des Lilas, 69003 Lyon." in message


def test_send_waits_for_the_pdf(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    oid = placed_order(c, [(new_product(c), "12", 1860)])
    before = len(outbox.sent)
    res = c.post(f"/crm/orders/{oid}/send", json={"to": "a@b.fr", "subject": "x", "message": "y"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_ready"
    assert c.post(f"/crm/orders/{oid}/download", json={"format": "pdf"}).status_code == 409
    assert len(outbox.sent) == before


def test_a_draft_is_not_sent(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    oid = c.post("/crm/orders", json={"supplier_id": new_supplier(c)}).json()["id"]
    res = c.post(f"/crm/orders/{oid}/send", json={"to": "a@b.fr", "subject": "x", "message": "y"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_placed"
    assert c.get(f"/crm/orders/{oid}/email").status_code == 409


def test_a_failed_pdf_is_made_again(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    oid = placed_order(c, [(new_product(c), "12", 1860)])
    queue.drain_order_files(PdfFake(RuntimeError("boom")))
    order = c.get(f"/crm/orders/{oid}").json()
    assert order["file_status"] == "error" and order["file_error"]
    res = c.post(f"/crm/orders/{oid}/file")
    assert res.status_code == 200 and res.json()["file_status"] == "making"
    queue.drain_order_files(PdfFake())
    assert c.get(f"/crm/orders/{oid}").json()["file_status"] == "ready"
    assert c.post(f"/crm/orders/{oid}/file").status_code == 409  # nothing to make again


def test_ordered_other(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    oid = placed_order(c, [(new_product(c), "12", 1860)])
    before = len(outbox.sent)
    res = c.post(f"/crm/orders/{oid}/ordered-other")
    assert res.status_code == 200 and res.json()["sent_how"] == "other"
    assert res.json()["sent_at"] and len(outbox.sent) == before


def test_another_company_gets_no_file(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c1 = crm_company(make_client, outbox, db)
    oid = placed_order(c1, [(new_product(c1), "12", 1860)])
    queue.drain_order_files(PdfFake())
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.post(f"/crm/orders/{oid}/download", json={"format": "pdf"}).status_code == 404
    assert c2.get(f"/crm/orders/{oid}/email").status_code == 404
    body = {"to": "a@b.fr", "subject": "x", "message": "y"}
    assert c2.post(f"/crm/orders/{oid}/send", json=body).status_code == 404
    assert c2.post(f"/crm/orders/{oid}/ordered-other").status_code == 404
    assert c2.post(f"/crm/orders/{oid}/file").status_code == 404
