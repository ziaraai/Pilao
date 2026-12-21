"""The CRM's figures of a year (lot 3, ADR-060): turnover, real margin, collected, by month and
source, the best clients, what each contract and project brings, the hours, the quotes."""

import io

from openpyxl import load_workbook
from sqlalchemy.orm import Session

from app.domain.crm_schedule import margin_bp
from tests.api.crm_helpers import (
    LINES,
    Factory,
    bare_project,
    billing_ready,
    clocked_visit,
    contract_with_clocked_hours,
    crm_company,
    invoice_client,
    issued,
    new_invoice,
    paris_today,
    placed_order,
)
from tests.conftest import Outbox


def test_the_year_in_four_figures(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    cl = invoice_client(c)
    a = issued(c, new_invoice(c, cl))  # 150,00 HT
    issued(c, new_invoice(c, cl, lines=LINES[:1]))  # 100,00 HT
    assert c.post(f"/crm/invoices/{a['id']}/cancel").status_code == 201  # credit: −150,00
    assert c.post(f"/crm/invoices/{new_invoice(c, cl)}/issue").status_code == 200
    new_invoice(c, cl)  # a draft: not counted
    year = paris_today().year
    res = c.get("/crm/stats", params={"year": year})
    assert res.status_code == 200, res.text
    s = res.json()
    assert s["year"] == year
    assert s["figures"]["revenue_ht_cents"] == 25_000
    assert len(s["months"]) == 12
    assert s["months"][paris_today().month - 1]["free_cents"] == 25_000
    assert s["sources"] == {"contracts_cents": 0, "quotes_cents": 0, "free_cents": 25_000}
    assert s["top_clients"] == [
        {"client_id": cl, "name": "Résidence Les Tilleuls", "revenue_ht_cents": 25_000}
    ]
    assert s["figures"]["margin_bp"] is None  # nothing clocked
    assert s["figures"]["collected_cents"] == 0
    assert c.get("/crm/stats").json()["year"] == year  # Paris's year by default


def test_profitability_uses_the_invoiced_amount_and_the_clocked_cost(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    k = contract_with_clocked_hours(c, db, minutes=120, hourly_cost_cents=2_000)  # cost 40,00
    i = c.post(f"/crm/contracts/{k}/invoices", json={"day": paris_today().isoformat()}).json()
    issued(c, i["id"])
    s = c.get("/crm/stats", params={"year": paris_today().year}).json()
    row = next(r for r in s["profitability"] if r["id"] == k)
    assert row["kind"] == "contract" and row["client_name"] == "Résidence Les Tilleuls"
    assert row["cost_cents"] == 4_000 and row["invoiced_cents"] == i["total_ht_cents"]
    assert row["margin_bp"] == margin_bp(i["total_ht_cents"], 4_000)
    assert row["href"] == f"/crm/contrats/{k}"
    assert s["figures"]["cost_cents"] == 4_000
    assert s["figures"]["margin_bp"] == margin_bp(i["total_ht_cents"], 4_000)
    assert s["sources"]["contracts_cents"] == i["total_ht_cents"]
    [agent] = s["agents"]
    assert (agent["minutes"], agent["days"], agent["cost_cents"]) == (120, 1, 4_000)
    assert s["contracts"]["recurring_yearly_cents"] == 1_200_000
    assert s["contracts"]["recurring_monthly_cents"] == 100_000
    assert (s["contracts"]["visits_done"], s["contracts"]["visits_planned"]) == (1, 1)


def test_a_year_out_of_range_is_refused(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    assert c.get("/crm/stats", params={"year": 1999}).status_code == 422
    assert c.get("/crm/stats", params={"year": 2101}).status_code == 422


def test_stats_export_and_isolation(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    issued(c, new_invoice(c, invoice_client(c)))
    res = c.get("/crm/stats.xlsx", params={"year": paris_today().year})
    assert res.status_code == 200, res.text
    assert "statistiques-" in res.headers["content-disposition"]
    book = load_workbook(io.BytesIO(res.content))
    assert book.sheetnames == ["Synthèse", "Mois", "Clients", "Rentabilité", "Heures", "Devis"]
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get("/crm/stats").json()["figures"]["revenue_ht_cents"] == 0
    assert c2.get("/crm/stats").json()["top_clients"] == []
    other = crm_company(make_client, outbox, db, modules=("veille",), n=3)
    assert other.get("/crm/stats").status_code == 403


def test_stats_profitability_counts_project_purchases(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    """Lot 4: a work's received purchases add to its cost, as on its own page."""
    c = crm_company(make_client, outbox, db)
    project = bare_project(c)
    clocked_visit(c, db, project, 60, hourly_cost_cents=2_000, day=str(paris_today()))
    order = placed_order(c, [(None, "1", 10_000)], destination="project", project_id=project)
    lines = c.get(f"/crm/orders/{order}").json()["lines"]
    body = {"lines": [{"line_id": lines[0]["id"], "quantity": "1"}]}
    assert c.post(f"/crm/orders/{order}/receive", json=body).status_code == 200
    s = c.get("/crm/stats", params={"year": paris_today().year}).json()
    row = next(r for r in s["profitability"] if r["id"] == project)
    assert row["cost_cents"] == 12_000
    assert row["cost_cents"] == c.get(f"/crm/projects/{project}/figures").json()["cost_cents"]
