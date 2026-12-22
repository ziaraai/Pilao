"""Finding a record of the CRM by a name or a date (ADR-066): the lists, then one search."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api.crm_helpers import (
    Factory,
    billing_ready,
    crm_company,
    invoice_client,
    issued,
    new_agent,
    new_client,
    new_invoice,
    new_product,
    paris_today,
    placed_order,
    visit_on,
)
from tests.api.test_bids import new_bid
from tests.api.test_crm_contracts import new_contract
from tests.api.test_crm_projects import new_project
from tests.api.test_crm_quotes import lump, new_quote
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db)


def titles(res: Any, key: str = "title") -> list[str]:
    assert res.status_code == 200, res.text
    body = res.json()
    return sorted(i[key] for i in (body["items"] if isinstance(body, dict) else body))


def test_the_quotes_by_words_and_dates(c: TestClient, queue: FakeQueue) -> None:
    dupont, martin = new_client(c, "Dupont SA"), new_client(c, "Martin")
    new_quote(c, dupont, lump(9_000), title="Nettoyage des vitres")
    new_quote(c, martin, lump(9_000), title="Nettoyage des vitres du siège")
    new_quote(c, dupont, lump(9_000), title="Remise en état")
    # its document is not made yet: the day it was written counts
    assert len(titles(c.get(f"/crm/quotes?from={paris_today()}"))) == 3
    queue.drain_quotes(FakeConverter())
    assert titles(c.get("/crm/quotes?q=vitres dupont")) == ["Nettoyage des vitres"]
    assert titles(c.get("/crm/quotes?q=dupont")) == ["Nettoyage des vitres", "Remise en état"]
    today = paris_today()
    yesterday = today - timedelta(days=1)
    assert len(titles(c.get(f"/crm/quotes?from={today}&to={today}"))) == 3  # both days included
    assert titles(c.get(f"/crm/quotes?to={yesterday}")) == []
    # the figures in the header do not move with the search
    assert c.get("/crm/quotes?q=dupont").json()["stats"] == c.get("/crm/quotes").json()["stats"]


def test_the_contracts_and_works_by_words(c: TestClient) -> None:
    ecole, parc = new_client(c, "École Jean-Macé"), new_client(c, "Résidence du Parc")
    new_contract(c, ecole, title="Entretien des classes")
    new_contract(c, parc, title="Parties communes")
    assert titles(c.get("/crm/contracts?q=jean mace classes")) == ["Entretien des classes"]
    assert c.get("/crm/contracts?q=parc").json()["stats"]["active_count"] == 2
    work = new_project(c, parc, title="Vitrerie")
    new_project(c, ecole, title="Décapage")
    assert titles(c.get("/crm/projects?q=VITRERIE parc")) == ["Vitrerie"]
    # by date: a work with a visit of the period, cancelled ones left out
    day = paris_today() + timedelta(days=3)
    visit = visit_on(c, f"/crm/projects/{work['id']}/visits", day)
    assert titles(c.get(f"/crm/projects?from={day}&to={day}")) == ["Vitrerie"]
    assert titles(c.get(f"/crm/projects?from={day + timedelta(days=1)}")) == []
    assert c.post(f"/crm/visits/{visit}/cancel").status_code == 200
    assert titles(c.get(f"/crm/projects?from={day}&to={day}")) == []


def test_the_orders_and_invoices_by_words_and_dates(c: TestClient) -> None:
    billing_ready(c)
    bags = new_product(c, "Sac poubelle 90 l")
    order = placed_order(c, [(bags, "2", 450)])
    by_id = [("q=hygiène sac", 1), ("q=hygiene gants", 0), ("q=BC-", 1), ("q=martin", 0)]
    for query, found in by_id:
        assert len(c.get(f"/crm/orders?{query}").json()) == found, query
    today = paris_today()
    assert [o["id"] for o in c.get(f"/crm/orders?from={today}").json()] == [order]
    assert c.get(f"/crm/orders?to={today - timedelta(days=1)}").json() == []

    client = invoice_client(c, "Dupont SA")
    invoice = issued(c, new_invoice(c, client, title="Vitres de mars"))
    draft = new_invoice(c, client, title="Vitres d'avril")
    found = c.get("/crm/invoices?q=dupont vitres").json()["items"]
    assert {i["id"] for i in found} == {invoice["id"], draft}
    dated = c.get(f"/crm/invoices?from={today}&to={today}").json()["items"]
    assert [i["id"] for i in dated] == [invoice["id"]]  # a draft has no date yet
    assert c.get(f"/crm/invoices?to={today - timedelta(days=1)}").json()["items"] == []
    export = c.get(f"/crm/invoices/export.xlsx?from={today}&q=vitres dupont")
    assert export.status_code == 200


def test_the_clients_by_words_in_any_order_and_siret(c: TestClient) -> None:
    lyon = invoice_client(c, "Dupont SA")
    new_client(c, "Dupont Frères", city="Paris")
    c.post(f"/crm/clients/{lyon}/contacts", json={"name": "Mme Exemple"})
    for q in ("lyon dupont", "exemple dupont", "732 829 320", "73282932000074"):
        assert titles(c.get("/crm/clients", params={"q": q}), "name") == ["Dupont SA"], q


def seeded(c: TestClient, queue: FakeQueue) -> None:
    billing_ready(c)
    client = invoice_client(c, "Dupont SA")
    new_quote(c, client, lump(9_000), title="Vitres")
    new_contract(c, client, title="Entretien des bureaux")
    new_project(c, client, title="Décapage")
    new_invoice(c, client, title="Mars")
    work = new_project(c, client, title="Parking")
    placed_order(c, [(None, "1", 100)], project_id=work["id"], destination="project")
    new_bid(c, title="Nettoyage des écoles", buyer_name="Mairie de Dupont")
    new_agent(c, "Karim Dupont")
    new_product(c, "Savon Dupont")
    queue.drain_quotes(FakeConverter())


def test_one_search_over_the_whole_company(c: TestClient, queue: FakeQueue) -> None:
    seeded(c, queue)
    found = c.get("/crm/search?q=dupont").json()
    by_kind: dict[str, list[dict[str, Any]]] = {}
    for item in found["items"]:
        by_kind.setdefault(item["kind"], []).append(item)
    assert list(by_kind) == [
        "client",
        "contract",
        "project",
        "quote",
        "invoice",
        "bid",
        "agent",
        "product",
    ]
    [client] = by_kind["client"]
    assert (client["title"], client["detail"]) == ("Dupont SA", "Entreprise · Lyon")
    assert client["href"] == f"/crm/clients/{client['id']}"
    [quote] = by_kind["quote"]
    assert quote["title"] == "Vitres" and quote["detail"].endswith("brouillon · Dupont SA")
    assert quote["href"] == f"/crm/devis/{quote['id']}"
    [bid] = by_kind["bid"]
    assert bid["detail"] == "Appel d'offres · à étudier · Mairie de Dupont"
    assert bid["href"] == f"/dossiers/{bid['id']}"
    assert by_kind["product"][0]["href"] == "/crm/stock?q=Savon%20Dupont"
    assert {i["title"] for i in by_kind["project"]} == {"Décapage", "Parking"}
    assert found["more"] == []
    [order] = c.get("/crm/search?q=gants hygiene").json()["items"]
    assert order["kind"] == "order" and order["href"].startswith("/crm/commandes/")
    assert order["title"].endswith("Hygiène Pro") and order["detail"] == "commandée · Gants nitrile"
    # every address given is one the lists know; nothing to look for: nothing found
    assert c.get("/crm/search?q=  ").json() == {"items": [], "more": []}
    assert c.get("/crm/search?q=zzz").json()["items"] == []


def test_the_search_says_when_there_are_more(c: TestClient) -> None:
    for n in range(4):
        new_client(c, f"Dupont {n}")
    found = c.get("/crm/search?q=dupont&limit=3").json()
    assert [i["title"] for i in found["items"]] == ["Dupont 0", "Dupont 1", "Dupont 2"]
    assert found["more"] == ["client"]
    assert c.get("/crm/search?q=dupont&limit=21").status_code == 422


def test_the_search_keeps_to_the_rights_and_the_modules(
    c: TestClient, make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    seeded(c, queue)
    blind = colleague_of(c, make_client, outbox, sees_prices=False)
    kinds = {i["kind"] for i in blind.get("/crm/search?q=dupont").json()["items"]}
    assert kinds == {"client", "contract", "project", "bid", "agent", "product"}
    assert blind.get("/crm/search?q=gants hygiene").json()["items"] == []
    other = crm_company(make_client, outbox, db, 2, modules=("crm",))
    assert other.get("/crm/search?q=dupont").json()["items"] == []
    theirs = {"kind": "company", "name": "Dupont Paris"}
    assert other.post("/crm/clients", json=theirs).status_code == 201
    assert [i["title"] for i in other.get("/crm/search?q=dupont").json()["items"]] == [
        "Dupont Paris"
    ]


def test_archived_records_are_left_out(c: TestClient) -> None:
    client, agent = new_client(c, "Dupont SA"), new_agent(c, "Dupont")
    c.delete(f"/crm/clients/{client}")
    c.delete(f"/crm/agents/{agent}")
    assert c.get("/crm/search?q=dupont").json()["items"] == []
