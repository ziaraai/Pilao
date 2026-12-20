"""Sending the CRM invoices by e-mail and reminding the late ones (lot 3, ADR-060): nothing
leaves without the user's click, the texts are proposed and can be changed."""

from sqlalchemy.orm import Session

from tests.api.crm_helpers import (
    Factory,
    billing_ready,
    crm_company,
    invoice_client,
    issued,
    new_invoice,
    paris_today,
    ready_invoice,
)
from tests.conftest import FakeQueue, Outbox


def test_sending_attaches_the_pdf_and_marks_the_invoice(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = ready_invoice(c, queue)  # issued, file ready
    res = c.get(f"/crm/invoices/{inv['id']}/email", params={"purpose": "send"})
    assert res.status_code == 200, res.text
    draft = res.json()
    assert draft["subject"] == f"Facture {inv['number']} — Entreprise 1"
    assert "d'un montant de 175,00 € TTC" in draft["message"]
    assert draft["level"] is None
    before = len(outbox.sent)
    res = c.post(
        f"/crm/invoices/{inv['id']}/send",
        json={"to": "compta@tilleuls.fr", "subject": draft["subject"], "message": draft["message"]},
    )
    assert res.status_code == 200, res.text
    assert res.json()["state"] == "sent" and res.json()["sent_to"] == "compta@tilleuls.fr"
    assert res.json()["sent_how"] == "email"
    mail = outbox.sent[before]
    assert mail.to == "compta@tilleuls.fr" and mail.body == draft["message"]
    assert mail.attachments[0].filename == f"Facture {inv['number']} - Résidence Les Tilleuls.pdf"
    assert mail.attachments[0].mime == "application/pdf"
    assert mail.sender_name == "Entreprise 1 via Pilao" and mail.reply_to == "user1@example.fr"
    assert mail.bcc == "user1@example.fr"


def test_the_recipients_are_the_client_then_its_contacts(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    client = invoice_client(c, email="accueil@tilleuls.fr")
    c.post(
        f"/crm/clients/{client}/contacts", json={"name": "Léa Martin", "email": "lea@tilleuls.fr"}
    )
    inv = issued(c, new_invoice(c, client))
    draft = c.get(f"/crm/invoices/{inv['id']}/email", params={"purpose": "send"}).json()
    assert draft["to"] == "accueil@tilleuls.fr"
    assert [r["email"] for r in draft["recipients"]] == ["accueil@tilleuls.fr", "lea@tilleuls.fr"]


def test_nothing_is_sent_without_a_ready_file(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    before = len(outbox.sent)
    res = c.post(
        f"/crm/invoices/{inv['id']}/send", json={"to": "a@b.fr", "subject": "x", "message": "y"}
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_ready"
    assert len(outbox.sent) == before


def test_a_draft_is_not_sent(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    i = new_invoice(c, invoice_client(c))
    res = c.post(f"/crm/invoices/{i}/send", json={"to": "a@b.fr", "subject": "x", "message": "y"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_issued"


def test_reminders_go_up_a_level_and_are_kept(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = ready_invoice(c, queue)
    one = c.get(f"/crm/invoices/{inv['id']}/email", params={"purpose": "reminder"}).json()
    assert one["level"] == 1 and one["subject"].startswith("Rappel : facture")
    assert "175,00 € TTC" in one["message"]
    res = c.post(
        f"/crm/invoices/{inv['id']}/reminders",
        json={"to": "a@b.fr", "subject": one["subject"], "message": one["message"]},
    )
    assert res.status_code == 201, res.text
    two = c.get(f"/crm/invoices/{inv['id']}/email", params={"purpose": "reminder"}).json()
    assert two["level"] == 2 and "40 €" in two["message"]
    assert two["subject"].startswith("Deuxième relance : facture")
    assert "trois fois le taux d'intérêt légal" in two["message"]
    reminders = c.get(f"/crm/invoices/{inv['id']}").json()["reminders"]
    assert [(r["level"], r["sent_to"]) for r in reminders] == [(1, "a@b.fr")]


def test_no_reminder_for_a_paid_invoice(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = ready_invoice(c, queue)
    pay = {"paid_on": paris_today().isoformat(), "amount_cents": 17_500, "method": "cheque"}
    assert c.post(f"/crm/invoices/{inv['id']}/payments", json=pay).status_code == 201
    res = c.post(
        f"/crm/invoices/{inv['id']}/reminders",
        json={"to": "a@b.fr", "subject": "x", "message": "y"},
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "paid"


def test_a_failed_email_records_nothing(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = ready_invoice(c, queue)

    def down(_: object) -> None:
        from app.core.errors import ApiError

        raise ApiError(503, "email_unavailable", "L'e-mail n'a pas pu être envoyé : réessayez.")

    outbox.send = down  # type: ignore[method-assign]
    res = c.post(
        f"/crm/invoices/{inv['id']}/send", json={"to": "a@b.fr", "subject": "x", "message": "y"}
    )
    assert res.status_code == 503
    out = c.get(f"/crm/invoices/{inv['id']}").json()
    assert out["state"] == "issued" and out["sent_at"] is None


def test_marked_as_sent_on_chorus_pro(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    res = c.post(f"/crm/invoices/{inv['id']}/mark-sent", json={"how": "chorus"})
    assert res.status_code == 200, res.text
    assert (res.json()["state"], res.json()["sent_how"]) == ("sent", "chorus")


def test_the_mail_stays_in_its_company(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = ready_invoice(c, queue)
    c2 = crm_company(make_client, outbox, db, n=2)
    body = {"to": "a@b.fr", "subject": "x", "message": "y"}
    assert c2.get(f"/crm/invoices/{inv['id']}/email").status_code == 404
    assert c2.post(f"/crm/invoices/{inv['id']}/send", json=body).status_code == 404
    assert c2.post(f"/crm/invoices/{inv['id']}/reminders", json=body).status_code == 404
    assert (
        c2.post(f"/crm/invoices/{inv['id']}/mark-sent", json={"how": "manual"}).status_code == 404
    )
    assert c.get("/crm/invoices/" + str(inv["id"]) + "/email").status_code == 200
