"""The invoices of the contracts (lot 3, ADR-060): by hand for a period, and every night."""

from datetime import date

from sqlalchemy.orm import Session

from app.services import crm_invoice_sources
from tests.api.crm_helpers import Factory, crm_company, new_client
from tests.api.test_crm_contracts import new_contract
from tests.conftest import Outbox


def test_the_night_prepares_last_month(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    k = new_contract(
        c, new_client(c, "Résidence"), starts_on="2027-01-15", annual_price_cents=1_200_000
    )["id"]
    assert crm_invoice_sources.prepare_contracts(db, date(2027, 2, 1)) == 1
    inv = c.get("/crm/invoices", params={"contract_id": k}).json()["items"][0]
    out = c.get(f"/crm/invoices/{inv['id']}").json()
    assert (out["kind"], out["period_start"], out["period_end"]) == (
        "contract",
        "2027-01-15",
        "2027-01-31",
    )
    assert out["lines"][0]["price_cents"] == 54_839 and out["lines"][0]["vat_bp"] == 2000
    assert "17 jours sur 31" in out["lines"][0]["label"]
    assert out["lines"][0]["label"].startswith("Entretien des bureaux — contrat C-")
    assert "janvier 2027 (du 15/01 au 31/01, 17 jours sur 31)" in out["lines"][0]["label"]
    assert out["title"] == "Entretien des bureaux"
    assert out["note"] == "0 passage fait du 15/01/2027 au 31/01/2027"


def test_never_twice_even_after_a_deleted_draft(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    k = new_contract(c, new_client(c, "Résidence"), starts_on="2027-01-01")["id"]
    crm_invoice_sources.prepare_contracts(db, date(2027, 2, 1))
    assert crm_invoice_sources.prepare_contracts(db, date(2027, 2, 2)) == 0
    i = c.get("/crm/invoices", params={"contract_id": k}).json()["items"][0]["id"]
    assert c.delete(f"/crm/invoices/{i}").status_code == 204
    assert crm_invoice_sources.prepare_contracts(db, date(2027, 2, 3)) == 0
    assert c.post(f"/crm/contracts/{k}/invoices", json={"day": "2027-01-10"}).status_code == 201
    res = c.post(f"/crm/contracts/{k}/invoices", json={"day": "2027-01-20"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "period_billed"
    assert "01/01/2027 au 31/01/2027" in res.json()["error"]["message"]


def test_start_timing_quarterly(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    k = new_contract(
        c,
        new_client(c, "Résidence"),
        starts_on="2027-01-01",
        billing="quarterly",
        billing_timing="start",
        annual_price_cents=1_200_000,
    )["id"]
    crm_invoice_sources.prepare_contracts(db, date(2027, 1, 1))
    out = c.get("/crm/invoices", params={"contract_id": k}).json()["items"]
    assert len(out) == 1 and out[0]["total_ht_cents"] == 300_000
    one = c.get(f"/crm/invoices/{out[0]['id']}").json()
    assert "1er trimestre 2027" in one["lines"][0]["label"]
    assert one["note"] == "0 passage prévu du 01/01/2027 au 31/03/2027"


def test_paused_stopped_and_ended_contracts_get_nothing(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    cl = new_client(c, "Résidence")
    new_contract(c, cl, starts_on="2027-01-01", status="paused")
    new_contract(c, cl, starts_on="2027-01-01", status="stopped")
    new_contract(c, cl, starts_on="2026-01-01", ends_on="2026-12-31", tacit_renewal=False)
    assert crm_invoice_sources.prepare_contracts(db, date(2027, 2, 1)) == 0


def test_by_hand_a_paused_contract_yes_a_stopped_one_no(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    cl = new_client(c, "Résidence")
    paused = new_contract(c, cl, starts_on="2027-01-01", status="paused")["id"]
    stopped = new_contract(c, cl, starts_on="2027-01-01", status="stopped")["id"]
    ok = c.post(f"/crm/contracts/{paused}/invoices", json={"day": "2027-01-10"})
    assert ok.status_code == 201 and ok.json()["status"] == "draft"
    res = c.post(f"/crm/contracts/{stopped}/invoices", json={"day": "2027-01-10"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "contract_stopped"


def test_a_day_out_of_the_contract_is_refused(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    k = new_contract(c, new_client(c, "Résidence"), starts_on="2027-03-01")["id"]
    res = c.post(f"/crm/contracts/{k}/invoices", json={"day": "2027-01-10"})
    assert res.status_code == 422 and res.json()["error"]["code"] == "out_of_contract"


def test_contract_invoices_stay_in_their_company(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    k = new_contract(c, new_client(c, "Résidence"), starts_on="2027-01-01")["id"]
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.post(f"/crm/contracts/{k}/invoices", json={"day": "2027-01-10"}).status_code == 404


def test_contract_invoices_need_the_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("veille", "reponse"))
    res = c.post(
        "/crm/contracts/00000000-0000-0000-0000-000000000000/invoices", json={"day": "2027-01-10"}
    )
    assert res.json()["error"]["code"] == "module_disabled"
