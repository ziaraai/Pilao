"""What the person orders on the CRM (ADR-077): what can be undone is done at once, what is final
waits for their « oui », nothing is made up, and the rights of the account stay."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.domain.vault import paris_today
from tests.api.assistant_helpers import says
from tests.api.crm_helpers import (
    Factory,
    accepted_quote,
    bare_project,
    billing_ready,
    contract_with_clocked_hours,
    crm_company,
    invoice_client,
    new_agent,
    new_client,
    new_invoice,
    new_product,
    new_supplier,
    placed_order,
    product,
    ready_invoice,
)
from tests.api.test_assistant_tools import ALL, offered, talk, use
from tests.api.test_crm_contracts import new_contract
from tests.api.test_crm_quotes import lump, new_quote
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    ready = crm_company(make_client, outbox, db, modules=ALL)
    billing_ready(ready)
    return ready


def sure(c: TestClient, db: Session, name: str, /, **args: object) -> Any:
    """Asked once, then done after the person's « oui »."""
    conversation = talk(c)
    asked = use(c, name, conversation, **args)
    assert not asked["ok"] and asked["facts"]["a_demander"].endswith("?"), asked
    assert not use(c, name, conversation, **args)["ok"]  # the model cannot answer for them
    says(db, conversation)
    done = use(c, name, conversation, **args)
    assert done["ok"], done
    return asked["facts"]["a_demander"], done


# ---------- the quotes ---------------------------------------------------------------------


def test_a_quote_moves_on_and_becomes_a_project_then_a_contract(
    c: TestClient, queue: FakeQueue, converter: FakeConverter
) -> None:
    quote = new_quote(c, new_client(c, "Tilleuls"), lump(93_600), title="Vitres")
    queue.drain_quotes(converter)
    out = use(c, "change_quote", what="Tilleuls", step="accepted")
    assert out["ok"] and out["open"] == f"/crm/devis/{quote['id']}", out
    assert c.get(f"/crm/quotes/{quote['id']}").json()["stage"] == "accepted"
    project = use(c, "change_quote", what="Tilleuls", step="project")
    assert project["ok"] and project["open"].startswith("/crm/chantiers/"), project
    again = use(c, "change_quote", what="Tilleuls", step="project")
    assert again["facts"]["fait"] == "Déjà créé." and again["open"] == project["open"]
    contract = use(c, "change_quote", what="Tilleuls", step="contract")
    assert contract["ok"] and contract["open"].startswith("/crm/contrats/"), contract


def test_a_quote_lost_says_why_a_copy_is_new_and_a_draft_goes_after_the_yes(
    c: TestClient, queue: FakeQueue, converter: FakeConverter, db: Session
) -> None:
    quote = new_quote(c, new_client(c, "Tilleuls"), lump(93_600), title="Vitres")
    queue.drain_quotes(converter)
    asked = use(c, "change_quote", what="Tilleuls", step="lost")
    assert not asked["ok"] and "pourquoi" in asked["facts"]["a_demander"]
    assert use(c, "change_quote", what="Tilleuls", step="lost", reason="price")["ok"]
    now = c.get(f"/crm/quotes/{quote['id']}").json()
    assert (now["stage"], now["lost_reason"]) == ("lost", "price")
    copied = use(c, "change_quote", what=quote["number"], step="copy")
    assert copied["ok"] and quote["id"] not in copied["open"]
    number = c.get(f"/crm/quotes/{copied['open'].split('/')[-1]}").json()["number"]
    question, gone = sure(c, db, "change_quote", what=number, step="delete")
    assert number in question and gone["open"] == "/crm/devis"
    assert [q["number"] for q in c.get("/crm/quotes").json()["items"]] == [quote["number"]]


# ---------- the invoices -------------------------------------------------------------------


def test_an_invoice_is_issued_paid_in_part_then_whole(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    inv = new_invoice(c, invoice_client(c))
    question, issued = sure(c, db, "change_invoice", what="Tilleuls", step="issue")
    assert "numéro définitif" in question and "€ TTC" in question
    now = c.get(f"/crm/invoices/{inv}").json()
    assert now["status"] == "issued" and now["number"] in issued["facts"]["fait"]
    how = use(c, "change_invoice", what="Tilleuls", step="paid")
    assert not how["ok"] and "comment" in how["facts"]["a_demander"]

    conversation = talk(c)
    says(db, conversation, "ils ont viré 100 euros hier")
    paid = {"what": "Tilleuls", "step": "paid", "method": "transfer"}
    invented = use(c, "change_invoice", conversation, **paid, amount_euros=250)
    assert not invented["ok"], invented
    part = use(c, "change_invoice", conversation, **paid, amount_euros=100)
    assert part["ok"] and "100,00 €" in part["facts"]["fait"], part
    left = c.get(f"/crm/invoices/{inv}").json()["remaining_cents"]
    assert left == now["total_ttc_cents"] - 10_000
    whole = use(c, "change_invoice", **paid)
    assert whole["facts"]["reste_a_payer"] == "rien, elle est payée", whole
    assert c.get(f"/crm/invoices/{inv}").json()["remaining_cents"] == 0
    assert not use(c, "change_invoice", **paid)["ok"]


def test_an_invoice_is_cancelled_by_a_credit_note_a_draft_is_deleted(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    inv = ready_invoice(c, queue)
    assert use(c, "change_invoice", what=inv["number"], step="sent")["ok"]
    assert c.get(f"/crm/invoices/{inv['id']}").json()["sent_how"] == "manual"
    question, credit = sure(c, db, "change_invoice", what=inv["number"], step="cancel")
    assert inv["number"] in question and "avoir" in question
    assert "Avoir" in credit["facts"]["fait"] and str(inv["id"]) not in credit["open"]
    copied = use(c, "change_invoice", what=inv["number"], step="copy")
    assert copied["ok"], copied
    draft = "r-" + copied["open"].split("/")[-1][:8]
    _, gone = sure(c, db, "change_invoice", what=draft, step="delete")
    assert gone["open"] == "/crm/factures"


def test_what_is_missing_on_an_invoice_is_said_first(c: TestClient) -> None:
    new_invoice(c, new_client(c, "Sans adresse"))
    out = use(c, "change_invoice", what="Sans adresse", step="issue")
    assert not out["ok"] and "il manque" in out["facts"]["a_demander"], out


# ---------- the orders and the stock -------------------------------------------------------


def test_the_orders_are_prepared_placed_and_received(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    assert use(c, "change_order", step="prepare")["facts"]["fait"] == "Rien à commander."
    supplier = new_supplier(c)
    bags = new_product(c, supplier_id=supplier, alert_qty="10", reorder_qty="20", stock_qty="2")
    made = use(c, "change_order", step="prepare")
    assert made["ok"] and "Hygiène Pro" in made["facts"]["commandes"][0], made
    question, placed = sure(c, db, "change_order", step="place", what="Hygiène Pro")
    assert "Hygiène Pro" in question and "€ HT" in question
    number = placed["facts"]["fait"].split(" : ")[1].split(".")[0]
    before = float(str(product(c, bags)["stock_qty"]))
    sure(c, db, "change_order", step="received", what=number)
    assert float(str(product(c, bags)["stock_qty"])) > before
    assert not use(c, "change_order", step="cancel", what="Inconnue")["ok"]


def test_an_order_is_cancelled_and_nothing_more_is_received(c: TestClient, db: Session) -> None:
    placed_order(c, [(None, "4", 600)])
    sure(c, db, "change_order", step="cancel", what="Hygiène Pro")
    conversation = talk(c)
    use(c, "change_order", conversation, step="received", what="Hygiène Pro")
    says(db, conversation)
    late = use(c, "change_order", conversation, step="received", what="Hygiène Pro")
    assert not late["ok"] and "attend plus" in late["facts"]["probleme"]


def test_the_stock_is_counted_added_and_taken_out(c: TestClient, db: Session) -> None:
    bags = new_product(c, "Sac poubelle", stock_qty="5")
    conversation = talk(c)
    says(db, conversation, "il reste 12 sacs poubelle, et j'en sors 2,5")
    assert use(c, "change_stock", conversation, what="Sac poubelle", counted=12)["ok"]
    out = use(c, "change_stock", conversation, what="Sac poubelle", removed="2,5")
    assert out["facts"]["en_stock"].startswith("9,5"), out
    assert float(str(product(c, bags)["stock_qty"])) == 9.5
    assert not use(c, "change_stock", conversation, what="Sac poubelle", added=40)["ok"]
    assert not use(c, "change_stock", conversation, what="Sac poubelle")["ok"]


# ---------- the works, the contracts, the planning -----------------------------------------


def test_a_project_starts_with_its_visit_moves_and_ends(c: TestClient, db: Session) -> None:
    new_client(c, "Dupont SA")
    karim = new_agent(c, "Karim Benali")
    day = paris_today() + timedelta(days=3)
    args = {"client": "Dupont", "title": "Remise en état", "day": day.isoformat()}
    asked = use(c, "create_project", **args)
    assert not asked["ok"] and "heure" in asked["facts"]["a_demander"]
    nobody = use(c, "create_project", **args, time="8h30", minutes=120, agents=["Zoé"])
    assert not nobody["ok"] and c.get("/crm/projects").json()["items"] == []
    made = use(c, "create_project", **args, time="8h30", minutes=120, agents=["Karim"])
    assert made["ok"] and made["facts"]["passage"]["passage"]["heure"] == "08:30", made
    assert use(c, "create_project", **args, time="8:30", minutes=120)["open"] == made["open"]

    later = day + timedelta(days=1)
    moved = use(
        c, "change_visit", step="move", what="Dupont", new_day=later.isoformat(), new_time="14h"
    )
    assert moved["ok"] and "&passage=" in moved["open"], moved
    (visit,) = _visits(c, later)
    assert visit["start_time"].startswith("14:00") and visit["agents"][0]["agent_id"] == karim
    assert use(c, "change_visit", step="cancel", what="Dupont", day=later.isoformat())["ok"]
    assert _visits(c, later)[0]["status"] == "cancelled"
    assert use(c, "change_visit", step="restore", what="Dupont")["ok"]
    added = use(
        c,
        "change_visit",
        step="add",
        what="Dupont",
        day=later.isoformat(),
        new_time="17h",
        minutes=60,
    )
    assert added["ok"] and "sans agent" in added["facts"]["fait"], added
    several = use(c, "change_visit", step="done", what="Dupont")
    assert not several["ok"] and several["facts"]["nombre"] == 2
    ref = several["facts"]["plusieurs"][0]["ref"]
    assert use(c, "change_visit", step="done", what=ref)["ok"]
    assert not use(c, "change_visit", step="move", what="Dupont", person="Karim")["ok"]
    # a date is still planned: the yes first
    _, done = sure(c, db, "change_work", what="Dupont", step="finish")
    assert done["ok"] and [v["status"] for v in _visits(c, later)] == ["done", "cancelled"], done


def _visits(c: TestClient, day: Any) -> list[Any]:
    res = c.get("/crm/visits", params={"from": day.isoformat(), "to": day.isoformat()})
    assert res.status_code == 200, res.text
    return list(res.json())


def test_a_project_is_cancelled_after_the_yes(c: TestClient, db: Session) -> None:
    project = bare_project(c)
    sure(c, db, "change_work", what="Vitrerie", step="cancel")
    assert c.get(f"/crm/projects/{project}").json()["status"] == "cancelled"
    assert use(c, "change_work", what="Vitrerie", step="reopen")["ok"]  # nothing is lost
    assert c.get(f"/crm/projects/{project}").json()["status"] == "planned"


def test_what_was_made_by_mistake_goes_after_the_yes(
    c: TestClient, make_client: Factory, outbox: Outbox, db: Session
) -> None:
    project = bare_project(c)
    question, done = sure(c, db, "change_work", what="Vitrerie", step="delete")
    assert "définitivement" in question and done["open"] == "/crm/chantiers"
    assert c.get(f"/crm/projects/{project}").status_code == 404

    contract = new_contract(c, new_client(c, "Dupont SA"))["id"]
    colleague = colleague_of(c, make_client, outbox, sees_prices=False)
    assert not use(colleague, "change_work", what="Entretien", step="delete")["ok"]
    _, done = sure(c, db, "change_work", what="Entretien", step="delete")
    assert done["open"] == "/crm/contrats"
    assert c.get(f"/crm/contracts/{contract}").status_code == 404


def test_what_already_worked_is_not_deleted(c: TestClient, db: Session) -> None:
    contract = contract_with_clocked_hours(c, db, 60, 1500)
    conversation = talk(c)
    use(c, "change_work", conversation, what="Entretien", step="delete")
    says(db, conversation)
    refused = use(c, "change_work", conversation, what="Entretien", step="delete")
    assert not refused["ok"] and "arrêtez-le" in refused["facts"]["probleme"], refused
    assert c.get(f"/crm/contracts/{contract}").status_code == 200


def test_a_contract_is_made_paused_resumed_and_stopped(c: TestClient, db: Session) -> None:
    new_client(c, "Dupont SA")
    conversation = talk(c)
    says(db, conversation, "un contrat à 500 euros par mois pour Dupont, à partir du 4 janvier")
    args: dict[str, object] = {"client": "Dupont", "title": "Entretien des bureaux"}
    asked = use(c, "create_contract", conversation, **args)
    assert "montant" in asked["facts"]["a_demander"] and "jour" in asked["facts"]["a_demander"]
    args |= {"amount_euros": 500, "per": "month", "start": "2027-01-04"}
    made = use(c, "create_contract", conversation, **args)
    assert made["ok"] and made["facts"]["montant_par_an"] == "6 000,00 € HT", made
    url = f"/crm/contracts/{made['open'].split('/')[-1]}"
    assert use(c, "create_contract", conversation, **args)["open"] == made["open"]
    for step, status in (("pause", "paused"), ("resume", "active")):
        assert use(c, "change_work", what="Entretien", step=step)["ok"]
        assert c.get(url).json()["status"] == status
    sure(c, db, "change_work", what="Entretien", step="stop")
    assert c.get(url).json()["status"] == "stopped"


def test_an_unknown_client_comes_first(c: TestClient) -> None:
    out = use(c, "create_project", client="Consulat", title="Vitres")
    assert not out["ok"] and "créer sa fiche" in out["facts"]["a_demander"]


def test_the_team_and_the_articles(c: TestClient, db: Session) -> None:
    made = use(c, "create_agent", name="Karim Benali", phone="06 12 34 56 78")
    assert made["ok"], made
    assert "existe" in str(use(c, "create_agent", name="karim benali")["facts"]) or (
        len(c.get("/crm/agents").json()) == 1
    )
    asked = use(c, "create_product", name="Javel")
    assert not asked["ok"] and "compté en quoi" in asked["facts"]["a_demander"]
    assert use(c, "create_product", name="Javel", unit="bidon", quantity=4)["ok"]
    (bottle,) = c.get("/crm/products").json()
    assert (bottle["unit"], float(bottle["stock_qty"])) == ("bidon", 4.0)


# ---------- the rights ---------------------------------------------------------------------


def test_without_the_prices_no_money_moves(
    c: TestClient,
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    converter: FakeConverter,
) -> None:
    accepted_quote(c, queue, converter, invoice_client(c))
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    money = {"change_quote", "change_invoice", "change_order", "create_contract", "send_document"}
    assert money <= offered(c) and not money & offered(office)
    assert "change_visit" in offered(office)
    assert not use(office, "change_quote", what="Tilleuls", step="lost", reason="price")["ok"]
    made = use(office, "create_product", name="Javel", unit="bidon", cost_euros=12)
    assert made["ok"]
    assert c.get("/crm/products").json()[0]["cost_cents"] == 0
