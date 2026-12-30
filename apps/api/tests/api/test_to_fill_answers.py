"""Answering in the step « À remplir » (ADR-100): said once, written where it is asked, kept for
the next tenders on a click."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api.crm_helpers import crm_company
from tests.api.helpers import signed_in_client
from tests.api.test_documents import generate, text_of
from tests.api.test_memoir import Factory, analyzed_bid
from tests.api.test_memoir_drafting import WriterModel, latest, model  # noqa: F401
from tests.api.test_price_right import colleague_of
from tests.api.test_profile_in_the_tender import given
from tests.api.test_profile_sources import MACHINE, article, proposed, take
from tests.api.test_to_fill import SCHOOL, asks, draft, progress, rows, states, writer  # noqa: F401
from tests.conftest import FakeQueue, MemoryStorage, Outbox

DEPUTY = "Paul Girard, chef d'équipe, 6 ans d'expérience"
REWORK = "\n\nReprise : [À COMPLÉTER : délai de reprise d'une prestation non conforme]."


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, writer: WriterModel) -> TestClient:  # noqa: F811
    return signed_in_client(make_client, outbox)


def post(c: TestClient, bid: str, path: str, status: int = 200, **body: Any) -> dict[str, Any]:
    res = c.post(f"/bids/{bid}/to-fill/{path}", json=body)
    assert res.status_code == status, res.text
    return dict(res.json())


def say(c: TestClient, bid: str, key: str, answer: str, status: int = 200) -> dict[str, Any]:
    return post(c, bid, "answer", status, key=key, answer=answer)


def texts(c: TestClient, memoir: dict[str, Any]) -> list[str]:
    return [s["content_md"] for s in latest(c, memoir["id"])["sections"]]


def flagged(c: TestClient, memoir: dict[str, Any]) -> set[str]:
    sections = latest(c, memoir["id"])["sections"]
    return {f["text"] for s in sections for f in s["flags"] if f["type"] == "commitment"}


# ---------- one answer --------------------------------------------------------------------


def test_an_answer_then_the_question_of_keeping_it(c: TestClient, queue: FakeQueue) -> None:
    bid = analyzed_bid(c, queue)
    say(c, bid, "deputy", DEPUTY)
    row = rows(c, bid)["deputy"]
    assert (row["state"], row["value"], row["origin"], row["kept"]) == (
        "ok", DEPUTY, "dossier", None,
    )  # fmt: skip
    assert c.get("/profile/people").json() == []  # nothing is kept without a click
    post(c, bid, "keep", key="deputy", keep=True, agreed=True)
    [kept] = c.get("/profile/people").json()
    assert (kept["role"], kept["name"], kept["agreed"]) == ("deputy", "Paul Girard", True)
    row = rows(c, bid)["deputy"]
    assert (row["origin"], row["kept"]) == ("profile", True)
    # the next tender does not ask it again
    assert states(c, analyzed_bid(c, queue))["deputy"] == "ok"


def test_a_person_who_has_not_agreed_is_kept_but_not_named(c: TestClient, queue: FakeQueue) -> None:
    bid = analyzed_bid(c, queue)
    say(c, bid, "site_manager", DEPUTY)
    post(c, bid, "keep", key="site_manager", keep=True)
    post(c, bid, "keep", key="site_manager", keep=True)  # twice: one person
    [kept] = c.get("/profile/people").json()
    assert (kept["role"], kept["job_title"], kept["years_total"], kept["agreed"]) == (
        "site_manager", "chef d'équipe", 6, False,
    )  # fmt: skip


def test_an_answer_of_the_documents_may_be_kept_too(c: TestClient, queue: FakeQueue) -> None:
    """Given in the step Documents before the table: the same question is asked, once."""
    bid = analyzed_bid(c, queue)
    key = next(k for k in rows(c, bid) if k.startswith("line:telephone"))
    answers = {"answers": [{"key": key.removeprefix("line:"), "answer": "04 77 00 00 01"}]}
    assert c.put(f"/bids/{bid}/documents/answers", json=answers).status_code == 200
    assert (rows(c, bid)[key]["origin"], rows(c, bid)[key]["kept"]) == ("dossier", None)
    post(c, bid, "keep", key=key, keep=False)
    assert rows(c, bid)[key]["kept"] is False
    post(c, bid, "keep", key=key, keep=True)
    assert c.get("/profile/company").json()["phone"] == "04 77 00 00 01"


def test_an_answer_for_this_tender_only(c: TestClient, queue: FakeQueue) -> None:
    bid = analyzed_bid(c, queue)
    say(c, bid, "agents", "6 agents le matin")
    assert rows(c, bid)["agents"]["kept"] is False  # never asked
    say(c, bid, "commitment:rework", "12 heures")
    post(c, bid, "keep", key="commitment:rework", keep=False)
    assert rows(c, bid)["commitment:rework"]["kept"] is False
    promised = {r["key"]: r["value"] for r in c.get("/profile/commitments").json()}
    assert promised["rework"] is None
    other = analyzed_bid(c, queue)
    assert states(c, other)["agents"] == states(c, other)["commitment:rework"] == "todo"
    # what is not worth for the next ones cannot be kept
    assert post(c, bid, "keep", 422, key="agents", keep=True)["error"]["code"] == "not_kept"


def test_this_tender_wins_over_the_profile(c: TestClient, queue: FakeQueue) -> None:
    c.put("/profile/commitments/rework", json={"value": "24 heures"})
    bid = analyzed_bid(c, queue)
    say(c, bid, "commitment:rework", "6 heures")
    row = rows(c, bid)["commitment:rework"]
    assert (row["value"], row["origin"]) == ("6 heures", "dossier")
    post(c, bid, "keep", key="commitment:rework", keep=True)
    assert rows(c, analyzed_bid(c, queue))["commitment:rework"]["value"] == "6 heures"


def test_a_free_question_is_kept_with_the_other_information(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    bid = analyzed_bid(c, queue)
    asks(db, bid, "Une astreinte est joignable le week-end")
    say(c, bid, "on_call", "un numéro joignable 7 j / 7")
    post(c, bid, "keep", key="on_call", keep=True)
    [fact] = c.get("/profile/facts").json()
    assert (fact["label"], fact["value"]) == (
        "Astreinte et demandes urgentes", "un numéro joignable 7 j / 7",
    )  # fmt: skip
    say(c, bid, "on_call", "un agent sur place sous 2 heures")
    post(c, bid, "keep", key="on_call", keep=True)
    assert len(c.get("/profile/facts").json()) == 1  # changed, not added
    other = analyzed_bid(c, queue)
    asks(db, other, "Astreinte 24 h sur 24")
    assert rows(c, other)["on_call"]["value"] == "un agent sur place sous 2 heures"


def test_identity_goes_to_the_documents_and_to_the_profile(
    c: TestClient, queue: FakeQueue, storage: MemoryStorage
) -> None:
    bid = analyzed_bid(c, queue)
    generate(c, bid, "dc1")
    say(c, bid, "line:forme juridique", "SARL")
    row = rows(c, bid)["line:forme juridique"]
    assert (row["state"], row["value"], row["origin"], row["kept"]) == (
        "ok",
        "SARL",
        "dossier",
        None,
    )
    assert c.get("/profile/company").json()["legal_form"] is None
    post(c, bid, "keep", key="line:forme juridique", keep=True)
    assert c.get("/profile/company").json()["legal_form"] == "SARL"
    assert rows(c, bid)["line:forme juridique"]["origin"] == "profile"
    # an answer the profile cannot hold as it is written: said, and kept here only
    say(c, bid, "line:chiffre d affaires n 1", "environ un million")
    refused = post(c, bid, "keep", 422, key="line:chiffre d affaires n 1", keep=True)
    assert "850 000 €" in refused["error"]["message"]


def test_the_agents_go_in_the_documents_that_ask_them(
    c: TestClient, queue: FakeQueue, storage: MemoryStorage, db: Session
) -> None:
    bid = analyzed_bid(c, queue)
    doc = generate(c, bid, "staff_list")
    assert "personnel affecté au marché (Profil > Moyens humains)" in doc["to_complete"]
    say(c, bid, "agents", "6 agents le matin, 2 l'après-midi")
    made = {d["kind"]: d["latest"] for d in c.get(f"/bids/{bid}/documents").json()}
    again = made["staff_list"]
    assert again["id"] != doc["id"]
    assert "personnel affecté au marché (Profil > Moyens humains)" not in again["to_complete"]
    assert "6 agents le matin, 2 l'après-midi" in text_of(storage, db, again["file_id"])


# ---------- a reference, a machine ------------------------------------------------------------


def test_the_total_headcount_is_asked_once_when_the_lines_are_doubtful(
    c: TestClient, queue: FakeQueue
) -> None:
    total = "line:effectif total de l entreprise"
    bid = analyzed_bid(c, queue)
    assert total not in rows(c, bid)  # no team yet: « Nombre de personnes par métier » asks it
    for name, count in (("Agent de propreté", 10), ("Agents de service", 15)):
        line = {"qualification": name, "count": count}
        assert c.post("/profile/human-resources", json=line).status_code == 201
    assert "25 personnes" in rows(c, bid)["staff"]["warning"]
    row = rows(c, bid)[total]
    assert (row["theme"], row["state"], row["value"]) == ("team", "todo", None)
    say(c, bid, total, "13 salariés")
    post(c, bid, "keep", key=total, keep=True)
    assert c.get("/profile/headcount").json()["total"] == 13
    row = rows(c, bid)[total]
    assert (row["state"], row["value"], row["origin"]) == ("ok", "13 personnes", "profile")


def test_the_contact_is_kept_on_its_reference(c: TestClient, queue: FakeQueue) -> None:
    c.post("/profile/references", json=SCHOOL)
    c.post("/profile/references", json={**SCHOOL, "client_name": "Lycée", "contact": "M. Roux"})
    bid = analyzed_bid(c, queue)
    keys = {r["label"]: k for k, r in rows(c, bid).items() if k.startswith("contact:")}
    say(c, bid, keys["Contact : Ville de Bron"], "Mme Blanc, 04 78 00 00 01")
    post(c, bid, "accept", keys=[keys["Contact : Lycée"]])  # « ce client est d'accord »
    known = {r["client_name"]: r for r in c.get("/profile/references").json()}
    assert (known["Ville de Bron"]["contact"], known["Ville de Bron"]["citation"]) == (
        "Mme Blanc, 04 78 00 00 01", "yes",
    )  # fmt: skip
    assert (known["Lycée"]["contact"], known["Lycée"]["citation"]) == ("M. Roux", "yes")
    assert {rows(c, bid)[k]["state"] for k in keys.values()} == {"ok"}


def test_the_noise_is_kept_on_its_machine(c: TestClient, queue: FakeQueue, db: Session) -> None:
    c.post("/profile/equipment", json={"name": "Monobrosse", "brand": "Numatic"})
    bid = analyzed_bid(c, queue)
    asks(db, bid, "Niveau sonore limité à 70 dB(A)")
    key = next(k for k in rows(c, bid) if k.startswith("noise:"))
    wrong = say(c, bid, key, "pas bruyante", 422)
    assert wrong["error"]["code"] == "not_a_noise"
    say(c, bid, key, "66 dB(A)")
    assert c.get("/profile/equipment").json()[0]["noise_db"] == 66
    assert rows(c, bid)[key]["value"] == "66 dB(A)"


def test_the_noise_of_a_machine_of_the_stock_is_kept_in_the_stock(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    db: Session,
    writer: WriterModel,  # noqa: F811
) -> None:
    c = crm_company(make_client, outbox, db)
    article(c, **{**MACHINE, "noise_db": None})
    take(c, proposed(c)["Autolaveuse"]["source"])
    bid = analyzed_bid(c, queue)
    asks(db, bid, "Niveau sonore limité à 70 dB(A)")
    key = next(k for k in rows(c, bid) if k.startswith("noise:"))
    say(c, bid, key, "66")
    assert c.get("/crm/products").json()[0]["noise_db"] == 66
    assert c.get("/profile/equipment").json()[0]["noise_db"] == 66


# ---------- the memoir --------------------------------------------------------------------


def test_the_answer_is_written_where_the_memoir_asks_it_then_changed(
    c: TestClient, queue: FakeQueue, writer: WriterModel  # noqa: F811
) -> None:
    bid = analyzed_bid(c, queue)
    memoir = draft(c, queue, bid)
    out = say(c, bid, "agents", "4 agents le matin")
    assert out["left"] == []
    assert all("4 agents le matin" in t and "À COMPLÉTER" not in t for t in texts(c, memoir))
    # one chapter is edited by hand: its words are not touched, and the company is told
    first = latest(c, memoir["id"])["sections"][0]
    edited = first["content_md"].replace("4 agents le matin", "une équipe de quatre")
    res = c.put(
        f"/memoir-sections/{first['id']}",
        json={"body_md": edited, "base_revision": first["revision"]},
    )
    assert res.status_code == 200, res.text
    out = say(c, bid, "agents", "6 agents le matin")
    assert out["left"] == [first["title"]]
    after = texts(c, memoir)
    assert "une équipe de quatre" in after[0]
    assert all("6 agents le matin" in t and "4 agents" not in t for t in after[1:])


def test_a_marker_of_its_own_is_answered_and_kept(
    c: TestClient, queue: FakeQueue, writer: WriterModel  # noqa: F811
) -> None:
    writer.sentence = "\n\nVéhicules : [À COMPLÉTER : véhicules de l'entreprise]."
    bid = analyzed_bid(c, queue)
    memoir = draft(c, queue, bid)
    key = "marker:vehicules de l entreprise"
    say(c, bid, key, "3 utilitaires électriques")
    assert all("Véhicules : 3 utilitaires électriques." in t for t in texts(c, memoir))
    row = rows(c, bid)[key]
    assert (row["state"], row["label"], row["theme"], row["kept"]) == (
        "ok", "véhicules de l'entreprise", "means", None,
    )  # fmt: skip
    post(c, bid, "keep", key=key, keep=True)
    [fact] = c.get("/profile/facts").json()
    assert fact["label"] == "Véhicules de l'entreprise"
    # the next memoir that asks it is proposed what was kept
    other = analyzed_bid(c, queue)
    second = draft(c, queue, other)
    assert rows(c, other)[key]["state"] == "ask"
    post(c, other, "accept", keys=[key])
    assert all("3 utilitaires électriques" in t for t in texts(c, second))


def test_an_answer_given_while_a_chapter_is_written_waits(
    c: TestClient, queue: FakeQueue, writer: WriterModel  # noqa: F811
) -> None:
    bid = analyzed_bid(c, queue)
    memoir = draft(c, queue, bid)
    section = latest(c, memoir["id"])["sections"][0]["id"]
    assert c.post(f"/memoir-sections/{section}/regenerate", json={}).status_code == 202
    say(c, bid, "agents", "4 agents")
    row = rows(c, bid)["agents"]
    assert (row["state"], row["value"], row["origin"]) == ("ask", "4 agents", "dossier")
    queue.drain_memoir()
    post(c, bid, "accept", keys=["agents"])
    assert all("À COMPLÉTER" not in t for t in texts(c, memoir))
    assert states(c, bid)["agents"] == "ok"


# ---------- the promises --------------------------------------------------------------------


def test_a_promise_accepted_is_not_asked_again(
    c: TestClient, queue: FakeQueue, writer: WriterModel  # noqa: F811
) -> None:
    writer.sentence = "\n\nUn agent absent est remplacé sous 4 heures."
    bid = analyzed_bid(c, queue)
    memoir = draft(c, queue, bid)
    asked = {k: r for k, r in rows(c, bid).items() if r["state"] == "ask"}
    # the model said one of them again in other words, found nowhere in the text
    assert len(asked) == 2 and len(flagged(c, memoir)) == 3
    post(c, bid, "accept", keys=list(asked))
    assert flagged(c, memoir) == set() and progress(c, bid)["to_confirm"] == 0
    usual = next(k for k, r in asked.items() if "absent" in r["value"])
    row = rows(c, bid)[usual]
    assert (row["state"], row["kept"]) == ("ok", None)
    post(c, bid, "keep", key=usual, keep=True)
    promised = {r["key"]: r["value"] for r in c.get("/profile/commitments").json()}
    assert promised["replacement"] == "4 heures"
    # the promise of its own words is for this tender: nothing is asked
    assert {rows(c, bid)[k]["kept"] for k in asked if k != usual and k in rows(c, bid)} == {False}


def test_a_promise_changed_before_it_is_accepted(
    c: TestClient, queue: FakeQueue, writer: WriterModel  # noqa: F811
) -> None:
    writer.sentence = "\n\nUn agent absent est remplacé sous 4 heures."
    bid = analyzed_bid(c, queue)
    memoir = draft(c, queue, bid)
    asked = {r["value"]: k for k, r in rows(c, bid).items() if r["state"] == "ask"}
    say(c, bid, asked["Un agent absent est remplacé sous 4 heures."],
        "Un agent absent est remplacé sous 8 heures.")  # fmt: skip
    say(c, bid, asked["Nous nous engageons à intervenir sous 2 heures."],
        "Nous intervenons dans la demi-journée.")  # fmt: skip
    after = texts(c, memoir)
    assert all("sous 8 heures" in t and "sous 4 heures" not in t for t in after)
    assert all("dans la demi-journée" in t and "sous 2 heures" not in t for t in after)
    assert flagged(c, memoir) == set() and progress(c, bid)["to_confirm"] == 0


def test_one_promise_said_in_other_words_is_asked_once(
    c: TestClient, queue: FakeQueue, writer: WriterModel  # noqa: F811
) -> None:
    writer.sentence = "\n\nIntervention sous 2 h, sur simple appel."
    bid = analyzed_bid(c, queue)
    memoir = draft(c, queue, bid)
    [asked] = [r for r in rows(c, bid).values() if r["state"] == "ask"]
    sections = latest(c, memoir["id"])["sections"]
    keys = {
        f["key"] for s in sections for f in s["flags"] if f["type"] == "commitment" and f["key"]
    }
    assert keys == {asked["key"]} and len(asked["sections"]) == len(sections)

    say(c, bid, asked["key"], "Nous intervenons sous 3 heures.")
    after = texts(c, memoir)
    assert not any("2 heures" in t or "2 h," in t for t in after)
    assert all(t.count("Nous intervenons sous 3 heures.") == 2 for t in after)
    assert flagged(c, memoir) == set() and progress(c, bid)["to_confirm"] == 0


def test_accepting_a_promise_covers_its_other_wordings(
    c: TestClient, queue: FakeQueue, writer: WriterModel  # noqa: F811
) -> None:
    writer.sentence = "\n\nIntervention sous 2 h, sur simple appel."
    bid = analyzed_bid(c, queue)
    memoir = draft(c, queue, bid)
    [asked] = [r["key"] for r in rows(c, bid).values() if r["state"] == "ask"]
    post(c, bid, "accept", keys=[asked])
    assert flagged(c, memoir) == set() and progress(c, bid)["to_confirm"] == 0


def test_a_usual_answer_changes_the_promise_of_the_memoir(
    c: TestClient, queue: FakeQueue, writer: WriterModel  # noqa: F811
) -> None:
    c.put("/profile/commitments/rework", json={"value": "24 heures"})
    writer.sentence = "\n\nUne prestation non conforme est reprise sous 24 h."
    bid = analyzed_bid(c, queue)
    memoir = draft(c, queue, bid)
    say(c, bid, "commitment:rework", "12 heures")
    assert all("reprise sous 12 heures" in t for t in texts(c, memoir))
    assert not any("reprise" in t for t in flagged(c, memoir))


# ---------- who may do it -------------------------------------------------------------------


def test_what_cannot_be_answered(
    c: TestClient, make_client: Factory, outbox: Outbox, queue: FakeQueue
) -> None:
    bid = analyzed_bid(c, queue)
    assert say(c, bid, "equipment", "2 autolaveuses", 422)["error"]["code"] == "add_a_line"
    assert say(c, bid, "marker:inconnu", "oui", 404)["error"]["code"] == "unknown_row"
    assert post(c, bid, "keep", 404, key="deputy", keep=True)["error"]["code"] == "unknown_row"
    other = colleague_of(c, make_client, outbox, sees_prices=False)
    assert say(other, bid, "line:chiffre d affaires n 1", "850 000 €", 404)
    assert "chiffre d affaires" not in str(rows(other, bid).keys())
    stranger = signed_in_client(make_client, outbox, 2)
    for path, body in [
        ("answer", {"key": "agents", "answer": "6"}),
        ("keep", {"key": "agents", "keep": True}),
        ("accept", {"keys": ["agents"]}),
    ]:
        assert stranger.post(f"/bids/{bid}/to-fill/{path}", json=body).status_code == 404


# ---------- the drafting ------------------------------------------------------------------------


def test_the_memoir_is_drafted_with_the_answers(
    c: TestClient, queue: FakeQueue, writer: WriterModel  # noqa: F811
) -> None:
    c.put("/profile/commitments/rework", json={"value": "24 heures"})
    person = {"role": "site_manager", "name": "Ana Silva", "years_total": 14, "agreed": True}
    c.post("/profile/people", json=person)
    c.post("/profile/people", json={"role": "deputy", "name": "Bob", "agreed": True})
    bid = analyzed_bid(c, queue)
    say(c, bid, "commitment:rework", "6 heures")
    say(c, bid, "site_manager", "Karim Benali, 20 ans d'expérience")
    say(c, bid, "agents", "6 agents le matin")
    say(c, bid, "line:chiffre d affaires n 1", "850 000 €")
    draft(c, queue, bid)
    data = given(writer.chapter_prompts[0], "company_data")
    assert data["dossier_answers"] == [
        {"label": "Délai de reprise d'une prestation mal faite", "value": "6 heures"},
        {"label": "Responsable du chantier", "value": "Karim Benali, 20 ans d'expérience"},
        {"label": "Agents sur ce marché", "value": "6 agents le matin"},
    ]  # never the turnover, which the memoir does not say
    # what the profile says of the same thing is not given: only one answer
    assert data["commitments"] == []
    assert [p["role"] for p in data["management"]] == ["Suppléant"]
    # another tender keeps the profile's
    other = analyzed_bid(c, queue)
    draft(c, queue, other)
    data = given(writer.chapter_prompts[-1], "company_data")
    assert "dossier_answers" not in data and data["commitments"][0]["value"] == "24 heures"
