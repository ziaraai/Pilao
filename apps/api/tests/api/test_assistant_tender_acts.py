"""What the person orders on a tender (ADR-077): its state, its DCE, the memoir, the documents,
what is missing, the notices; what takes minutes is told in the conversation at the end."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CreditEntry, Organization
from app.services.assistant import tender_acts
from app.services.past_awards import Reading
from tests.api.assistant_helpers import says
from tests.api.crm_helpers import Factory, crm_company
from tests.api.test_assistant_tools import ALL, offered, talk, use
from tests.api.test_exports import FakeConverter
from tests.api.test_memoir import analyzed_bid
from tests.api.test_memoir_drafting import WriterModel, model  # noqa: F401  (a fixture)
from tests.api.test_past_awards import Reader, reader  # noqa: F401  (a fixture)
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
    asked = use(c, "fill_missing", what=what, answers=[{"missing": text}])
    assert not asked["ok"] and text in asked["facts"]["a_demander"]
    out = use(c, "fill_missing", what=what, answers=[{"missing": text, "answer": "trois agents"}])
    assert out["ok"] and "trois agents" in out["facts"]["fait"], out
    left = c.get(f"/bids/{bid}/missing").json()["items"]
    assert text not in [i["text"] for i in left if i["sections"]]
    assert "trois agents" in str(c.get(f"/memoirs/{memoir['id']}").json()["sections"])
    unknown = [{"missing": "couleur du camion", "remove": True}]
    assert not use(c, "fill_missing", what=what, answers=unknown)["ok"]


def use_bid(c: TestClient) -> str:
    return f"/bids/{c.get('/bids').json()[0]['id']}/documents"


def gap(facts: dict[str, Any], label: str) -> dict[str, Any]:
    return next(dict(g) for g in facts if g["manque"] == label)  # type: ignore[index]


def test_the_documents_are_explained_then_filled_in_one_go(c: TestClient, db: Session) -> None:
    """ADR-078: « seul, à Lyon le 5 janvier, le téléphone c'est… » is written in DC1 and DC2."""
    use(c, "create_tender", title="Nettoyage de l'école")
    made = use(c, "work_on_tender", what="école", step="forms", form="dc1")
    assert gap(made["facts"]["a_completer"], "Lieu et date")["dans"] == "DC1"
    use(c, "work_on_tender", what="école", step="forms", form="dc2")
    read = use(c, "read_tender", what="école", part="documents")["facts"]
    alone = gap(read["a_completer_dans_ces_documents"], "Seul ou en groupement")
    assert alone["cases_a_cocher"][0] == "Le candidat se présente seul"
    assert "votre entreprise répond en son nom" in alone["explication"]
    signed = gap(read["a_completer_dans_ces_documents"], "Lieu et date")
    assert signed["dans"] == "DC1, DC2"
    everything = use(c, "read_tender", what="école", part="missing")["facts"]
    assert gap(everything["manques_des_documents"], "Téléphone")

    conversation = talk(c)
    says(db, conversation, "seul, à Lyon le 5 janvier 2027, et le téléphone c'est le 0478 111213")
    out = use(
        c,
        "fill_missing",
        conversation,
        what="école",
        answers=[
            {"missing": "seul ou en groupement", "answer": "seul"},
            {"missing": "Lieu et date", "answer": "Lyon, le 5 janvier 2027"},
            {"missing": "Téléphone", "answer": "04 78 11 12 13"},
            {"missing": "Sous-traitance", "answer": "peut-être"},
            {"missing": "Chiffre d'affaires N-1", "answer": "850 000 €"},
        ],
    )
    facts = out["facts"]
    assert out["ok"] and out["open"].endswith("?onglet=documents"), out
    assert "« Seul ou en groupement » : Le candidat se présente seul" in facts["fait"]
    assert facts["documents_mis_a_jour"] == ["DC1", "DC2"]
    assert "Téléphone" in str(facts["garde_dans_le_profil_pour_tous_les_dossiers"])
    assert c.get("/profile/company").json()["phone"] == "04 78 11 12 13"
    # what was not said is asked: a box, and a figure of the company that nobody gave
    assert "Sous-traitance" in facts["a_demander"] and "850" not in str(facts["fait"])
    assert "Chiffre d'affaires N-1" in facts["a_demander"]
    assert c.get("/profile").json()["revenue_y1_cents"] is None
    left = use(c, "read_tender", what="école", part="documents")["facts"]
    asked = [g["manque"] for g in left["a_completer_dans_ces_documents"]]
    assert "Lieu et date" not in asked and "Téléphone" not in asked and "Sous-traitance" in asked

    # a line already filled is corrected, for this dossier only; then taken back
    says(db, conversation, "finalement le téléphone, mets le 06 01 02 03 04")
    again = [{"missing": "Téléphone", "answer": "06 01 02 03 04"}]
    assert use(c, "fill_missing", conversation, what="école", answers=again)["ok"]
    assert c.get("/profile/company").json()["phone"] == "04 78 11 12 13"
    back = [{"missing": "Téléphone", "remove": True}]
    assert use(c, "fill_missing", conversation, what="école", answers=back)["ok"]
    lines = c.get(use_bid(c)).json()[0]["latest"]["lines"]
    assert next(x for x in lines if x["label"] == "Téléphone")["value"] == "04 78 11 12 13"


def test_an_answer_waits_for_its_document(c: TestClient) -> None:
    use(c, "create_tender", title="Nettoyage de l'école")
    answers = [{"missing": "Lieu et date", "answer": "Lyon, demain"}]
    out = use(c, "fill_missing", what="école", answers=answers)
    assert out["ok"] and "pas encore générés" in out["facts"]["a_savoir"]
    made = use(c, "work_on_tender", what="école", step="forms", form="dc1")
    assert "Lieu et date" not in str(made["facts"]["a_completer"])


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


def test_who_won_the_contract_before(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    db: Session,
    reader: Reader,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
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
    monkeypatch.setattr(tender_acts, "WAIT_SECONDS", 0.0)
    # a notice nobody follows yet; the lists are slow: said, never invented
    slow = use(c, "who_won", what="gymnases")
    assert slow["ok"] and "en cours" in slow["facts"]["fait"], slow
    assert "marche_d_avant" not in slow["facts"]
    queue.drain_past_awards()
    out = use(c, "who_won", what="l'annonce des gymnases")
    assert out["ok"], out
    [one] = out["facts"]["marche_d_avant"]
    assert one["titulaire"] == ["PROPRE NET"] and one["offres_recues"] == 8
    assert one["montant_ht"] == "400 000,00 € (maximum d'un accord-cadre)"
    assert one["par_an_ht"] == "100 000,00 €"
    assert one["signe_le"] == "lundi 20 février 2023"
    assert one["finit_le"] == "samedi 20 février 2027"
    assert one["source"] == "données publiques du ministère de l'Économie"
    [other] = out["facts"]["autres_marches_de_l_acheteur"]
    assert other["avis"] == "Lot 1 : VITRES"
    which = use(c, "who_won", what="Lyon")
    assert not which["ok"] and which["facts"]["nombre"] == 2
    # in a dossier: the same search, its page beside
    followed = use(c, "follow_notice", what="gymnases", step="follow")
    again = use(c, "who_won", what="gymnases")
    assert again["ok"] and again["open"].startswith(followed["open"].split("?")[0]), again
    assert len(reader.asked) == 1
    assert not use(c, "who_won", what="piscine")["ok"]
    # a notice set aside: its card leads to the list that holds it
    assert "statut" not in out["cards"][0]["href"]
    use(c, "follow_notice", what="écoles", step="dismiss")
    aside = use(c, "who_won", what="écoles")
    assert "statut=dismissed" in aside["cards"][0]["href"], aside


def test_nothing_found_is_said_with_what_was_not_read(
    c: TestClient,
    queue: FakeQueue,
    reader: Reader,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tender_acts, "WAIT_SECONDS", 0.0)
    use(c, "create_tender", title="Nettoyage de la gare")
    who = use(c, "who_won", what="gare")
    assert not who["ok"] and "acheteur" in who["facts"]["a_demander"]
    use(c, "change_tender", what="gare", buyer="Ville de Tours")
    reader.answer = Reading(None, "Ville de Tours", [], [], ("decp",))
    use(c, "who_won", what="gare")
    queue.drain_past_awards()
    out = use(c, "who_won", what="gare")
    assert out["ok"] and "Aucun marché d'avant" in out["facts"]["resultat"], out
    assert "n'a pas répondu" in out["facts"]["a_savoir"]


# ---------- the rights ---------------------------------------------------------------------


def test_each_action_needs_its_module_and_its_right(
    c: TestClient, make_client: Factory, outbox: Outbox, db: Session
) -> None:
    acts = {"create_tender", "change_tender", "work_on_tender", "change_memoir"}
    acts |= {"rewrite_chapter", "fill_missing"}
    crm = crm_company(make_client, outbox, db, 2, modules=("crm", "assistant"))
    assert acts <= offered(c) and not acts & offered(crm)
    assert "who_won" in offered(c) and "who_won" not in offered(crm)
    assert "follow_notice" in offered(c) and "follow_notice" not in offered(crm)
    use(c, "create_tender", title="Nettoyage de l'école")
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    out = use(office, "change_tender", what="école", status="submitted", amount_euros=48000)
    assert not out["ok"] and "prix" in out["facts"]["probleme"]
    assert c.get("/bids").json()[0]["submitted_amount_cents"] is None
    other = crm_company(make_client, outbox, db, 3, modules=ALL)
    assert not use(other, "change_tender", what="école", status="won")["ok"]
