"""The step « À remplir » (ADR-100): one table of what Pilao has, what is missing and what is to
confirm, answered once and kept for the next tenders on a click."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Requirement
from tests.api import test_vault as papers
from tests.api.crm_helpers import crm_company
from tests.api.helpers import signed_in_client
from tests.api.test_joined_papers import trained
from tests.api.test_memoir import Factory, analyzed_bid
from tests.api.test_memoir_drafting import WriterModel, latest, model  # noqa: F401
from tests.api.test_price_right import colleague_of
from tests.api.test_profile_sources import MACHINE, article, proposed, take
from tests.conftest import FakeQueue, Outbox

PERSON = {"role": "site_manager", "name": "Ana Silva", "job_title": "Responsable de secteur"}
SCHOOL = {"client_name": "Ville de Bron", "client_type": "public", "title": "Écoles", "year": 2025}


@pytest.fixture
def writer(model: WriterModel) -> WriterModel:  # noqa: F811
    model.sentence = ""
    return model


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, writer: WriterModel) -> TestClient:
    return signed_in_client(make_client, outbox)


def table(c: TestClient, bid: str) -> dict[str, Any]:
    res = c.get(f"/bids/{bid}/to-fill")
    assert res.status_code == 200, res.text
    return dict(res.json())


def rows(c: TestClient, bid: str) -> dict[str, dict[str, Any]]:
    return {r["key"]: r for r in table(c, bid)["rows"]}


def states(c: TestClient, bid: str) -> dict[str, str]:
    return {key: r["state"] for key, r in rows(c, bid).items()}


def asks(db: Session, bid: str, *texts: str) -> None:
    """What the CCTP asks, one sentence a requirement."""
    found = db.scalars(
        select(Requirement).where(Requirement.bid_id == bid).order_by(Requirement.position)
    ).all()
    for row, text in zip(found, texts, strict=False):
        row.text = text
    db.commit()


def draft(c: TestClient, queue: FakeQueue, bid: str) -> dict[str, Any]:
    memoir = c.post(f"/bids/{bid}/memoir").json()
    assert c.post(f"/memoirs/{memoir['id']}/generate").status_code == 202
    queue.drain_memoir()
    return latest(c, memoir["id"])


def progress(c: TestClient, bid: str) -> dict[str, Any]:
    return dict(c.get(f"/bids/{bid}").json()["progress"])


# ---------- the table -------------------------------------------------------------------------


def test_what_comes_back_in_every_tender(c: TestClient, queue: FakeQueue) -> None:
    bid = analyzed_bid(c, queue)
    found = states(c, bid)
    assert {k for k, s in found.items() if s == "todo"} == {
        "site_manager", "deputy", "staff", "agents", "references", "equipment",
        "commitment:rework", "commitment:replacement",
        "line:forme juridique", "line:adresse du siege social",
        "line:telephone profil identite", "line:personne habilitee a engager l entreprise",
        "line:chiffre d affaires n 1", "line:chiffre d affaires n 2",
        "line:chiffre d affaires n 3",
    }  # fmt: skip
    deputy = rows(c, bid)["deputy"]
    assert deputy["theme"] == "team" and deputy["value"] is None
    assert deputy["help"].startswith("La personne qui prend le relais")
    assert (
        deputy["example"].startswith("Paul Girard") and deputy["keep_in"] == "Profil, encadrement"
    )
    assert rows(c, bid)["agents"]["keep_in"] is None  # for this market only
    counts = progress(c, bid)
    assert (counts["to_fill"], counts["to_confirm"]) == (15, 0)


def test_what_the_profile_gives_says_where_it_comes_from(c: TestClient, queue: FakeQueue) -> None:
    for path, body in [
        ("people", {**PERSON, "years_total": 14, "years_company": 9, "agreed": True}),
        ("people", {"role": "deputy", "name": "Bob Martin"}),
        ("human-resources", {"qualification": "Agent", "count": 6}),
        ("human-resources", {"qualification": "Chef d'équipe", "count": 1}),
        ("equipment", {"name": "Autolaveuse", "brand": "Nilfisk", "quantity": 2}),
        ("references", SCHOOL),
        ("references", {**SCHOOL, "client_name": "Lycée Pasteur", "surface_m2": 6100}),
    ]:
        assert c.post(f"/profile/{path}", json=body).status_code == 201
    c.put("/profile/commitments/rework", json={"value": "24 heures"})
    c.put("/profile/company", json={"name": "Net", "legal_form": "SARL", "signatory_name": "Ana Silva",
                                    "signatory_role": "gérante"})  # fmt: skip
    found = rows(c, analyzed_bid(c, queue))
    said = {k: (r["value"], r["origin"]) for k, r in found.items() if r["state"] == "ok"}
    assert said == {
        "site_manager": (
            "Ana Silva, Responsable de secteur, 14 ans d'expérience dont 9 dans l'entreprise",
            "profile",
        ),
        "deputy": ("Bob Martin", "profile"),
        "staff": ("6 Agent, 1 Chef d'équipe", "profile"),
        "equipment": ("2 Autolaveuse Nilfisk", "profile"),
        "commitment:rework": ("24 heures", "profile"),
        "line:forme juridique": ("SARL", "profile"),
        "line:personne habilitee a engager l entreprise": ("Ana Silva, gérante", "profile"),
    }
    assert (
        found["deputy"]["warning"].startswith("Accord à demander : Bob Martin.")
        and found["site_manager"]["warning"] is None
    )
    assert found["site_manager"]["change"] == "/profil?onglet=moyens"  # a line of the profile
    assert found["commitment:rework"]["change"] is None  # changed here
    # two works are not three
    assert found["references"]["state"] == "todo"
    assert found["references"]["value"] == "Ville de Bron (2025), Lycée Pasteur (2025, 6 100 m²)"


def test_the_contact_of_a_reference_and_the_noise_of_a_machine(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    for more in [
        {"citation": "yes"},
        {"client_name": "Lycée", "contact": "M. Roux", "citation": "yes"},
        {"client_name": "Mairie", "contact": "Mme Blanc"},  # its agreement is not known
        {"client_name": "Client discret", "contact": "M. Noir", "citation": "no"},
    ]:
        c.post("/profile/references", json={**SCHOOL, **more})
    c.post("/profile/equipment", json={"name": "Monobrosse", "brand": "Numatic"})
    c.post("/profile/equipment", json={"name": "Aspirateur", "noise_db": 62})
    c.post("/profile/equipment", json={"name": "Chariot de ménage"})
    bid = analyzed_bid(c, queue)
    contacts = {r["label"]: r for k, r in rows(c, bid).items() if k.startswith("contact:")}
    assert {label: r["state"] for label, r in contacts.items()} == {
        "Contact : Ville de Bron": "todo", "Contact : Lycée": "ok", "Contact : Mairie": "ask",
    }  # fmt: skip
    assert contacts["Contact : Ville de Bron"]["keep_in"] == "Profil, références"
    assert not [k for k in rows(c, bid) if k.startswith("noise:")]  # not asked by this DCE
    asks(db, bid, "Le niveau sonore des machines reste sous 70 dB(A).")
    noise = {r["label"]: r for k, r in rows(c, bid).items() if k.startswith("noise:")}
    assert {label: (r["state"], r["value"]) for label, r in noise.items()} == {
        "Niveau de bruit : Monobrosse Numatic": ("todo", None),
        "Niveau de bruit : Aspirateur": ("ok", "62 dB(A)"),
    }  # nothing for the trolley


def test_what_this_dce_asks_comes_with_its_page(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    trained(c, "Chloé")
    bid = analyzed_bid(c, queue)
    asks(db, bid, "Un SST par équipe et une astreinte le week-end", "CACES exigé pour la nacelle")
    found = rows(c, bid)
    assert found["training:sst"]["state"] == "ok"
    assert found["training:sst"]["value"] == "SST : 1 personne"
    assert found["training:sst"]["origin"] == "vault"
    caces = found["training:caces"]
    assert (caces["state"], caces["form"], caces["change"]) == ("todo", "vault", "/coffre-fort")
    assert caces["asked"]["text"] == "CACES exigé pour la nacelle"
    assert caces["asked"]["source"]["page"] == 2 and caces["asked"]["source"]["dce_file_id"]
    assert found["on_call"]["state"] == "todo" and found["on_call"]["theme"] == "market"


def test_an_expired_certificate_is_not_proposed(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    trained(c, "Paul Girard", valid_until=papers.day(-2))
    bid = analyzed_bid(c, queue)
    asks(db, bid, "Un SST par équipe")
    sst = rows(c, bid)["training:sst"]
    assert sst["state"] == "todo" and sst["value"] is None
    assert "Paul Girard" in sst["warning"] and "expiré" in sst["warning"]


def test_once_drafted_only_what_is_still_asked(
    c: TestClient, queue: FakeQueue, writer: WriterModel
) -> None:
    writer.sentence = (
        "\n\nUn agent absent est remplacé sous 4 heures. "
        "Responsable : [À COMPLÉTER : nom du responsable de site]. "
        "Marque : [À COMPLÉTER : marque de l'autolaveuse]."
    )
    bid = analyzed_bid(c, queue)
    memoir = draft(c, queue, bid)
    found = rows(c, bid)
    asked = {k for k, r in found.items() if r["state"] == "todo"}
    # the two questions the memoir repeats, and its own; the rest no longer blocks anything
    assert asked == {"agents", "site_manager", "marker:marque de l autolaveuse"}
    titles = [s["title"] for s in memoir["sections"]]
    assert [s["title"] for s in found["agents"]["sections"]] == titles
    own = found["marker:marque de l autolaveuse"]
    assert (own["theme"], own["label"], own["kind"]) == (
        "means", "marque de l'autolaveuse", "equipment",
    )  # fmt: skip
    assert own["keep_in"] == "Profil, autres informations"
    # the promises with a figure, each once; what they are about when it is a usual one
    confirm = {r["value"]: r for r in found.values() if r["state"] == "ask"}
    assert set(confirm) == {
        "Nous nous engageons à intervenir sous 2 heures.",
        "Un agent absent est remplacé sous 4 heures.",
    }
    usual = confirm["Un agent absent est remplacé sous 4 heures."]
    assert usual["label"] == "Délai de remplacement d'un agent absent"
    assert usual["keep_in"] == "Profil, engagements" and usual["origin"] == "memoir"
    assert confirm["Nous nous engageons à intervenir sous 2 heures."]["keep_in"] is None
    counts = progress(c, bid)
    assert (counts["to_fill"], counts["to_confirm"]) == (3, 2)


def test_what_the_profile_got_since_is_proposed(
    c: TestClient, queue: FakeQueue, writer: WriterModel
) -> None:
    writer.sentence = (
        "\n\n[À COMPLÉTER : délai de reprise d'une prestation]\n\n[À COMPLÉTER : véhicules]"
    )
    bid = analyzed_bid(c, queue)
    draft(c, queue, bid)
    assert rows(c, bid)["commitment:rework"]["state"] == "todo"
    c.put("/profile/commitments/rework", json={"value": "24 heures"})
    c.post("/profile/facts", json={"kind": "other", "label": "Véhicules", "value": "3 utilitaires"})
    rework, cars = rows(c, bid)["commitment:rework"], rows(c, bid)["marker:vehicules"]
    assert (rework["state"], rework["value"], rework["origin"]) == ("ask", "24 heures", "profile")
    assert (cars["state"], cars["value"], cars["origin"]) == ("ask", "3 utilitaires", "profile")


def test_what_comes_from_the_crm_is_changed_there(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, db: Session, writer: WriterModel
) -> None:
    c = crm_company(make_client, outbox, db)
    article(c, **MACHINE)
    take(c, proposed(c)["Autolaveuse"]["source"])
    found = rows(c, analyzed_bid(c, queue))
    assert (found["equipment"]["origin"], found["equipment"]["change"]) == ("stock", "/crm/stock")


def test_the_turnover_is_not_shown_without_the_prices(
    c: TestClient, make_client: Factory, outbox: Outbox, queue: FakeQueue
) -> None:
    c.put("/profile", json={"revenue_y1_cents": 85_000_000})
    bid = analyzed_bid(c, queue)
    assert rows(c, bid)["line:chiffre d affaires n 1"]["value"] == "850 000 € HT"
    other = colleague_of(c, make_client, outbox, sees_prices=False)
    assert not [k for k in rows(other, bid) if "chiffre d affaires" in k]
    assert progress(c, bid)["to_fill"] - progress(other, bid)["to_fill"] == 2


def test_another_company_and_a_consultation(
    c: TestClient, make_client: Factory, outbox: Outbox, queue: FakeQueue
) -> None:
    bid = analyzed_bid(c, queue)
    stranger = signed_in_client(make_client, outbox, 2)
    assert stranger.get(f"/bids/{bid}/to-fill").status_code == 404
    quote = c.post("/bids", json={"kind": "consultation", "title": "Vitrerie"}).json()["id"]
    assert table(c, quote)["rows"] == [] and progress(c, quote)["to_fill"] == 0


def test_nothing_is_asked_before_the_analysis(c: TestClient) -> None:
    bid = c.post("/bids", json={"title": "Écoles"}).json()["id"]
    assert table(c, bid)["rows"] == [] and progress(c, bid)["to_fill"] == 0
