"""The company's own pages, by the assistant (ADR-097): its identity and its search, the lines of
its profile, its price list and cadences, its papers, its people, its settings."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.domain.vault import paris_today
from tests.api.assistant_helpers import says
from tests.api.crm_helpers import Factory, crm_company
from tests.api.test_assistant_crm_acts import sure
from tests.api.test_assistant_tools import ALL, offered, talk, use
from tests.api.test_knowledge import ready_doc
from tests.api.test_price_right import colleague_of
from tests.api.test_profile_suggestions import MEMOIR, FakeModel, model  # noqa: F401  (a fixture)
from tests.api.test_vault import read_doc
from tests.conftest import FakeQueue, FakeReader, Outbox

IBAN = "FR76 3000 6000 0112 3456 7890 189"


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


def get(c: TestClient, path: str) -> Any:
    res = c.get(path)
    assert res.status_code == 200, res.text
    return res.json()


# ---------- the profile ---------------------------------------------------------------------


def test_the_identity_changes_after_the_yes_and_keeps_the_rest(c: TestClient, db: Session) -> None:
    before = get(c, "/profile/company")
    question, done = sure(
        c, db, "change_company", phone="04 72 00 00 00", signatory="Amel Berrada", role="Gérante"
    )
    assert "04 72 00 00 00" in question and "Amel Berrada" in question
    now = get(c, "/profile/company")
    assert (now["phone"], now["signatory_name"], now["signatory_role"]) == (
        "04 72 00 00 00",
        "Amel Berrada",
        "Gérante",
    )
    assert now["name"] == before["name"] and done["open"] == "/profil?onglet=identite"
    assert not use(c, "change_company", postal_code="69")["ok"]
    assert not use(c, "change_company")["ok"]


def test_the_headcount_is_said_once_and_the_lines_put_right(c: TestClient, db: Session) -> None:
    for name, count in (("Agent de propreté", 10), ("Agents de service", 13)):
        line = {"qualification": name, "count": count}
        assert c.post("/profile/human-resources", json=line).status_code == 201
    told = use(c, "company", part="profile")["facts"]
    assert "23 personnes" in told["a_verifier"] and "effectif_total" not in told

    question, done = sure(c, db, "change_company", headcount=13)
    assert "13 personnes" in question and done["open"] == "/profil?onglet=moyens"
    assert use(c, "company", part="profile")["facts"]["effectif_total"] == 13

    question, done = sure(c, db, "change_company", team_lines="same")
    assert "une seule ligne : 13 Agents de service" in question
    left = get(c, "/profile/human-resources")
    assert [(r["qualification"], r["count"]) for r in left] == [("Agents de service", 13)]
    assert not use(c, "change_company", team_lines="same")["ok"]  # nothing looks alike any more


def test_lines_of_other_people_are_left_as_they_are(c: TestClient) -> None:
    for name, count in (("Agent de propreté", 4), ("Agents de service", 8)):
        line = {"qualification": name, "count": count}
        assert c.post("/profile/human-resources", json=line).status_code == 201
    assert use(c, "change_company", team_lines="others")["ok"]  # nothing goes away: no « oui »
    assert get(c, "/profile/headcount")["alike"] == []


def test_what_the_company_looks_for_is_changed(c: TestClient) -> None:
    out = use(
        c,
        "change_search",
        add_trades=["Vitrerie"],
        add_keywords=["bio-nettoyage"],
        add_departments=["69", "42"],
        max_distance_km=80,
    )
    assert out["ok"], out
    use(c, "change_search", remove=["42"], add_excluded=["espaces verts"])
    now = get(c, "/profile")
    assert "vitrerie" in now["trades"] and now["departments"][-1] == "69"
    assert "bio-nettoyage" in now["keywords_include"] and "42" not in now["departments"]
    assert (now["keywords_exclude"], now["max_distance_km"]) == (["espaces verts"], 80)
    lost = use(c, "change_search", add_trades=["Boulangerie"])
    assert not lost["ok"] and "Vitrerie" in str(lost["facts"]["choix"])


def test_the_lines_of_the_profile(c: TestClient, db: Session) -> None:
    def line(kind: str, step: str, **args: object) -> Any:
        return use(c, "profile_line", kind=kind, step=step, **args)

    assert line("staff", "add", name="Agent de service", count=12)["ok"]
    assert "déjà" in line("staff", "add", name="agent de service", count=3)["facts"]["a_demander"]
    assert line("staff", "edit", what="agent", count=14)["ok"]
    assert [h["count"] for h in get(c, "/profile/human-resources")] == [14]

    assert line("equipment", "add", name="Autolaveuse", count=2, category="Machines")["ok"]
    assert line("certificate", "add", name="Qualipropre", number="Q-12", until="2028-01-31")["ok"]
    (one,) = get(c, "/profile/certifications")
    assert (one["number"], one["valid_until"]) == ("Q-12", "2028-01-31")

    asked = line("reference", "add", name="Ville de Lyon")
    assert not asked["ok"] and "objet" in asked["facts"]["a_demander"], asked
    made = line(
        "reference",
        "add",
        name="Ville de Lyon",
        title="Nettoyage des écoles",
        client_type="public",
        year=2025,
        amount_euros=48000,
    )
    assert made["ok"], made
    assert line("reference", "edit", what="Lyon", place="Lyon 3e")["ok"]
    (ref,) = get(c, "/profile/references")
    assert (ref["amount_cents"], ref["location"], ref["year"]) == (4_800_000, "Lyon 3e", 2025)

    question, _ = sure(c, db, "profile_line", kind="equipment", step="remove", what="autolaveuse")
    assert "Autolaveuse" in question and get(c, "/profile/equipment") == []


def test_what_the_documents_propose_joins_the_profile(
    c: TestClient, db: Session, queue: FakeQueue, model: FakeModel  # noqa: F811
) -> None:
    ready_doc(c, queue, MEMOIR)
    assert use(c, "profile_proposals", step="read")["ok"]
    queue.drain_profile_prefill()
    listed = use(c, "profile_proposals", step="list")
    assert "Tenante" in str(listed["facts"]["propositions"]), listed
    assert use(c, "profile_proposals", step="accept", which=["laveuse"])["ok"]
    assert [e["quantity"] for e in get(c, "/profile/equipment")] == [6]
    asked = use(c, "profile_proposals", step="accept", which=["agent"])
    assert not asked["ok"] and "Nombre" in str(asked["facts"]["a_demander"]), asked
    assert use(c, "profile_proposals", step="accept", which=["agent"], count=25)["ok"]
    assert [h["count"] for h in get(c, "/profile/human-resources")] == [25]
    assert use(c, "profile_proposals", step="dismiss", which=["Nilfisk"])["ok"]
    assert "Nilfisk" not in str(use(c, "profile_proposals", step="list"))


# ---------- prices --------------------------------------------------------------------------


def test_the_price_list_and_the_cadences(
    c: TestClient, db: Session, make_client: Factory, outbox: Outbox
) -> None:
    conversation = talk(c)
    says(db, conversation, "vitrerie à 3,50 le m², coût 2 euros ; bureaux 250 m² par heure ; 32 €")
    out = use(
        c,
        "change_prices",
        conversation,
        services=[{"name": "Vitrerie", "unit": "m²", "price_euros": 3.5, "cost_euros": 2}],
        cadences=[{"kind": "Bureaux", "m2_per_hour": 250}],
        hourly_rate_euros=32,
    )
    assert out["ok"], out
    use(c, "change_prices", services=[{"name": "Remise en état", "unit": "forfait"}])
    (row,) = get(c, "/profile/services")
    assert (row["name"], row["price_cents"], row["cost_cents"]) == ("Vitrerie", 350, 200)
    assert get(c, "/profile/cadences")[0]["name"] == "Bureaux"
    assert get(c, "/profile/rates")["hourly_rate_cents"] == 3200
    invented = use(
        c, "change_prices", conversation, services=[{"name": "vitrerie", "price_euros": 9}]
    )
    assert not invented["ok"] and "prix" in invented["facts"]["a_demander"], invented
    sure(c, db, "change_prices", services=[{"name": "vitrerie", "remove": True}])
    assert get(c, "/profile/services") == []
    hidden = offered(colleague_of(c, make_client, outbox, sees_prices=False))
    assert not {"change_prices", "document_settings", "billing_settings"} & hidden


# ---------- the papers ----------------------------------------------------------------------


def test_a_paper_is_confirmed_and_deleted(
    c: TestClient, db: Session, queue: FakeQueue, reader: FakeReader
) -> None:
    read_doc(c, queue, reader)
    until = (paris_today() + timedelta(days=90)).isoformat()
    out = use(c, "manage_paper", what="urssaf", step="confirm", valid_until=until)
    assert out["ok"], out
    (paper,) = get(c, "/vault")
    assert paper["valid_until"] == until and paper["confirmed_at"]
    question, _ = sure(c, db, "manage_paper", what="vigilance", step="delete")
    assert "URSSAF" in question and get(c, "/vault") == []


def test_an_old_memoir_is_sorted_and_deleted(c: TestClient, db: Session, queue: FakeQueue) -> None:
    ready_doc(c, queue)
    out = use(c, "manage_paper", what="memoire", step="kind", kind="memoir_template")
    assert out["ok"], out
    assert get(c, "/knowledge")[0]["kind"] == "memoir_template"
    sure(c, db, "manage_paper", what="memoire", step="delete")
    assert get(c, "/knowledge") == []


# ---------- the people ----------------------------------------------------------------------


def test_the_people_of_the_company(
    c: TestClient, db: Session, make_client: Factory, outbox: Outbox
) -> None:
    question, _ = sure(
        c,
        db,
        "members",
        step="invite",
        email="sophie@dupont.fr",
        name="Sophie Martin",
        prices=False,
    )
    assert "sophie@dupont.fr" in question and "sans voir les prix" in question
    assert "sophie@dupont.fr" in str(outbox.sent[-1].to)
    people = use(c, "members", step="list")["facts"]["utilisateurs"]
    assert len(people) == 2 and "invit" in str(people)
    sure(c, db, "members", step="change", who="Sophie", prices=True)
    both = use(c, "members", step="change", who="Sophie", role="org_admin", prices=False)
    assert not both["ok"] and "voit toujours les prix" in both["facts"]["probleme"], both
    sure(c, db, "members", step="change", who="Sophie", role="org_admin", prices=True)
    sophie = next(m for m in get(c, "/organization/members") if not m["is_me"])
    assert (sophie["role"], sophie["sees_prices"]) == ("org_admin", True)
    sure(c, db, "members", step="remove", who="Sophie")
    assert len(get(c, "/organization/members")) == 1


def test_only_an_administrator_manages_the_people(
    c: TestClient, make_client: Factory, outbox: Outbox
) -> None:
    other = colleague_of(c, make_client, outbox, sees_prices=True)
    assert use(other, "members", step="list")["ok"]
    refused = use(other, "members", step="invite", email="x@dupont.fr")
    assert not refused["ok"] and "administrateur" in refused["facts"]["probleme"], refused


# ---------- the settings --------------------------------------------------------------------


def test_the_settings_of_the_documents(c: TestClient, db: Session) -> None:
    shown = use(c, "document_settings", step="show")
    assert shown["ok"] and shown["facts"]["modele"] == "classique", shown
    question, _ = sure(
        c,
        db,
        "document_settings",
        step="change",
        template="moderne",
        series="quote",
        prefix="EG",
        next_number=118,
        deposit_percent=30,
    )
    assert "EG" in question and "118" in question
    now = get(c, "/document-settings")
    assert (now["template"], now["quote"]["prefix"], now["quote"]["next"]) == ("moderne", "EG", 118)
    assert now["quote_deposit_bp"] == 3000 and now["invoice"]["prefix"] == "F"
    assert not use(c, "document_settings", step="change", prefix="ZZ")["ok"]  # of which series?


def test_the_settings_of_the_invoices(c: TestClient, db: Session) -> None:
    question, _ = sure(c, db, "billing_settings", step="change", iban=IBAN, payment_days=45)
    assert IBAN in question
    now = get(c, "/crm/billing-settings")
    assert (now["iban"], now["payment_days"], now["vat_regime"]) == (IBAN, 45, "normal")
    wrong = use(c, "billing_settings", step="change", iban="FR76 3000 6000 0112 3456 7890 188")
    assert not wrong["ok"] and "IBAN" in str(wrong["facts"]), wrong
    assert use(c, "billing_settings", step="show")["facts"]["iban"] == IBAN


def test_how_the_robot_fetches_the_dces(c: TestClient, db: Session) -> None:
    assert use(c, "dce_robot", step="show")["ok"]
    sure(
        c,
        db,
        "dce_robot",
        step="change",
        mode="identified",
        first_name="Amel",
        last_name="Berrada",
        email="amel@dupont.fr",
    )
    now = get(c, "/profile/dce-retrieval")
    assert now["mode"] == "identified" and now["contact"]["last_name"] == "Berrada"
