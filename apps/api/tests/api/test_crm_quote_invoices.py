"""The invoices of an accepted quote (advance, progress, balance) and of a project for its clocked
time (lot 3, ADR-060)."""

from datetime import date

import pytest
from sqlalchemy.orm import Session

from tests.api.crm_helpers import (
    BILLING,
    Factory,
    accepted_quote,
    bare_project,
    billing_ready,
    clocked_visit,
    crm_company,
    invoice_client,
    issued,
    project_from_quote,
)
from tests.api.test_crm_dashboard import sent_quote
from tests.api.test_exports import FakeConverter
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


def test_advance_progress_and_balance_add_up_to_the_quote(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue, converter: FakeConverter
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    q = accepted_quote(
        c,
        queue,
        converter,
        invoice_client(c),
        lines=[
            {
                "label": "Remise en état",
                "unit": "forfait",
                "quantity": "1",
                "price_cents": 1_000_000,
            },
            {
                "label": "Option vitres",
                "unit": "forfait",
                "quantity": "1",
                "price_cents": 50_000,
                "option": True,
            },
        ],
    )
    a = c.post(f"/crm/quotes/{q}/invoices", json={"part": "advance", "percent_bp": 3000}).json()
    assert a["lines"][0]["label"].startswith("Acompte de 30 % du devis D-")
    assert a["total_ht_cents"] == 300_000 and a["kind"] == "quote"
    first = issued(c, a["id"])
    s = c.post(f"/crm/quotes/{q}/invoices", json={"part": "progress", "percent_bp": 6000}).json()
    assert s["total_ht_cents"] == 300_000
    assert s["lines"][0]["label"].startswith("Situation à 60 % du devis D-")
    issued(c, s["id"])
    b = c.post(f"/crm/quotes/{q}/invoices", json={"part": "balance"}).json()
    assert [line["price_cents"] for line in b["lines"]] == [1_000_000, -300_000, -300_000]
    assert b["lines"][1]["label"] == (
        f"Déjà facturé : facture {first['number']} du "
        f"{date.fromisoformat(str(first['issued_on'])):%d/%m/%Y}"
    )
    assert b["lines"][1]["origin"] == "deduction" and b["total_ht_cents"] == 400_000
    issued(c, b["id"])
    billing = c.get(f"/crm/quotes/{q}/billing").json()
    assert (billing["agreed_cents"], billing["invoiced_cents"], billing["remaining_cents"]) == (
        1_000_000,
        1_000_000,
        0,
    )
    assert len(billing["invoices"]) == 3
    res = c.post(f"/crm/quotes/{q}/invoices", json={"part": "balance"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "nothing_left"


def test_an_advance_by_amount_and_the_drafts_count(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue, converter: FakeConverter
) -> None:
    c = crm_company(make_client, outbox, db)
    q = accepted_quote(c, queue, converter, invoice_client(c))
    a = c.post(f"/crm/quotes/{q}/invoices", json={"part": "advance", "amount_cents": 250_000})
    assert a.status_code == 201, a.text
    assert a.json()["lines"][0]["label"].startswith("Acompte du devis D-")
    billing = c.get(f"/crm/quotes/{q}/billing").json()
    assert (billing["drafts_cents"], billing["remaining_cents"]) == (250_000, 750_000)
    res = c.post(f"/crm/quotes/{q}/invoices", json={"part": "advance", "amount_cents": 800_000})
    assert res.status_code == 422 and res.json()["error"]["code"] == "too_much"
    assert "7 500,00 €" in res.json()["error"]["message"]
    res = c.post(f"/crm/quotes/{q}/invoices", json={"part": "balance"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "drafts_pending"


def test_quote_parts_are_checked(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue, converter: FakeConverter
) -> None:
    c = crm_company(make_client, outbox, db)
    q = accepted_quote(c, queue, converter, invoice_client(c))  # 1 000 000 HT
    too_much = c.post(
        f"/crm/quotes/{q}/invoices", json={"part": "advance", "amount_cents": 1_000_001}
    )
    assert too_much.json()["error"]["code"] == "too_much"
    assert c.post(f"/crm/quotes/{q}/invoices", json={"part": "progress"}).status_code == 422
    both = {"part": "advance", "percent_bp": 3000, "amount_cents": 1000}
    assert c.post(f"/crm/quotes/{q}/invoices", json=both).status_code == 422
    sent = sent_quote(
        c, queue, converter, invoice_client(c, "Autre", siret="40483304800022")
    )  # sent only
    res = c.post(f"/crm/quotes/{sent}/invoices", json={"part": "balance"})
    assert res.json()["error"]["code"] == "not_accepted"


def test_a_project_is_invoiced_for_its_clocked_time(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue, converter: FakeConverter
) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/crm/billing-settings", json={**BILLING, "products_markup_bp": 2500})
    project = project_from_quote(c, queue, converter, hour_price=3_000)  # an hour line at 30 €
    clocked_visit(
        c,
        db,
        project,
        minutes=150,
        products=[("Détergent", 400, None, "3"), ("Sacs", 200, 350, "2")],
    )
    preview = c.get(f"/crm/projects/{project}/time").json()
    assert (preview["start"], preview["minutes"], preview["rate_cents"]) == (
        "2027-01-10",
        150,
        3_000,
    )
    res = c.post(
        f"/crm/projects/{project}/invoices", json={"start": "2027-01-01", "end": "2027-01-31"}
    )
    assert res.status_code == 201, res.text
    out = res.json()
    assert [(line["unit"], line["quantity"], line["price_cents"]) for line in out["lines"]] == [
        ("heure", "2.5", 3_000),
        ("litre", "3", 500),
        ("u", "2", 350),
    ]
    assert out["kind"] == "project" and out["lines"][0]["label"].startswith("Main-d'œuvre")
    assert (out["period_start"], out["period_end"]) == ("2027-01-01", "2027-01-31")
    # the next preview starts the day after
    assert c.get(f"/crm/projects/{project}/time").json()["start"] == "2027-02-01"
    again = c.post(
        f"/crm/projects/{project}/invoices", json={"start": "2027-01-20", "end": "2027-02-10"}
    )
    assert again.status_code == 409 and again.json()["error"]["code"] == "period_billed"


def test_no_rate_at_all_is_flagged_not_invented(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    project = bare_project(c)  # no quote, no hourly rate in the Profile
    clocked_visit(c, db, project, minutes=60)
    out = c.post(
        f"/crm/projects/{project}/invoices", json={"start": "2027-01-01", "end": "2027-01-31"}
    ).json()
    assert out["lines"][0]["price_cents"] == 0 and out["lines"][0]["flag"] == "no_price"


def test_the_profile_rate_is_used_without_a_quote(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/profile/rates", json={"hourly_rate_cents": 2800})
    project = bare_project(c)
    clocked_visit(c, db, project, minutes=90)
    out = c.post(
        f"/crm/projects/{project}/invoices", json={"start": "2027-01-01", "end": "2027-01-31"}
    ).json()
    assert (out["lines"][0]["quantity"], out["lines"][0]["price_cents"]) == ("1.5", 2800)
    assert out["lines"][0]["flag"] is None


def test_nothing_clocked_is_nothing_to_bill(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    project = bare_project(c)
    res = c.post(
        f"/crm/projects/{project}/invoices", json={"start": "2027-01-01", "end": "2027-01-31"}
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "nothing_to_bill"


def test_quote_and_project_invoices_stay_in_their_company(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue, converter: FakeConverter
) -> None:
    c = crm_company(make_client, outbox, db)
    q = accepted_quote(c, queue, converter, invoice_client(c))
    project = bare_project(c)
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get(f"/crm/quotes/{q}/billing").status_code == 404
    assert c2.post(f"/crm/quotes/{q}/invoices", json={"part": "balance"}).status_code == 404
    assert c2.get(f"/crm/projects/{project}/time").status_code == 404
    body = {"start": "2027-01-01", "end": "2027-01-31"}
    assert c2.post(f"/crm/projects/{project}/invoices", json=body).status_code == 404


def test_quote_invoices_need_the_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("veille", "reponse"))
    zero = "00000000-0000-0000-0000-000000000000"
    assert c.get(f"/crm/quotes/{zero}/billing").json()["error"]["code"] == "module_disabled"
    assert c.get(f"/crm/projects/{zero}/time").json()["error"]["code"] == "module_disabled"
