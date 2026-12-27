"""The assistant writes what every tender asks, and links the profile to the CRM (ADR-099)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api.crm_helpers import Factory, crm_company
from tests.api.test_assistant_crm_acts import sure
from tests.api.test_assistant_tools import ALL, use
from tests.api.test_price_right import colleague_of
from tests.api.test_vault import read_doc
from tests.conftest import FakeQueue, FakeReader, Outbox


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


def get(c: TestClient, path: str) -> Any:
    res = c.get(path)
    assert res.status_code == 200, res.text
    return res.json()


def line(c: TestClient, kind: str, step: str = "add", **args: object) -> Any:
    return use(c, "profile_line", kind=kind, step=step, **args)


def test_the_people_who_lead_the_work(c: TestClient, db: Session) -> None:
    asked = line(c, "person", name="Ana Silva")
    assert not asked["ok"] and "rôle" in asked["facts"]["a_demander"], asked
    made = line(c, "person", name="Ana Silva", role="site_manager", years_total=12,
                years_company=5, diplomas="BTS MSE", worksites="Lycée Pasteur")  # fmt: skip
    assert made["ok"], made
    (ana,) = get(c, "/profile/people")
    assert (ana["role"], ana["years_total"], ana["agreed"]) == ("site_manager", 12, False)
    # her name goes to a buyer: the person at the screen says she agreed
    question, _ = sure(c, db, "profile_line", kind="person", step="edit", what="Ana", agreed=True)
    assert "Ana Silva" in question and "accord" in question
    assert get(c, "/profile/people")[0]["agreed"] is True
    assert line(c, "person", "edit", what="Ana", agreed=False)["ok"]  # taking it back is free
    assert get(c, "/profile/people")[0]["agreed"] is False


def test_products_promises_and_other_facts(c: TestClient, db: Session) -> None:
    assert line(c, "product", name="Détergent", brand="Tork", model="TX-9", usage="Sols",
                standard="Ecolabel")["ok"]  # fmt: skip
    (product,) = get(c, "/profile/products")
    assert (product["model"], product["usage"], product["standard"]) == ("TX-9", "Sols", "Ecolabel")
    made = line(c, "equipment", name="Autolaveuse", brand="Nilfisk", noise_db=66, owned="rented",
                checked_on="2026-05-04")  # fmt: skip
    assert made["ok"], made
    (machine,) = get(c, "/profile/equipment")
    assert (machine["noise_db"], machine["ownership"]) == (66, "rented")
    assert machine["last_check_on"] == "2026-05-04"

    # « on reprend sous 24 heures »: one of the usual promises
    assert line(c, "promise", name="délai de reprise", details="24 heures")["ok"]
    usual = {p["key"]: p["value"] for p in get(c, "/profile/commitments")}
    assert usual["rework"] == "24 heures" and usual["replacement"] is None
    assert line(c, "promise", name="Astreinte", details="7 jours sur 7")["ok"]
    assert line(c, "fact", name="Véhicules", details="3 utilitaires électriques")["ok"]
    facts = [(f["kind"], f["label"], f["value"]) for f in get(c, "/profile/facts")]
    assert facts == [("commitment", "Astreinte", "7 jours sur 7"),
                     ("other", "Véhicules", "3 utilitaires électriques")]  # fmt: skip
    assert line(c, "promise", "edit", what="reprise", details="12 heures")["ok"]
    assert get(c, "/profile/commitments")[0]["value"] == "12 heures"
    question, _ = sure(c, db, "profile_line", kind="promise", step="remove", what="reprise")
    assert "reprise" in question and get(c, "/profile/commitments")[0]["value"] is None

    # « reprise du personnel » is another subject: never written over the time to do again
    line(c, "promise", name="délai de reprise", details="24 heures")
    assert line(c, "promise", name="Reprise du personnel", details="Convention collective")["ok"]
    assert get(c, "/profile/commitments")[0]["value"] == "24 heures"
    assert "Reprise du personnel" in [f["label"] for f in get(c, "/profile/facts")]

    ref = line(c, "reference", name="Ville de Bron", title="Écoles", client_type="public",
               surface_m2=4200, sector="Scolaire", contact="M. Roux", may_be_cited="yes")  # fmt: skip
    assert ref["ok"], ref
    (bron,) = get(c, "/profile/references")
    assert (bron["surface_m2"], bron["contact"], bron["citation"]) == (4200, "M. Roux", "yes")


def test_the_profile_is_read_whole(c: TestClient) -> None:
    line(c, "person", name="Ana Silva", role="site_manager")
    line(c, "product", name="Détergent", brand="Tork")
    line(c, "promise", name="reprise", details="24 heures")
    facts = use(c, "company", part="profile")["facts"]
    assert facts["encadrement"] == [
        "Responsable de chantier : Ana Silva (accord pour être nommé non noté)"
    ]
    assert facts["produits"] == ["Détergent (Tork)"]
    assert any("24 heures" in said for said in facts["engagements"])
    waited = facts["il_manque_pour_les_appels_d_offres"]
    assert "Machines : marque, modèle, bruit" in str(waited) and "Le suppléant" in str(waited)


def test_the_crm_and_the_profile_share_their_lines(c: TestClient, db: Session) -> None:
    use(c, "create_agent", name="Karim Haddad", role="Agent d'entretien")
    changed = use(c, "change_agent", what="Karim", step="edit", contract="cdi")
    assert changed["ok"], changed
    use(c, "create_product", name="Autolaveuse", unit="u", quantity=2)
    changed = use(c, "change_product", what="Autolaveuse", step="edit", equipment=True,
                  brand="Nilfisk", model="SC450", noise_db=66, owned="owned")  # fmt: skip
    assert changed["ok"], changed
    listed = use(c, "profile_and_crm", step="list")
    names = [p["nom"] for p in listed["facts"]["a_reprendre_dans_le_profil"]]
    assert any("Agent" in n for n in names) and "Autolaveuse" in names, listed
    assert use(c, "profile_and_crm", step="dismiss", which=["agent"])["ok"]
    assert use(c, "profile_and_crm", step="again")["ok"]
    assert use(c, "profile_and_crm", step="accept", everything=True)["ok"]
    (staff,) = get(c, "/profile/human-resources")
    assert (staff["count"], staff["status"], staff["origin"]) == (1, "1 CDI", "team")
    (machine,) = get(c, "/profile/equipment")
    assert (machine["brand"], machine["origin"]) == ("Nilfisk", "stock")
    refused = line(c, "equipment", "edit", what="autolaveuse", brand="Taski")
    assert not refused["ok"] and "stock" in str(refused["facts"]).lower(), refused

    line(c, "product", name="Détergent", brand="Tork")
    listed = use(c, "profile_and_crm", step="list")
    assert [p["nom"] for p in listed["facts"]["a_reprendre_dans_le_stock"]] == ["Détergent"]
    assert use(c, "profile_and_crm", step="to_stock", which=["détergent"])["ok"]
    assert get(c, "/profile/products")[0]["origin"] == "stock"


def test_a_certificate_of_a_person_is_confirmed(
    c: TestClient, db: Session, queue: FakeQueue, reader: FakeReader
) -> None:
    doc = read_doc(c, queue, reader, kind="person_certificate", person_name=None, training="SST")
    asked = use(c, "manage_paper", what="SST", step="confirm")
    assert not asked["ok"] and "personne" in str(asked["facts"]), asked
    done = use(c, "manage_paper", what="SST", step="confirm", person="Ana Silva",
               valid_until="2028-01-31")  # fmt: skip
    assert done["ok"], done
    held = get(c, f"/vault/{doc}")
    assert (held["person_name"], held["status"]) == ("Ana Silva", "valid")


def test_an_account_without_the_prices_hears_no_amount(
    c: TestClient, make_client: Factory, outbox: Outbox
) -> None:
    c.put("/profile", json={"revenue_y1_cents": 125_000_000})
    ref = {"client_name": "Ville", "client_type": "public", "title": "X", "amount_cents": 777_700}
    c.post("/profile/references", json=ref)
    blind = colleague_of(c, make_client, outbox, sees_prices=False)
    said = str(use(blind, "company", part="profile")["facts"])
    assert "1 250 000" not in said.replace("\u202f", " ") and "7 777" not in said
