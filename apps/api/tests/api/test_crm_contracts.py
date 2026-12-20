"""The maintenance contracts of the CRM, and the links with the dossiers (module CRM, lot 1)."""

import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.models import Bid, CrmInvoice
from tests.api.crm_helpers import (
    Factory,
    billing_ready,
    contract_with_clocked_hours,
    crm_company,
    issued,
    new_client,
    paris_today,
)
from tests.api.test_bids import new_bid
from tests.api.test_exports import FakeConverter
from tests.api.test_modules import set_modules
from tests.conftest import FakeQueue, Outbox

SITE = "2 rue Ferdinand, 42000 Saint-Étienne"


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


def contract_body(client: str, **fields: Any) -> dict[str, Any]:
    return {
        "client_id": client,
        "title": "Entretien des bureaux",
        "frequency_count": 2,
        "frequency_period": "week",
        "annual_price_cents": 1_200_000,
        "billing": "monthly",
        "starts_on": paris_today().isoformat(),
        **fields,
    }


def new_contract(c: TestClient, client: str, **fields: Any) -> dict[str, Any]:
    res = c.post("/crm/contracts", json=contract_body(client, **fields))
    assert res.status_code == 201, res.text
    return dict(res.json())


def won_bid(c: TestClient, **fields: Any) -> str:
    bid = new_bid(
        c,
        title="Nettoyage des écoles",
        buyer_name="Mairie de Saint-Étienne",
        site_address=SITE,
        reference="2026-AO-12",
        **fields,
    )
    res = c.patch(f"/bids/{bid}", json={"status": "won", "submitted_amount_cents": 1_250_000})
    assert res.status_code == 200, res.text
    return bid


def test_a_contract_is_numbered_and_counted(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Résidence Les Tilleuls")
    year = paris_today().year
    first = new_contract(c, client)
    assert first["number"] == f"C-{year}-0001" and first["client_name"] == "Résidence Les Tilleuls"
    assert new_contract(c, client, annual_price_cents=300_000)["number"] == f"C-{year}-0002"
    new_contract(c, client, status="paused", annual_price_cents=999)
    out = c.get("/crm/contracts").json()
    assert out["stats"] == {
        "active_count": 2,
        "active_yearly_cents": 1_500_000,
        "renewal_soon_count": 0,
        "visits_month_done": 0,
        "visits_month_planned": 0,
        "late_count": 0,
    }
    assert len(out["items"]) == 3
    assert len(c.get("/crm/contracts", params={"status": "paused"}).json()["items"]) == 1
    other = new_client(c, "Boulangerie Hélène")
    new_contract(c, other)
    assert len(c.get("/crm/contracts", params={"client_id": other}).json()["items"]) == 1
    # the contract appears in its client's history
    history = c.get(f"/crm/clients/{client}").json()["history"]
    assert any(h["kind"] == "contract" and h["title"] == "Entretien des bureaux" for h in history)


def test_a_contract_number_is_never_given_twice(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Résidence Les Tilleuls")
    year = paris_today().year
    first = new_contract(c, client)
    new_contract(c, client, title="Vitrerie trimestrielle")
    res = c.put(
        f"/crm/contracts/{first['id']}",
        json=contract_body(client, number=f"c-{year}-0002"),
    )
    assert res.status_code == 409 and res.json()["error"] == {
        "code": "number_taken",
        "message": f"Le numéro C-{year}-0002 est déjà celui du contrat « Vitrerie trimestrielle ».",
    }
    res = c.put(f"/crm/contracts/{first['id']}", json=contract_body(client, number="ENT-7"))
    assert res.status_code == 200 and res.json()["number"] == "ENT-7"
    res = c.put(f"/crm/contracts/{first['id']}", json=contract_body(client, number=""))
    assert res.json()["number"] == f"C-{year}-0001"


def test_the_notice_deadline_is_flagged(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    today = paris_today()
    contract = new_contract(
        c,
        new_client(c, "Résidence Les Tilleuls"),
        starts_on=(today - timedelta(days=300)).isoformat(),
        ends_on=(today + timedelta(days=40)).isoformat(),
        notice_days=30,
        tacit_renewal=False,
    )
    assert contract["notice_deadline"] == (today + timedelta(days=10)).isoformat()
    assert contract["flags"] == ["notice_soon", "renewal_soon"]
    assert c.get("/crm/contracts").json()["stats"]["renewal_soon_count"] == 1


def test_a_tacit_renewal_moves_the_term(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    contract = new_contract(
        c,
        new_client(c, "Résidence Les Tilleuls"),
        starts_on="2024-01-01",
        ends_on="2025-01-01",
        tacit_renewal=True,
    )
    today = paris_today()
    expected = date(2025, 1, 1)
    while expected < today:
        expected = expected.replace(year=expected.year + 1)
    assert contract["term_end"] == expected.isoformat()
    assert contract["ends_on"] == "2025-01-01"


def test_a_contract_from_a_won_bid(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    bid = won_bid(c)
    res = c.post(f"/crm/bids/{bid}/contract")
    assert res.status_code == 201, res.text
    contract = res.json()
    assert (contract["client_name"], contract["site_name"], contract["bid_id"]) == (
        "Mairie de Saint-Étienne",
        "Lieu d'exécution",
        bid,
    )
    assert (contract["annual_price_cents"], contract["tacit_renewal"], contract["billing"]) == (
        1_250_000,
        False,
        "monthly",
    )
    assert contract["title"] == "Nettoyage des écoles" and contract["notes"] == "Marché 2026-AO-12"
    assert contract["starts_on"] == paris_today().isoformat()
    client = c.get(f"/crm/clients/{contract['client_id']}").json()
    assert client["kind"] == "public"
    assert [(s["name"], s["address_line"]) for s in client["sites"]] == [("Lieu d'exécution", SITE)]
    again = c.post(f"/crm/bids/{bid}/contract")
    assert again.status_code == 200 and again.json()["id"] == contract["id"]
    # a second dossier of the same buyer at the same place: the same site
    other = won_bid(c)
    res = c.post(f"/crm/bids/{other}/contract")
    assert res.status_code == 201 and res.json()["site_id"] == contract["site_id"]
    # a dossier not won yet
    pending = new_bid(c, title="Gymnases", buyer_name="Mairie de Saint-Étienne")
    res = c.post(f"/crm/bids/{pending}/contract")
    assert res.status_code == 409 and res.json()["error"] == {
        "code": "not_won",
        "message": "Le marché n'est pas encore gagné.",
    }


def test_a_contract_from_a_bid_needs_the_tenders_module(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    bid = won_bid(c)
    set_modules(db, "user1@example.fr", ["crm"])  # the same company, with the CRM alone
    res = c.post(f"/crm/bids/{bid}/contract")
    assert res.status_code == 403 and res.json()["error"]["code"] == "module_disabled"


def test_a_contract_from_an_accepted_quote(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Résidence Les Tilleuls")
    site = c.post(f"/crm/clients/{client}/sites", json={"name": "Bâtiment A"}).json()["id"]
    line = {"label": "Entretien", "unit": "forfait", "quantity": "12", "price_cents": 50000}
    quote = c.post(
        "/crm/quotes",
        json={"client_id": client, "site_id": site, "title": "Entretien annuel", "lines": [line]},
    ).json()["id"]
    queue.drain_quotes(converter)
    res = c.post(f"/crm/quotes/{quote}/contract")
    assert res.status_code == 409 and res.json()["error"] == {
        "code": "not_accepted",
        "message": "Le devis n'est pas accepté.",
    }
    c.put(f"/crm/quotes/{quote}/stage", json={"stage": "accepted"})
    res = c.post(f"/crm/quotes/{quote}/contract")
    assert res.status_code == 201, res.text
    contract = res.json()
    assert (
        contract["client_id"],
        contract["site_id"],
        contract["title"],
        contract["annual_price_cents"],
        contract["quote_id"],
    ) == (client, site, "Entretien annuel", 600_000, quote)
    again = c.post(f"/crm/quotes/{quote}/contract")
    assert again.status_code == 200 and again.json()["id"] == contract["id"]
    assert c.get(f"/crm/quotes/{quote}").json()["contract_id"] == contract["id"]


def test_winning_links_the_buyer_when_the_crm_is_on(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    bid = won_bid(c)
    assert db.get_one(Bid, uuid.UUID(bid)).client_id is not None
    without = crm_company(make_client, outbox, db, n=2, modules=("veille", "reponse"))
    other = won_bid(without)
    db.expire_all()
    assert db.get_one(Bid, uuid.UUID(other)).client_id is None


def test_contracts_stay_in_their_company(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Résidence Les Tilleuls")
    contract = new_contract(c, client)
    bid = won_bid(c)
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get(f"/crm/contracts/{contract['id']}").status_code == 404
    assert c2.put(f"/crm/contracts/{contract['id']}", json=contract_body(client)).status_code == 404
    assert c2.get("/crm/contracts").json()["items"] == []
    assert c2.post("/crm/contracts", json=contract_body(client)).status_code == 404
    assert c2.post(f"/crm/bids/{bid}/contract").status_code == 404
    mine = new_client(c2, "Boulangerie Hélène")
    assert new_contract(c2, mine)["number"].endswith("-0001")  # its own numbering


def test_dates_and_sites_are_checked(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Résidence Les Tilleuls")
    body = contract_body(client, starts_on="2026-06-01", ends_on="2026-05-31")
    assert c.post("/crm/contracts", json=body).status_code == 422
    other = new_client(c, "Boulangerie Hélène")
    site = c.post(f"/crm/clients/{other}/sites", json={"name": "Boutique"}).json()["id"]
    assert c.post("/crm/contracts", json=contract_body(client, site_id=site)).status_code == 422
    for bad in ({"billing": "daily"}, {"annual_price_cents": -1}, {"notice_days": 400}):
        assert c.post("/crm/contracts", json=contract_body(client, **bad)).status_code == 422
    assert c.delete(f"/crm/clients/{client}").status_code == 204
    res = c.post("/crm/contracts", json=contract_body(client))
    assert res.status_code == 409 and res.json()["error"]["code"] == "client_archived"


def test_the_visits_of_the_month_and_of_the_year(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    contract = contract_with_clocked_hours(c, db, 60, 2_000)  # one visit done today
    today = paris_today()
    url = f"/crm/contracts/{contract}/visits"
    body = {"day": today.isoformat(), "start_time": "14:00", "duration_minutes": 60}
    assert c.post(url, json=body).status_code == 201
    cancelled = c.post(url, json={**body, "start_time": "16:00"}).json()["id"]
    assert c.post(f"/crm/visits/{cancelled}/cancel").status_code == 200
    out = c.get("/crm/contracts").json()
    stats = out["stats"]
    assert (stats["visits_month_done"], stats["visits_month_planned"], stats["late_count"]) == (
        1,
        2,
        0,
    )
    [row] = out["items"]
    assert (row["visits_year_done"], row["visits_year_planned"]) == (1, 2)
    res = c.post(f"/crm/contracts/{contract}/invoices", json={"day": today.isoformat()})
    assert res.status_code == 201, res.text
    late = issued(c, res.json()["id"])
    db.execute(
        update(CrmInvoice)
        .where(CrmInvoice.id == uuid.UUID(str(late["id"])))
        .values(due_on=today - timedelta(days=1))
    )
    db.commit()
    assert c.get("/crm/contracts").json()["stats"]["late_count"] == 1
