"""The invoices of the CRM (lot 3, ADR-060): drafts, their totals and missing mentions, the list."""

import uuid

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.models import CrmInvoice
from tests.api.crm_helpers import (
    BILLING,
    LINES,
    Factory,
    billing_ready,
    crm_company,
    invoice_client,
    new_client,
    new_invoice,
)
from tests.conftest import Outbox


def test_a_free_invoice_is_a_draft_with_its_totals(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = c.get(f"/crm/invoices/{new_invoice(c, invoice_client(c), title='Remise en état')}").json()
    assert (inv["kind"], inv["state"], inv["number"]) == ("free", "draft", None)
    assert inv["vat"] == [
        {"vat_bp": 2000, "base_cents": 10_000, "vat_cents": 2_000},
        {"vat_bp": 1000, "base_cents": 5_000, "vat_cents": 500},
    ]
    assert (inv["total_ht_cents"], inv["total_ttc_cents"]) == (15_000, 17_500)
    assert inv["missing"] == []
    assert inv["lines"][1]["quantity"] == "2" and inv["lines"][1]["total_cents"] == 5_000


def test_missing_mentions_lead_to_where_they_are_typed(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    cl = new_client(c, "Résidence Les Tilleuls")
    missing = c.get(f"/crm/invoices/{new_invoice(c, cl)}").json()["missing"]
    hrefs = {m["key"]: m["href"] for m in missing}
    assert hrefs["vat_number"] == "/profil?onglet=facturation"
    assert hrefs["client_siren"] == f"/crm/clients/{cl}"
    assert hrefs["company_address"] == "/profil?onglet=identite"


def test_a_draft_changes_and_is_deleted(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    cl = invoice_client(c)
    i = new_invoice(c, cl)
    res = c.put(f"/crm/invoices/{i}", json={"client_id": cl, "title": "Vitres", "lines": LINES[:1]})
    assert res.json()["total_ttc_cents"] == 12_000
    assert c.delete(f"/crm/invoices/{i}").status_code == 204
    assert c.get(f"/crm/invoices/{i}").status_code == 404


def test_bad_drafts_are_refused(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    cl = invoice_client(c)
    other = new_client(c, "Autre")
    site = c.post(f"/crm/clients/{other}/sites", json={"name": "Dépôt"}).json()["id"]
    body = {"client_id": cl, "title": "X", "lines": LINES}
    assert c.post("/crm/invoices", json={**body, "site_id": site}).status_code == 422
    period = {"period_start": "2027-02-01", "period_end": "2027-01-31"}
    assert c.post("/crm/invoices", json={**body, **period}).status_code == 422
    assert c.post("/crm/invoices", json={**body, "lines": []}).status_code == 422
    assert c.post("/crm/invoices", json={**body, "lines": LINES * 51}).status_code == 422
    c.delete(f"/crm/clients/{other}")
    res = c.post("/crm/invoices", json={**body, "client_id": other})
    assert res.status_code == 409 and res.json()["error"]["code"] == "client_archived"


def test_an_issued_invoice_never_changes(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    cl = invoice_client(c)
    i = new_invoice(c, cl)
    db.execute(update(CrmInvoice).where(CrmInvoice.id == uuid.UUID(i)).values(status="issued"))
    db.commit()
    res = c.put(f"/crm/invoices/{i}", json={"client_id": cl, "title": "X", "lines": LINES})
    assert res.status_code == 409 and res.json()["error"]["code"] == "invoice_issued"
    assert c.delete(f"/crm/invoices/{i}").status_code == 409


def test_franchise_and_reverse_charge_put_lines_at_zero(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/crm/billing-settings", json={**BILLING, "vat_regime": "franchise"})
    inv = c.get(f"/crm/invoices/{new_invoice(c, invoice_client(c))}").json()
    assert inv["total_vat_cents"] == 0
    c.put("/crm/billing-settings", json=BILLING)
    i = new_invoice(c, invoice_client(c, "Autre", siret=None), reverse_charge=True)
    assert c.get(f"/crm/invoices/{i}").json()["total_vat_cents"] == 0


def test_the_list_counts_and_filters(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    cl = invoice_client(c)
    new_invoice(c, cl, title="Vitres")
    new_invoice(c, cl, title="Moquette")
    out = c.get("/crm/invoices", params={"filter": "draft"}).json()
    assert out["stats"]["draft_count"] == 2 and out["stats"]["draft_ht_cents"] == 30_000
    found = c.get("/crm/invoices", params={"q": "moq"}).json()["items"]
    assert [i["title"] for i in found] == ["Moquette"]
    assert c.get("/crm/invoices", params={"filter": "paid"}).json()["items"] == []
    assert len(c.get("/crm/invoices", params={"client_id": cl}).json()["items"]) == 2


def test_invoices_stay_in_their_company(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    i = new_invoice(c, invoice_client(c))
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get("/crm/invoices").json()["items"] == []
    assert c2.get(f"/crm/invoices/{i}").status_code == 404
    assert c2.delete(f"/crm/invoices/{i}").status_code == 404
    cl2 = invoice_client(c2)
    res = c2.put(f"/crm/invoices/{i}", json={"client_id": cl2, "title": "X", "lines": LINES})
    assert res.status_code == 404


def test_invoices_need_the_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("veille",))
    assert c.get("/crm/invoices").json()["error"]["code"] == "module_disabled"
