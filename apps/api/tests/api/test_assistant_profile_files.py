"""The photo of a machine, a safety sheet, a CV or a filled Word given to the assistant (ADR-101):
read, told, and written only after the person's « oui »."""

import io
import uuid
from typing import Any

import pytest
from docx.document import Document as Doc
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AssistantFile, File, ProfileRead
from tests.api.assistant_helpers import says
from tests.api.crm_helpers import Factory, crm_company
from tests.api.test_ask_form import DEPUTY, of_bid, questions, word, write
from tests.api.test_assistant_joined import give, ref, say, told
from tests.api.test_assistant_quote_files import Models, models  # noqa: F401
from tests.api.test_assistant_tools import ALL, talk, use
from tests.api.test_memoir import analyzed_bid
from tests.api.test_memoir_drafting import model  # noqa: F401
from tests.api.test_price_right import colleague_of
from tests.api.test_profile_reads import CV, MACHINE, PERSON, PRODUCT, SHEET, photo
from tests.api.test_profile_reads import word as doc_of
from tests.api.test_to_fill import rows, writer  # noqa: F401
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


def place(**args: Any) -> dict[str, Any]:
    return {"tool": "place_files", "args": args, "last": True}


def machines(c: TestClient) -> list[dict[str, Any]]:
    return list(c.get("/profile/equipment").json())


# ---------- a photo, a sheet, a CV ------------------------------------------------------------------


def test_the_photo_of_a_machine_becomes_a_line(
    c: TestClient, models: Models, queue: FakeQueue, db: Session  # noqa: F811
) -> None:
    models.reads = MACHINE
    models.steps.append(place(place="profile", line="equipment"))
    first = say(c, "ajoute cette machine", None, give(c, ("plaque.jpg", photo())))
    assert "plaque.jpg" in first["text"] and first["pending"]
    queue.drain_profile_reads()
    asked = told(c, first["conversation_id"])["text"]
    assert "Autolaveuse Nilfisk SC351" in asked and "66 dB(A)" in asked and asked.endswith("?")
    assert "photo" in asked  # to check against the plate
    assert machines(c) == []
    models.steps.append({"answer": "C'est ajouté."})
    say(c, "oui", first["conversation_id"])
    [line] = machines(c)
    assert (line["brand"], line["model"], line["noise_db"]) == ("Nilfisk", "SC351", 66)
    assert db.scalars(select(ProfileRead)).all() == []
    assert db.scalars(select(File)).all() == []  # the photo was only there to be read


def test_a_safety_sheet_is_recognized_and_stays_with_its_product(
    c: TestClient, models: Models, queue: FakeQueue, db: Session  # noqa: F811
) -> None:
    models.reads = PRODUCT
    models.steps.append({"answer": "Bien reçu."})
    file_id = give(c, ("sani.docx", doc_of(SHEET)))
    first = say(c, "Voici un fichier.", None, file_id)
    assert "Je lis" in first["text"]
    queue.drain_profile_reads()
    assert "Sani Plus" in told(c, first["conversation_id"])["text"]
    models.steps.append({"answer": "C'est fait."})
    say(c, "oui", first["conversation_id"])
    [line] = c.get("/profile/products").json()
    given = db.get_one(AssistantFile, uuid.UUID(file_id))
    db.refresh(given)
    assert line["sheet_file_id"] == str(given.file_id) and given.went_to == "profile"
    # given again, it says so
    again = use(c, "place_files", first["conversation_id"], files=[ref(file_id)])
    assert again["ok"] and "déjà" in again["facts"]["fait"]


def test_a_machine_already_there_is_completed(
    c: TestClient, models: Models, queue: FakeQueue  # noqa: F811
) -> None:
    c.post("/profile/equipment", json={"name": "Autolaveuse", "brand": "Nilfisk", "quantity": 2})
    models.reads = MACHINE
    models.steps.append(place(place="profile", line="equipment"))
    first = say(c, "voici la plaque", None, give(c, ("plaque.jpg", photo())))
    queue.drain_profile_reads()
    asked = told(c, first["conversation_id"])["text"]
    assert "déjà" in asked and "SC351" in asked and "66 dB(A)" in asked
    models.steps.append({"answer": "C'est complété."})
    say(c, "oui", first["conversation_id"])
    [line] = machines(c)
    assert (line["quantity"], line["model"], line["noise_db"]) == (2, "SC351", 66)


def test_a_person_needs_a_role_and_is_never_said_to_agree(
    c: TestClient, models: Models, queue: FakeQueue  # noqa: F811
) -> None:
    models.reads = PERSON
    file_id = give(c, ("CV Ana Silva.docx", doc_of(CV)))
    models.steps.append(place())
    first = say(c, "Voici un CV.", None, file_id)
    queue.drain_profile_reads()
    talk_id = first["conversation_id"]
    asked = told(c, talk_id)["text"]
    assert "Ana Silva" in asked and "suppléant" in asked and asked.endswith("?")
    args = {"file": ref(file_id), "role": "site_manager"}
    models.steps.append({"tool": "line_from_file", "args": args, "last": True})
    question = say(c, "c'est la responsable de chantier", talk_id)["text"]
    assert question.endswith("?") and c.get("/profile/people").json() == []
    models.steps.append({"answer": "C'est ajouté."})
    say(c, "oui", talk_id)
    [person] = c.get("/profile/people").json()
    assert (person["role"], person["agreed"]) == ("site_manager", False)
    assert person["cv_file_id"] is not None and "1985" not in str(person)


def test_a_correction_said_before_the_yes(
    c: TestClient, models: Models, queue: FakeQueue  # noqa: F811
) -> None:
    models.reads = MACHINE
    file_id = give(c, ("plaque.jpg", photo()))
    models.steps.append(place(place="profile", line="equipment"))
    talk_id = say(c, "ajoute cette machine", None, file_id)["conversation_id"]
    queue.drain_profile_reads()
    args = {"file": ref(file_id), "noise_db": 68, "count": 2}
    models.steps.append({"tool": "line_from_file", "args": args, "last": True})
    asked = say(c, "non, c'est 68 dB, et on en a deux", talk_id)["text"]
    assert "68 dB(A)" in asked and "2" in asked and machines(c) == []
    models.steps.append({"answer": "C'est ajouté."})
    say(c, "oui", talk_id)
    [line] = machines(c)
    assert (line["noise_db"], line["quantity"], line["model"]) == (68, 2, "SC351")


def test_nobody_knows_what_the_photo_is(c: TestClient, models: Models) -> None:  # noqa: F811
    models.steps.append(place(place="profile"))
    out = say(c, "mets-la dans le profil", None, give(c, ("photo.jpg", photo())))
    assert "machine" in out["text"] and "produit" in out["text"] and out["text"].endswith("?")


def test_a_reading_that_fails_is_told_and_done_again(
    c: TestClient, models: Models, queue: FakeQueue  # noqa: F811
) -> None:
    models.reads, models.down = MACHINE, True
    file_id = give(c, ("plaque.jpg", photo()))
    models.steps.append(place(place="profile", line="equipment"))
    talk_id = say(c, "ajoute cette machine", None, file_id)["conversation_id"]
    queue.drain_profile_reads()
    assert "pas pu lire" in told(c, talk_id)["text"]
    models.down = False
    args = {"file": ref(file_id), "read_again": True}
    models.steps.append({"tool": "line_from_file", "args": args, "last": True})
    assert say(c, "recommence", talk_id)["pending"]
    queue.drain_profile_reads()
    assert "SC351" in told(c, talk_id)["text"]


def test_a_reading_is_thrown_away(
    c: TestClient, models: Models, queue: FakeQueue, db: Session  # noqa: F811
) -> None:
    models.reads = MACHINE
    file_id = give(c, ("plaque.jpg", photo()))
    models.steps.append(place(place="profile", line="equipment"))
    talk_id = say(c, "ajoute cette machine", None, file_id)["conversation_id"]
    queue.drain_profile_reads()
    args = {"file": ref(file_id), "drop": True}
    models.steps.append({"tool": "line_from_file", "args": args, "last": True})
    assert "supprimé" in say(c, "laisse tomber", talk_id)["text"]
    assert db.scalars(select(ProfileRead)).all() == [] and machines(c) == []


# ---------- the Word with yellow boxes ------------------------------------------------------------------


def given_word(c: TestClient, doc: Doc, name: str = "a-remplir.docx") -> str:
    out = io.BytesIO()
    doc.save(out)
    return give(c, (name, out.getvalue()))


@pytest.mark.usefixtures("writer")
def test_the_word_to_give_is_on_the_screen(c: TestClient, queue: FakeQueue) -> None:
    bid = analyzed_bid(c, queue)
    title = c.get("/bids").json()[0]["title"]
    out = use(c, "word_to_fill", what=title)
    assert out["ok"], out
    assert out["open"] == f"/dossiers/{bid}?onglet=remplir&word=1"
    mine = use(c, "word_to_fill", what="le profil")
    assert mine["ok"], mine
    assert mine["open"] == "/profil?word=1"


def test_no_word_when_nothing_is_missing(c: TestClient) -> None:
    c.post("/bids", json={"title": "Sans analyse"})
    out = use(c, "word_to_fill", what="Sans analyse")
    assert out["ok"] and "rien" in out["facts"]["fait"] and "word=1" not in (out["open"] or "")


@pytest.mark.usefixtures("writer")
def test_a_filled_word_is_recognized_and_saved_after_a_yes(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    bid = analyzed_bid(c, queue)
    doc = word(c, of_bid(bid))
    questions(doc)["Suppléant du responsable"].text = DEPUTY
    write(doc, "Matériel", 1, Matériel="Autolaveuse", Marque="Nilfisk")
    write(doc, "Matériel", 2, Matériel="Monobrosse", Quantité="deux")
    file_id = given_word(c, doc, "rempli par Karim.docx")
    conversation = talk(c)
    asked = use(c, "place_files", conversation, files=[ref(file_id)])
    text = asked["facts"]["a_demander"]
    assert "Suppléant du responsable" in text and "Autolaveuse" in text and text.endswith("?")
    assert c.get("/bids").json()[0]["title"] in text
    assert "ligne 2" in text  # what will not be saved is said before the yes
    assert rows(c, bid)["deputy"]["state"] == "todo"
    says(db, conversation)
    done = use(c, "place_files", conversation, files=[ref(file_id)])
    assert done["ok"] and "1 réponse" in done["facts"]["fait"], done
    assert done["open"] == f"/dossiers/{bid}?onglet=remplir"
    assert rows(c, bid)["deputy"]["value"] == DEPUTY
    assert [m["name"] for m in machines(c)] == ["Autolaveuse"]
    assert c.get("/profile/people").json() == []  # this dossier only


@pytest.mark.usefixtures("writer")
def test_the_answers_are_kept_when_told(c: TestClient, queue: FakeQueue, db: Session) -> None:
    bid = analyzed_bid(c, queue)
    doc = word(c, of_bid(bid))
    questions(doc)["Suppléant du responsable"].text = DEPUTY
    conversation, args = talk(c), {"file": ref(given_word(c, doc)), "keep": True}
    asked = use(c, "word_to_fill", conversation, **args)
    assert "prochains dossiers" in asked["facts"]["a_demander"]
    says(db, conversation)
    assert use(c, "word_to_fill", conversation, **args)["ok"]
    assert [p["name"] for p in c.get("/profile/people").json()] == ["Paul Girard"]


def test_the_word_of_the_profile(c: TestClient, db: Session) -> None:
    doc = word(c, "/profile/word")
    questions(doc)["Forme juridique"].text = "SARL"
    conversation, args = talk(c), {"files": [ref(given_word(c, doc))]}
    assert "SARL" in use(c, "place_files", conversation, **args)["facts"]["a_demander"]
    says(db, conversation)
    assert use(c, "place_files", conversation, **args)["ok"]
    assert c.get("/profile/company").json()["legal_form"] == "SARL"
    done = use(c, "place_files", conversation, **args)
    assert done["ok"] and "déjà" in done["facts"]["fait"]


@pytest.mark.usefixtures("writer")
def test_an_empty_word_says_so(c: TestClient, queue: FakeQueue) -> None:
    doc = word(c, of_bid(analyzed_bid(c, queue)))
    out = use(c, "place_files", files=[ref(given_word(c, doc))])
    assert not out["ok"] and "rien de nouveau" in out["facts"]["probleme"]


@pytest.mark.usefixtures("writer")
def test_the_word_of_another_company_reaches_nothing(
    c: TestClient,
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    db: Session,
) -> None:
    bid = analyzed_bid(c, queue)
    doc = word(c, of_bid(bid))
    questions(doc)["Suppléant du responsable"].text = DEPUTY
    other = crm_company(make_client, outbox, db, 2, modules=ALL)
    out = use(other, "place_files", files=[ref(given_word(other, doc))])
    assert not out["ok"] and "dossier" in out["facts"]["a_demander"]
    assert rows(c, bid)["deputy"]["state"] == "todo"


def test_no_amount_for_an_account_without_the_prices(
    c: TestClient, make_client: Factory, outbox: Outbox
) -> None:
    doc = word(c, "/profile/word")
    questions(doc)["Chiffre d'affaires N-1"].text = "850 000 €"
    questions(doc)["Forme juridique"].text = "SARL"
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    out = use(office, "place_files", files=[ref(given_word(office, doc))])
    assert "SARL" in out["facts"]["a_demander"] and "850" not in str(out)
