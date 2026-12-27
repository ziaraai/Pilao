"""The rest of the CRM, by the assistant (ADR-097): what each page changes, a tool changes."""

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.crm_team import today
from tests.api.assistant_helpers import says
from tests.api.crm_helpers import (
    Factory,
    bare_project,
    billing_ready,
    crm_company,
    invoice_client,
    new_agent,
    new_client,
    new_product,
    new_supplier,
    product,
    ready_invoice,
)
from tests.api.test_assistant_crm_acts import sure
from tests.api.test_assistant_tools import ALL, offered, talk, use
from tests.api.test_crm_contracts import new_contract
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    ready = crm_company(make_client, outbox, db, modules=ALL)
    billing_ready(ready)
    return ready


def get(c: TestClient, path: str) -> Any:
    res = c.get(path)
    assert res.status_code == 200, res.text
    return res.json()


# ---------- a client ------------------------------------------------------------------------


def test_an_address_of_a_client_is_added_changed_and_removed(c: TestClient, db: Session) -> None:
    client = new_client(c, "Dupont SA")
    made = use(
        c,
        "client_details",
        what="Dupont",
        step="add_address",
        which="Entrepôt",
        address="3 rue des Lilas",
        postal_code="69003",
        city="Lyon",
    )
    assert made["ok"] and made["open"] == f"/crm/clients/{client}", made
    again = use(c, "client_details", what="Dupont", step="add_address", which="entrepôt")
    assert "déjà" in again["facts"]["fait"]
    use(c, "client_details", what="Dupont", step="edit_address", which="entrepôt", city="Bron")
    (site,) = get(c, f"/crm/clients/{client}")["sites"]
    assert (site["name"], site["address_line"], site["city"]) == (
        "Entrepôt",
        "3 rue des Lilas",
        "Bron",
    )
    sure(c, db, "client_details", what="Dupont", step="remove_address", which="entrepôt")
    assert get(c, f"/crm/clients/{client}")["sites"] == []


def test_a_contact_and_a_note_are_removed(c: TestClient, db: Session) -> None:
    client = new_client(c, "Dupont SA")
    for name in ("Amel Berrada", "Paul Martin"):
        use(c, "edit_client", what="Dupont", contact_name=name)
    use(c, "edit_client", what="Dupont", note="Fermé le lundi")
    unknown = use(c, "client_details", what="Dupont", step="remove_contact", which="Zoé")
    assert not unknown["ok"] and "Amel Berrada" in str(unknown["facts"])
    sure(c, db, "client_details", what="Dupont", step="remove_contact", which="Martin")
    sure(c, db, "client_details", what="Dupont", step="remove_note", which="lundi")
    page = get(c, f"/crm/clients/{client}")
    assert [x["name"] for x in page["contacts"]] == ["Amel Berrada"]
    assert not [e for e in page["history"] if e["kind"] == "note"]


# ---------- the team and the articles --------------------------------------------------------


def test_an_agent_is_changed_linked_and_leaves(c: TestClient, db: Session) -> None:
    agent = new_agent(c, "Karim Benali")
    out = use(c, "change_agent", what="Karim", step="edit", phone="06 11 22 33 44", role="Vitrier")
    assert out["ok"], out
    (now,) = get(c, "/crm/agents")
    assert (now["phone"], now["qualification"]) == ("06 11 22 33 44", "Vitrier")
    link = use(c, "change_agent", what="Karim", step="link")
    (card,) = link["cards"]
    assert (card["kind"], card["id"], card["title"]) == (
        "agent_link",
        agent,
        "Lien de Karim Benali",
    )
    assert "/a/" not in str(link)  # the address is never kept: made when the button is touched
    c.post(f"/crm/agents/{agent}/link")
    sure(c, db, "change_agent", what="Karim", step="cut_link")
    assert get(c, "/crm/agents")[0]["has_link"] is False
    sure(c, db, "change_agent", what="Karim", step="archive")
    assert get(c, "/crm/agents") == []


def test_an_article_is_changed_and_archived(c: TestClient, db: Session) -> None:
    supplier = new_supplier(c)
    article = new_product(c, stock_qty="4")
    out = use(
        c,
        "change_product",
        what="sac poubelle",
        step="edit",
        cost_euros="5,20",
        supplier="Hygiène Pro",
        supplier_ref="SP90",
        storage="Étagère B",
        alert=5,
        reorder=20,
    )
    assert out["ok"], out
    now = product(c, article)
    assert (now["cost_cents"], now["supplier_id"], now["storage"]) == (520, supplier, "Étagère B")
    assert (Decimal(now["alert_qty"]), Decimal(now["reorder_qty"])) == (5, 20)
    assert Decimal(now["stock_qty"]) == 4  # counted apart
    sure(c, db, "change_product", what="sac poubelle", step="archive")
    assert get(c, "/crm/products") == []


# ---------- the contracts and the works -------------------------------------------------------


def test_a_contract_is_changed_and_gets_its_rhythm(c: TestClient, db: Session) -> None:
    client = new_client(c, "Dupont SA")
    contract = new_contract(c, client, title="Entretien des bureaux")["id"]
    karim = new_agent(c, "Karim Benali")
    out = use(
        c,
        "change_contract",
        what="Entretien des bureaux",
        title="Entretien des bureaux et vitres",
        amount_euros=900,
        per="month",
        notice_days=60,
        renewal=False,
        end="2030-12-31",
    )
    assert out["ok"], out
    now = get(c, f"/crm/contracts/{contract}")
    assert (now["title"], now["annual_price_cents"], now["notice_days"], now["tacit_renewal"]) == (
        "Entretien des bureaux et vitres",
        1_080_000,
        60,
        False,
    )
    said: dict[str, Any] = {
        "what": "Entretien des bureaux",
        "slots": [
            {"days": ["monday", "thursday"], "time": "06:00", "minutes": 120, "agents": ["Karim"]}
        ],
    }
    first = use(c, "set_rhythm", **said)
    assert first["ok"], first  # nothing planned yet: nothing to lose
    schedule = get(c, f"/crm/contracts/{contract}/schedule")
    assert [(s["weekday"], s["duration_minutes"]) for s in schedule["slots"]] == [
        (0, 120),
        (3, 120),
    ]
    assert schedule["slots"][0]["agent_ids"] == [karim]
    said["every_weeks"] = 2
    question, _ = sure(c, db, "set_rhythm", **said)  # the visits to come are planned again
    assert "lundi et jeudi" in question and "2 semaines" in question
    assert get(c, f"/crm/contracts/{contract}/schedule")["every_weeks"] == 2


def test_a_project_is_renamed_and_noted(c: TestClient) -> None:
    project = bare_project(c)
    out = use(
        c, "change_project", what="Vitrerie", title="Vitrerie du hall", note="Clé chez le gardien"
    )
    assert out["ok"], out
    now = get(c, f"/crm/projects/{project}")
    assert (now["title"], now["notes"]) == ("Vitrerie du hall", "Clé chez le gardien")


# ---------- a visit ---------------------------------------------------------------------------


def planned(c: TestClient, days: int = 0) -> tuple[str, str]:
    """A visit of Karim on a project; ``days`` from today."""
    agent, project = new_agent(c, "Karim Benali"), bare_project(c)
    res = c.post(
        f"/crm/projects/{project}/visits",
        json={
            "day": (today() + timedelta(days=days)).isoformat(),
            "start_time": "08:00",
            "duration_minutes": 120,
            "agent_ids": [agent],
        },
    )
    assert res.status_code == 201, res.text
    return res.json()["id"], agent


def test_a_visit_takes_its_note_and_hours(c: TestClient) -> None:
    visit, _ = planned(c, days=-1)
    where = {"what": "Vitrerie", "day": (today() - timedelta(days=1)).isoformat()}
    noted = use(c, "visit_details", step="note", note="Digicode 1234", **where)
    assert noted["ok"], noted
    clocked = use(c, "visit_details", step="clock", arrived="08:05", left="10:20", **where)
    assert clocked["ok"], clocked
    now = get(c, f"/crm/visits/{visit}")
    assert now["office_note"] == "Digicode 1234" and now["worked_minutes"] == 135


def test_a_visit_takes_the_products_used(c: TestClient) -> None:
    visit, _ = planned(c)
    bags = new_product(c, stock_qty="10")
    where = {"what": "Vitrerie", "day": today().isoformat()}
    used = use(c, "visit_details", step="used", article="sac", quantity=3, **where)
    assert used["ok"], used
    now = get(c, f"/crm/visits/{visit}")
    assert [(u["product_id"], Decimal(u["quantity"])) for u in now["usages"]] == [(bags, 3)]
    gone = use(c, "visit_details", step="remove_used", article="sac", **where)
    assert gone["ok"], gone
    assert get(c, f"/crm/visits/{visit}")["usages"] == []


def test_what_a_visit_takes_from_the_depot(c: TestClient) -> None:
    visit, _ = planned(c)
    new_product(c, stock_qty="10")
    listed = use(
        c, "usual_items", what="Vitrerie", items=[{"article": "sac poubelle", "quantity": 2}]
    )
    assert listed["ok"], listed
    where = {"what": "Vitrerie", "day": today().isoformat()}
    more = use(c, "visit_details", step="bring", article="sac", quantity=1, note="Hall", **where)
    assert more["ok"], more
    (line,) = get(c, f"/crm/visits/{visit}/picks")
    assert Decimal(line["quantity"]) == 3
    assert use(c, "visit_details", step="loaded", article="sac", **where)["ok"]
    assert get(c, f"/crm/visits/{visit}/picks")[0]["loaded_by"] is not None
    assert use(c, "visit_details", step="returned", article="sac", quantity=1, **where)["ok"]
    assert Decimal(get(c, f"/crm/visits/{visit}/picks")[0]["returned_qty"]) == 1
    mop = new_product(c, name="Balai", stock_qty="3")
    use(c, "visit_details", step="bring", article="balai", **where)
    whole = use(c, "visit_details", step="loaded", **where)  # « tout est chargé »
    assert "Tout est chargé : 2" in whole["facts"]["fait"], whole
    assert all(x["loaded_by"] for x in get(c, f"/crm/visits/{visit}/picks"))
    assert mop in [x["product_id"] for x in get(c, f"/crm/visits/{visit}/picks")]
    empty = use(
        c, "usual_items", what="Vitrerie", items=[{"article": "sac poubelle", "remove": True}]
    )
    assert empty["ok"], empty


# ---------- the invoices ----------------------------------------------------------------------


def test_a_free_invoice_is_written(c: TestClient) -> None:
    client = invoice_client(c)
    name = get(c, f"/crm/clients/{client}")["name"]
    out = use(
        c,
        "draft_invoice",
        what=name,
        title="Nettoyage après travaux",
        lines=[
            {"service": "Nettoyage", "quantity": 2, "unit": "jour", "price_euros": 450},
            {"service": "Location nacelle", "quantity": 1, "unit": "forfait", "price_euros": 300},
        ],
    )
    assert out["ok"] and out["cards"][0]["draft"], out
    (made,) = get(c, "/crm/invoices")["items"]
    assert (made["title"], made["total_ht_cents"]) == ("Nettoyage après travaux", 120_000)
    asked = use(c, "draft_invoice", what=name, lines=[{"service": "Lavage", "quantity": 1}])
    assert not asked["ok"] and "prix" in str(asked["facts"]["a_demander"])


def test_a_payment_noted_by_mistake_is_removed(
    c: TestClient, db: Session, queue: FakeQueue
) -> None:
    invoice = ready_invoice(c, queue)
    paid = use(c, "change_invoice", what=invoice["number"], step="paid", method="cheque")
    assert paid["ok"], paid
    assert get(c, f"/crm/invoices/{invoice['id']}")["payments"]
    sure(c, db, "change_invoice", what=invoice["number"], step="unpaid")
    assert get(c, f"/crm/invoices/{invoice['id']}")["payments"] == []


# ---------- the rights --------------------------------------------------------------------------


def test_without_the_prices_nothing_of_money(
    c: TestClient, make_client: Factory, outbox: Outbox
) -> None:
    new_contract(c, new_client(c, "Dupont SA"), title="Entretien des bureaux")
    new_product(c)
    new_agent(c, "Karim Benali")
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    assert "change_contract" not in offered(office)
    kept = use(office, "change_product", what="sac", step="edit", cost_euros=9, storage="B2")
    assert kept["ok"] and get(c, "/crm/products")[0]["cost_cents"] == 450
    assert "€" not in str(kept)
    use(office, "change_agent", what="Karim", step="edit", hourly_cost_euros=30)
    assert get(c, "/crm/agents")[0]["hourly_cost_cents"] is None


def test_a_rarer_tool_says_what_it_takes(c: TestClient) -> None:
    out = use(c, "client_details")
    assert not out["ok"] and any("step*" in x for x in out["facts"]["a_lui_donner"])
    wrong = use(c, "client_details", what="Dupont", step="paint")
    assert any("add_address" in x for x in wrong["facts"]["a_lui_donner"])


def test_nothing_is_removed_on_a_no(c: TestClient, db: Session) -> None:
    new_agent(c, "Karim Benali")
    conversation = talk(c)
    use(c, "change_agent", conversation, what="Karim", step="archive")
    says(db, conversation, "non")
    assert not use(c, "change_agent", conversation, what="Karim", step="archive")["ok"]
    assert len(get(c, "/crm/agents")) == 1
