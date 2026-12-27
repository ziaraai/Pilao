"""What the profile holds goes in the memoir and in the lists of the dossier (US-1.8, ADR-099)."""

import json
import re
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api import test_vault as papers
from tests.api.helpers import signed_in_client
from tests.api.test_documents import generate, text_of
from tests.api.test_joined_papers import trained
from tests.api.test_means_import import upload, workbook
from tests.api.test_memoir import Factory, analyzed_bid
from tests.api.test_memoir_drafting import WriterModel, drafted, model  # noqa: F401
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, MemoryStorage, Outbox

ANA = {
    "role": "site_manager", "name": "Ana Silva", "job_title": "Responsable de secteur",
    "years_total": 12, "years_company": 5, "diplomas": "BTS MSE", "worksites": "Lycée Pasteur",
}  # fmt: skip
MACHINE = {
    "name": "Autolaveuse", "brand": "Nilfisk", "model": "SC450", "noise_db": 66, "quantity": 2,
    "last_check_on": "2026-05-04", "ownership": "owned",
}  # fmt: skip
PRODUCT = {
    "name": "Détergent sols", "brand": "Tork", "model": "TX-9", "usage": "Sols",
    "standard": "Ecolabel européen",
}  # fmt: skip
SCHOOL = {
    "client_name": "Ville de Bron", "client_type": "public", "title": "Nettoyage des écoles",
    "year": 2025, "surface_m2": 4200, "sector": "Scolaire", "contact": "M. Roux, 04 78 00 00 01",
}  # fmt: skip


@pytest.fixture
def c(make_client: Factory, outbox: Outbox) -> TestClient:
    c = signed_in_client(make_client, outbox)
    for path, body in [
        ("people", {**ANA, "agreed": True}),
        ("people", {"role": "deputy", "name": "Bob Martin", "years_total": 8}),
        ("human-resources", {"qualification": "Agent", "count": 6, "status": "5 CDI, 1 CDD"}),
        ("human-resources", {"qualification": "Laveur de vitres", "count": 0}),
        ("equipment", MACHINE),
        ("products", PRODUCT),
        ("references", {**SCHOOL, "citation": "yes"}),
        ("references", {**SCHOOL, "client_name": "Client discret", "citation": "no"}),
        ("references", {**SCHOOL, "client_name": "Lycée Pasteur"}),
        ("facts", {"kind": "other", "label": "Véhicules", "value": "3 utilitaires électriques"}),
    ]:
        res = c.post(f"/profile/{path}", json=body)
        assert res.status_code == 201, res.text
    assert c.put("/profile/commitments/rework", json={"value": "24 heures"}).status_code == 200
    trained(c, "Chloé")
    trained(c, "Driss")
    trained(c, "Emma", valid_until=papers.day(-2))
    return c


def given(prompt: str, tag: str) -> Any:
    found = re.search(rf"<{tag}>\n(.*?)\n</{tag}>", prompt, re.DOTALL)
    assert found is not None
    return json.loads(found.group(1))


def test_the_memoir_is_written_with_the_whole_profile(
    c: TestClient, queue: FakeQueue, model: WriterModel  # noqa: F811
) -> None:
    model.sentence = (
        "Nous reprenons sous 24 heures toute prestation mal faite. "
        "Nous garantissons un renfort sous 48 heures."
    )
    memoir = drafted(c, queue)
    data = given(model.chapter_prompts[0], "company_data")
    ana, deputy = data["management"]
    assert ana == {
        "role": "Responsable de chantier", "name": "Ana Silva",
        "job_title": "Responsable de secteur", "years_total": 12, "years_company": 5,
        "diplomas": "BTS MSE", "worksites": "Lycée Pasteur",
    }  # fmt: skip
    assert deputy == {"role": "Suppléant", "years_total": 8}  # no agreement: never named
    assert "Bob Martin" not in model.chapter_prompts[0]
    assert data["human_resources"] == [
        {"qualification": "Agent", "count": 6, "status": "5 CDI, 1 CDD"}
    ]
    assert data["trainings"] == [{"training": "SST", "people": 2}]  # counted, never named
    assert "Chloé" not in model.chapter_prompts[0]
    assert data["equipment"] == [
        {
            "name": "Autolaveuse", "brand": "Nilfisk", "model": "SC450", "quantity": 2,
            "noise_db": 66, "last_check_on": "2026-05-04", "ownership": "en propriété",
        }
    ]  # fmt: skip
    assert data["products"] == [
        {
            "name": "Détergent sols", "brand": "Tork", "reference": "TX-9", "usage": "Sols",
            "standard": "Ecolabel européen",
        }
    ]  # fmt: skip
    assert data["commitments"] == [
        {"label": "Délai de reprise d'une prestation mal faite", "value": "24 heures"}
    ]
    assert data["other_facts"] == [{"label": "Véhicules", "value": "3 utilitaires électriques"}]

    cited = {r["client"]: r for r in given(model.chapter_prompts[0], "references")}
    assert set(cited) == {"Ville de Bron", "Lycée Pasteur"}  # « no »: never
    school = cited["Ville de Bron"]
    assert (school["surface_m2"], school["secteur"]) == (4200, "Scolaire")
    assert school["contact"] == SCHOOL["contact"]
    assert "contact" not in cited["Lycée Pasteur"]  # not asked yet: the contact stays here

    shown = memoir["sections"][0]["flags"]
    asked = [f["text"] for f in shown if f["type"] == "commitment"]
    assert not any("24 heures" in text for text in asked)  # accepted in the profile
    assert any("48 heures" in text for text in asked)


def test_a_new_promise_counts_for_the_memoirs_already_written(
    c: TestClient, queue: FakeQueue, model: WriterModel  # noqa: F811
) -> None:
    model.sentence = "Nous garantissons un renfort sous 48 heures."
    memoir = drafted(c, queue)

    def asked() -> list[str]:
        section = c.get(f"/memoirs/{memoir['id']}").json()["sections"][0]
        return [f["text"] for f in section["flags"] if f["type"] == "commitment"]

    assert any("48 heures" in text for text in asked())
    c.put("/profile/commitments/reinforcement", json={"value": "48 heures"})
    assert not any("48 heures" in text for text in asked())


def test_the_lists_of_the_dossier_hold_the_details(
    c: TestClient, queue: FakeQueue, model: Any, storage: MemoryStorage, db: Session  # noqa: F811
) -> None:
    bid = analyzed_bid(c, queue)

    def made(kind: str) -> str:
        return text_of(storage, db, generate(c, bid, kind)["file_id"])

    staff = made("staff_list")
    assert (
        "Encadrement" in staff
        and "Ana Silva" in staff
        and "12 ans, dont 5 ans dans l'entreprise" in staff
    )
    assert "Suppléant" in staff and "Bob Martin" not in staff
    assert "5 CDI, 1 CDD" in staff and "Laveur de vitres" not in staff
    assert "SST" in staff and "Chloé" not in staff
    means = made("equipment_list")
    assert "Nilfisk SC450" in means and "66 dB(A)" in means and "4 mai 2026" in means
    assert "En propriété" in means
    assert "Tork TX-9" in means and "Ecolabel européen" in means
    refs = made("references_list")
    assert "4 200 m²" in refs and "Scolaire" in refs and SCHOOL["contact"] in refs
    assert "Client discret" not in refs
    assert refs.count(SCHOOL["contact"]) == 1  # of the client who agreed


def test_the_excel_lists_take_the_new_columns(c: TestClient) -> None:
    header = ["Machine", "Marque", "Modèle", "Bruit dB(A)", "Dernière vérification", "Propriété"]
    rows = [
        ["Monobrosse", "Taski", "ergodisc", 58, "04/05/2026", "location"],
        ["Aspirateur", "Numatic", None, "fort", None, None],
        ["Nacelle", None, None, None, None, "prêtée"],
    ]
    report = upload(c, "equipment", workbook(header, rows)).json()
    assert report["created"] == 1 and [e["row"] for e in report["errors"]] == [3, 4]
    machine = next(m for m in c.get("/profile/equipment").json() if m["name"] == "Monobrosse")
    assert (machine["brand"], machine["model"], machine["noise_db"]) == ("Taski", "ergodisc", 58)
    assert (machine["last_check_on"], machine["ownership"]) == ("2026-05-04", "rented")

    staff = workbook(["Qualification", "Nombre", "Contrats"], [["Chef d'équipe", 2, "2 CDI"]])
    upload(c, "human-resources", staff)
    assert c.get("/profile/human-resources").json()[-1]["status"] == "2 CDI"

    head = ["Client", "Type de client", "Objet", "Surface (m²)", "Secteur", "Contact",
            "Accord pour être cité"]  # fmt: skip
    refs = [["Ville de Lyon", "public", "Mairies", "1 250", "Bureaux", "Mme Roy", "oui"]]
    report = upload(c, "references", workbook(head, refs)).json()
    assert report["created"] == 1, report
    lyon = next(r for r in c.get("/profile/references").json() if r["client_name"].endswith("Lyon"))
    assert (lyon["surface_m2"], lyon["sector"], lyon["contact"]) == (1250, "Bureaux", "Mme Roy")
    assert lyon["citation"] == "yes"


def test_an_account_without_the_prices_imports_no_amount(
    c: TestClient, make_client: Factory, outbox: Outbox
) -> None:
    blind = colleague_of(c, make_client, outbox, sees_prices=False)
    head = ["Client", "Type de client", "Objet", "Montant"]
    file = workbook(head, [["Ville de Lyon", "public", "Mairies", 125000]])
    report = upload(blind, "references", file).json()
    assert report["created"] == 1 and report["ignored_columns"] == ["Montant (€ HT)"]
    lyon = next(r for r in c.get("/profile/references").json() if r["client_name"].endswith("Lyon"))
    assert lyon["amount_cents"] is None
