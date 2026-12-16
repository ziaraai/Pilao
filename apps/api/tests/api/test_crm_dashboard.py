"""The CRM's dashboard (module CRM, lot 1): four figures and what needs doing."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import Quote
from app.services.documents import PARIS
from tests.api.crm_helpers import Factory, crm_company, new_client, paris_today
from tests.api.test_bids import new_bid
from tests.api.test_exports import FakeConverter
from tests.api.test_modules import set_modules
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


def sent_quote(c: TestClient, queue: FakeQueue, converter: FakeConverter, client: str) -> str:
    line = {"label": "Remise en état", "unit": "forfait", "quantity": "1", "price_cents": 40000}
    res = c.post("/crm/quotes", json={"client_id": client, "title": "Vitrerie", "lines": [line]})
    assert res.status_code == 201, res.text
    queue.drain_quotes(converter)
    quote = str(res.json()["id"])
    assert c.put(f"/crm/quotes/{quote}/stage", json={"stage": "sent"}).status_code == 200
    return quote


def won_bid(c: TestClient) -> str:
    bid = new_bid(c, title="Nettoyage des écoles", buyer_name="Mairie de Saint-Étienne")
    assert c.patch(f"/bids/{bid}", json={"status": "won"}).status_code == 200
    return bid


def test_an_empty_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    d = c.get("/crm/dashboard").json()
    assert d["empty"] is True and d["todo"] == []
    assert d["cards"] == {
        "pending_count": 0,
        "pending_ht_cents": 0,
        "accepted_month_ht_cents": 0,
        "active_contracts": 0,
        "active_yearly_cents": 0,
        "success_rate_bp": None,
        "today_count": 0,
        "today_done": 0,
    }
    new_client(c, "Résidence Les Tilleuls")
    assert c.get("/crm/dashboard").json()["empty"] is False


def test_the_dashboard_needs_the_module(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("veille", "reponse"))
    res = c.get("/crm/dashboard")
    assert res.status_code == 403 and res.json()["error"]["code"] == "module_disabled"


def test_what_needs_doing(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Résidence Les Tilleuls")
    today = paris_today()
    late = sent_quote(c, queue, converter, client)
    sent_at = datetime.now(UTC) - timedelta(days=8)
    db.get_one(Quote, uuid.UUID(late)).sent_at = sent_at
    expiring = sent_quote(c, queue, converter, client)
    db.get_one(Quote, uuid.UUID(expiring)).issued_on = today - timedelta(days=25)  # 30 days
    db.commit()
    accepted = sent_quote(c, queue, converter, client)
    c.put(f"/crm/quotes/{accepted}/stage", json={"stage": "accepted"})
    contract = c.post(
        "/crm/contracts",
        json={
            "client_id": client,
            "title": "Entretien des bureaux",
            "annual_price_cents": 1_200_000,
            "starts_on": (today - timedelta(days=300)).isoformat(),
            "ends_on": (today + timedelta(days=40)).isoformat(),
            "notice_days": 30,
            "tacit_renewal": False,
        },
    ).json()
    bid = won_bid(c)
    d = c.get("/crm/dashboard").json()
    assert [(t["kind"], t["href"]) for t in d["todo"]] == [
        ("contract_notice", f"/crm/contrats/{contract['id']}"),
        ("quote_follow_up", f"/crm/devis/{late}"),
        ("quote_expiring", f"/crm/devis/{expiring}"),
        ("won_without_contract", f"/dossiers/{bid}"),
    ]
    details = [t["detail"] for t in d["todo"]]
    assert details == [
        f"Résiliation possible jusqu'au {(today + timedelta(days=10)):%d/%m}",
        f"Envoyé le {sent_at.astimezone(PARIS):%d/%m}, sans réponse",
        f"Valable jusqu'au {(today + timedelta(days=5)):%d/%m}",
        "Marché gagné, aucun contrat dans le CRM",
    ]
    assert d["todo"][3]["title"] == "Nettoyage des écoles"
    assert d["cards"] == {
        "pending_count": 2,
        "pending_ht_cents": 80000,
        "accepted_month_ht_cents": 40000,
        "active_contracts": 1,
        "active_yearly_cents": 1_200_000,
        "success_rate_bp": 10000,
        "today_count": 0,
        "today_done": 0,
    }
    assert c.post(f"/crm/bids/{bid}/contract").status_code == 201
    kinds = [t["kind"] for t in c.get("/crm/dashboard").json()["todo"]]
    assert "won_without_contract" not in kinds


def test_no_won_dossier_without_the_reponse_module(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    won_bid(c)
    assert [t["kind"] for t in c.get("/crm/dashboard").json()["todo"]] == ["won_without_contract"]
    set_modules(db, "user1@example.fr", ["crm"])
    assert c.get("/crm/dashboard").json()["todo"] == []


def test_another_company_sees_nothing(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    new_client(c, "Résidence Les Tilleuls")
    won_bid(c)
    c2 = crm_company(make_client, outbox, db, n=2)
    d = c2.get("/crm/dashboard").json()
    assert d["empty"] is True and d["todo"] == []


def test_visits_to_handle(make_client: Factory, outbox: Outbox, db: Session) -> None:
    from tests.api.crm_helpers import new_agent
    from tests.api.test_crm_contracts import new_contract

    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    contract = new_contract(c, new_client(c, "Syndic Les Tilleuls"))

    def visit(days: int, agents: list[str]) -> str:
        body = {
            "day": (paris_today() + timedelta(days=days)).isoformat(),
            "start_time": "07:00",
            "duration_minutes": 60,
            "agent_ids": agents,
        }
        return str(c.post(f"/crm/contracts/{contract['id']}/visits", json=body).json()["id"])

    missed = visit(-1, [karim])
    visit(-8, [karim])  # too old
    alone = visit(3, [])
    visit(9, [])  # too far
    visit(0, [karim])
    done = visit(0, [karim])
    c.post(f"/crm/visits/{done}/done")

    board = c.get("/crm/dashboard").json()
    assert (board["cards"]["today_count"], board["cards"]["today_done"]) == (2, 1)
    rows = {(t["kind"], t["id"]): t for t in board["todo"]}
    assert set(rows) == {("visit_not_clocked", missed), ("visit_without_agent", alone)}
    row = rows[("visit_not_clocked", missed)]
    assert row["href"] == f"/crm/planning?passage={missed}"
    assert "Syndic Les Tilleuls" in row["title"]
