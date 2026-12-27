"""The pieces the RC asks for, each with the state it is in (ADR-098)."""

import io
from typing import Any

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app.ai import llm
from tests.acts import act_docx
from tests.api import test_vault as papers
from tests.api.helpers import signed_in_client
from tests.api.test_analysis import RC, SRC_RC
from tests.api.test_analysis_comments import P1, Reviewer, model  # noqa: F401
from tests.api.test_bids import deposit, new_bid, zipped
from tests.api.test_commitments import acts, fill, priced
from tests.api.test_document_answers import put
from tests.api.test_documents import COMPANY, generate
from tests.api.test_memoir import Factory
from tests.api.test_price_right import colleague_of
from tests.api.test_pricing import LINES, PriceModel
from tests.conftest import FakeQueue, Outbox
from tests.domain.test_pricing import rillieux_like

ASKED = (
    ("Formulaires DC1 et DC2", "candidature"),
    ("Attestation URSSAF", "candidature"),
    ("Acte d'engagement (AE)", "offre"),
    ("Mémoire technique", "offre"),
    ("Attestation de visite signée", "offre"),
    ("Fiches techniques des produits", "offre"),
    ("DC4 en cas de sous-traitance", "offre"),
)


@pytest.fixture
def c(make_client: Factory, outbox: Outbox) -> TestClient:
    c = signed_in_client(make_client, outbox)
    c.put("/profile/company", json=COMPANY)
    return c


def letter() -> bytes:
    doc, out = Document(), io.BytesIO()
    doc.add_paragraph("Le représentant de l'acheteur certifie la visite des lieux.")
    doc.save(out)
    return out.getvalue()


def analysed(
    c: TestClient,
    queue: FakeQueue,
    model: Reviewer,  # noqa: F811
    files: dict[str, bytes],
    asked: tuple[tuple[str, str], ...] = ASKED,
) -> str:
    model.extra = {"required_documents": [{"name": n, "phase": p, "source": P1} for n, p in asked]}
    bid = new_bid(c)
    deposit(c, bid, ("dce.zip", zipped({SRC_RC: RC, **files})))
    queue.drain_dce()
    queue.drain_analyses()
    return bid


def pieces(c: TestClient, bid: str) -> dict[str, dict[str, Any]]:
    res = c.get(f"/bids/{bid}/pieces")
    assert res.status_code == 200, res.text
    return {p["name"]: p for p in res.json()}


def test_each_piece_says_what_is_left_to_do(
    c: TestClient, queue: FakeQueue, model: Reviewer  # noqa: F811
) -> None:
    visit = "DCE/Attestation de visite.docx"
    bid = analysed(c, queue, model, {"DCE/AE.docx": act_docx(amounts=False), visit: letter()})
    found = pieces(c, bid)
    assert [found[name]["state"] for name, _ in ASKED] == [
        "fill",  # DC1, DC2: not made yet
        "join",  # not in the vault
        "fill",
        "fill",
        "join",
        "join",
        "maybe",
    ]
    forms = found["Formulaires DC1 et DC2"]
    assert forms["phase"] == "candidature"
    assert [(p["part"], p["kind"], p["state"]) for p in forms["parts"]] == [
        ("dc1", "dc1", "fill"),
        ("dc2", "dc2", "fill"),
    ]
    [act] = found["Acte d'engagement (AE)"]["parts"]
    assert act["label"] == "AE.docx" and act["dce_file_id"] and act["file_id"]
    [paper] = found["Attestation de visite signée"]["parts"]
    assert paper["file_id"] and "visite" in paper["detail"]
    assert "coffre-fort" in found["Attestation URSSAF"]["parts"][0]["detail"]

    generate(c, bid, "dc1")
    made = fill(c, bid, acts(c, bid)[0])["latest"]
    found = pieces(c, bid)
    [dc1, dc2] = found["Formulaires DC1 et DC2"]["parts"]
    assert dc1["state"] == "complete" and dc1["count"] > 0 and dc1["file_id"]
    assert dc2["state"] == "fill" and found["Formulaires DC1 et DC2"]["state"] == "fill"
    [act] = found["Acte d'engagement (AE)"]["parts"]
    assert act["state"] == "complete" and act["count"] == len(made["to_complete"])
    assert act["file_id"] == made["file_id"]


def test_a_document_with_nothing_left_to_say_is_read_again_and_signed(
    c: TestClient, queue: FakeQueue, model: Reviewer  # noqa: F811
) -> None:
    bid = analysed(c, queue, model, {"DCE/AE.docx": act_docx(amounts=False)})
    generate(c, bid, "dc1")
    fill(c, bid, acts(c, bid)[0])
    lines = [
        line
        for doc in [c.get(f"/bids/{bid}/documents").json()[0], acts(c, bid)[0]]
        for line in doc["latest"]["lines"]
        if line["value"] is None and "signature" not in line["key"]
    ]
    answers = {ln["key"]: ln["options"][0] if ln["options"] else "Sans objet" for ln in lines}
    assert put(c, bid, *({"key": k, "answer": v} for k, v in answers.items())).status_code == 200
    found = pieces(c, bid)
    dc1 = found["Formulaires DC1 et DC2"]["parts"][0]
    assert dc1["state"] == "sign" and dc1["count"] is None  # the date and the place are not asked
    assert "déclaration sur l'honneur" in dc1["detail"]
    [act] = found["Acte d'engagement (AE)"]["parts"]
    assert act["state"] == "sign" and "sign" in act["detail"]


def test_an_attestation_that_ends_too_soon_is_to_check(
    c: TestClient, queue: FakeQueue, model: Reviewer  # noqa: F811
) -> None:
    bid = analysed(c, queue, model, {})
    assert papers.deposit(c, kind="urssaf_vigilance").status_code == 201
    paper = pieces(c, bid)["Attestation URSSAF"]
    assert paper["state"] == "check" and paper["parts"][0]["detail"]
    paper_id = c.get("/vault").json()[0]["id"]
    assert papers.confirm(c, paper_id).status_code == 200
    assert pieces(c, bid)["Attestation URSSAF"]["state"] == "ready"
    late = {"valid_until": papers.day(-1)}
    assert papers.confirm(c, paper_id, **late).status_code == 200
    paper = pieces(c, bid)["Attestation URSSAF"]
    assert paper["state"] == "check" and paper["parts"][0]["detail"]


def test_the_amount_and_the_prices_are_kept_from_who_does_not_see_them(
    make_client: Factory,
    outbox: Outbox,
    c: TestClient,
    queue: FakeQueue,
    model: Reviewer,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = (("Acte d'engagement", "offre"), ("BPU et DQE", "offre"))
    files = {"DCE/AE.docx": act_docx(), "DCE/DQE.xlsx": rillieux_like()}
    bid = analysed(c, queue, model, files, asked)
    before = pieces(c, bid)
    assert before["BPU et DQE"]["state"] == "fill"
    reader = PriceModel()
    reader.lines = LINES[:3]
    monkeypatch.setattr(llm, "_call_provider", reader)
    sheet = priced(c, queue, bid)
    act = fill(c, bid, acts(c, bid)[0])
    assert act["amount"]["state"] == "same"
    assert pieces(c, bid)["BPU et DQE"]["state"] == "ready"
    entries = {f"DQE!B{row}": {"price_cents": 11_000} for row in (5, 6, 32)}
    c.put(f"/price-sheets/{sheet}", json={"entries": entries})
    [mine] = pieces(c, bid)["Acte d'engagement"]["parts"]
    assert mine["state"] == "check" and "fichier de prix" in mine["detail"]

    other = colleague_of(c, make_client, outbox, sees_prices=False)
    [theirs] = pieces(other, bid)["Acte d'engagement"]["parts"]
    assert "€" not in (theirs["detail"] or "") and theirs["state"] != "check"
    assert theirs["file_id"] is None  # it holds the amount
    assert pieces(other, bid)["BPU et DQE"]["state"] == "ready"


def test_a_dossier_without_analysis_asks_nothing_and_another_company_neither(
    make_client: Factory, outbox: Outbox, c: TestClient
) -> None:
    bid = new_bid(c)
    assert c.get(f"/bids/{bid}/pieces").json() == []
    stranger = signed_in_client(make_client, outbox, 2)
    assert stranger.get(f"/bids/{bid}/pieces").status_code == 404
