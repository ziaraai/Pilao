"""A market of several lots: Pilao asks which one before it gives its opinion (ADR-107)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.ai import llm
from app.core.config import get_settings
from app.db.models import Bid
from tests.api.crm_helpers import crm_company
from tests.api.helpers import signed_in_client
from tests.api.test_analysis import SRC_RC, FakeModel, full_answer
from tests.api.test_assistant_tools import ALL, use
from tests.api.test_documents import generate, text_of
from tests.api.test_memoir import Factory, analyzed_bid
from tests.conftest import FakeQueue, MemoryStorage, Outbox

P1 = {"file": SRC_RC, "page": 1}
CLEANING = "Lot 15 : Nettoyage de fin de chantier"


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> FakeModel:
    fake = FakeModel()
    monkeypatch.setattr(get_settings(), "llm_model_extraction", "test/extraction")
    fake.extra = {
        "key_info": full_answer()["key_info"]
        | {
            "title": {"value": "Construction d'une école", "source": P1},
            "estimated_amount_eur_ht": {"value": 4_000_000, "source": P1},
            "lots": [
                {"number": "1", "title": "Gros œuvre", "source": P1},
                {"number": "2", "title": "Désamiantage", "source": P1},
                {
                    "number": "15",
                    "title": "Nettoyage de fin de chantier",
                    "estimated_amount_eur_ht": 25_000,
                    "source": P1,
                },
            ],
        },
        "watch_points": [
            {
                "text": "Lot 1 : visite obligatoire sous peine de rejet",
                "title": "Visite",
                "severity": "blocking",
                "source": P1,
            },
            {
                "text": "Lots 1 et 2 : qualification Qualibat exigée",
                "title": "Qualification",
                "severity": "blocking",
                "source": P1,
            },
        ],
    }
    monkeypatch.setattr(llm, "_call_provider", fake)
    return fake


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, model: FakeModel) -> TestClient:
    client = signed_in_client(make_client, outbox)
    looking = {
        "trades": ["nettoyage_locaux"],
        "keywords_exclude": ["désamiantage"],
        "max_amount_cents": 10_000_000,
    }
    assert client.put("/profile", json=looking).status_code == 200
    return client


def analysis(c: TestClient, bid: str) -> dict[str, Any]:
    res = c.get(f"/bids/{bid}/analysis")
    assert res.status_code == 200, res.text
    return dict(res.json())


def answer(c: TestClient, bid: str, label: str | None) -> dict[str, Any]:
    res = c.patch(f"/bids/{bid}", json={"lot_label": label})
    assert res.status_code == 200, res.text
    return analysis(c, bid)


def test_no_opinion_before_the_lot_is_said(c: TestClient, queue: FakeQueue) -> None:
    bid = analyzed_bid(c, queue)
    seen = analysis(c, bid)
    assert seen["go_no_go"] is None
    lots = seen["lots"]
    assert lots["asked"] is True and lots["read_again"] is False
    # the one of the company's trade comes first
    assert [(x["label"], x["fits"], x["chosen"]) for x in lots["choices"]] == [
        (CLEANING, True, False),
        ("Lot 1 : Gros œuvre", False, False),
        ("Lot 2 : Désamiantage", False, False),
    ]


def test_several_lots_with_long_titles_are_kept(
    c: TestClient, queue: FakeQueue, model: FakeModel
) -> None:
    named = [f"Lot {n} : " + "Nettoyage des locaux du groupe scolaire " * 4 for n in range(1, 7)]
    model.extra["key_info"]["lots"] = [
        {"number": str(n), "title": label.split(" : ")[1], "source": P1}
        for n, label in enumerate(named, 1)
    ]
    bid = analyzed_bid(c, queue)
    labels = [x["label"] for x in analysis(c, bid)["lots"]["choices"]]
    seen = answer(c, bid, " ; ".join(labels[:5]))
    assert [x["label"] for x in seen["lots"]["choices"] if x["chosen"]] == labels[:5]


def test_the_opinion_is_on_the_lot_chosen(
    c: TestClient, queue: FakeQueue, storage: MemoryStorage, db: Session
) -> None:
    bid = analyzed_bid(c, queue)
    seen = answer(c, bid, CLEANING)
    opinion = seen["go_no_go"]
    # neither the excluded trade, nor the amount, nor the watch points of the other lots
    assert opinion["verdict"] == "go", opinion
    factors = {f["label"]: f["detail"] for f in opinion["factors"]}
    assert "25 000 € HT" in factors["Montant"] and "Points de vigilance" not in factors
    assert [x["label"] for x in seen["lots"]["choices"] if x["chosen"]] == [CLEANING]
    assert seen["lots"]["asked"] is False
    dc1 = text_of(storage, db, generate(c, bid, "dc1")["file_id"])
    assert f"Lot visé : {CLEANING}" in dc1
    assert f"☐ {CLEANING}" in dc1  # the box stays with the company

    whole = answer(c, bid, "Tous les lots")
    said = {f["label"]: f["status"] for f in whole["go_no_go"]["factors"]}
    assert (said["Montant"], said["Points de vigilance"]) == ("warning", "blocking")
    assert all(x["chosen"] for x in whole["lots"]["choices"])
    assert answer(c, bid, None)["lots"]["asked"] is True


def test_the_dce_is_read_again_for_this_lot_when_asked(
    c: TestClient, queue: FakeQueue, model: FakeModel
) -> None:
    bid = analyzed_bid(c, queue)
    assert answer(c, bid, CLEANING)["lots"]["read_again"] is True  # read for every lot
    model.prompts.clear()
    assert c.post(f"/bids/{bid}/analysis").status_code in (200, 201, 202)
    queue.drain_analyses()
    assert f"L'entreprise répond seulement au lot suivant : {CLEANING}" in model.prompts[0]
    assert analysis(c, bid)["lots"]["read_again"] is False
    assert answer(c, bid, "Lot 1 : Gros œuvre")["lots"]["read_again"] is True


def test_a_lot_said_in_a_comment_is_not_asked_again(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    bid = analyzed_bid(c, queue)
    said = {
        "point": "all",
        "text": "Nous répondons seulement au lot 15 (Nettoyage).",
        "later": True,
    }
    res = c.post(f"/bids/{bid}/analysis/comments", json=said)
    assert res.status_code in (200, 201, 202), res.text
    assert c.get(f"/bids/{bid}").json()["lot_label"] == CLEANING
    assert analysis(c, bid)["go_no_go"]["verdict"] == "go"
    # a dossier commented before this version: read in its comments
    db.query(Bid).update({"lot_label": None})
    db.commit()
    seen = analysis(c, bid)
    assert seen["lots"]["asked"] is False and seen["go_no_go"]["verdict"] == "go"


def test_a_lot_that_is_not_of_this_market_is_asked_again(c: TestClient, queue: FakeQueue) -> None:
    seen = answer(c, analyzed_bid(c, queue), "Lot 7")
    assert seen["go_no_go"] is None and seen["lots"]["asked"] is True


def test_a_market_of_one_lot_asks_nothing(
    c: TestClient, queue: FakeQueue, model: FakeModel
) -> None:
    model.extra["key_info"] = full_answer()["key_info"]
    seen = analysis(c, analyzed_bid(c, queue))
    assert seen["lots"] is None and seen["go_no_go"] is not None


def test_the_assistant_asks_the_lot_then_gives_the_opinion(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue, model: FakeModel
) -> None:
    c = crm_company(make_client, outbox, db, modules=ALL)
    c.put("/profile", json={"trades": ["nettoyage_locaux"]})
    bid = analyzed_bid(c, queue)
    title = c.get(f"/bids/{bid}").json()["title"]
    told = use(c, "read_tender", what=title)["facts"]
    assert "quel lot" in told["avis_go_no_go"] and "/100" not in str(told)
    watch = use(c, "read_tender", what=title, part="watch_points")["facts"]
    assert "quel lot" in watch["avis_go_no_go"] and len(watch["points"]) == 2
    answer(c, bid, CLEANING)
    told = use(c, "read_tender", what=title)["facts"]
    assert told["avis_go_no_go"].startswith("favorable") and told["lot"] == CLEANING
