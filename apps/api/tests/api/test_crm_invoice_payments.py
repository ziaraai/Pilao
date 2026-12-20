"""Payments, credit notes and copies of the CRM invoices (lot 3, ADR-060)."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog
from app.services import crm_invoice_sources
from tests.api.crm_helpers import (
    ArchiveFake,
    Factory,
    accepted_quote,
    billing_ready,
    crm_company,
    invoice_client,
    issued,
    new_invoice,
    paris_today,
)
from tests.api.test_crm_contracts import new_contract
from tests.api.test_exports import FakeConverter
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


def test_partial_then_full_payment(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))  # 175,00 € TTC
    pay = {"paid_on": paris_today().isoformat(), "method": "transfer"}
    res = c.post(f"/crm/invoices/{inv['id']}/payments", json={**pay, "amount_cents": 7_500})
    assert res.status_code == 201, res.text
    out = res.json()
    assert (out["state"], out["remaining_cents"]) == ("partly_paid", 10_000)
    res = c.post(f"/crm/invoices/{inv['id']}/payments", json={**pay, "amount_cents": 10_001})
    assert res.status_code == 422 and res.json()["error"]["code"] == "overpaid"
    assert "100,00 €" in res.json()["error"]["message"]
    out = c.post(f"/crm/invoices/{inv['id']}/payments", json={**pay, "amount_cents": 10_000}).json()
    assert out["state"] == "paid" and out["remaining_cents"] == 0
    assert c.get("/crm/invoices").json()["stats"]["collected_month_cents"] == 17_500
    res = c.delete(f"/crm/invoices/{inv['id']}/payments/{out['payments'][1]['id']}")
    assert res.status_code == 204
    assert c.get(f"/crm/invoices/{inv['id']}").json()["state"] == "partly_paid"
    log = db.scalars(select(AuditLog).where(AuditLog.action == "payment_deleted")).one()
    assert log.meta is not None and log.meta["amount_cents"] == 10_000


def test_a_payment_in_the_future_is_refused(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    tomorrow = (paris_today() + timedelta(days=1)).isoformat()
    res = c.post(
        f"/crm/invoices/{inv['id']}/payments",
        json={"paid_on": tomorrow, "amount_cents": 100, "method": "cheque"},
    )
    assert res.status_code == 422 and res.json()["error"]["code"] == "future_payment"


def test_a_draft_is_not_paid(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    i = new_invoice(c, invoice_client(c))
    res = c.post(
        f"/crm/invoices/{i}/payments",
        json={"paid_on": paris_today().isoformat(), "amount_cents": 100, "method": "cash"},
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_payable"


def test_an_avoir_cancels_the_invoice_then_a_copy_corrects_it(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    res = c.post(f"/crm/invoices/{inv['id']}/cancel")
    assert res.status_code == 201, res.text
    credit = res.json()
    assert credit["kind"] == "credit" and credit["number"] == f"AV-{paris_today().year}-0001"
    assert credit["total_ttc_cents"] == -17_500 and credit["credited_number"] == inv["number"]
    assert credit["title"] == f"Avoir sur la facture {inv['number']}"
    assert credit["due_on"] is None and credit["file_status"] == "making"
    assert {line["origin"] for line in credit["lines"]} == {"credit"}
    assert len(queue.pending_invoice_files) == 2  # the invoice's file, then the credit note's
    queue.drain_invoice_files(ArchiveFake())
    assert c.get(f"/crm/invoices/{credit['id']}").json()["file_status"] == "ready"
    again = c.get(f"/crm/invoices/{inv['id']}").json()
    assert again["state"] == "cancelled" and again["credit_note_id"] == credit["id"]
    assert c.post(f"/crm/invoices/{inv['id']}/cancel").status_code == 409
    copy = c.post(f"/crm/invoices/{inv['id']}/copy").json()
    assert copy["state"] == "draft" and copy["lines"] == inv["lines"] and copy["number"] is None
    res = c.post(f"/crm/invoices/{credit['id']}/copy")
    assert res.status_code == 409 and res.json()["error"]["code"] == "credit_note"
    res = c.post(f"/crm/invoices/{credit['id']}/cancel")
    assert res.status_code == 409 and res.json()["error"]["code"] == "credit_note"


def test_a_draft_is_deleted_not_cancelled(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    i = new_invoice(c, invoice_client(c))
    res = c.post(f"/crm/invoices/{i}/cancel")
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_issued"


def test_a_paid_invoice_is_not_cancelled_before_its_payments(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    res = c.post(
        f"/crm/invoices/{inv['id']}/payments",
        json={"paid_on": paris_today().isoformat(), "amount_cents": 100, "method": "cash"},
    )
    assert res.status_code == 201, res.text
    res = c.post(f"/crm/invoices/{inv['id']}/cancel")
    assert res.status_code == 409 and res.json()["error"]["code"] == "has_payments"
    assert "supprimez-les d'abord" in res.json()["error"]["message"]


def test_a_contract_period_is_copied_only_once_cancelled(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    k = new_contract(c, invoice_client(c), starts_on="2027-01-01")["id"]
    assert crm_invoice_sources.prepare_contracts(db, date(2027, 2, 1)) == 1
    inv = c.get("/crm/invoices", params={"contract_id": k}).json()["items"][0]
    res = c.post(f"/crm/invoices/{inv['id']}/copy")
    assert res.status_code == 409 and res.json()["error"]["code"] == "period_billed"
    first = issued(c, inv["id"])
    assert c.post(f"/crm/invoices/{first['id']}/cancel").status_code == 201
    copy = c.post(f"/crm/invoices/{first['id']}/copy")
    assert copy.status_code == 201, copy.text
    assert (copy.json()["kind"], copy.json()["period_start"]) == ("contract", "2027-01-01")
    assert copy.json()["contract_id"] == k


def test_a_quote_part_is_not_copied_beyond_the_quote(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue, converter: FakeConverter
) -> None:
    c = crm_company(make_client, outbox, db)
    q = accepted_quote(c, queue, converter, invoice_client(c))
    a = c.post(f"/crm/quotes/{q}/invoices", json={"part": "advance", "percent_bp": 8000}).json()
    res = c.post(f"/crm/invoices/{a['id']}/copy")
    assert res.status_code == 422 and res.json()["error"]["code"] == "too_much"


def test_payments_stay_in_their_company(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    c2 = crm_company(make_client, outbox, db, n=2)
    pay = {"paid_on": paris_today().isoformat(), "amount_cents": 1, "method": "cash"}
    assert c2.post(f"/crm/invoices/{inv['id']}/payments", json=pay).status_code == 404
    assert c2.post(f"/crm/invoices/{inv['id']}/cancel").status_code == 404
    assert c2.post(f"/crm/invoices/{inv['id']}/copy").status_code == 404
    paid = c.post(f"/crm/invoices/{inv['id']}/payments", json=pay).json()
    pid = paid["payments"][0]["id"]
    assert c2.delete(f"/crm/invoices/{inv['id']}/payments/{pid}").status_code == 404


def test_payments_need_the_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("veille", "reponse"))
    zero = "00000000-0000-0000-0000-000000000000"
    assert c.post(f"/crm/invoices/{zero}/cancel").json()["error"]["code"] == "module_disabled"
