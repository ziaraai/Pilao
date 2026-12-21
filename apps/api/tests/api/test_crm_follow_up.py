"""Module CRM, lot 2 (ADR-059): hours and real margin of a contract and of a work."""

from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.documents import PARIS
from tests.api.crm_helpers import (
    Factory,
    clocked_visit,
    crm_company,
    new_agent,
    new_client,
    new_product,
    paris_today,
    placed_order,
    project_from_quote,
)
from tests.api.test_crm_contracts import new_contract
from tests.api.test_crm_quotes import HOURS, lump, new_quote, stage
from tests.api.test_exports import FakeConverter
from tests.api.test_pricing import bid_with_prices, read, reader  # noqa: F401 (fixture)
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


def at(day: int, hour: int, minute: int = 0) -> str:
    when = datetime.combine(paris_today() + timedelta(days=day), time(hour, minute), PARIS)
    return when.astimezone(UTC).isoformat()


def worked(
    c: TestClient, url: str, agent: str, day: int, hours: tuple[int, int], **more: Any
) -> str:
    """A visit of ``day`` (from today) clocked by ``agent`` from hours[0] to hours[1]."""
    body = {
        "day": (paris_today() + timedelta(days=day)).isoformat(),
        "start_time": f"{hours[0]:02d}:00",
        "duration_minutes": 60 * (hours[1] - hours[0]),
        "agent_ids": [agent],
        **more,
    }
    visit = c.post(url, json=body).json()["id"]
    res = c.put(
        f"/crm/visits/{visit}/clock/{agent}",
        json={"arrived_at": at(day, hours[0]), "left_at": at(day, hours[1])},
    )
    assert res.status_code == 200, res.text
    return str(visit)


def test_contract_real_margin(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/profile/rates", json={"hourly_rate_cents": 3000, "labour_cost_cents": 2200})
    karim = new_agent(c, "Karim Benali")
    nadia = new_agent(c, "Nadia Roux", hourly_cost_cents=2500)
    start = paris_today() - timedelta(days=100)
    contract = new_contract(
        c,
        new_client(c, "Syndic Les Tilleuls"),
        annual_price_cents=3_650_000,
        starts_on=start.isoformat(),
    )
    url = f"/crm/contracts/{contract['id']}/visits"
    first = worked(c, url, karim, -5, (7, 9))
    worked(c, url, nadia, -3, (7, 9))
    worked(c, url, karim, -200, (7, 9))  # before the start: outside the period
    product = c.post(
        "/crm/products", json={"name": "Détergent", "unit": "litre", "cost_cents": 450}
    ).json()["id"]
    c.post(f"/crm/visits/{first}/usages", json={"product_id": product, "quantity": "2"})

    res = c.get(f"/crm/contracts/{contract['id']}/follow-up")
    assert res.status_code == 200, res.text
    f = res.json()
    assert (f["period_start"], f["period_days"]) == (start.isoformat(), 100)
    assert f["worked_minutes_12m"] == 240
    this_month = sum(
        120 for d in (-5, -3) if (paris_today() + timedelta(days=d)).month == paris_today().month
    )
    assert f["worked_minutes_month"] == this_month
    assert f["revenue_cents"] == 1_000_000
    assert f["cost_cents"] == 4400 + 5000 + 900
    assert f["margin_bp"] == 9897 and f["costs_missing"] is False
    assert f["planned_minutes_per_month"] == 0 and f["bid_hours"] is None


def test_costs_missing_without_labour_cost(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    contract = new_contract(
        c,
        new_client(c, "Syndic Les Tilleuls"),
        starts_on=(paris_today() - timedelta(days=30)).isoformat(),
    )
    worked(c, f"/crm/contracts/{contract['id']}/visits", karim, -2, (7, 9))
    f = c.get(f"/crm/contracts/{contract['id']}/follow-up").json()
    assert f["worked_minutes_12m"] == 120
    assert (f["cost_cents"], f["margin_bp"], f["costs_missing"]) == (None, None, True)


def test_a_contract_starting_today_has_an_empty_period(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/profile/rates", json={"hourly_rate_cents": 3000, "labour_cost_cents": 2200})
    karim = new_agent(c, "Karim Benali")
    contract = new_contract(
        c, new_client(c, "Syndic Les Tilleuls"), starts_on=paris_today().isoformat()
    )
    worked(c, f"/crm/contracts/{contract['id']}/visits", karim, 0, (7, 9))
    f = c.get(f"/crm/contracts/{contract['id']}/follow-up").json()
    assert (f["period_days"], f["revenue_cents"], f["margin_bp"]) == (0, 0, None)
    assert f["worked_minutes_month"] == 120 and f["worked_minutes_12m"] == 0


def test_no_margin_without_clocked_hours(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/profile/rates", json={"hourly_rate_cents": 3000, "labour_cost_cents": 2200})
    contract = new_contract(
        c,
        new_client(c, "Syndic Les Tilleuls"),
        starts_on=(paris_today() - timedelta(days=30)).isoformat(),
    )
    f = c.get(f"/crm/contracts/{contract['id']}/follow-up").json()
    assert f["revenue_cents"] > 0 and f["worked_minutes_12m"] == 0
    assert f["margin_bp"] is None


def test_a_contract_of_a_quote_shows_its_planned_margin(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/profile/rates", json={"hourly_rate_cents": 3000, "labour_cost_cents": 2200})
    quote = new_quote(c, new_client(c, "Syndic Les Tilleuls"), HOURS)
    stage(c, quote["id"], "accepted")
    contract = c.post(f"/crm/quotes/{quote['id']}/contract").json()
    f = c.get(f"/crm/contracts/{contract['id']}/follow-up").json()
    assert f["quote_margin_bp"] == 2667
    assert f["worked_minutes_12m"] == 0 and f["cost_cents"] == 0


def test_bid_hours_for_a_contract_of_a_won_bid(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    reader: Any,  # noqa: F811
) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/profile/rates", json={"hourly_rate_cents": 2500})
    bid = bid_with_prices(c, queue)
    sheet = read(c, queue, bid)
    c.put(f"/price-sheets/{sheet['id']}", json={"entries": {"DQE!B5": {"hours": "2.5"}}})
    res = c.patch(f"/bids/{bid}", json={"status": "won", "submitted_amount_cents": 1_250_000})
    assert res.status_code == 200, res.text
    contract = c.post(f"/crm/bids/{bid}/contract").json()
    assert c.get(f"/crm/contracts/{contract['id']}/follow-up").json()["bid_hours"] == "520"


def test_project_figures(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/profile/rates", json={"hourly_rate_cents": 3000, "labour_cost_cents": 2200})
    karim = new_agent(c, "Karim Benali")
    quote = new_quote(
        c, new_client(c, "Syndic Les Tilleuls"), HOURS, lump(50_000, cost_cents=20_000)
    )
    stage(c, quote["id"], "accepted")
    project = c.post(f"/crm/quotes/{quote['id']}/project").json()
    worked(c, f"/crm/projects/{project['id']}/visits", karim, -1, (7, 16))
    res = c.get(f"/crm/projects/{project['id']}/figures")
    assert res.status_code == 200, res.text
    f = res.json()
    assert (f["sold_minutes"], f["worked_minutes"]) == (600, 540)
    assert (f["amount_ht_cents"], f["cost_cents"]) == (80_000, 19_800)
    assert f["margin_bp"] == 7525 and f["costs_missing"] is False


def test_a_project_without_quote_has_no_margin(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Syndic Les Tilleuls")
    project = c.post("/crm/projects", json={"client_id": client, "title": "Vitrerie"}).json()
    f = c.get(f"/crm/projects/{project['id']}/figures").json()
    assert (f["sold_minutes"], f["amount_ht_cents"], f["margin_bp"]) == (None, None, None)


def test_a_project_with_nothing_clocked_has_no_margin(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/profile/rates", json={"hourly_rate_cents": 3000, "labour_cost_cents": 2200})
    quote = new_quote(c, new_client(c, "Syndic Les Tilleuls"), HOURS)
    stage(c, quote["id"], "accepted")
    project = c.post(f"/crm/quotes/{quote['id']}/project").json()
    f = c.get(f"/crm/projects/{project['id']}/figures").json()
    assert (f["worked_minutes"], f["cost_cents"]) == (0, 0)
    assert f["amount_ht_cents"] == 30_000 and f["margin_bp"] is None


def test_figures_stay_in_their_company(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Syndic Les Tilleuls")
    contract = new_contract(c, client)
    project = c.post("/crm/projects", json={"client_id": client, "title": "Vitrerie"}).json()
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get(f"/crm/contracts/{contract['id']}/follow-up").status_code == 404
    assert c2.get(f"/crm/projects/{project['id']}/figures").status_code == 404


def test_the_budget_of_a_project(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    project = project_from_quote(c, queue, converter, hour_price=3_000, hour_cost=2_000)
    f = c.get(f"/crm/projects/{project}/figures").json()
    assert (f["planned_cost_cents"], f["budget_bp"]) == (20_000, None)  # nothing spent yet
    clocked_visit(c, db, project, minutes=300, hourly_cost_cents=2_000)
    f = c.get(f"/crm/projects/{project}/figures").json()
    assert (f["planned_cost_cents"], f["budget_bp"]) == (20_000, 5000)


def test_no_budget_without_every_cost(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    c = crm_company(make_client, outbox, db)
    quote = new_quote(c, new_client(c, "Syndic Les Tilleuls"), lump(50_000))  # no cost given
    queue.drain_quotes(converter)
    stage(c, quote["id"], "sent")
    stage(c, quote["id"], "accepted")
    project = c.post(f"/crm/quotes/{quote['id']}/project").json()
    f = c.get(f"/crm/projects/{project['id']}/figures").json()
    assert (f["planned_cost_cents"], f["budget_bp"]) == (None, None)


def received(c: TestClient, order_id: str) -> None:
    """Every line of the order received in full."""
    lines = c.get(f"/crm/orders/{order_id}").json()["lines"]
    body = {"lines": [{"line_id": ln["id"], "quantity": ln["quantity"]} for ln in lines]}
    res = c.post(f"/crm/orders/{order_id}/receive", json=body)
    assert res.status_code == 200, res.text


def test_project_margin_counts_its_purchases(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    """Lot 4: what was delivered on the work counts in its cost, once its hours are costed."""
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali", hourly_cost_cents=2000)
    client = new_client(c, "Syndic Les Tilleuls")
    project = c.post("/crm/projects", json={"client_id": client, "title": "Vitrerie"}).json()
    order = placed_order(c, [(None, "1", 10_000)], destination="project", project_id=project["id"])
    f = c.get(f"/crm/projects/{project['id']}/figures").json()
    assert (f["cost_cents"], f["purchases_cents"]) == (0, 0)  # placed, nothing received yet
    received(c, order)
    worked(c, f"/crm/projects/{project['id']}/visits", karim, -1, (8, 9))
    f = c.get(f"/crm/projects/{project['id']}/figures").json()
    assert (f["cost_cents"], f["purchases_cents"]) == (12_000, 10_000)
    # a depot order is not the work's
    received(c, placed_order(c, [(new_product(c), "4", 500)]))
    assert c.get(f"/crm/projects/{project['id']}/figures").json()["cost_cents"] == 12_000


def test_project_orders_are_listed(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Syndic Les Tilleuls")
    project = c.post("/crm/projects", json={"client_id": client, "title": "Vitrerie"}).json()
    mine = placed_order(c, [(None, "2", 1_500)], destination="project", project_id=project["id"])
    placed_order(c, [(None, "1", 900)])  # to the depot
    res = c.get(f"/crm/projects/{project['id']}/orders")
    assert res.status_code == 200, res.text
    assert [o["id"] for o in res.json()] == [mine]
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get(f"/crm/projects/{project['id']}/orders").status_code == 404
