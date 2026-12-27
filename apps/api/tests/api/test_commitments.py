"""The buyer's « acte d'engagement » filled from the dossier (ADR-098)."""

import io
import shutil
import uuid
import zipfile
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Bid, File, OrgBillingSettings
from app.domain.commitment import ADVANCE, ALONE, ALONE_OPTIONS
from app.domain.form_lines import AMOUNT, CAPITAL, LEGAL_FORM
from app.domain.memoir_checks import marker_key
from tests.acts import act_docx, act_pdf, lines_of
from tests.api.helpers import signed_in_client
from tests.api.test_analysis import RC, zipped
from tests.api.test_bids import deposit, new_bid
from tests.api.test_document_answers import answer, put
from tests.api.test_documents import COMPANY, generate
from tests.api.test_exports import FakeConverter, exported
from tests.api.test_memoir import Factory
from tests.api.test_memoir_drafting import WriterModel, model  # noqa: F401
from tests.api.test_missing import drafted_bid
from tests.api.test_price_right import colleague_of
from tests.api.test_pricing import LINES, PriceModel, read, reader  # noqa: F401
from tests.conftest import FakeQueue, MemoryStorage, Outbox
from tests.domain.test_pricing import rillieux_like

ACT = "DCE/AE.docx"


def dossier(c: TestClient, queue: FakeQueue, files: dict[str, bytes], **more: Any) -> str:
    bid = new_bid(c, **more)
    res = deposit(c, bid, ("DCE.zip", zipped({"DCE/RC.pdf": RC, **files})))
    assert res.status_code == 202, res.text
    queue.drain_dce()
    return bid


def acts(c: TestClient, bid: str) -> list[dict[str, Any]]:
    res = c.get(f"/bids/{bid}/commitments")
    assert res.status_code == 200, res.text
    return list(res.json())


def fill(c: TestClient, bid: str, act: dict[str, Any]) -> dict[str, Any]:
    res = c.post(f"/bids/{bid}/commitments/{act['dce_file_id']}")
    assert res.status_code == 201, res.text
    return dict(res.json())


def words(storage: MemoryStorage, db: Session, act: dict[str, Any]) -> list[str]:
    record = db.get_one(File, uuid.UUID(act["latest"]["file_id"]))
    return lines_of(storage.objects[record.storage_key])


def lines(act: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {line["key"]: line for line in act["latest"]["lines"]}


def priced(c: TestClient, queue: FakeQueue, bid: str, cents: int = 10_000) -> str:
    """The price file read and every line priced: 208 + 188 + 2 days."""
    sheet = read(c, queue, bid)
    entries = {f"DQE!B{row}": {"price_cents": cents} for row in (5, 6, 32)}
    assert c.put(f"/price-sheets/{sheet['id']}", json={"entries": entries}).status_code == 200
    return str(sheet["id"])


def test_the_act_of_the_dce_is_filled_with_the_profile(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    storage: MemoryStorage,
    db: Session,
) -> None:
    c = signed_in_client(make_client, outbox)
    c.put("/profile/company", json=COMPANY)
    files = {ACT: act_docx(), "DCE/AE.pdf": RC, "DCE/AE - Annexe 1 sous-traitance.docx": act_docx()}
    bid = dossier(c, queue, files)
    [act] = acts(c, bid)  # its PDF twin and its annexes are not other acts
    assert (act["name"], act["latest"], act["other_lot"]) == ("AE.docx", None, False)
    assert act["file_id"]  # the buyer's own, to open
    assert c.get(f"/bids/{bid}").json()["progress"]["documents_ready"] is False

    act = fill(c, bid, act)
    made = act["latest"]
    assert made["kind"] == "commitment" and made["filename"] == "AE - rempli.docx"
    said = words(storage, db, act)
    assert "engage la société Entreprise 1, sur la base de son offre ;" in said
    assert "Forme juridique | SAS" in said
    assert "Capital social | [À COMPLÉTER : capital social]" in said
    assert "Taux de la TVA : 20 %" in said  # the rate of the company's quotes
    assert lines(act)[marker_key(LEGAL_FORM)]["value"] == "SAS"
    asked = lines(act)[marker_key(CAPITAL)]
    assert asked["value"] is None and asked["profile"] is True and "Kbis" in asked["help"]
    assert any("IBAN" in note for note in act["notes"])
    assert any("signature" in note for note in act["notes"])
    assert act["amount"]["state"] == "no_file" and act["amount"]["act_ht_cents"] is None
    assert acts(c, bid) == [act]
    progress = c.get(f"/bids/{bid}").json()["progress"]
    assert progress["documents_ready"] is True
    assert progress["documents_missing"] == len(made["to_complete"])


def test_an_answer_goes_into_the_act_and_the_other_documents(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    storage: MemoryStorage,
    db: Session,
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = dossier(c, queue, {ACT: act_docx()})
    fill(c, bid, acts(c, bid)[0])
    generate(c, bid, "dc1")
    alone = marker_key(ALONE)
    docs = answer(c, bid, alone, "seul")  # the words of one box only
    assert next(x for x in docs["dc1"]["lines"] if x["key"] == alone)["answered"]
    [act] = acts(c, bid)
    assert "☒ Le candidat, se présentant seul" in words(storage, db, act)

    answer(c, bid, marker_key(LEGAL_FORM), "SARL", keep=True)
    answer(c, bid, marker_key(CAPITAL), "10 000 €", keep=True)
    answer(c, bid, marker_key(ADVANCE), "Renoncer à l'avance")
    [act] = acts(c, bid)
    said = "\n".join(words(storage, db, act))
    assert "Forme juridique | SARL" in said and "Capital social | 10 000 €" in said
    assert "l'avance :\n☒ Oui\n☐ Non" in said
    kept = lines(act)[marker_key(CAPITAL)]
    assert kept["answered"] is False  # one place: « Devis et factures », for every dossier
    assert db.scalars(select(OrgBillingSettings)).one().capital == "10 000 €"

    # a question only this buyer asks
    key = marker_key("Délai d'intervention en cas d'urgence proposé … heures")
    answer(c, bid, key, "4")
    assert "proposé : 4 heures" in "\n".join(words(storage, db, acts(c, bid)[0]))
    assert put(c, bid, {"key": "inconnu", "answer": "x"}).status_code == 404


def test_the_amount_is_the_one_of_the_price_file(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    storage: MemoryStorage,
    db: Session,
    reader: PriceModel,  # noqa: F811
) -> None:
    reader.lines = LINES[:3]
    c = signed_in_client(make_client, outbox)
    bid = dossier(c, queue, {ACT: act_docx(), "DCE/26_AE_Anx1_DQE.xlsx": rillieux_like()})
    act = fill(c, bid, acts(c, bid)[0])
    assert act["amount"]["state"] == "to_price"
    assert "étape Prix" in act["amount"]["note"]
    sheet = priced(c, queue, bid)
    assert acts(c, bid)[0]["amount"]["state"] == "gap"  # the price is ready, not in the act yet
    act = fill(c, bid, act)
    assert act["amount"] == {
        "state": "same",
        "act_ht_cents": 3_980_000,
        "price_ht_cents": 3_980_000,
        "price_file": "26_AE_Anx1_DQE.xlsx",
        "note": None,
        "typed_key": None,
    }
    assert "Montant hors TVA : 39\u00a0800,00 €" in words(storage, db, act)
    assert lines(act)[marker_key(AMOUNT)]["source"] == "26_AE_Anx1_DQE.xlsx"

    # the prices change after: the gap is told, until the act is filled again
    c.put(f"/price-sheets/{sheet}", json={"entries": {"DQE!B32": {"price_cents": 20_000}}})
    late = acts(c, bid)[0]["amount"]
    assert (late["state"], late["act_ht_cents"], late["price_ht_cents"]) == (
        "gap",
        3_980_000,
        4_000_000,
    )
    assert "39\u00a0800,00 €" in late["note"] and "40\u00a0000,00 €" in late["note"]
    assert fill(c, bid, act)["amount"]["state"] == "same"

    # typed by the company: hers, and the gap is told
    assert put(c, bid, {"key": marker_key(AMOUNT), "answer": "trente"}).status_code == 422
    answer(c, bid, marker_key(AMOUNT), "39 000")
    [act] = acts(c, bid)
    assert act["amount"]["state"] == "gap" and act["amount"]["typed_key"] == marker_key(AMOUNT)
    assert "Montant hors TVA : 39\u00a0000,00 €" in words(storage, db, act)


def test_each_lot_has_its_act_and_its_price(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    storage: MemoryStorage,
    db: Session,
    reader: PriceModel,  # noqa: F811
) -> None:
    reader.lines = LINES[:3]
    c = signed_in_client(make_client, outbox)
    files = {
        "DCE/Lot 1/AE lot 1.docx": act_docx(lot="1"),
        "DCE/Lot 15/AE lot 15.docx": act_docx(lot="15"),
        "DCE/Lot 15/DQE lot 15.xlsx": rillieux_like(),
    }
    bid = dossier(c, queue, files, lot_label="Lot 15 : nettoyage")
    listed = acts(c, bid)
    assert [(a["name"], a["lot"], a["other_lot"]) for a in listed] == [
        ("AE lot 15.docx", "15", False),
        ("AE lot 1.docx", "1", True),
    ]
    priced(c, queue, bid)
    assert fill(c, bid, listed[0])["amount"]["state"] == "same"
    other = fill(c, bid, listed[1])
    assert other["amount"]["state"] == "no_file" and other["amount"]["act_ht_cents"] is None


def test_an_account_without_the_prices_never_reads_the_amount(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    reader: PriceModel,  # noqa: F811
) -> None:
    reader.lines = LINES[:3]
    c = signed_in_client(make_client, outbox)
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    bid = dossier(c, queue, {ACT: act_docx(), "DCE/DQE.xlsx": rillieux_like()})
    act = fill(office, bid, acts(office, bid)[0])
    assert act["latest"]["file_id"]  # no amount in it yet: a document like the others
    assert act["amount"] is None
    priced(c, queue, bid)
    mine = fill(c, bid, act)["latest"]
    [hers] = acts(office, bid)
    text = str(hers)
    assert "39\u00a0800" not in text and "3980000" not in text
    assert hers["latest"]["file_id"] is None and hers["latest"]["prices_hidden"] is True
    assert marker_key(AMOUNT) not in lines(hers) and marker_key(LEGAL_FORM) in lines(hers)
    assert "39\u00a0800" not in office.get(f"/generated-documents/{mine['id']}").text
    refused = office.get(f"/files/{mine['file_id']}/view")
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "prices_hidden"
    typed = put(office, bid, {"key": marker_key(AMOUNT), "answer": "1 €"})
    assert typed.status_code == 403
    # an answer of theirs is written, the amount stays in the act
    answer(office, bid, marker_key(LEGAL_FORM), "SARL")
    assert acts(c, bid)[0]["amount"]["state"] == "same"


def test_a_group_keeps_the_act_as_it_is(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    storage: MemoryStorage,
    db: Session,
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = dossier(c, queue, {ACT: act_docx()})
    fill(c, bid, acts(c, bid)[0])
    answer(c, bid, marker_key(ALONE), ALONE_OPTIONS[1])
    [act] = acts(c, bid)
    assert words(storage, db, act) == lines_of(act_docx())
    assert act["latest"]["to_complete"] == [] and "groupement" in act["notes"][0]
    answer(c, bid, marker_key(ALONE), None)  # taken back
    assert "Entreprise 1" in "\n".join(words(storage, db, acts(c, bid)[0]))


def test_the_same_act_in_a_new_dce_keeps_its_document(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    same = act_docx()
    bid = dossier(c, queue, {ACT: same})
    made = fill(c, bid, acts(c, bid)[0])["latest"]
    deposit(c, bid, ("DCE.zip", zipped({"DCE/RC.pdf": RC, ACT: same})))
    queue.drain_dce()
    assert db.get_one(Bid, uuid.UUID(bid)) is not None
    [act] = acts(c, bid)
    assert act["latest"] is not None and act["latest"]["id"] == made["id"]


def test_an_act_that_cannot_be_read_says_what_to_do(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, storage: MemoryStorage, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = dossier(c, queue, {ACT: act_docx()})
    [act] = acts(c, bid)
    record = db.get_one(File, uuid.UUID(act["file_id"]))
    storage.objects[record.storage_key] = b"PK broken"
    res = c.post(f"/bids/{bid}/commitments/{act['dce_file_id']}")
    assert res.status_code == 422 and "à la main" in res.json()["error"]["message"]
    assert c.post(f"/bids/{bid}/commitments/{uuid.uuid4()}").status_code == 404


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice absent")
def test_an_older_word_is_filled_too(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    storage: MemoryStorage,
    db: Session,
) -> None:
    from tests.api.test_office_formats import office

    c = signed_in_client(make_client, outbox)
    bid = dossier(c, queue, {"DCE/ATTRI1.doc": office(act_docx(), "docx", "doc")})
    act = fill(c, bid, acts(c, bid)[0])
    assert act["latest"]["filename"] == "ATTRI1 - rempli.docx"
    assert "engage la société Entreprise 1" in "\n".join(words(storage, db, act))


def test_an_act_in_pdf_is_filled_in_pdf(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    storage: MemoryStorage,
    db: Session,
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = dossier(c, queue, {"DCE/AE.pdf": act_pdf()})
    act = fill(c, bid, acts(c, bid)[0])
    assert act["latest"]["filename"] == "AE - rempli.pdf"
    assert marker_key(CAPITAL) in {k for k, v in lines(act).items() if v["value"] is None}
    record = db.get_one(File, uuid.UUID(act["latest"]["file_id"]))
    assert record.mime == "application/pdf"
    assert storage.objects[record.storage_key].startswith(b"%PDF-")
    assert c.get(f"/files/{act['latest']['file_id']}/view").status_code == 200


def test_another_company_sees_nothing(
    make_client: Factory, outbox: Outbox, queue: FakeQueue
) -> None:
    c, other = signed_in_client(make_client, outbox), signed_in_client(make_client, outbox, 2)
    bid = dossier(c, queue, {ACT: act_docx()})
    [act] = acts(c, bid)
    assert other.get(f"/bids/{bid}/commitments").status_code == 404
    assert other.post(f"/bids/{bid}/commitments/{act['dce_file_id']}").status_code == 404
    mine = new_bid(other)
    assert other.post(f"/bids/{mine}/commitments/{act['dce_file_id']}").status_code == 404


def test_the_complete_folder_holds_the_act(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    model: WriterModel,  # noqa: F811
    storage: MemoryStorage,
    db: Session,
) -> None:
    c = signed_in_client(make_client, outbox)
    bid, memoir = drafted_bid(c, queue)
    deposit(c, bid, ("AE.docx", act_docx()))
    queue.drain_dce()
    assert acts(c, bid)
    done = exported(c, queue, FakeConverter(), memoir["id"], "zip")
    record = db.get_one(File, uuid.UUID(done["file_id"]))
    bundle = zipfile.ZipFile(io.BytesIO(storage.objects[record.storage_key]))
    name = "02 - Pièces administratives/AE - rempli.docx"
    assert "Entreprise 1" in "\n".join(lines_of(bundle.read(name)))
    readme = bundle.read("LISEZ-MOI.txt").decode("utf-8-sig")
    assert "AE - rempli" in readme and "point(s) à compléter" in readme and "IBAN" in readme


def test_a_folder_that_holds_the_amount_is_kept_from_who_does_not_see_the_prices(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    model: WriterModel,  # noqa: F811
    storage: MemoryStorage,
    db: Session,
) -> None:
    c = signed_in_client(make_client, outbox)
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    bid, memoir = drafted_bid(c, queue)
    deposit(c, bid, ("AE.docx", act_docx()))
    queue.drain_dce()
    fill(c, bid, acts(c, bid)[0])
    answer(c, bid, marker_key(AMOUNT), "39 000,50 €")
    done = exported(c, queue, FakeConverter(), memoir["id"], "zip")
    seen = office.get(f"/generated-documents/{done['id']}").json()
    assert seen["file_id"] is None and seen["prices_hidden"] is True
    assert office.get(f"/files/{done['file_id']}/view").status_code == 403

    hers = exported(office, queue, FakeConverter(), memoir["id"], "zip")
    record = db.get_one(File, uuid.UUID(hers["file_id"]))  # hers opens: without the act
    bundle = zipfile.ZipFile(io.BytesIO(storage.objects[record.storage_key]))
    assert not [n for n in bundle.namelist() if "AE" in n]
    assert "contient vos prix" in bundle.read("LISEZ-MOI.txt").decode("utf-8-sig")
