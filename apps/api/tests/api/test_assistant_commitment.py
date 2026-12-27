"""The assistant fills the buyer's « acte d'engagement » and says where each piece stands
(ADR-098)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.ai import llm
from app.domain.form_lines import AMOUNT
from app.domain.memoir_checks import marker_key
from tests.acts import act_docx
from tests.api.assistant_helpers import says
from tests.api.crm_helpers import crm_company
from tests.api.test_analysis_comments import P1, Reviewer, model  # noqa: F401
from tests.api.test_assistant_tools import ALL, talk, use
from tests.api.test_commitments import acts, dossier, fill, priced
from tests.api.test_documents import COMPANY
from tests.api.test_memoir import Factory
from tests.api.test_price_right import colleague_of
from tests.api.test_pricing import LINES, PriceModel
from tests.api.test_required_pieces import analysed
from tests.conftest import FakeQueue, Outbox
from tests.domain.test_pricing import rillieux_like

HOSPITAL = "hôpital"


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    c = crm_company(make_client, outbox, db, modules=ALL)
    c.put("/profile/company", json=COMPANY)
    return c


def filled(c: TestClient, **more: Any) -> dict[str, Any]:
    return dict(use(c, "work_on_tender", what=HOSPITAL, step="forms", form="commitment", **more))


def test_the_act_is_filled_then_what_it_asks_is_answered(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    bid = dossier(c, queue, {"DCE/AE.docx": act_docx()}, title="Nettoyage de l'hôpital")
    out = filled(c)
    assert out["ok"] and out["open"].startswith("/fichier/"), out
    [made] = out["facts"]["documents"]
    assert made["document"] == "AE - rempli.docx" and made["a_completer"] > 0
    asked = {g["manque"]: g for g in out["facts"]["a_completer"]}
    assert asked["Capital social"]["dans"] == "Acte d'engagement"
    assert any("IBAN" in x for x in out["facts"]["reste_a_l_entreprise"])
    assert "fichier de prix" in out["facts"]["montant"]

    conversation = talk(c)
    says(db, conversation, "le capital c'est 10 000 euros et le montant 48 250,50")
    answers = [
        {"missing": "Capital social", "answer": "10 000 €"},
        {"missing": asked_label(asked, "ontant"), "answer": "48 250,50"},
    ]
    done = use(c, "fill_missing", conversation, what=HOSPITAL, answers=answers)
    assert done["ok"] and done["facts"]["documents_mis_a_jour"] == ["Acte d'engagement"], done
    [act] = acts(c, bid)
    said = {x["key"]: x["value"] for x in act["latest"]["lines"]}
    assert said[marker_key(AMOUNT)].startswith("48")
    # an amount nobody said is asked, never written
    invented = [{"missing": asked_label(asked, "ontant"), "answer": "99 000"}]
    out = use(c, "fill_missing", conversation, what=HOSPITAL, answers=invented)
    assert not out["ok"] and "exactement" in out["facts"]["a_demander"]

    opened = use(c, "open_file", what=HOSPITAL, piece="l'acte d'engagement")
    assert opened["open"] == f"/fichier/{act['latest']['file_id']}"


def asked_label(asked: dict[str, Any], words: str) -> str:
    return next(label for label in asked if words in label)


def test_one_act_a_lot_asks_which(c: TestClient, queue: FakeQueue) -> None:
    files = {f"DCE/AE lot {n}.docx": act_docx(str(n)) for n in (1, 2)}
    dossier(c, queue, files, title="Nettoyage de l'hôpital")
    out = filled(c)
    assert not out["ok"] and out["facts"]["actes"] == ["AE lot 1.docx", "AE lot 2.docx"]
    out = filled(c, lot="lot 2")
    assert out["ok"] and out["facts"]["documents"][0]["document"] == "AE lot 2 - rempli.docx"


def test_without_an_act_in_the_dce_it_says_so(c: TestClient, queue: FakeQueue) -> None:
    dossier(c, queue, {}, title="Nettoyage de l'hôpital")
    out = filled(c)
    assert not out["ok"] and "acte d'engagement" in out["facts"]["a_demander"]


def test_the_state_of_each_piece_is_told(
    c: TestClient,
    queue: FakeQueue,
    model: Reviewer,  # noqa: F811
    make_client: Factory,
    outbox: Outbox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = (("DC1", "candidature"), ("Acte d'engagement", "offre"), ("Échantillons", "offre"))
    files = {"DCE/AE.docx": act_docx(), "DCE/DQE.xlsx": rillieux_like()}
    bid = analysed(c, queue, model, files, asked)
    title = c.get(f"/bids/{bid}").json()["title"]

    def read(who: TestClient) -> dict[str, Any]:
        out = use(who, "read_tender", what=title, part="documents")
        assert out["ok"], out
        return {p["piece"].split(" (")[0]: p for p in out["facts"]["pieces"]}

    told = read(c)
    assert [told[n]["etat"] for n, _ in asked] == [
        "Pilao peut le remplir",
        "Pilao peut le remplir",
        "à joindre par l'entreprise",
    ]
    assert "page 1" in told["DC1"]["piece"]
    reader = PriceModel()
    reader.lines = LINES[:3]
    monkeypatch.setattr(llm, "_call_provider", reader)
    priced(c, queue, bid)
    act = fill(c, bid, acts(c, bid)[0])
    assert "à compléter" in read(c)["Acte d'engagement"]["etat"]

    # an account that does not see the prices: neither the amount nor the file that holds it
    other = colleague_of(c, make_client, outbox, sees_prices=False)
    said = use(other, "read_tender", what=title, part="documents")["facts"]
    assert "39" not in str(said)
    opened = use(other, "open_file", what=title, piece="l'acte d'engagement")
    assert act["latest"]["file_id"] not in str(opened)
    again = use(other, "work_on_tender", what=title, step="forms", form="commitment")
    assert "39" not in str(again["facts"]) and not str(again["open"]).startswith("/fichier/")
