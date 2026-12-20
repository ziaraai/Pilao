"""Issuing an invoice (lot 3, ADR-060): its number, its frozen mentions, the refusals."""

from datetime import timedelta

from sqlalchemy.orm import Session

from tests.api.crm_helpers import (
    BILLING,
    LINES,
    Factory,
    billing_ready,
    crm_company,
    invoice_client,
    issued,
    new_invoice,
    paris_today,
)
from tests.conftest import FakeQueue, Outbox


def test_issuing_numbers_and_freezes_the_invoice(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    cl = invoice_client(c)
    year, today = paris_today().year, paris_today()
    first = issued(c, new_invoice(c, cl))
    assert first["number"] == f"F-{year}-0001" and first["state"] == "issued"
    assert first["issued_on"] == today.isoformat()
    assert first["due_on"] == (today + timedelta(days=30)).isoformat()
    assert first["file_status"] == "making" and len(queue.pending_invoice_files) == 1
    assert issued(c, new_invoice(c, cl))["number"] == f"F-{year}-0002"
    c.put(
        f"/crm/clients/{cl}",
        json={"kind": "company", "name": "Nouveau nom", "siret": "73282932000074"},
    )
    assert c.get(f"/crm/invoices/{first['id']}").json()["client_name"] == "Résidence Les Tilleuls"
    res = c.post(f"/crm/invoices/{first['id']}/issue")
    assert res.status_code == 409 and res.json()["error"]["code"] == "invoice_issued"


def test_issuing_is_refused_while_a_mention_is_missing(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    i = new_invoice(c, invoice_client(c))
    res = c.post(f"/crm/invoices/{i}/issue")
    assert res.status_code == 409 and res.json()["error"]["code"] == "mentions_missing"
    assert "n° de TVA intracommunautaire" in res.json()["error"]["message"]
    assert c.get(f"/crm/invoices/{i}").json()["number"] is None


def test_a_zero_invoice_is_not_issued(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    zero = [{**LINES[0], "price_cents": 0}]
    res = c.post(f"/crm/invoices/{new_invoice(c, invoice_client(c), lines=zero)}/issue")
    assert res.status_code == 422 and res.json()["error"]["code"] == "empty_invoice"


def test_the_number_starts_where_the_company_says(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    year = paris_today().year
    c.put("/crm/billing-settings", json={**BILLING, "start_seq": 118})
    assert issued(c, new_invoice(c, invoice_client(c)))["number"] == f"F-{year}-0118"
    res = c.put("/crm/billing-settings", json={**BILLING, "start_seq": 100})
    assert res.status_code == 422 and res.json()["error"]["code"] == "number_passed"
    assert f"F-{year}-0118" in res.json()["error"]["message"]
    c.put("/crm/billing-settings", json={**BILLING, "invoice_prefix": "FA", "start_seq": 118})
    other = invoice_client(c, "Autre", siret="40483304800022")
    assert issued(c, new_invoice(c, other))["number"] == f"FA-{year}-0119"


def test_an_issued_invoice_stays_issued_when_the_queue_is_down(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    queue.down = True
    inv = issued(c, new_invoice(c, invoice_client(c)))
    assert inv["state"] == "issued" and inv["file_status"] == "error"
    assert "refaites le fichier" in str(inv["file_error"])


def test_issuing_stays_in_its_company(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    i = new_invoice(c, invoice_client(c))
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.post(f"/crm/invoices/{i}/issue").status_code == 404
