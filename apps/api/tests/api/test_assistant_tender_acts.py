"""What the person orders on a tender (ADR-077): its state, its DCE, the memoir, the documents,
what is missing, the notices; what takes minutes is told in the conversation at the end."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CreditEntry, Organization
from tests.api.assistant_helpers import says
from tests.api.crm_helpers import Factory, crm_company
from tests.api.test_assistant_tools import ALL, offered, talk, use
from tests.api.test_exports import FakeConverter
from tests.api.test_memoir import analyzed_bid
from tests.api.test_memoir_drafting import WriterModel, model  # noqa: F401  (a fixture)
from tests.api.test_price_right import colleague_of
from tests.api.test_tenders import company, load, notice, tender_id
from tests.conftest import FakeQueue, FakeRobot, Outbox


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


def bid_of(c: TestClient, out: Any) -> Any:
    return c.get("/bids/" + out["open"].split("/")[2].split("?")[0]).json()


def told(c: TestClient, conversation: str) -> tuple[list[Any], bool]:
    """What came by itself in the conversation, and whether something is still awaited."""
    res = c.get(f"/assistant/conversations/{conversation}").json()
    return [e for e in res["entries"] if e["follow"]], res["pending"]


# ---------- the dossier itself -------------------------------------------------------------


def test_a_dossier_is_opened_changed_and_closed(c: TestClient, db: Session) -> None:
    conversation = talk(c)
    says(db, conversation, "on a déposé à 48 000 euros")
    asked = use(c, "create_tender", title="Nettoyage de l'école", day="2027-02-10")
    assert not asked["ok"] and "heure" in asked["facts"]["a_demander"]
    made = use(c, "create_tender", title="Nettoyage de l'école", day="2027-02-10", time="12h")
    assert made["ok"] and "mercredi 10 février 2027 à 12:00" in made["facts"]["date_limite"], made
    assert use(c, "create_tender", title="nettoyage de l'ecole")["open"].startswith(
        made["open"].split("?")[0]
    )
    moved = use(c, "change_tender", what="école", day="2027-02-15", time="16:30")
    assert "15 février 2027" in moved["facts"]["date_limite"], moved
    args: dict[str, object] = {"what": "école", "status": "submitted"}
    wrong = use(c, "change_tender", conversation, **args, amount_euros=52000)
    assert not wrong["ok"] and "montant" in wrong["facts"]["a_demander"]
    sent = use(c, "change_tender", conversation, **args, amount_euros=48000)
    assert sent["ok"] and "ne dépose jamais" in sent["facts"]["a_savoir"], sent
    bid = bid_of(c, sent)
    assert (bid["status"], bid["submitted_amount_cents"]) == ("submitted", 4_800_000)
    assert use(c, "change_tender", what="école", status="won")["ok"]
    assert not use(c, "change_tender", what="école")["ok"]


def test_a_deadline_moved_keeps_its_day_when_only_the_hour_changes(c: TestClient) -> None:
    use(c, "create_tender", title="Vitrerie du lycée", day="2027-02-10", time="12h")
    out = use(c, "change_tender", what="lycée", time="17h")
    assert "10 février 2027 à 17:00" in out["facts"]["date_limite"], out
    assert not use(c, "change_tender", what="lycée", day="2027-02-11")["ok"]


# ---------- the DCE ------------------------------------------------------------------------


def test_the_robot_brings_the_dce_and_it_is_told(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    made = use(c, "create_tender", title="Nettoyage de l'école")
    bid_id = made["open"].split("/")[2].split("?")[0]
    first = use(c, "work_on_tender", what="école", step="get_dce")
    assert not first["ok"] and first["open"] == f"/dossiers/{bid_id}?onglet=dce", first
    org = db.scalars(select(Organization).order_by(Organization.created_at.desc())).first()
    assert org is not None
    org.dce_retrieval_mode = "anonymous"
    db.commit()
    nowhere = use(c, "work_on_tender", what="école", step="get_dce")
    assert not nowhere["ok"] and nowhere["facts"]["probleme"]
    url = "https://www.marches-publics.gouv.fr/?page=Entreprise.EntrepriseAdvancedSearch"
    url += "&AllCons&id=123456&orgAcronyme=x7c"
    assert c.put(f"/bids/{bid_id}/dce/source", json={"url": url}).status_code == 200
    conversation = talk(c)
    out = use(c, "work_on_tender", conversation, what="école", step="get_dce")
    assert out["ok"] and told(c, conversation) == ([], True), out
    queue.drain_fetches(FakeRobot())
    (entry,), waiting = told(c, conversation)
    assert "DCE" in entry["text"] and not waiting


# ---------- the memoir, the documents ------------------------------------------------------


def test_the_memoir_is_planned_written_rewritten_and_exported(
    c: TestClient,
    queue: FakeQueue,
    model: WriterModel,  # noqa: F811
    converter: FakeConverter,
    db: Session,
) -> None:
    analyzed_bid(c, queue)
    what = c.get("/bids").json()[0]["title"]
    none = use(c, "work_on_tender", what=what, step="pdf")
    assert not none["ok"] and "rédiger" in none["facts"]["a_demander"]
    plan = use(c, "work_on_tender", what=what, step="prepare_memoir")
    assert plan["ok"] and plan["facts"]["chapitres"] == ["1. Moyens", "2. Méthodologie"], plan

    conversation = talk(c)
    asked = use(c, "work_on_tender", conversation, what=what, step="write_memoir")
    assert not asked["ok"] and "l'équipe" in asked["facts"]["a_demander"], asked
    assert "crédit" in asked["facts"]["a_demander"]
    says(db, conversation)
    going = use(c, "work_on_tender", conversation, what=what, step="write_memoir")
    assert going["ok"] and "utilisé" in going["facts"]["credits"], going
    assert told(c, conversation) == ([], True)
    queue.drain_memoir()
    (written,), waiting = told(c, conversation)
    assert "rédigé" in written["text"] and not waiting
    assert not use(c, "work_on_tender", what=what, step="write_memoir")["ok"]  # once

    for times in (1, 2):  # the same chapter twice: told twice
        again = use(
            c, "rewrite_chapter", conversation, what=what, chapter="Moyens", instruction="Court"
        )
        assert again["ok"] and told(c, conversation)[1], again
        queue.drain_memoir()
        entries, waiting = told(c, conversation)
        assert len(entries) == 1 + times and not waiting
        assert "1. Moyens" in entries[-1]["text"]
    assert not use(c, "rewrite_chapter", what=what, chapter="Développement durable")["ok"]

    file = {"what": what, "step": "pdf"}
    warned = use(c, "work_on_tender", conversation, **file)
    assert not warned["ok"] and "quand même" in warned["facts"]["a_demander"], warned
    says(db, conversation)
    assert use(c, "work_on_tender", conversation, **file)["ok"]
    queue.drain_exports(converter)
    last = told(c, conversation)[0][-1]
    assert ".pdf » est prêt" in last["text"] and last["open"].startswith("/fichier/")
    spent = db.scalars(select(CreditEntry.action)).all()
    assert spent.count("memoir_generation") == 1 and spent.count("chapter_regeneration") == 2


def test_what_is_missing_is_filled_or_taken_out(
    c: TestClient,
    queue: FakeQueue,
    model: WriterModel,  # noqa: F811
    db: Session,
) -> None:
    bid = analyzed_bid(c, queue)
    what = c.get("/bids").json()[0]["title"]
    memoir = c.post(f"/bids/{bid}/memoir").json()
    c.post(f"/memoirs/{memoir['id']}/generate")
    queue.drain_memoir()
    items = [i for i in c.get(f"/bids/{bid}/missing").json()["items"] if i["sections"]]
    assert items, "the model leaves something to complete"
    text = items[0]["text"]
    asked = use(c, "fill_missing", what=what, missing=text)
    assert not asked["ok"] and text in asked["facts"]["a_demander"]
    out = use(c, "fill_missing", what=what, missing=text, answer="trois agents")
    assert out["ok"] and "trois agents" in out["facts"]["fait"], out
    left = c.get(f"/bids/{bid}/missing").json()["items"]
    assert text not in [i["text"] for i in left if i["sections"]]
    assert "trois agents" in str(c.get(f"/memoirs/{memoir['id']}").json()["sections"])
    assert not use(c, "fill_missing", what=what, missing="couleur du camion", remove=True)["ok"]


def test_the_forms_are_prepared(c: TestClient) -> None:
    use(c, "create_tender", title="Nettoyage de l'école")
    one = use(c, "work_on_tender", what="école", step="forms", form="dc1")
    assert one["ok"] and one["open"].startswith("/fichier/"), one
    everything = use(c, "work_on_tender", what="école", step="forms")
    assert len(everything["facts"]["documents"]) == 6
    assert everything["open"].endswith("?onglet=documents")


# ---------- the notices --------------------------------------------------------------------


def test_a_notice_is_followed_set_aside_and_brought_back(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, db: Session
) -> None:
    c = company(make_client, outbox, queue)
    org = db.scalars(select(Organization)).first()
    assert org is not None
    org.modules = list(ALL)
    db.commit()
    load(
        db,
        queue,
        outbox,
        notice("A", title="Nettoyage des écoles"),
        notice("B", title="Nettoyage des gymnases"),
    )
    which = use(c, "follow_notice", what="Lyon", step="follow")
    assert not which["ok"] and which["facts"]["nombre"] == 2
    aside = use(c, "follow_notice", what="gymnases", step="dismiss", reason="Trop loin")
    assert aside["ok"], aside
    seen = c.get(f"/tenders/{tender_id(db, 'B')}").json()
    assert (seen["status"], seen["dismiss_reason"]) == ("dismissed", "Trop loin")
    assert use(c, "follow_notice", what="gymnases", step="restore")["ok"]
    followed = use(c, "follow_notice", what="l'annonce des écoles", step="follow")
    assert followed["ok"] and bid_of(c, followed)["title"] == "Nettoyage des écoles", followed
    assert not use(c, "follow_notice", what="piscine", step="follow")["ok"]


# ---------- the rights ---------------------------------------------------------------------


def test_each_action_needs_its_module_and_its_right(
    c: TestClient, make_client: Factory, outbox: Outbox, db: Session
) -> None:
    acts = {"create_tender", "change_tender", "work_on_tender", "rewrite_chapter", "fill_missing"}
    crm = crm_company(make_client, outbox, db, 2, modules=("crm", "assistant"))
    assert acts <= offered(c) and not acts & offered(crm)
    assert "follow_notice" in offered(c) and "follow_notice" not in offered(crm)
    use(c, "create_tender", title="Nettoyage de l'école")
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    out = use(office, "change_tender", what="école", status="submitted", amount_euros=48000)
    assert not out["ok"] and "prix" in out["facts"]["probleme"]
    assert c.get("/bids").json()[0]["submitted_amount_cents"] is None
    other = crm_company(make_client, outbox, db, 3, modules=ALL)
    assert not use(other, "change_tender", what="école", status="won")["ok"]
