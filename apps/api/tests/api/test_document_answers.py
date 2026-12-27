"""What is missing in DC1, DC2… answered in place (ADR-078)."""

import io
import uuid
import zipfile
from typing import Any

import pytest
from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, Bid, GeneratedDocument
from app.domain.missing import marker_key
from app.exports.dc_forms import ALONE, CANDIDACY, RECEIVERSHIP
from tests.api.helpers import signed_in_client
from tests.api.test_documents import COMPANY, generate, text_of
from tests.api.test_exports import FakeConverter, content, exported
from tests.api.test_memoir import Factory
from tests.api.test_memoir_drafting import WriterModel, model  # noqa: F401
from tests.api.test_missing import drafted_bid
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, MemoryStorage, Outbox

ADDRESS = marker_key("adresse du siège social")
SIGNED = marker_key("lieu et date de signature")


def new_bid(c: TestClient) -> str:
    return str(c.post("/bids", json={"title": "Nettoyage du gymnase"}).json()["id"])


def put(c: TestClient, bid: str, *answers: dict[str, Any]) -> Any:
    return c.put(f"/bids/{bid}/documents/answers", json={"answers": list(answers)})


def answer(c: TestClient, bid: str, key: str, text: str | None, **more: Any) -> dict[str, Any]:
    res = put(c, bid, {"key": key, "answer": text, **more})
    assert res.status_code == 200, res.text
    return {d["kind"]: d["latest"] for d in res.json()}


def line(doc: dict[str, Any], key: str) -> dict[str, Any]:
    return next(dict(found) for found in doc["lines"] if found["key"] == key)


def test_an_answer_goes_into_every_document_that_asks_it(
    make_client: Factory, outbox: Outbox, storage: MemoryStorage, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = new_bid(c)
    dc1, dc2 = generate(c, bid, "dc1"), generate(c, bid, "dc2")
    plan = generate(c, bid, "planning")
    asked = line(dc1, SIGNED)
    assert asked["value"] is None and asked["label"] == "Lieu et date"
    assert "ville et le jour" in asked["help"] and asked["example"].startswith("ex. ")
    assert asked["drawer"] == "tender" and asked["profile"] is False
    before = c.get(f"/bids/{bid}").json()["progress"]["documents_missing"]

    docs = answer(c, bid, SIGNED, "  Lyon, le 5 janvier 2027 ")
    for kind, old in (("dc1", dc1), ("dc2", dc2)):
        assert docs[kind]["id"] != old["id"]  # made again at once
        assert "lieu et date de signature" not in docs[kind]["to_complete"]
        assert "Lieu et date : Lyon, le 5 janvier 2027" in text_of(
            storage, db, docs[kind]["file_id"]
        )
        said = line(docs[kind], SIGNED)
        assert said["value"] == "Lyon, le 5 janvier 2027" and said["answered"] is True
    assert docs["planning"]["id"] == plan["id"]  # it does not ask it
    assert docs["staff_list"] is None  # never made: still to make
    assert c.get(f"/bids/{bid}").json()["progress"]["documents_missing"] == before - 1

    # made again later, or taken back
    assert "Lyon, le 5 janvier 2027" in text_of(storage, db, generate(c, bid, "dc1")["file_id"])
    docs = answer(c, bid, SIGNED, None)
    assert "lieu et date de signature" in docs["dc1"]["to_complete"]
    assert db.scalars(select(AuditLog).where(AuditLog.action == "answer_document_line")).all()


def test_a_filled_line_is_corrected_for_this_dossier(
    make_client: Factory, outbox: Outbox, storage: MemoryStorage, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    c.put("/profile/company", json=COMPANY)
    bid, other = new_bid(c), new_bid(c)
    phone = next(x for x in generate(c, bid, "dc1")["lines"] if x["label"] == "Téléphone")
    assert phone["value"] == "04 78 00 00 00" and phone["answered"] is False
    docs = answer(c, bid, phone["key"], "06 11 22 33 44")
    assert "Téléphone : 06 11 22 33 44" in text_of(storage, db, docs["dc1"]["file_id"])
    assert c.get("/profile/company").json()["phone"] == "04 78 00 00 00"
    assert "04 78 00 00 00" in text_of(storage, db, generate(c, other, "dc1")["file_id"])
    docs = answer(c, bid, phone["key"], None)  # back to the profile's
    assert line(docs["dc1"], phone["key"])["value"] == "04 78 00 00 00"


def test_an_answer_kept_in_the_profile_serves_every_dossier(
    make_client: Factory, outbox: Outbox, storage: MemoryStorage, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    bid, other = new_bid(c), new_bid(c)
    dc1 = generate(c, bid, "dc1")
    assert line(dc1, ADDRESS)["profile"] is True
    docs = answer(c, bid, ADDRESS, "12 rue de la Paix, 69001 Lyon", keep=True)
    assert "Adresse du siège : 12 rue de la Paix 69001 Lyon" in text_of(
        storage, db, docs["dc1"]["file_id"]
    )
    assert line(docs["dc1"], ADDRESS)["answered"] is False  # the profile's, not this dossier's
    company = c.get("/profile/company").json()
    assert (company["address_line"], company["postal_code"], company["city"]) == (
        "12 rue de la Paix",
        "69001",
        "Lyon",
    )
    assert "12 rue de la Paix" in text_of(storage, db, generate(c, other, "dc2")["file_id"])

    answer(
        c,
        bid,
        marker_key("personne habilitée à engager l'entreprise"),
        "K. Martin, gérant",
        keep=True,
    )
    answer(c, bid, marker_key("chiffre d'affaires N-1"), "850 000 €", keep=True)
    answer(c, bid, marker_key("code NAF"), "8121Z", keep=True)
    company = c.get("/profile/company").json()
    assert (company["signatory_name"], company["signatory_role"]) == ("K. Martin", "gérant")
    assert company["naf_code"] == "81.21Z" and company["city"] == "Lyon"
    assert c.get("/profile").json()["revenue_y1_cents"] == 85_000_000


@pytest.mark.parametrize(
    ("text", "answer_"),
    [
        ("adresse du siège social", "rue de la Paix"),
        ("téléphone (Profil > Identité)", "demandez Karim"),
        ("chiffre d'affaires N-1", "je ne sais pas"),
    ],
)
def test_what_the_profile_cannot_hold_is_said_and_changes_nothing(
    make_client: Factory, outbox: Outbox, db: Session, text: str, answer_: str
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = new_bid(c)
    generate(c, bid, "dc1")
    key = marker_key(text)
    signed = {"key": SIGNED, "answer": "Lyon, demain"}
    res = put(c, bid, signed, {"key": key, "answer": answer_, "keep": True})  # all, or none
    assert res.status_code == 422 and res.json()["error"]["code"] == "not_for_profile"
    assert "ce dossier seulement" in res.json()["error"]["message"]
    assert db.get_one(Bid, uuid.UUID(bid)).document_answers == {}
    assert put(c, bid, signed, {"key": key, "answer": answer_}).status_code == 200
    assert db.get_one(Bid, uuid.UUID(bid)).document_answers == {
        SIGNED: "Lyon, demain",
        key: answer_,
    }


def test_boxes_are_ticked_with_the_words_of_the_company(
    make_client: Factory, outbox: Outbox, storage: MemoryStorage, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = new_bid(c)
    generate(c, bid, "dc1")
    generate(c, bid, "dc2")
    docs = answer(c, bid, marker_key(ALONE), "Le candidat est un groupement d'entreprises")
    assert "☒ Le candidat est un groupement" in text_of(storage, db, docs["dc1"]["file_id"])
    grouping = next(x for x in docs["dc1"]["lines"] if x["label"] == "Forme du groupement")
    assert grouping["options"] == ["conjoint", "solidaire"]  # asked only of a group
    docs = answer(c, bid, marker_key(ALONE), "seul")
    text = text_of(storage, db, docs["dc1"]["file_id"])
    assert "☒ Le candidat se présente seul" in text and "☒ Le candidat est un" not in text
    assert all(x["label"] != "Forme du groupement" for x in docs["dc1"]["lines"])
    docs = answer(c, bid, marker_key(RECEIVERSHIP), "non")
    assert "☒ Non" in text_of(storage, db, docs["dc2"]["file_id"])
    docs = answer(c, bid, marker_key(CANDIDACY), "pour le marché public")
    assert "Lot visé : sans objet" in text_of(storage, db, docs["dc1"]["file_id"])

    res = put(c, bid, {"key": marker_key(ALONE), "answer": "peut-être"})
    assert res.status_code == 422 and res.json()["error"]["code"] == "unknown_option"
    assert "se présente seul" in res.json()["error"]["message"]


def test_refusals(make_client: Factory, outbox: Outbox) -> None:
    c = signed_in_client(make_client, outbox)
    bid = new_bid(c)
    generate(c, bid, "dc1")
    assert put(c, bid, {"key": "autre chose", "answer": "x"}).status_code == 404
    assert put(c, bid, {"key": SIGNED, "answer": "  "}).status_code == 422
    assert put(c, bid, {"key": SIGNED, "answer": "x" * 2001}).status_code == 422
    assert put(c, bid).status_code == 422
    other = signed_in_client(make_client, outbox, 2)
    assert put(other, bid, {"key": SIGNED, "answer": "x"}).status_code == 404


def test_a_document_made_before_can_be_answered(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    """Its lines were not kept then: only what it lacked is shown, and it can be answered."""
    c = signed_in_client(make_client, outbox)
    bid = new_bid(c)
    generate(c, bid, "dc1")
    doc = db.scalars(select(GeneratedDocument)).one()
    doc.meta = {}
    db.commit()
    shown = next(d for d in c.get(f"/bids/{bid}/documents").json() if d["kind"] == "dc1")
    assert [x["value"] for x in shown["latest"]["lines"]] == [None] * len(doc.to_complete)
    docs = answer(c, bid, SIGNED, "Lyon, demain")
    assert line(docs["dc1"], SIGNED)["value"] == "Lyon, demain"
    assert line(docs["dc1"], marker_key("dénomination sociale"))["value"] == "Entreprise 1"


def test_the_zip_and_the_memoir_get_the_answer_too(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    model: WriterModel,  # noqa: F811
    storage: MemoryStorage,
    db: Session,
) -> None:
    c = signed_in_client(make_client, outbox)
    bid, memoir = drafted_bid(c, queue)
    generate(c, bid, "dc1")
    section = memoir["sections"][0]
    body = "Notre siège : [À COMPLÉTER : adresse du siège social]. Merci."
    res = c.put(
        f"/memoir-sections/{section['id']}",
        json={"body_md": body, "base_revision": section["revision"]},
    )
    assert res.status_code == 200, res.text
    asked = {i["key"]: i for i in c.get(f"/bids/{bid}/missing").json()["items"]}
    assert asked[ADDRESS]["documents"] == ["dc1"] and len(asked[ADDRESS]["sections"]) == 1

    answer(c, bid, ADDRESS, "12 rue de la Paix, 69001 Lyon")
    assert ADDRESS not in {i["key"] for i in c.get(f"/bids/{bid}/missing").json()["items"]}
    text = c.get(f"/bids/{bid}/memoir").json()["sections"][0]["content_md"]
    assert "Notre siège : 12 rue de la Paix, 69001 Lyon. Merci." in text

    done = exported(c, queue, FakeConverter(), memoir["id"], "zip")
    with zipfile.ZipFile(io.BytesIO(content(storage, db, done["file_id"]))) as z:
        name = next(n for n in z.namelist() if "DC1" in n)
        dc1 = Document(io.BytesIO(z.read(name)))
    assert "Adresse du siège : 12 rue de la Paix, 69001 Lyon" in [p.text for p in dc1.paragraphs]


def test_an_answer_in_the_memoir_goes_into_the_documents(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    model: WriterModel,  # noqa: F811
    storage: MemoryStorage,
    db: Session,
) -> None:
    c = signed_in_client(make_client, outbox)
    bid, memoir = drafted_bid(c, queue)
    generate(c, bid, "dc1")
    section = memoir["sections"][0]
    body = "Notre siège : [À COMPLÉTER : adresse du siège social]."
    c.put(
        f"/memoir-sections/{section['id']}",
        json={"body_md": body, "base_revision": section["revision"]},
    )
    res = c.post(f"/bids/{bid}/missing/answer", json={"key": ADDRESS, "answer": "Lyon 3e"})
    assert res.status_code == 200 and ADDRESS not in {i["key"] for i in res.json()["items"]}
    dc1 = c.get(f"/bids/{bid}/documents").json()[0]["latest"]
    assert "Adresse du siège : Lyon 3e" in text_of(storage, db, dc1["file_id"])


def test_the_turnover_never_reaches_an_account_without_the_prices(
    make_client: Factory, outbox: Outbox, storage: MemoryStorage, db: Session
) -> None:
    """The DC2 and the list of the references hold the company's own amounts (ADR-099)."""
    c = signed_in_client(make_client, outbox)
    bid = new_bid(c)
    turnover = marker_key("chiffre d'affaires N-1")
    empty = generate(c, bid, "dc2")
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    seen = {d["kind"]: d["latest"] for d in office.get(f"/bids/{bid}/documents").json()}
    assert seen["dc2"]["file_id"] == empty["file_id"]  # no amount in it: like the others
    assert turnover in {ln["key"] for ln in empty["lines"]}
    assert turnover not in {ln["key"] for ln in seen["dc2"]["lines"]}
    refused = put(office, bid, {"key": turnover, "answer": "850 000 €"})
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "prices_hidden"

    dc2 = answer(c, bid, turnover, "850 000 €")["dc2"]  # for this dossier only
    ref = {"client_name": "Ville", "client_type": "public", "title": "Écoles"}
    c.post("/profile/references", json={**ref, "amount_cents": 8_500_000})
    listed = generate(c, bid, "references_list")
    page = office.get(f"/bids/{bid}/documents")
    assert "850 000" not in page.text
    for doc in (d["latest"] for d in page.json() if d["kind"] in ("dc2", "references_list")):
        assert doc["prices_hidden"] is True and doc["file_id"] is None
    for doc in (dc2, listed):
        res = office.get(f"/files/{doc['file_id']}/view")
        assert res.status_code == 403 and res.json()["error"]["code"] == "prices_hidden"
    # a document made before this rule holds them until it is made again
    row = db.get_one(GeneratedDocument, uuid.UUID(listed["id"]))
    row.meta = {k: v for k, v in row.meta.items() if k != "priced"}
    db.commit()
    assert office.get(f"/files/{listed['file_id']}/view").status_code == 403
