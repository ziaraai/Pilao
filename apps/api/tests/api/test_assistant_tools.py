"""The tools of the assistant (ADR-069): the right record or a question, never a guess; what an
account may not see is neither offered nor given; everything is written in the journal."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AssistantEntry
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
    visit_on,
)
from tests.api.test_bids import new_bid
from tests.api.test_crm_contracts import new_contract
from tests.api.test_crm_projects import new_project
from tests.api.test_crm_quotes import lump, new_quote
from tests.api.test_price_right import colleague_of
from tests.conftest import Outbox

ALL = ("veille", "reponse", "crm", "assistant")


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


def talk(c: TestClient) -> str:
    res = c.post("/assistant/conversations", json={"channel": "voice"})
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def use(c: TestClient, name: str, conversation: str | None = None, /, **args: object) -> Any:
    url = f"/assistant/conversations/{conversation or talk(c)}/tools"
    res = c.post(url, json={"name": name, "args": args})
    assert res.status_code == 200, res.text
    return res.json()


def offered(c: TestClient) -> set[str]:
    res = c.get("/assistant/tools")
    assert res.status_code == 200, res.text
    return {t["name"] for t in res.json()}


# ---------- which record -------------------------------------------------------------------


def test_the_quote_of_a_client_opens(c: TestClient) -> None:
    dupont = new_client(c, "Dupont SA")
    new_contract(c, dupont, title="Entretien des bureaux")
    quote = new_quote(c, dupont, lump(93_600), title="Nettoyage des vitres")
    out = use(c, "find", what="le devis Dupont")
    assert (out["ok"], out["open"]) == (True, f"/crm/devis/{quote['id']}")
    assert out["facts"]["montant_ht"] == "936,00 €"  # ready to say, never cents
    assert out["facts"]["client"] == "Dupont SA" and out["facts"]["etat"] == "brouillon"
    assert [card["title"] for card in out["cards"]] == ["Nettoyage des vitres"]


def test_several_records_are_listed_and_nothing_opens(c: TestClient) -> None:
    dupont = new_client(c, "Dupont SA")
    new_quote(c, dupont, lump(90_000), title="Vitres")
    second = new_quote(c, dupont, lump(50_000), title="Remise en état")
    conversation = talk(c)
    out = use(c, "find", conversation, what="Dupont", kind="quote")
    assert (out["ok"], out["open"], out["facts"]["nombre"]) == (False, None, 2)
    refs = {f["quoi"]: f["ref"] for f in out["facts"]["plusieurs"]}
    # the short reference says which one
    chosen = use(c, "find", conversation, what=refs["Remise en état"])
    assert chosen["open"] == f"/crm/devis/{second['id']}"


def test_a_name_heard_a_little_wrong_is_proposed_not_opened(c: TestClient) -> None:
    new_quote(c, new_client(c, "Dupont SA"), lump(90_000), title="Vitres")
    out = use(c, "find", what="Dupond", kind="quote")
    assert (out["ok"], out["open"]) == (False, None)
    assert [f["quoi"] for f in out["facts"]["noms_proches"]] == ["Vitres"]
    nothing = use(c, "find", what="Schmidt")
    assert (nothing["ok"], nothing["facts"]["noms_proches"]) == (False, [])


def test_the_exact_name_wins_over_a_longer_one(c: TestClient) -> None:
    client = new_client(c, "Dupont")
    new_client(c, "Duponteau")
    new_quote(c, client, lump(90_000), title="Vitres")
    assert use(c, "find", what="Dupont")["open"] == f"/crm/clients/{client}"


def test_a_number_finds_its_document_only(c: TestClient) -> None:
    billing_ready(c)
    client = invoice_client(c, "Dupont SA")
    quote = new_quote(c, client, lump(90_000), title="Devis des vitres")
    invoice = issued(c, new_invoice(c, client, title="Vitres de mars"))
    assert str(quote["number"])[1:] == str(invoice["number"])[1:]  # D- and F-, the same digits
    assert use(c, "find", what=str(quote["number"]))["open"] == f"/crm/devis/{quote['id']}"
    assert use(c, "find", what=str(invoice["number"]))["open"] == f"/crm/factures/{invoice['id']}"


# ---------- what it reads ------------------------------------------------------------------


def test_reading_each_kind_of_record(c: TestClient) -> None:
    billing_ready(c)
    client = invoice_client(c, "Dupont SA", phone="04 78 00 00 00")
    invoice = issued(c, new_invoice(c, client, title="Vitres de mars"))
    contract = new_contract(c, client, title="Entretien", annual_price_cents=1_200_000)
    work = new_project(c, client, title="Décapage")
    day = paris_today() + timedelta(days=1)
    visit_on(c, f"/crm/projects/{work['id']}/visits", day)
    bid = new_bid(c, title="Entretien du groupe scolaire")

    read = use(c, "read", what="Vitres de mars")["facts"]
    assert (read["numero"], read["montant_ttc"]) == (invoice["number"], "175,00 €")
    assert read["reste_a_encaisser"] == "175,00 €" and read["etat"] == "émise"
    read = use(c, "read", what="Dupont", kind="contract")["facts"]
    assert (read["numero"], read["prix_annuel_ht"]) == (contract["number"], "12 000,00 €")
    read = use(c, "read", what="décapage")["facts"]
    assert (read["etat"], read["passages"]) == ("prévu", 1)
    read = use(c, "read", what="Dupont SA", kind="client")
    assert read["facts"]["telephone"] == "04 78 00 00 00" and read["open"] is None
    assert use(c, "read", what="groupe scolaire")["cards"][0]["href"] == f"/dossiers/{bid}"


def test_a_list_counts_for_the_model(c: TestClient) -> None:
    dupont, martin = new_client(c, "Dupont SA"), new_client(c, "Martin")
    for client, price in ((dupont, 90_000), (dupont, 50_050), (martin, 10_000)):
        new_quote(c, client, lump(price), title="Vitres")
    out = use(c, "list", kind="quote", state="draft", words="dupont")
    assert (out["facts"]["nombre"], out["facts"]["total_ht"]) == (2, "1 400,50 €")
    assert out["open"] == "/crm/devis?filtre=brouillons&q=dupont"
    today = paris_today().isoformat()
    out = use(c, "list", kind="quote", start=today, end=today)
    assert out["facts"]["nombre"] == 3 and (
        out["open"] == f"/crm/devis?filtre=tous&du={today}&au={today}"  # it opens on « En cours »
    )
    empty = use(c, "list", kind="invoice", state="late")
    assert (empty["ok"], empty["facts"]["nombre"]) == (True, 0)
    refused = use(c, "list", kind="quote", state="paid")  # not a state of a quote
    assert refused["ok"] is False and "brouillon" in str(refused["facts"])


def test_the_planning_of_a_person(c: TestClient) -> None:
    amel, karim = new_agent(c, "Amel"), new_agent(c, "Karim")
    work = new_project(c, new_client(c, "Dupont SA"), title="Vitrerie")
    day = paris_today() + timedelta(days=1)
    url = f"/crm/projects/{work['id']}/visits"
    visit_on(c, url, day, [amel])
    visit_on(c, url, day, [karim], start="14:00")
    out = use(c, "planning", start=day.isoformat(), end=day.isoformat(), person="Karim")
    assert out["facts"]["nombre"] == 1
    [row] = out["facts"]["passages"]
    assert (row["heure"], row["client"], row["agents"]) == ("14:00", "Dupont SA", ["Karim"])
    assert out["open"] == f"/crm/planning?vue=semaine&semaine={day}&agent={karim}"
    assert use(c, "planning", person="Zoé")["ok"] is False
    far = (day + timedelta(days=100)).isoformat()
    assert use(c, "planning", start=day.isoformat(), end=far)["ok"] is False  # the screen's limit


def test_the_stock_the_hours_the_figures_and_the_day(c: TestClient) -> None:
    new_product(c, "Sac poubelle 90 l", alert_qty="5")
    out = use(c, "stock", state="to_order")
    assert [r["article"] for r in out["facts"]["articles"]] == ["Sac poubelle 90 l"]
    assert out["open"] == "/crm/stock?filtre=commander"
    assert use(c, "hours")["open"] == "/crm/equipe?onglet=heures"
    assert use(c, "hours", month="2026-08")["facts"]["mois"] == "août 2026"
    assert use(c, "figures")["facts"]["chiffre_affaires_ht"] == "0,00 €"
    todo = use(c, "to_do")
    assert todo["open"] == "/crm" and todo["facts"]["nombre"] >= 1
    assert use(c, "open_page", screen="planning")["open"] == "/crm/planning"


def test_the_price_list(c: TestClient) -> None:
    services = [{"name": "Vitres", "unit": "m²", "price_cents": 250}]
    assert c.put("/profile/services", json={"services": services}).status_code == 200
    out = use(c, "price_list", words="vitre")
    assert out["facts"]["prestations"] == [{"nom": "Vitres", "prix_ht": "2,50 € le m²"}]


# ---------- the rights ---------------------------------------------------------------------


def test_without_the_prices_none_is_offered_nor_given(
    c: TestClient, make_client: Factory, outbox: Outbox
) -> None:
    client = new_client(c, "Dupont SA")
    new_quote(c, client, lump(93_600), title="Vitres")
    new_contract(c, client, title="Entretien", annual_price_cents=1_200_000)
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    closed = {"figures", "price_list", "draft_quote", "draft_invoice"}
    assert closed <= offered(c) and not closed & offered(office)
    kinds = next(t for t in office.get("/assistant/tools").json() if t["name"] == "list")
    assert "quote" not in kinds["parameters"]["properties"]["kind"]["enum"]

    for name, args in (
        ("figures", {}),
        ("list", {"kind": "quote"}),
        ("find", {"what": "Vitres", "kind": "quote"}),
        ("open_page", {"screen": "devis"}),
    ):
        out = use(office, name, **args)
        assert (out["ok"], out["open"], out["cards"]) == (False, None, []), name
    everything = [
        use(office, "find", what="Dupont SA"),
        use(office, "read", what="Entretien"),
        use(office, "list", kind="contract"),
        use(office, "to_do"),
    ]
    assert "€" not in str(everything) and "Vitres" not in str(everything)


def test_each_tool_needs_its_module(make_client: Factory, outbox: Outbox, db: Session) -> None:
    bids = crm_company(make_client, outbox, db, 2, modules=("reponse", "assistant"))
    tenders = {"read_tender", "search_tender", "read_chapter", "note_on_tender", "company"}
    tenders |= {"settle_comment", "rerun_analysis", "open_file", "create_tender", "change_tender"}
    tenders |= {
        "price_tender",
        "work_on_tender",
        "change_memoir",
        "rewrite_chapter",
        "fill_missing",
    }
    tenders |= {"place_files", "read_file", "who_won"}
    # the rarer ones (ADR-097)
    tenders |= {"tender_details", "memoir_plan", "dce_mail", "dce_robot", "profile_proposals"}
    tenders |= {"change_search", "profile_line", "change_prices", "manage_paper"}
    tenders |= {"document_settings", "line_from_file", "word_to_fill"}
    everyone = {"remind", "change_reminder", "remember"}  # the person's own (ADR-087)
    everyone |= {"change_company", "members", "put_back"}
    assert offered(bids) == {"find", "list", "read", "open_page", "to_do"} | everyone | tenders
    assert use(bids, "planning")["ok"] is False
    none = crm_company(make_client, outbox, db, 3, modules=("crm",))
    assert none.get("/assistant/tools").status_code == 403
    assert none.post("/assistant/conversations", json={"channel": "text"}).status_code == 403


def test_a_conversation_is_only_its_person_s(
    c: TestClient, make_client: Factory, outbox: Outbox, db: Session
) -> None:
    mine = talk(c)
    colleague = colleague_of(c, make_client, outbox)
    other = crm_company(make_client, outbox, db, 2, modules=ALL)
    new_client(other, "Schmidt")
    for stranger in (colleague, other):
        url = f"/assistant/conversations/{mine}/tools"
        assert stranger.post(url, json={"name": "to_do"}).status_code == 404
        assert stranger.get(f"/assistant/conversations/{mine}").status_code == 404
    assert use(c, "find", what="Schmidt")["ok"] is False  # another company's client


def test_everything_asked_is_in_the_journal(c: TestClient, db: Session) -> None:
    new_client(c, "Dupont SA")
    conversation = talk(c)
    use(c, "find", conversation, what="Dupont")
    use(c, "delete_everything", conversation)  # not a tool: refused, and written too
    use(c, "find", conversation)  # nothing said
    rows = db.scalars(select(AssistantEntry).order_by(AssistantEntry.seq)).all()
    assert [(r.tool, r.ok) for r in rows] == [
        ("find", True),
        ("delete_everything", False),
        ("find", False),
    ]
    assert rows[0].args == {"what": "Dupont"} and rows[0].facts["nom"] == "Dupont SA"
