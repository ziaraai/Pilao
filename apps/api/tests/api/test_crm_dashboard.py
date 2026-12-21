"""The CRM's dashboard (module CRM, lot 1): four figures and what needs doing."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text, update
from sqlalchemy.orm import Session

from app.db.models import CrmInvoice, Quote
from app.services.documents import PARIS
from tests.api.crm_helpers import (
    Factory,
    agent_link,
    bare_project,
    billing_ready,
    clocked_visit,
    contract_for,
    crm_company,
    invoice_client,
    issued,
    new_agent,
    new_client,
    new_invoice,
    new_product,
    paris_today,
    placed_order,
    project_from_quote,
    public_client,
    visit_on,
)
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
        "draft_ht_cents": 0,
        "to_collect_ttc_cents": 0,
        "late_ttc_cents": 0,
        "collected_month_cents": 0,
        "revenue_year_ht_cents": 0,
        "revenue_last_year_same_day_ht_cents": 0,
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
        "draft_ht_cents": 0,
        "to_collect_ttc_cents": 0,
        "late_ttc_cents": 0,
        "collected_month_cents": 0,
        "revenue_year_ht_cents": 0,
        "revenue_last_year_same_day_ht_cents": 0,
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


def test_the_dashboard_counts_the_money(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    cl = invoice_client(c)
    draft = new_invoice(c, cl)
    by_hand = new_invoice(c, cl)
    late = issued(c, new_invoice(c, cl))
    old = issued(c, new_invoice(c, cl))
    today = paris_today()
    year_ago = today.replace(year=today.year - 1)
    db.execute(  # the night prepared it
        update(CrmInvoice).where(CrmInvoice.id == uuid.UUID(draft)).values(created_by=None)
    )
    db.execute(
        update(CrmInvoice)
        .where(CrmInvoice.id == uuid.UUID(str(late["id"])))
        .values(due_on=today - timedelta(days=8))
    )
    db.execute(
        update(CrmInvoice)
        .where(CrmInvoice.id == uuid.UUID(str(old["id"])))
        .values(issued_on=year_ago)  # the same day counts
    )
    db.commit()
    out = c.get("/crm/dashboard").json()
    cards = out["cards"]
    assert (cards["draft_ht_cents"], cards["to_collect_ttc_cents"]) == (30_000, 35_000)
    assert (cards["late_ttc_cents"], cards["collected_month_cents"]) == (17_500, 0)
    assert cards["revenue_year_ht_cents"] == 15_000
    assert cards["revenue_last_year_same_day_ht_cents"] == 15_000
    ready = [t for t in out["todo"] if t["kind"] == "invoice_ready"]
    assert [t["href"] for t in ready] == [f"/crm/factures/{draft}"]  # not the one typed by hand
    assert ready[0]["title"].startswith("Facture prête à émettre")
    assert by_hand not in {t["id"] for t in out["todo"]}
    row = next(t for t in out["todo"] if t["kind"] == "invoice_late")
    assert row["href"] == f"/crm/factures/{late['id']}?relancer=1"
    assert row["title"].startswith(f"Facture {late['number']} en retard")


def test_a_finished_project_with_something_left_to_invoice(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    project = project_from_quote(c, queue, converter, hour_price=3_000)
    bare = bare_project(c)
    for p in (project, bare):
        assert c.post(f"/crm/projects/{p}/finish").status_code == 200
    todo = c.get("/crm/dashboard").json()["todo"]
    rows = [t for t in todo if t["kind"] == "project_to_invoice"]
    assert {r["href"] for r in rows} == {f"/crm/chantiers/{project}", f"/crm/chantiers/{bare}"}
    assert all(r["detail"] == "Chantier terminé : reste à facturer" for r in rows)
    quote = c.get(f"/crm/projects/{project}").json()["quote_id"]
    res = c.post(f"/crm/quotes/{quote}/invoices", json={"part": "balance"})
    assert res.status_code == 201, res.text
    todo = c.get("/crm/dashboard").json()["todo"]
    rows = [t for t in todo if t["kind"] == "project_to_invoice"]
    assert [r["href"] for r in rows] == [f"/crm/chantiers/{bare}"]


def test_the_projects_under_way_and_their_budget(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    project = project_from_quote(c, queue, converter, hour_price=3_000, hour_cost=2_000)
    assert c.get("/crm/dashboard").json()["projects"] == []  # planned, not started
    clocked_visit(c, db, project, minutes=300, hourly_cost_cents=2_000)
    [p] = c.get("/crm/dashboard").json()["projects"]
    assert (p["id"], p["title"], p["client_name"]) == (
        project,
        "Remise en état",
        "Résidence Les Tilleuls",
    )
    assert (p["cost_cents"], p["planned_cost_cents"], p["budget_bp"]) == (10_000, 20_000, 5000)


def test_dashboard_lists_stock_orders_and_missing(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    """Lot 4: articles to order or to count, late orders, a missing with no visit to carry it."""
    c = crm_company(make_client, outbox, db)
    new_product(c, "Savon 5 l", unit="bidon", stock_qty="1", alert_qty="5")
    new_product(c, "Gants", unit="boîte", stock_qty="0", alert_qty="2")
    below = new_product(c, "Aspirateur", unit="pièce", kind="equipment", stock_qty="1")
    db.execute(text("update crm_products set stock_qty = -1 where id = :id"), {"id": below})
    db.commit()
    order = placed_order(c, [(None, "3", 1_200)])
    day = paris_today() - timedelta(days=3)
    db.execute(
        text("update crm_orders set expected_on = :d where id = :id"), {"d": day, "id": order}
    )
    db.commit()
    number = c.get(f"/crm/orders/{order}").json()["number"]
    karim = new_agent(c, "Karim")
    token = agent_link(c, karim)
    contract = contract_for(c)
    visit = visit_on(c, f"/crm/contracts/{contract}/visits", paris_today(), [karim])
    phone = public_client(make_client)
    phone.post(f"/agent/{token}/visits/{visit}/arrive")
    soap = next(p["id"] for p in c.get("/crm/products").json() if p["name"] == "Savon 5 l")
    res = phone.post(f"/agent/{token}/visits/{visit}/missing", json={"product_id": soap})
    assert res.status_code == 200, res.text
    todo = c.get("/crm/dashboard").json()["todo"]
    kinds = {"stock_to_order", "stock_to_count", "order_late", "missing_without_visit"}
    # the visit it was reported from never carries it, and no other visit is planned
    assert [t["kind"] for t in todo if t["kind"] == "missing_without_visit"] == [
        "missing_without_visit"
    ]
    phone.post(f"/agent/{token}/visits/{visit}/leave")
    todo = c.get("/crm/dashboard").json()["todo"]
    rows = {t["kind"]: t for t in todo if t["kind"] in kinds}
    assert set(rows) == kinds
    assert (rows["stock_to_order"]["title"], rows["stock_to_order"]["detail"]) == (
        "2 articles à commander",
        "Préparez les commandes en un clic.",
    )
    assert rows["stock_to_order"]["href"] == "/crm/stock?filtre=commander"
    assert (rows["stock_to_count"]["title"], rows["stock_to_count"]["detail"]) == (
        "1 article à compter",
        "Leur quantité au dépôt est sous zéro.",
    )
    assert rows["stock_to_count"]["href"] == "/crm/stock?filtre=compter"
    assert (rows["order_late"]["title"], rows["order_late"]["detail"]) == (
        f"Commande {number} en retard",
        f"Hygiène Pro · attendue le {day:%d/%m/%Y}",
    )
    assert rows["order_late"]["href"] == f"/crm/commandes/{order}"
    assert (rows["missing_without_visit"]["title"], rows["missing_without_visit"]["detail"]) == (
        "Il manque Savon 5 l chez Résidence Les Pins",
        "Aucun passage prévu.",
    )
    assert rows["missing_without_visit"]["href"] == f"/crm/contrats/{contract}"
    # another company sees none of them
    c2 = crm_company(make_client, outbox, db, n=2)
    assert not [t for t in c2.get("/crm/dashboard").json()["todo"] if t["kind"] in kinds]
