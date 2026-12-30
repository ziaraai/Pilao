"""The assistant fills the Prix step (ADR-084): hours, prices and rates as the person says them,
the hours proposed from the surfaces, the buyer's file, the quote of a consultation. A price is
the person's or their list's; a paid reading is asked first, and the order goes on after it."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.ai import llm
from app.core.config import get_settings
from tests.api.assistant_helpers import says
from tests.api.crm_helpers import Factory, crm_company
from tests.api.test_analysis import RC, zipped
from tests.api.test_assistant_tools import ALL, offered, talk, use
from tests.api.test_bids import deposit, new_bid
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.api.test_pricing import (
    bid_with_prices,
    credits_left,
    dpgf_line,
    lump_sum_bid,
    prices,
    read,
)
from tests.api.test_surfaces import (
    CADENCES,
    SurfaceModel,
    bid_with_surfaces,
    lines_of,
    read_surfaces,
)
from tests.conftest import FakeQueue, Outbox

RATES = {"hourly_rate_cents": 2500, "night_pct": 25}


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> SurfaceModel:
    fake = SurfaceModel()
    monkeypatch.setattr(get_settings(), "llm_model_extraction", "test/extraction")
    monkeypatch.setattr(llm, "_call_provider", fake)
    return fake


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session, model: SurfaceModel) -> TestClient:
    client = crm_company(make_client, outbox, db, modules=ALL)
    client.put("/profile/rates", json=RATES)
    return client


def ready(c: TestClient, queue: FakeQueue, **kw: Any) -> str:
    bid = bid_with_prices(c, queue, **kw)
    read(c, queue, bid)
    return bid


def sheet(c: TestClient, bid: str) -> dict[str, Any]:
    return dict(prices(c, bid)["files"][0]["sheet"])


def last_told(c: TestClient, conversation: str) -> dict[str, Any]:
    return dict(c.get(f"/assistant/conversations/{conversation}").json()["entries"][-1])


# ---------- hours, prices, rates -----------------------------------------------------------


def test_the_hours_and_the_prices_said(c: TestClient, queue: FakeQueue, db: Session) -> None:
    bid = ready(c, queue)
    conversation = talk(c)
    says(db, conversation, "2 h 30 par jour au gymnase B et 300 euros pour l'annuelle du A")
    lines = [
        {"line": "gymnase B", "hours": 2.5},
        {"line": "gymnase A", "section": "annuelle", "price_euros": 300},
    ]
    out = use(c, "price_tender", conversation, what="écoles", lines=lines)
    assert out["ok"] and out["open"] == f"/dossiers/{bid}?onglet=prix", out
    made = lines_of(c, bid)
    assert made["prestation quo|Gymnase B"]["hours"] == "2.5"
    assert made["prestation quo|Gymnase B"]["price_cents"] == 6_250
    assert made["prestation ann|Gymnase A"]["price_cents"] == 30_000
    told = out["facts"]["fait"]
    assert "Gymnase B : 2,5 h par jour, soit 62,50 €" in told
    assert "Gymnase A (prestation annuelle) : 300,00 €" in told
    # 188 × 62,50 + 2 × 300 + 2 × 31,25 (the night, at the rate of the profile)
    assert out["facts"]["total_ht"] == "12 412,50 €" and "12 412,50 € HT" in told
    assert "1 ligne sans prix" in told
    # an invented price or hours are asked, nothing is written
    wrong = [{"line": "gymnase B", "price_euros": 80}, {"line": "gymnase B", "hours": 7}]
    for line in wrong:
        refused = use(c, "price_tender", conversation, what="écoles", lines=[line])
        assert not refused["ok"] and "par jour" in refused["facts"]["a_demander"], refused
    assert lines_of(c, bid) == made


@pytest.mark.parametrize(
    ("line", "asked"),
    [
        ({"line": "gymnase A", "hours": 2}, "prestation annuelle"),
        ({"line": "piscine", "hours": 2}, "Aucune ligne"),
        ({"line": "gymnase B"}, "combien d'heures par jour"),
        ({"line": "nuit", "hours": 2}, "prix par heure"),
    ],
)
def test_a_doubt_on_a_line_is_asked(
    c: TestClient, queue: FakeQueue, line: dict[str, Any], asked: str
) -> None:
    bid = ready(c, queue)
    good = {"line": "gymnase B", "hours": 3}
    out = use(c, "price_tender", what="écoles", lines=[good, line])
    assert not out["ok"] and asked in str(out["facts"]["a_demander"]), out
    assert all(x["hours"] is None for x in sheet(c, bid)["lines"])


def test_every_line_the_rate_then_a_lower_offer(c: TestClient, queue: FakeQueue) -> None:
    bid = ready(c, queue)
    every = [{"line": "toutes les lignes", "hours": 2}]
    out = use(c, "price_tender", what="écoles", lines=every, rate_euros=30)
    assert out["ok"] and "Taux horaire de ce dossier : 30,00 €" in out["facts"]["fait"], out
    now = sheet(c, bid)
    assert [x["price_cents"] for x in now["lines"]] == [6_000, 6_000, 6_000, 3_750]
    assert now["missing_count"] == 0 and "sans prix" not in out["facts"]["fait"]
    use(c, "price_tender", what="écoles", lines=[{"line": "nuit", "price_euros": 40}])
    out = use(c, "price_tender", what="écoles", raise_percent=-10)
    now = sheet(c, bid)
    assert [x["price_cents"] for x in now["lines"]] == [5_400, 5_400, 5_400, 3_600]
    assert now["rate_cents"] == 2_700 and now["lines"][0]["hours"] == "2"
    assert "baissés de 10 %" in out["facts"]["fait"]
    out = use(c, "price_tender", what="écoles", profile_rate=True)
    assert sheet(c, bid)["rate_cents"] is None and out["ok"]
    cleared = [{"line": "nuit", "clear": True}]
    assert use(c, "price_tender", what="écoles", lines=cleared)["ok"]
    assert sheet(c, bid)["lines"][3]["price_cents"] == 3_125  # the rate of the profile again


def test_the_rate_of_the_company_and_what_is_missing(c: TestClient, queue: FakeQueue) -> None:
    c.put("/profile/rates", json={"hourly_rate_cents": None})
    bid = ready(c, queue)
    lines = [{"line": "gymnase B", "hours": 2}]
    out = use(c, "price_tender", what="écoles", lines=lines)
    assert "taux horaire" in out["facts"]["a_demander"] and "fait" in out["facts"]
    assert sheet(c, bid)["lines"][1]["hours"] == "2"
    out = use(c, "price_tender", rate_euros=28, in_profile=True, night_percent=20)
    assert out["ok"], out
    rates = c.get("/profile/rates").json()
    assert (rates["hourly_rate_cents"], rates["night_pct"]) == (2_800, 20)
    now = sheet(c, bid)["lines"]
    assert (now[1]["price_cents"], now[3]["price_cents"]) == (5_600, 3_360)
    assert "dossier" in use(c, "price_tender", lines=lines)["facts"]["a_demander"].lower()


def test_the_last_change_is_undone(c: TestClient, queue: FakeQueue) -> None:
    bid = ready(c, queue)
    use(c, "price_tender", what="écoles", lines=[{"line": "gymnase B", "hours": 3}])
    first = sheet(c, bid)
    use(c, "price_tender", what="écoles", raise_percent=5)
    assert use(c, "price_tender", what="écoles", undo=True)["ok"]
    assert sheet(c, bid) == first
    changed = {"entries": {"DQE!B6": {"hours": "4"}}}
    c.put(f"/price-sheets/{first['id']}", json=changed)
    out = use(c, "price_tender", what="écoles", undo=True)
    assert not out["ok"] and sheet(c, bid)["lines"][1]["hours"] == "4"


def test_a_rise_given_twice_by_the_model_is_done_once(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    bid = ready(c, queue)
    use(c, "price_tender", what="écoles", lines=[{"line": "gymnase B", "price_euros": 100}])
    conversation = talk(c)
    says(db, conversation, "monte tout de 10 %")
    for _ in range(2):
        assert use(c, "price_tender", conversation, what="écoles", raise_percent=10)["ok"]
    assert sheet(c, bid)["lines"][1]["price_cents"] == 11_000


def test_a_rubrique_is_set_aside_and_taken_back(c: TestClient, queue: FakeQueue) -> None:
    bid = ready(c, queue)
    out = use(c, "price_tender", what="écoles", set_aside="annuelle")
    assert out["ok"] and "prestation annuelle" in out["facts"]["fait"], out
    assert sheet(c, bid)["excluded_sections"] == ["prestation annuelle"]
    aside = [{"line": "gymnase A", "hours": 2}]  # only one Gymnase A is left to price
    assert use(c, "price_tender", what="écoles", lines=aside)["ok"]
    assert use(c, "price_tender", what="écoles", take_back="annuelle")["ok"]
    assert sheet(c, bid)["excluded_sections"] == []


# ---------- a file not read yet, the hours proposed ----------------------------------------


def test_the_reading_is_asked_then_the_order_goes_on(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    bid = bid_with_prices(c, queue)
    before = credits_left(c)
    conversation = talk(c)
    says(db, conversation, "3 heures par jour au gymnase B")
    order = {"what": "écoles", "lines": [{"line": "gymnase B", "hours": 3}]}
    out = use(c, "price_tender", conversation, **order)
    assert not out["ok"] and "1 crédit" in out["facts"]["a_demander"], out
    assert credits_left(c) == before and not queue.pending_price_reads
    says(db, conversation)
    out = use(c, "price_tender", conversation, **order)
    assert out["ok"] and "se lit" in out["facts"]["fait"], out
    assert credits_left(c) == before - 1
    queue.drain_price_reads()
    assert sheet(c, bid)["lines"][1]["hours"] == "3"
    told = last_told(c, conversation)
    assert "Gymnase B : 3 h par jour" in told["text"], told


def test_a_reading_asked_for_starts_at_once_and_its_failure_is_told(
    c: TestClient, queue: FakeQueue, model: SurfaceModel
) -> None:
    bid = bid_with_prices(c, queue)
    conversation = talk(c)
    out = use(c, "price_tender", conversation, what="écoles", step="read")
    assert out["ok"] and "1 crédit" in out["facts"]["credits"], out
    again = use(c, "price_tender", conversation, what="écoles", step="read")
    assert again["ok"] and len(queue.pending_price_reads) == 1  # on its way: not paid twice
    queue.drain_price_reads()
    told = last_told(c, conversation)["text"]
    assert "4 lignes" in told and "3 lignes sans prix" in told
    model.error = llm.LlmInvalidOutput("no")
    out = use(c, "price_tender", conversation, what="écoles", step="read")
    assert not out["ok"] and "déjà lu" in out["facts"]["a_demander"]  # never paid by surprise
    assert sheet(c, bid)["status"] == "ready"


def test_the_hours_proposed_from_the_surfaces(c: TestClient, queue: FakeQueue, db: Session) -> None:
    bid = bid_with_surfaces(c, queue)
    conversation = talk(c)
    out = use(c, "price_tender", conversation, what="écoles", proposed_hours=True)
    assert "surfaces" in out["facts"]["a_demander"] and "1 crédit" in out["facts"]["a_demander"]
    says(db, conversation)
    assert use(c, "price_tender", conversation, what="écoles", proposed_hours=True)["ok"]
    queue.drain_surface_reads()
    told = last_told(c, conversation)["text"]
    assert "Sanitaires" in told and "m² par heure" in told, told  # its cadences are asked
    cadences = [{"kind": x["name"], "m2_per_hour": x["m2_per_hour"]} for x in CADENCES]
    out = use(c, "price_tender", what="écoles", proposed_hours=True, cadences=cadences)
    assert out["ok"], out
    made = lines_of(c, bid)
    assert made["prestation quo|Gymnase A"]["hours"] == "2.5"
    assert "2 lignes" in out["facts"]["fait"]
    assert [x["name"] for x in c.get("/profile/cadences").json()] == [x["name"] for x in CADENCES]
    out = use(c, "price_tender", what="écoles", proposed_hours=True)
    assert not out["ok"] and "Aucune ligne vide" in out["facts"]["probleme"]


def test_the_hours_proposed_for_one_line(c: TestClient, queue: FakeQueue) -> None:
    c.put("/profile/cadences", json={"cadences": CADENCES})
    bid = bid_with_surfaces(c, queue)
    read_surfaces(c, queue, bid)
    one = [{"line": "gymnase B", "proposed": True}]
    out = use(c, "price_tender", what="écoles", lines=one)
    assert out["ok"] and "0,75 h par jour" in out["facts"]["fait"], out
    made = lines_of(c, bid)
    assert made["prestation quo|Gymnase A"]["hours"] is None
    one = [{"line": "gymnase A", "section": "annuelle", "proposed": True}]
    out = use(c, "price_tender", what="écoles", lines=one)
    assert not out["ok"] and "aucune heure proposée" in str(out["facts"]).lower()


# ---------- the file, the quote ------------------------------------------------------------


def test_the_buyer_file_is_filled_and_opened(c: TestClient, queue: FakeQueue) -> None:
    ready(c, queue)
    lines = [{"line": "gymnase B", "hours": 3}]
    out = use(c, "price_tender", what="écoles", lines=lines, step="file")
    assert out["ok"] and out["open"].startswith("/fichier/"), out
    assert "2 lignes sans prix" in out["facts"]["fait"]


def test_the_quote_of_a_consultation(c: TestClient, queue: FakeQueue) -> None:
    bid = ready(c, queue, kind="consultation")
    out = use(c, "price_tender", what="écoles", step="quote")
    assert not out["ok"] and "prix à saisir" in out["facts"]["probleme"], out
    every = [{"line": "toutes", "hours": 2}]
    out = use(c, "price_tender", what="écoles", lines=every, step="quote")
    assert out["ok"] and "D-2026-0001" in out["facts"]["fait"], out
    assert out["open"] == f"/dossiers/{bid}?onglet=devis"
    queue.drain_quotes(FakeConverter())
    made = c.get(f"/bids/{bid}/quote").json()["quote"]
    assert made["status"] == "ready" and made["total_ht_cents"] == 1_990_000 + 6_250


def test_a_consultation_without_any_price_file(c: TestClient, queue: FakeQueue) -> None:
    c.put(
        "/profile/services",
        json={"services": [{"name": "Remise en état", "unit": "forfait", "price_cents": 95_000}]},
    )
    bid = new_bid(c, kind="consultation", title="Fin de chantier")
    assert deposit(c, bid, ("DCE.zip", zipped({"RC.pdf": RC}))).status_code == 202
    queue.drain_dce()
    out = use(c, "price_tender", what="Fin de chantier", step="quote")
    assert not out["ok"], out
    added = [{"service": "remise en état"}]
    out = use(c, "price_tender", what="Fin de chantier", step="quote", quote_lines=added)
    assert out["ok"] and "950,00 €" in out["facts"]["fait"], out
    assert [x["label"] for x in c.get(f"/bids/{bid}/quote").json()["quote"]["added_lines"]] == [
        "Remise en état"
    ]


def test_a_tender_has_no_quote_and_a_dce_without_prices_says_so(
    c: TestClient, queue: FakeQueue
) -> None:
    ready(c, queue)
    assert not use(c, "price_tender", what="écoles", step="quote")["ok"]
    empty = new_bid(c, title="Piscine")
    assert empty
    out = use(c, "price_tender", what="Piscine", lines=[{"line": "bassin", "hours": 2}])
    assert not out["ok"] and "fichier de prix" in out["facts"]["probleme"]


def test_an_account_without_the_prices(
    c: TestClient, queue: FakeQueue, make_client: Factory, outbox: Outbox
) -> None:
    bid = ready(c, queue)
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    assert "price_tender" in offered(c) and "price_tender" not in offered(office)
    order = {"what": "écoles", "lines": [{"line": "gymnase B", "hours": 3}]}
    assert not use(office, "price_tender", **order)["ok"]
    assert sheet(c, bid)["lines"][1]["hours"] is None


def test_an_empty_quantity_is_asked_then_typed(
    c: TestClient, queue: FakeQueue, db: Session, model: SurfaceModel
) -> None:
    """ADR-107: the buyer left the m² empty; the price alone makes no total."""
    bid = lump_sum_bid(c, queue, ("Vitres", "m²", None))
    model.lines = [dpgf_line(2, "Vitres", "m²")]
    read(c, queue, bid)
    conversation = talk(c)
    says(db, conversation, "mets 3 euros le m² pour les vitres")
    line = {"line": "vitres", "price_euros": 3}
    out = use(c, "price_tender", conversation, what="écoles", lines=[line])
    assert out["ok"] and "1 ligne sans quantité : Vitres" in out["facts"]["fait"], out
    assert out["facts"]["a_demander"] == "Vitres : quelle quantité, en m² ?"
    says(db, conversation, "il y a 120 m²")
    out = use(
        c, "price_tender", conversation, what="écoles", lines=[{"line": "vitres", "quantity": 120}]
    )
    assert out["ok"] and out["facts"]["total_ht"] == "360,00 €", out
    now = sheet(c, bid)
    assert now["lines"][0]["price_cents"] == 300 and now["missing_count"] == 0
    # a quantity nobody said is asked, never written
    refused = use(
        c, "price_tender", conversation, what="écoles", lines=[{"line": "vitres", "quantity": 77}]
    )
    assert not refused["ok"] and sheet(c, bid)["total_cents"] == 36_000


def test_the_buyers_quantity_is_not_the_companys_to_change(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    ready(c, queue)
    conversation = talk(c)
    says(db, conversation, "mets 12 jours au gymnase B")
    out = use(
        c,
        "price_tender",
        conversation,
        what="écoles",
        lines=[{"line": "gymnase B", "quantity": 12}],
    )
    assert not out["ok"] and "donnée par l'acheteur" in str(out["facts"]), out
