"""A client created and completed by the assistant (ADR-077): the registry fills what it knows,
a public buyer goes without SIRET, nobody is created twice, nothing is made up."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.integrations.recherche_entreprises import get_company_directory
from app.main import app
from tests.api.assistant_helpers import Registry, company, says
from tests.api.crm_helpers import Factory, crm_company, new_client
from tests.api.test_assistant_tools import ALL, offered, talk, use
from tests.conftest import Outbox

ATLAS = company("ATLAS PROPRETE", "73282932000074")
OTHER = company("ATLAS PROPRETE SERVICES", "81245678900013", "PARIS")


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


@pytest.fixture
def registry(c: TestClient) -> Iterator[Registry]:
    fake = Registry()
    app.dependency_overrides[get_company_directory] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_company_directory, None)


def clients(c: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = c.get("/crm/clients").json()
    return found


def record(c: TestClient, client_id: str) -> dict[str, Any]:
    found: dict[str, Any] = c.get(f"/crm/clients/{client_id}").json()
    return found


def test_a_name_is_enough_the_registry_fills_the_rest(c: TestClient, registry: Registry) -> None:
    registry.known = [ATLAS, OTHER]
    out = use(c, "create_client", name="Atlas Propreté SARL")
    assert out["ok"], out
    (made,) = clients(c)
    assert out["open"] == f"/crm/clients/{made['id']}" and out["cards"][0]["id"] == made["id"]
    full = record(c, made["id"])
    assert (full["name"], full["siret"], full["kind"]) == (ATLAS.name, ATLAS.siret, "company")
    assert (full["address_line"], full["postal_code"], full["city"]) == (
        "12 RUE DES LILAS",
        "69003",
        "LYON",
    )
    assert "registre" in out["facts"]["source"]


def test_a_siret_said_or_written(c: TestClient, registry: Registry) -> None:
    registry.known = [ATLAS]
    out = use(c, "create_client", siret="732 829 320 00074", phone="04 72 00 00 00")
    assert out["ok"], out
    full = record(c, clients(c)[0]["id"])
    assert (full["name"], full["siret"], full["phone"]) == (
        "ATLAS PROPRETE",
        ATLAS.siret,
        "04 72 00 00 00",
    )
    wrong = use(c, "create_client", siret="732 829 320 0007")
    assert not wrong["ok"] and "14 chiffres" in wrong["facts"]["a_demander"]
    unknown = use(c, "create_client", siret="812 456 789 00012")  # the key is wrong
    assert not unknown["ok"] and len(clients(c)) == 1


def test_a_siret_nobody_knows_asks_the_name(c: TestClient, registry: Registry) -> None:
    out = use(c, "create_client", siret=ATLAS.siret)
    assert not out["ok"] and "nom" in out["facts"]["a_demander"].lower()
    assert use(c, "create_client", siret=ATLAS.siret, name="Atlas")["ok"]
    assert record(c, clients(c)[0]["id"])["siret"] == ATLAS.siret


def test_a_public_buyer_without_siret(c: TestClient, registry: Registry) -> None:
    """« Ajoute le consulat d'Algérie de Saint-Étienne »: a public client, whatever the registry."""
    registry.known = [company("CONSULTING SAINT ETIENNE", "81245678900013")]
    out = use(c, "create_client", name="Consulat d'Algérie Saint-Étienne", city="Saint-Étienne")
    assert out["ok"], out
    full = record(c, clients(c)[0]["id"])
    assert (full["name"], full["kind"]) == ("Consulat d'Algérie Saint-Étienne", "public")
    assert (full["siret"], full["city"]) == (None, "Saint-Étienne")
    assert "sans SIRET" in out["facts"]["source"]


def test_the_town_hall_is_the_commune_of_the_registry(c: TestClient, registry: Registry) -> None:
    registry.known = [company("COMMUNE DE BRON", "21690029900019", "BRON", legal_form="7210")]
    assert use(c, "create_client", name="Mairie de Bron")["ok"]
    full = record(c, clients(c)[0]["id"])
    assert (full["kind"], full["siret"]) == ("public", "21690029900019")


def test_a_person_is_not_looked_for(c: TestClient, registry: Registry) -> None:
    out = use(c, "create_client", name="Karim Benali", kind="individual", phone="06 12 34 56 78")
    assert out["ok"] and registry.asked == []
    assert record(c, clients(c)[0]["id"])["kind"] == "individual"


def test_several_companies_are_told_and_one_is_chosen(c: TestClient, registry: Registry) -> None:
    lyon = company("DUPONT NETTOYAGE", "73282932000074")
    paris = company("DUPONT SERVICES", "81245678900013", "PARIS")
    registry.known = [lyon, paris]
    out = use(c, "create_client", name="Dupont")
    assert not out["ok"] and clients(c) == []
    assert [x["nom"] for x in out["facts"]["registre"]] == ["DUPONT NETTOYAGE", "DUPONT SERVICES"]
    assert "LYON" in str(out["facts"]) and lyon.siret in str(out["facts"])
    assert use(c, "create_client", name="Dupont", siret=lyon.siret)["ok"]
    assert record(c, clients(c)[0]["id"])["name"] == "DUPONT NETTOYAGE"


def test_none_of_them_is_the_one(c: TestClient, registry: Registry) -> None:
    registry.known = [ATLAS, OTHER]
    assert not use(c, "create_client", name="Atlas")["ok"]
    out = use(c, "create_client", name="Atlas", not_in_registry=True)
    assert out["ok"] and record(c, clients(c)[0]["id"])["siret"] is None


def test_the_same_client_is_opened_not_made_twice(c: TestClient, registry: Registry) -> None:
    registry.known = [ATLAS]
    dupont = new_client(c, "Dupont SA")
    out = use(c, "create_client", name="dupont")
    assert not out["ok"] and "Dupont SA" in str(out["facts"])  # the same one, or another?
    assert out["cards"][0]["id"] == dupont
    same = use(c, "create_client", name="Dupont SA")
    assert same["ok"] and same["open"] == f"/crm/clients/{dupont}"
    assert "existe déjà" in same["facts"]["deja_la"]
    assert len(clients(c)) == 1
    registry.known = []
    assert use(c, "create_client", name="Dupont", another=True)["ok"] and len(clients(c)) == 2
    registry.known = [ATLAS]
    use(c, "create_client", siret=ATLAS.siret)
    again = use(c, "create_client", name="ATLAS PROPRETE", siret=ATLAS.siret)
    assert again["ok"] and "existe déjà" in again["facts"]["deja_la"]


def test_the_registry_is_down(c: TestClient, registry: Registry) -> None:
    registry.down = True
    out = use(c, "create_client", name="Atlas Propreté", email="contact@atlas.fr")
    assert out["ok"] and "registre" in out["facts"]["source"]
    assert record(c, clients(c)[0]["id"])["email"] == "contact@atlas.fr"


def test_what_was_not_heard_word_for_word_is_flagged(
    c: TestClient, registry: Registry, db: Session
) -> None:
    out = use(c, "create_client", name="Atlas", email="contact@atlas.fr", phone="0472000000")
    assert "contact@atlas.fr" in str(out["facts"]["a_verifier"])
    bad = use(c, "create_client", name="Bron", email="contact arobase bron")
    assert not bad["ok"] and "e-mail" in bad["facts"]["a_demander"]
    assert not use(c, "create_client")["ok"]


def test_a_contact_a_note_and_a_phone(c: TestClient, registry: Registry) -> None:
    dupont = new_client(c, "Dupont SA", address_line="1 rue A", phone="01")
    out = use(
        c,
        "edit_client",
        what="Dupont",
        email="contact@dupont.fr",
        contact_name="Mme Martin",
        contact_phone="06 00 00 00 00",
        note="Appeler avant de passer",
    )
    assert out["ok"], out
    full = record(c, dupont)
    assert (full["email"], full["address_line"], full["phone"]) == (
        "contact@dupont.fr",
        "1 rue A",
        "01",
    )
    assert [x["name"] for x in full["contacts"]] == ["Mme Martin"]
    assert full["history"][0]["title"] == "Appeler avant de passer"
    use(c, "edit_client", what="Dupont", contact_name="Mme Martin", contact_email="m@dupont.fr")
    (martin,) = record(c, dupont)["contacts"]
    assert (martin["phone"], martin["email"]) == ("06 00 00 00 00", "m@dupont.fr")
    assert not use(c, "edit_client", what="Dupont")["ok"]


def test_a_client_is_archived_after_a_yes(c: TestClient, registry: Registry, db: Session) -> None:
    dupont = new_client(c, "Dupont SA")
    talk_id = talk(c)
    asked = use(c, "edit_client", talk_id, what="Dupont", archive=True)
    assert not asked["ok"] and "?" in asked["facts"]["a_demander"]
    assert not use(c, "edit_client", talk_id, what="Dupont", archive=True)["ok"]  # nobody spoke
    says(db, talk_id, "non")
    assert not use(c, "edit_client", talk_id, what="Dupont", archive=True)["ok"]
    says(db, talk_id, "oui")
    assert use(c, "edit_client", talk_id, what="Dupont", archive=True)["ok"]
    assert record(c, dupont)["archived_at"] is not None


def test_only_with_the_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("reponse", "assistant"))
    assert not {"create_client", "edit_client"} & offered(c)
