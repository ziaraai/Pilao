"""« Faire remplir par quelqu'un » (US-4.14, ADR-101): a Word with yellow boxes, given to someone,
then read again, checked and saved. No AI."""

import io
import uuid
import zipfile
from typing import Any

import pytest
from docx import Document
from docx.document import Document as Doc
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.exports.ask_form_docx import YELLOW
from app.services import ask_form as svc
from tests.api.crm_helpers import crm_company
from tests.api.helpers import signed_in_client
from tests.api.test_memoir import Factory, analyzed_bid
from tests.api.test_memoir_drafting import WriterModel, model  # noqa: F401
from tests.api.test_price_right import colleague_of
from tests.api.test_quote_imports import excel
from tests.api.test_to_fill import asks, draft, rows
from tests.conftest import FakeQueue, Outbox

DEPUTY = "Paul Girard, chef d'équipe, 6 ans d'expérience"


@pytest.fixture
def writer(model: WriterModel) -> WriterModel:  # noqa: F811
    model.sentence = ""
    return model


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, writer: WriterModel) -> TestClient:
    return signed_in_client(make_client, outbox)


# ---------- the Word, and someone who fills it --------------------------------------------------


def word(c: TestClient, path: str) -> Doc:
    res = c.get(path)
    assert res.status_code == 200, res.text
    assert "attachment" in res.headers["content-disposition"]
    return Document(io.BytesIO(res.content))


def of_bid(bid: str) -> str:
    return f"/bids/{bid}/to-fill/word"


def questions(doc: Doc) -> dict[str, Any]:
    """Each question, and the box beside it."""
    return {
        row.cells[0].paragraphs[0].text: row.cells[1]
        for table in doc.tables
        if len(table.columns) == 2
        for row in table.rows[1:]
    }


def lines(doc: Doc, first: str) -> Any:
    """The table whose first column is ``first``."""
    return next(t for t in doc.tables if t.rows[0].cells[0].text == first)


def heads(doc: Doc, first: str) -> list[str]:
    return [cell.text for cell in lines(doc, first).rows[0].cells]


def write(doc: Doc, first: str, row: int, **said: str) -> None:
    """``row``: the first line under the headers is 1."""
    table = lines(doc, first)
    names = heads(doc, first)
    for name, text in said.items():
        column = next(i for i, n in enumerate(names) if n.lower().startswith(name.lower()))
        table.rows[row].cells[column].text = text


def give(c: TestClient, path: str, doc: Doc) -> dict[str, Any]:
    out = io.BytesIO()
    doc.save(out)
    res = c.post(path, files={"file": ("rempli.docx", out.getvalue())})
    assert res.status_code == 200, res.text
    return dict(res.json())


def save(c: TestClient, path: str, read: dict[str, Any], keep: bool = False) -> dict[str, Any]:
    body = {
        "answers": [{"key": a["key"], "answer": a["answer"]} for a in read["answers"]],
        "lines": [{"kind": x["kind"], "into": x["into"], "line": x["line"]} for x in read["lines"]],
        "keep": keep,
    }
    res = c.post(f"{path}/save", json=body)
    assert res.status_code == 200, res.text
    return dict(res.json())


def everything(doc: Doc) -> str:
    cells = [cell.text for t in doc.tables for row in t.rows for cell in row.cells]
    return "\n".join([*(p.text for p in doc.paragraphs), *cells])


# ---------- a dossier ------------------------------------------------------------------------------


def test_the_word_asks_only_what_is_missing(c: TestClient, queue: FakeQueue) -> None:
    c.put("/profile/commitments/rework", json={"value": "24 heures"})
    c.post("/profile/human-resources", json={"qualification": "Agent", "count": 6})
    doc = word(c, of_bid(analyzed_bid(c, queue)))
    asked = questions(doc)
    assert {"Responsable du chantier", "Suppléant du responsable", "Forme juridique"} <= set(asked)
    assert "Délai de reprise d'une prestation mal faite" not in asked  # the profile says it
    assert all(cell.text == "" for cell in asked.values())
    assert YELLOW in asked["Forme juridique"]._tc.xml
    first = [t.rows[0].cells[0].text for t in doc.tables]
    assert [name for name in first if name != "Question"] == ["Matériel", "Client"]
    text = everything(doc)
    assert "Exemple : Paul Girard" in text and "laissez-la vide" in text
    for never in ("signature", "déclare sur l'honneur", "IBAN", "RIB"):
        assert never.lower() not in text.lower()


def test_what_someone_wrote_is_shown_then_saved(c: TestClient, queue: FakeQueue) -> None:
    bid = analyzed_bid(c, queue)
    doc = word(c, of_bid(bid))
    asked = questions(doc)
    asked["Suppléant du responsable"].text = DEPUTY
    asked["Délai de remplacement d'un agent absent"].text = "4 heures"
    write(doc, "Matériel", 1, Matériel="Autolaveuse", Marque="Nilfisk", Modèle="SC351", Bruit="66")
    write(doc, "Client", 1, Client="Ville de Bron", Type="public", Objet="Écoles", Année="2025")
    read = give(c, of_bid(bid), doc)
    assert {(a["key"], a["answer"], a["current"]) for a in read["answers"]} == {
        ("deputy", DEPUTY, None),
        ("commitment:replacement", "4 heures", None),
    }
    assert [(x["kind"], x["name"], x["into"]) for x in read["lines"]] == [
        ("equipment", "Autolaveuse", None),
        ("reference", "Ville de Bron", None),
    ]
    assert {"label": "Bruit (dB)", "before": None, "after": "66"} in read["lines"][0]["changes"]
    assert (read["errors"], read["unknown"], read["other"]) == ([], [], False)
    assert rows(c, bid)["deputy"]["state"] == "todo"  # nothing is saved yet
    assert c.get("/profile/equipment").json() == []

    done = save(c, of_bid(bid), read)
    assert (done["answers"], done["lines"], done["failed"]) == (2, 2, [])
    table = rows(c, bid)
    assert table["deputy"]["value"] == DEPUTY and table["deputy"]["kept"] is None
    assert c.get("/profile/people").json() == []  # for this dossier only
    [machine] = c.get("/profile/equipment").json()
    assert (machine["model"], machine["noise_db"]) == ("SC351", 66)
    [work] = c.get("/profile/references").json()
    assert (work["client_type"], work["year"]) == ("public", 2025)


def test_kept_for_the_next_tenders(c: TestClient, queue: FakeQueue) -> None:
    bid = analyzed_bid(c, queue)
    doc = word(c, of_bid(bid))
    asked = questions(doc)
    asked["Suppléant du responsable"].text = DEPUTY
    asked["Délai de remplacement d'un agent absent"].text = "4 heures"
    asked["Agents sur ce marché"].text = "6 agents le matin"
    done = save(c, of_bid(bid), give(c, of_bid(bid), doc), keep=True)
    assert done["failed"] == []
    [person] = c.get("/profile/people").json()
    assert (person["name"], person["role"], person["agreed"]) == ("Paul Girard", "deputy", False)
    promised = {p["key"]: p["value"] for p in c.get("/profile/commitments").json()}
    assert promised["replacement"] == "4 heures"
    assert rows(c, bid)["agents"]["kept"] is False  # worth for this market only


def test_the_answers_go_where_the_memoir_asks_them(
    c: TestClient, queue: FakeQueue, writer: WriterModel
) -> None:
    writer.sentence = "La suppléance : [À COMPLÉTER : nom du suppléant]."
    bid = analyzed_bid(c, queue)
    memoir = draft(c, queue, bid)
    doc = word(c, of_bid(bid))
    questions(doc)["Suppléant du responsable"].text = DEPUTY
    save(c, of_bid(bid), give(c, of_bid(bid), doc))
    now = c.get(f"/memoirs/{memoir['id']}").json()
    written = " ".join(s["content_md"] or "" for s in now["sections"])
    assert DEPUTY in written and "nom du suppléant" not in written


def test_a_bad_answer_does_not_lose_the_others(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    c.post("/profile/equipment", json={"name": "Autolaveuse", "brand": "Nilfisk"})
    bid = analyzed_bid(c, queue)
    asks(db, bid, "Le niveau sonore des machines ne dépasse pas 70 dB.")
    doc = word(c, of_bid(bid))
    asked = questions(doc)
    asked["Niveau de bruit : Autolaveuse Nilfisk"].text = "pas trop fort"
    asked["Suppléant du responsable"].text = DEPUTY
    done = save(c, of_bid(bid), give(c, of_bid(bid), doc))
    assert done["answers"] == 1
    assert done["failed"] == [
        {
            "label": "Niveau de bruit : Autolaveuse Nilfisk",
            "error": "Écrivez le niveau de bruit, par exemple 66 dB(A).",
        }
    ]


def test_a_line_that_cannot_be_saved_says_why(c: TestClient) -> None:
    lines = [
        {"kind": "equipment", "into": None, "line": {"name": "Autolaveuse", "noise_db": 900}},
        {"kind": "staff", "into": None, "line": {"qualification": "Agent", "count": 6}},
        {"kind": "product", "into": str(uuid.uuid4()), "line": {"name": "Sani Plus"}},
    ]
    done = c.post("/profile/word/save", json={"answers": [], "lines": lines}).json()
    assert done["lines"] == 1 and len(c.get("/profile/human-resources").json()) == 1
    assert [f["label"] for f in done["failed"]] == ["Autolaveuse", "Sani Plus"]
    assert done["failed"][0]["error"].startswith("Bruit (dB) : doit être")
    assert "n'est plus dans votre profil" in done["failed"][1]["error"]


def test_a_word_with_nothing_to_ask_says_so(c: TestClient) -> None:
    bid = c.post("/bids", json={"title": "Sans analyse"}).json()["id"]
    doc = word(c, of_bid(bid))
    assert "Il ne manque rien" in everything(doc) and "cases jaunes" not in everything(doc)


def test_a_contact_is_asked_once(c: TestClient, queue: FakeQueue) -> None:
    client = {"client_name": "Ville de Bron", "client_type": "public", "title": "Écoles"}
    c.post("/profile/references", json=client)
    doc = word(c, of_bid(analyzed_bid(c, queue)))
    assert not any(q.startswith("Contact") for q in questions(doc))
    assert lines(doc, "Client").rows[1].cells[0].text == "Ville de Bron"


def test_an_answer_given_since_is_shown_beside(c: TestClient, queue: FakeQueue) -> None:
    bid = analyzed_bid(c, queue)
    doc = word(c, of_bid(bid))
    asked = questions(doc)
    asked["Suppléant du responsable"].text = DEPUTY
    asked["Forme juridique"].text = "SARL"
    c.post(f"/bids/{bid}/to-fill/answer", json={"key": "deputy", "answer": "Ana Silva"})
    c.post(f"/bids/{bid}/to-fill/answer", json={"key": "line:forme juridique", "answer": "sarl"})
    read = give(c, of_bid(bid), doc)
    assert [(a["key"], a["current"]) for a in read["answers"]] == [("deputy", "Ana Silva")]


def test_what_is_not_recognized_is_shown(c: TestClient, queue: FakeQueue) -> None:
    bid = analyzed_bid(c, queue)
    doc = word(c, of_bid(bid))
    table = doc.tables[0]
    table.rows[1].cells[0].paragraphs[0].text = "Qui dirige ?"
    table.rows[1].cells[1].text = "Ana Silva"
    read = give(c, of_bid(bid), doc)
    assert read["unknown"] == [{"label": "Qui dirige ?", "answer": "Ana Silva"}]
    assert read["answers"] == []


def test_the_word_of_another_dossier_is_told(c: TestClient, queue: FakeQueue) -> None:
    one = analyzed_bid(c, queue)
    doc = word(c, of_bid(one))
    questions(doc)["Suppléant du responsable"].text = DEPUTY
    two = c.post("/bids", json={"title": "Autre marché"}).json()["id"]
    assert give(c, of_bid(two), doc)["other"] is True
    assert give(c, of_bid(one), doc)["other"] is False


def test_only_a_word_is_read(c: TestClient, queue: FakeQueue) -> None:
    path = of_bid(analyzed_bid(c, queue))
    for content in (excel(), b"%PDF-1.4 rien", b""):
        res = c.post(path, files={"file": ("a.docx", content)})
        assert (res.status_code, res.json()["error"]["code"]) == (422, "not_a_word")
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "x")
        z.writestr("word/document.xml", b"0" * (70 * 1024 * 1024))
    res = c.post(path, files={"file": ("a.docx", bomb.getvalue())})
    assert res.status_code in (413, 422)


def test_a_dossier_of_another_company_stays_closed(
    c: TestClient, make_client: Factory, outbox: Outbox, queue: FakeQueue
) -> None:
    path = of_bid(analyzed_bid(c, queue))
    other = signed_in_client(make_client, outbox, 2)
    doc = word(c, path)
    out = io.BytesIO()
    doc.save(out)
    assert other.get(path).status_code == 404
    assert other.post(path, files={"file": ("a.docx", out.getvalue())}).status_code == 404
    body = {"answers": [{"key": "deputy", "answer": "X"}], "lines": [], "keep": False}
    assert other.post(f"{path}/save", json=body).status_code == 404


# ---------- the profile ------------------------------------------------------------------------------

PROFILE = "/profile/word"


def test_the_profile_asks_its_own_holes(c: TestClient) -> None:
    c.post("/profile/equipment", json={"name": "Autolaveuse", "brand": "Nilfisk", "quantity": 2})
    c.post("/profile/equipment", json={"name": "Monobrosse", "brand": "Numatic", "noise_db": 54})
    c.post("/profile/people", json={"role": "deputy", "name": "Bob Martin"})
    doc = word(c, PROFILE)
    asked = questions(doc)
    assert "Délai de reprise d'une prestation mal faite" in asked
    assert "Chiffre d'affaires N-1" in asked and "Suppléant du responsable" not in asked
    machines = [[cell.text for cell in row.cells] for row in lines(doc, "Matériel").rows[1:]]
    assert machines[0] == ["Autolaveuse", "2", "Nilfisk", "", ""]  # the noise is missing
    assert "Monobrosse" not in {row[0] for row in machines}  # nothing to ask
    people = [[cell.text for cell in row.cells][:2] for row in lines(doc, "Rôle").rows[1:]]
    assert ["Suppléant", "Bob Martin"] in people
    assert ["Responsable de chantier", ""] in people


def test_a_line_is_completed_not_doubled(c: TestClient) -> None:
    c.post("/profile/equipment", json={"name": "Autolaveuse", "brand": "Nilfisk", "quantity": 2})
    c.post("/profile/people", json={"role": "deputy", "name": "Bob Martin"})
    doc = word(c, PROFILE)
    write(doc, "Matériel", 1, Bruit="66", Modèle="SC351")
    who = [row.cells[1].text for row in lines(doc, "Rôle").rows]
    write(doc, "Rôle", who.index("Bob Martin"), Poste="Chef d'équipe", accord="oui")
    write(doc, "Produit", 1, Produit="Sani Plus", Marque="Hydrachim")
    read = give(c, PROFILE, doc)
    found = {x["name"]: x for x in read["lines"]}
    assert set(found) == {"Autolaveuse", "Bob Martin", "Sani Plus"}  # an untouched role is no line
    assert found["Autolaveuse"]["changes"] == [
        {"label": "Modèle", "before": None, "after": "SC351"},
        {"label": "Bruit (dB)", "before": None, "after": "66"},
    ]
    done = save(c, PROFILE, read)
    assert (done["lines"], done["failed"]) == (3, [])
    [machine] = c.get("/profile/equipment").json()
    assert (machine["quantity"], machine["model"], machine["noise_db"]) == (2, "SC351", 66)
    [person] = c.get("/profile/people").json()
    assert (person["job_title"], person["agreed"], person["role"]) == (
        "Chef d'équipe",
        True,
        "deputy",
    )


def test_a_value_changed_in_the_word_is_shown_with_the_former(c: TestClient) -> None:
    c.post("/profile/products", json={"name": "Sani Plus", "brand": "Hydra"})
    doc = word(c, PROFILE)
    write(doc, "Produit", 1, Marque="Hydrachim")
    [line] = give(c, PROFILE, doc)["lines"]
    assert line["changes"] == [{"label": "Marque", "before": "Hydra", "after": "Hydrachim"}]


def test_another_machine_of_the_same_name_is_a_new_line(c: TestClient) -> None:
    c.post("/profile/equipment", json={"name": "Autolaveuse", "brand": "Nilfisk", "noise_db": 66})
    doc = word(c, PROFILE)
    # nothing misses for the first one: it is not in the Word, and the other is not mixed with it
    assert all(t.rows[0].cells[0].text != "Matériel" for t in doc.tables)
    c.post("/profile/equipment", json={"name": "Aspirateur"})
    doc = word(c, PROFILE)
    write(doc, "Matériel", 2, Matériel="Autolaveuse", Marque="Kärcher")
    [line] = give(c, PROFILE, doc)["lines"]
    assert (line["name"], line["into"]) == ("Autolaveuse", None)


def test_a_machine_of_the_stock_is_completed_there(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    article = c.post(
        "/crm/products", json={"name": "Autolaveuse", "unit": "u", "kind": "equipment"}
    ).json()
    c.post("/profile/crm-proposals/accept", json={"sources": [f"product:{article['id']}"]})
    doc = word(c, PROFILE)
    write(doc, "Matériel", 1, Quantité="3", Marque="Nilfisk")
    read = give(c, PROFILE, doc)
    assert read["lines"][0]["in_stock"] is True
    assert [x["label"] for x in read["lines"][0]["changes"]] == ["Marque"]  # the stock counts
    assert save(c, PROFILE, read)["failed"] == []
    assert [p["brand"] for p in c.get("/crm/products").json()] == ["Nilfisk"]
    assert c.get("/profile/equipment").json()[0]["brand"] == "Nilfisk"


def test_the_answers_of_the_profile_are_filed(c: TestClient) -> None:
    doc = word(c, PROFILE)
    asked = questions(doc)
    asked["Délai de reprise d'une prestation mal faite"].text = "24 heures"
    asked["Forme juridique"].text = "SARL"
    asked["Chiffre d'affaires N-1"].text = "850 000 €"
    asked["Chiffre d'affaires N-2"].text = "beaucoup"
    done = save(c, PROFILE, give(c, PROFILE, doc))
    assert done["answers"] == 3
    assert [f["label"] for f in done["failed"]] == ["Chiffre d'affaires N-2"]
    assert c.get("/profile/company").json()["legal_form"] == "SARL"
    assert c.get("/profile").json()["revenue_y1_cents"] == 85_000_000
    assert "Forme juridique" not in questions(word(c, PROFILE))


def test_a_mistake_in_a_line_says_where(c: TestClient) -> None:
    doc = word(c, PROFILE)
    write(doc, "Matériel", 1, Matériel="Autolaveuse", Quantité="deux")
    write(doc, "Client", 2, Client="Ville de Bron")
    read = give(c, PROFILE, doc)
    assert read["lines"] == []
    assert [e["where"] for e in read["errors"]] == ["Machines, ligne 1", "Références, ligne 2"]
    assert "quantité illisible" in read["errors"][0]["error"]


def test_without_the_prices_no_amount_goes_through(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    admin = crm_company(make_client, outbox, db)
    colleague = colleague_of(admin, make_client, outbox, sees_prices=False)
    assert "Chiffre d'affaires N-1" not in questions(word(colleague, PROFILE))
    assert not any("Montant" in h for h in heads(word(colleague, PROFILE), "Client"))
    doc = word(admin, PROFILE)  # filled by someone who sees them, given by someone who does not
    questions(doc)["Chiffre d'affaires N-1"].text = "850 000 €"
    write(doc, "Client", 1, Client="Ville de Bron", Type="public", Objet="Écoles", Montant="90000")
    read = give(colleague, PROFILE, doc)
    assert read["answers"] == [] and "850" not in str(read) and "90000" not in str(read)
    assert "amount_cents" not in read["lines"][0]["line"]
    body = {
        "answers": [{"key": "line:chiffre d affaires n 1", "answer": "850 000 €"}],
        "lines": [],
        "keep": False,
    }
    assert colleague.post(f"{PROFILE}/save", json=body).json()["answers"] == 0
    assert admin.get("/profile").json()["revenue_y1_cents"] is None


def test_every_table_reads_back_what_it_shows() -> None:
    """The headers of the Word are those the reader knows: none is lost on the way back."""
    for table in svc.TABLES.values():
        known = table.sheet.header_keys()
        for field in table.columns:
            assert known[svc.norm(svc.header_of(table, field))] == field
