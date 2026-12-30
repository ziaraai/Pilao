"""What the dossier's pages change, by the assistant (ADR-097): its deletion, its date, its link,
the kind of a file, its result, the zones to clean, the plan of the memoir, the DCE mailbox."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection
from sqlalchemy.orm import Session

from tests.api.crm_helpers import Factory, crm_company
from tests.api.test_assistant_crm_acts import sure
from tests.api.test_assistant_tools import ALL, use
from tests.api.test_bids import CCTP_V1, RC, new_bid, processed
from tests.api.test_dce_mail import Mailbox, mail
from tests.api.test_memoir import add_reference, analyzed_bid
from tests.api.test_memoir_drafting import WriterModel, model  # noqa: F401  (a fixture)
from tests.conftest import FakeQueue, FakeScanner, MemoryStorage, Outbox


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


def tender(c: TestClient, step: str, what: str = "écoles", /, **args: object) -> Any:
    return use(c, "tender_details", what=what, step=step, **args)


def test_a_dossier_is_deleted_after_the_yes(c: TestClient, db: Session) -> None:
    kept = new_bid(c, title="Vitrerie du lycée")
    new_bid(c, title="Nettoyage des écoles")
    question, done = sure(c, db, "tender_details", what="écoles", step="delete")
    assert "Nettoyage des écoles" in question and "définitivement" in question
    assert done["open"] == "/dossiers"
    assert [b["id"] for b in c.get("/bids").json()] == [kept]


def test_the_result_the_people_and_the_link_of_a_dossier(c: TestClient) -> None:
    bid = new_bid(c, title="Nettoyage des écoles")
    out = tender(
        c,
        "edit",
        rank=2,
        lesson="Trop chers sur la vitrerie",
        lot="Lot 2",
        contact="Mme Roy",
        email="roy@ville.fr",
        phone="04 77 00 00 00",
        site_address="2 rue des Écoles, Lyon",
    )
    assert out["ok"], out
    now = c.get(f"/bids/{bid}").json()
    assert (now["result_rank"], now["lot_label"], now["contact_name"]) == (2, "Lot 2", "Mme Roy")
    assert now["result_notes"] == "Trop chers sur la vitrerie"
    assert not tender(c, "edit", email="roy")["ok"]
    url = "https://www.marches-publics.gouv.fr/?page=Entreprise.EntrepriseAdvancedSearch"
    url += "&AllCons&id=123456&orgAcronyme=x7c"
    assert tender(c, "link", link=url)["ok"]
    assert "123456" in c.get(f"/bids/{bid}/dce/source").json()["url"]
    assert not tender(c, "link", link="bonjour")["ok"]


def test_the_date_read_in_the_dce_is_taken_or_not(
    c: TestClient, queue: FakeQueue, model: WriterModel  # noqa: F811
) -> None:
    bid = analyzed_bid(c, queue)
    what = c.get("/bids").json()[0]["title"]
    c.patch(f"/bids/{bid}", json={"deadline_at": "2027-05-01T10:00:00Z"})
    kept = tender(c, "deadline", what, take="current")
    assert kept["ok"], kept
    assert c.get(f"/bids/{bid}").json()["deadline"] is None
    assert not tender(c, "deadline", what, take="former")["ok"]


def test_the_kind_of_a_file_is_corrected(c: TestClient, queue: FakeQueue) -> None:
    bid = new_bid(c, title="Nettoyage des écoles")
    processed(c, queue, bid, ("Piece-3.pdf", CCTP_V1))
    out = tender(c, "file_kind", file="piece 3", kind="cctp")
    assert out["ok"], out
    (f,) = c.get(f"/bids/{bid}/dce/1").json()["files"]
    assert (f["detected_kind"], f["kind_source"]) == ("cctp", "user")
    lost = tender(c, "file_kind", file="CCAP", kind="ccap")
    assert not lost["ok"] and "Piece-3.pdf" in str(lost["facts"]["choix"])


def test_a_won_dossier_becomes_a_contract(c: TestClient) -> None:
    bid = new_bid(c, title="Nettoyage des écoles", buyer_name="Ville de Lyon")
    assert not tender(c, "contract")["ok"]
    c.patch(f"/bids/{bid}", json={"status": "won"})
    made = tender(c, "contract")
    assert made["ok"] and made["open"].startswith("/crm/contrats/"), made
    assert tender(c, "contract")["open"] == made["open"]


def test_the_zones_to_clean_are_written(c: TestClient) -> None:
    bid = new_bid(c, title="Nettoyage des écoles")
    out = tender(c, "zones", zones=[{"room": "Classes", "kind": "Salles de classe", "m2": 420}])
    assert out["ok"], out
    tender(c, "zones", zones=[{"room": "Couloirs", "m2": 80, "passes_per_year": 200}])
    tender(c, "zones", zones=[{"room": "classes", "m2": 450}, {"room": "couloirs", "remove": True}])
    (zone,) = c.get(f"/bids/{bid}/prices").json()["surfaces"]["zones"]
    assert (zone["room"], zone["kind"], float(zone["area"])) == ("Classes", "Salles de classe", 450)


# ---------- the plan of the memoir ---------------------------------------------------------


def test_the_plan_of_the_memoir_is_changed(
    c: TestClient, queue: FakeQueue, model: WriterModel, db: Session  # noqa: F811
) -> None:
    bid = analyzed_bid(c, queue)
    what = c.get("/bids").json()[0]["title"]
    school = add_reference(c, client_name="Ville de Lyon", title="Écoles")
    add_reference(c, client_name="Mairie de Bron", title="Bureaux")

    def plan(step: str, **args: object) -> Any:
        return use(c, "memoir_plan", what=what, step=step, **args)

    assert not plan("show")["ok"]  # not prepared yet
    use(c, "work_on_tender", what=what, step="prepare_memoir")
    assert plan("add", title="Développement durable", after="Moyens")["ok"]
    assert plan("rename", chapter="Méthodologie", title="Méthode")["ok"]
    assert plan("size", chapter="Méthode", words=600)["ok"]
    titles = ["1. Moyens", "Développement durable", "Méthode"]
    shown = plan("show")
    assert [x["chapitre"] for x in shown["facts"]["plan"]] == titles, shown
    assert plan("move", chapter="Méthode", after="Moyens")["ok"]
    assert plan("remove", chapter="durable")["ok"]
    memoir = c.get(f"/bids/{bid}/memoir").json()
    assert [(s["title"], s["requirement_refs"]) for s in memoir["sections"]] == [
        ("1. Moyens", []),
        ("Méthode", ["CCTP-1", "CCTP-2"]),
    ]
    assert memoir["sections"][1]["word_budget"] == 600
    chosen = plan("references", references=["Lyon"])
    assert chosen["ok"], chosen
    memoir = c.get(f"/bids/{bid}/memoir").json()
    assert [r["id"] for r in memoir["references"] if r["selected"]] == [school]


def test_an_earlier_version_and_the_check_of_the_memoir(
    c: TestClient, queue: FakeQueue, model: WriterModel, db: Session  # noqa: F811
) -> None:
    bid = analyzed_bid(c, queue)
    what = c.get("/bids").json()[0]["title"]
    memoir = c.post(f"/bids/{bid}/memoir").json()
    c.post(f"/memoirs/{memoir['id']}/generate")
    queue.drain_memoir()
    section = c.get(f"/bids/{bid}/memoir").json()["sections"][0]
    first = section["content_md"]
    c.put(
        f"/memoir-sections/{section['id']}",
        json={"body_md": "Texte de la personne.", "base_revision": section["revision"]},
    )
    versions = use(c, "memoir_plan", what=what, step="versions", chapter="Moyens")
    assert len(versions["facts"]["versions"]) == 2, versions
    question, _ = sure(c, db, "memoir_plan", what=what, step="restore", chapter="Moyens", version=1)
    assert "Moyens" in question
    assert c.get(f"/bids/{bid}/memoir").json()["sections"][0]["content_md"] == first
    assert use(c, "memoir_plan", what=what, step="check")["ok"]
    queue.drain_memoir()
    checked = use(c, "memoir_plan", what=what, step="show")
    assert "couvertes" in str(checked["facts"]["exigences"]), checked
    # read by someone who did not write it (ADR-108): what they say is told, and asked again
    assert any("est déjà au chapitre" in x for x in checked["facts"]["a_corriger"]), checked
    assert use(c, "memoir_plan", what=what, step="reread")["ok"]
    assert not use(c, "memoir_plan", what=what, step="reread")["ok"]  # already being read
    queue.drain_memoir()
    assert c.get(f"/bids/{bid}/memoir").json()["review_status"] == "ready"


# ---------- the DCE mailbox -----------------------------------------------------------------


def test_the_dce_mailbox_is_sorted(
    c: TestClient,
    db: Session,
    conn: Connection,
    storage: MemoryStorage,
    scanner: FakeScanner,
    queue: FakeQueue,
) -> None:
    box = Mailbox(conn, storage, scanner, queue)
    address = c.get("/dce-mail").json()["address"]
    for subject in ("Marché A école", "Marché B stade", "Marché C piscine"):
        box.deliver(mail(address, subject=subject, files=[("RC.pdf", RC)]))
    listed = use(c, "dce_mail", step="list")
    assert listed["ok"] and listed["facts"]["adresse"] == address, listed
    assert len(listed["facts"]["a_classer"]) == 3
    bid = new_bid(c, title="Nettoyage des écoles")
    filed = use(c, "dce_mail", step="file", mail="école", tender="Nettoyage des écoles")
    assert filed["ok"] and bid in filed["open"], filed
    made = use(c, "dce_mail", step="new_dossier", mail="stade")
    assert made["ok"] and len(c.get("/bids").json()) == 2, made
    sure(c, db, "dce_mail", step="ignore", mail="piscine")
    assert c.get("/dce-mail/inbox").json() == []
    assert uuid.UUID(made["open"].split("/")[2].split("?")[0])


def test_the_documents_of_a_consultation_are_read_again(
    c: TestClient, db: Session, queue: FakeQueue
) -> None:
    assert not tender(c, "reread", "rien")["ok"]
    bid = new_bid(c, kind="consultation", title="Fin de chantier")
    processed(c, queue, bid, ("CCTP.pdf", CCTP_V1))
    question, done = sure(c, db, "tender_details", what="chantier", step="reread")
    assert "crédit" in question and "crédit" in done["facts"]["credits"]
    assert c.get(f"/bids/{bid}/consultation-read").json()["status"] == "reading"
