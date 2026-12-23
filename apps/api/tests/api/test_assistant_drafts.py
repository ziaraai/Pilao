"""The drafts of the assistant (ADR-069): made with the prices of the company, marked, never
sent; a missing piece of information is asked, and nothing is created meanwhile."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog
from tests.api.crm_helpers import (
    Factory,
    accepted_quote,
    bare_project,
    billing_ready,
    clocked_on,
    crm_company,
    invoice_client,
    issued,
    new_client,
    paris_today,
    project_from_quote,
)
from tests.api.test_assistant_tools import ALL, talk, use
from tests.api.test_crm_contracts import new_contract
from tests.api.test_exports import FakeConverter
from tests.conftest import FakeQueue, Outbox

PRICES = [
    {"name": "Nettoyage des vitres", "unit": "m²", "price_cents": 250, "cost_cents": 90},
    {"name": "Remise en état", "unit": "forfait", "price_cents": 95_000},
    {"name": "Nettoyage courant", "unit": "heure", "price_cents": 2_800},
    {"name": "Nettoyage de parking", "unit": "m²", "price_cents": 120},
]


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    client = crm_company(make_client, outbox, db, modules=ALL)
    assert client.put("/profile/services", json={"services": PRICES}).status_code == 200
    return client


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


def quotes(c: TestClient) -> list[dict[str, object]]:
    return list(c.get("/crm/quotes").json()["items"])


def invoices(c: TestClient) -> list[dict[str, object]]:
    return list(c.get("/crm/invoices").json()["items"])


# ---------- a quote ------------------------------------------------------------------------


def test_a_quote_takes_the_prices_of_the_list(c: TestClient, db: Session) -> None:
    client = new_client(c, "Dupont SA")
    lines = [
        {"service": "vitres", "quantity": 120, "unit": "m2"},
        {"service": "remise en état"},  # a forfait is one
    ]
    out = use(c, "draft_quote", client="Dupont", lines=lines)
    [quote] = quotes(c)
    assert (out["ok"], out["open"]) == (True, f"/crm/devis/{quote['id']}")
    assert out["cards"][0]["draft"] is True and "a_verifier" not in out["facts"]
    assert out["facts"]["montant_ht"] == "1 250,00 €"  # 120 × 2,50 + 950
    made = c.get(f"/crm/quotes/{quote['id']}").json()
    assert (made["client_id"], made["stage"], made["by_assistant"]) == (client, "draft", True)
    assert [(x["label"], x["unit"], x["price_cents"]) for x in made["added_lines"]] == [
        ("Nettoyage des vitres", "m²", 250),
        ("Remise en état", "forfait", 95_000),
    ]
    assert made["added_lines"][0]["cost_cents"] == 90  # its cost too, for the margin
    assert db.scalar(select(AuditLog).where(AuditLog.action == "assistant_draft")) is not None


def test_a_dictated_price_is_kept_and_flagged(c: TestClient) -> None:
    new_client(c, "Dupont SA")
    lines = [
        {"service": "Lavage des bardages", "unit": "forfait", "price_euros": "1200,50"},
        {"service": "vitres", "quantity": 10, "price_euros": 2.5},  # the list's: nothing to check
    ]
    out = use(c, "draft_quote", client="Dupont", lines=lines, title="Façade nord")
    assert out["facts"]["a_verifier"] == ["Lavage des bardages : prix dicté, 1 200,50 € au forfait"]
    assert "prix dicté" in out["cards"][0]["detail"] and quotes(c)[0]["title"] == "Façade nord"


@pytest.mark.parametrize(
    ("client", "lines", "asked"),
    [
        ("Dupont", [{"service": "vitres"}], "quantité"),
        ("Dupont", [{"service": "Lavage de bardage", "quantity": 3, "unit": "jour"}], "prix"),
        ("Dupont", [{"service": "Bardage", "quantity": 3, "price_euros": 12}], "unité"),
        ("Dupont", [{"service": "nettoyage", "quantity": 3}], "laquelle"),
        ("Dupont", [{"service": "vitres", "quantity": 3, "unit": "heure"}], "m²"),
        ("Dupont", [], "prestations"),
        (None, [{"service": "vitres", "quantity": 3}], "client"),
        ("Dupond", [{"service": "vitres", "quantity": 3}], "noms proches"),
        ("Schmidt", [{"service": "vitres", "quantity": 3}], "Aucune fiche"),
    ],
)
def test_what_is_missing_is_asked_and_nothing_is_created(
    c: TestClient, client: str | None, lines: list[dict[str, object]], asked: str
) -> None:
    new_client(c, "Dupont SA")
    out = use(c, "draft_quote", client=client, lines=lines)
    assert (out["ok"], out["open"]) == (False, None)
    assert asked in str(out["facts"]["a_demander"]) and quotes(c) == []


def test_the_same_request_twice_makes_one_quote(c: TestClient) -> None:
    new_client(c, "Dupont SA")
    conversation = talk(c)
    args = {"client": "Dupont", "lines": [{"service": "vitres", "quantity": 10}]}
    first = use(c, "draft_quote", conversation, **args)
    again = use(c, "draft_quote", conversation, **args)
    assert first["open"] == again["open"] and len(quotes(c)) == 1
    other = {"client": "Dupont", "lines": [{"service": "vitres", "quantity": 12}]}
    assert use(c, "draft_quote", conversation, **other)["open"] != first["open"]


# ---------- an invoice ---------------------------------------------------------------------


def test_a_project_is_invoiced_on_its_time_or_its_quote(
    c: TestClient, queue: FakeQueue, converter: FakeConverter
) -> None:
    billing_ready(c)
    project = project_from_quote(c, queue, converter, 3_000)  # 10 h at 30 €
    clocked_on(c, f"/crm/projects/{project}/visits", 120, day=paris_today().isoformat())
    asked = use(c, "draft_invoice", what="ce chantier", kind="project")
    assert asked["ok"] is False  # « ce chantier » says none: the open page gives its reference
    ref = f"r-{project.replace('-', '')[:8]}"
    asked = use(c, "draft_invoice", what=ref)
    assert "temps passé" in str(asked["facts"]["a_demander"]) and invoices(c) == []
    out = use(c, "draft_invoice", what=ref, basis="time")
    assert out["ok"] is True and out["facts"]["montant_ht"] == "60,00 €"
    [invoice] = invoices(c)
    assert out["open"] == f"/crm/factures/{invoice['id']}"
    assert c.get(f"/crm/invoices/{invoice['id']}").json()["by_assistant"] is True
    again = use(c, "draft_invoice", what=ref, basis="time")
    assert again["open"] == out["open"] and "déjà" in str(again["facts"]) and len(invoices(c)) == 1


def test_a_project_without_a_quote_takes_its_time(c: TestClient) -> None:
    billing_ready(c)
    project = bare_project(c)
    nothing = use(c, "draft_invoice", what="Vitrerie")
    assert nothing["ok"] is False and "Aucune heure" in nothing["facts"]["probleme"]
    clocked_on(c, f"/crm/projects/{project}/visits", 90, day=paris_today().isoformat())
    out = use(c, "draft_invoice", what="Vitrerie")
    assert out["ok"] is True and "a_verifier" in out["facts"]  # no hourly price anywhere: 0 €


def test_an_accepted_quote_is_invoiced_in_parts(
    c: TestClient, queue: FakeQueue, converter: FakeConverter
) -> None:
    billing_ready(c)
    client = invoice_client(c, "Dupont SA")
    accepted_quote(c, queue, converter, client)  # 10 000 €
    asked = use(c, "draft_invoice", what="le devis Dupont")
    assert "acompte" in str(asked["facts"]["a_demander"])
    asked = use(c, "draft_invoice", what="le devis Dupont", part="advance")
    assert "pourcentage" in str(asked["facts"]["a_demander"]) and invoices(c) == []
    out = use(c, "draft_invoice", what="le devis Dupont", part="advance", percent=30)
    assert out["facts"]["montant_ht"] == "3 000,00 €"
    issued(c, str(invoices(c)[0]["id"]))
    out = use(c, "draft_invoice", what="le devis Dupont", part="balance")
    assert out["facts"]["montant_ht"] == "7 000,00 €"


def test_only_an_accepted_quote_is_invoiced(c: TestClient) -> None:
    new_client(c, "Dupont SA")
    lines = [{"service": "vitres", "quantity": 10}]
    assert use(c, "draft_quote", client="Dupont", lines=lines)["ok"]
    out = use(c, "draft_invoice", what="le devis Dupont", part="balance")
    assert out["ok"] is False and "accepté" in out["facts"]["probleme"] and invoices(c) == []


def test_a_contract_is_invoiced_for_the_period_of_the_day(c: TestClient) -> None:
    billing_ready(c)
    client = invoice_client(c, "Dupont SA")
    new_contract(c, client, title="Entretien", annual_price_cents=1_200_000)
    out = use(c, "draft_invoice", what="le contrat Dupont")
    assert out["ok"] is True and out["facts"]["periode"].startswith("du ")
    invoice = str(invoices(c)[0]["id"])
    again = use(c, "draft_invoice", what="le contrat Dupont")
    assert again["open"] == f"/crm/factures/{invoice}" and len(invoices(c)) == 1
    issued(c, invoice)
    billed = use(c, "draft_invoice", what="le contrat Dupont")
    assert billed["ok"] is False and "déjà sa facture" in billed["facts"]["probleme"]
