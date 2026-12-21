"""Estimated hours (ADR-062): the surfaces read in the DCE, corrected by the company."""

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import llm
from app.core.config import get_settings
from app.db.models import AiCall, SurfaceRead
from app.services.surfaces import MAX_CHARS
from tests.api.helpers import signed_in_client
from tests.api.test_analysis import RC, zipped
from tests.api.test_bids import deposit, new_bid
from tests.api.test_dce_add import send
from tests.api.test_pricing import LINES, PriceModel, credits_left, prices, read
from tests.conftest import FakeQueue, Outbox
from tests.documents_helpers import make_pdf
from tests.domain.test_pricing import rillieux_like

Factory = Callable[[], TestClient]

CCTP = make_pdf(
    [
        ["CAHIER DES CLAUSES TECHNIQUES", "Article 1 : objet du marche"],
        ["Gymnase A", "Salle de sport 900 m2", "Vestiaires et sanitaires 80 m2"],
        ["Gymnase B", "Salle de sport 450", "Local technique"],  # the table goes on
        ["Article 4 : nettoyage 5 fois par semaine"],
        ["Article 9 : penalites"],
    ]
)
ZONES: list[dict[str, Any]] = [
    {"site": "Gymnase A", "room": "Salle de sport", "kind": "Salles de sport", "surface": "900",
     "frequency": "5 fois par semaine", "times": 5, "per": "week", "line": "L1",
     "file": "DCE/CCTP.pdf", "page": 2},
    {"site": "Gymnase A", "room": "Vestiaires et sanitaires", "kind": "Sanitaires",
     "surface": "80 m2", "frequency": "5 fois par semaine", "times": 5, "per": "week",
     "line": "L1", "file": "DCE/CCTP.pdf", "page": 2},
    {"site": "Gymnase B", "room": "Salle de sport", "kind": "Salles de sport", "surface": "450",
     "frequency": "5 fois par semaine", "times": 5, "per": "week", "line": "L2",
     "file": "DCE/CCTP.pdf", "page": 3},
    {"site": "Gymnase B", "room": "Salle de sport", "kind": "Salles de sport", "surface": "4500",
     "line": "L2", "file": "DCE/CCTP.pdf", "page": 3},
]  # fmt: skip


class SurfaceModel(PriceModel):
    """The price file's reading, then the surfaces' one."""

    def __init__(self) -> None:
        super().__init__()
        self.zones: Any = ZONES
        self.surface_error: Exception | None = None
        self.surface_prompts: list[str] = []

    def __call__(
        self, model: str, messages: list[dict[str, Any]], max_tokens: int | None = None
    ) -> tuple[str, int, int, float]:
        prompt = messages[1]["content"]
        if "<lignes>" not in prompt:
            return super().__call__(model, messages, max_tokens)
        if self.surface_error is not None:
            raise self.surface_error
        self.surface_prompts.append(prompt)
        return json.dumps({"zones": self.zones}), 5000, 900, 0.004


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> SurfaceModel:
    fake = SurfaceModel()
    monkeypatch.setattr(get_settings(), "llm_model_extraction", "test/extraction")
    monkeypatch.setattr(llm, "_call_provider", fake)
    return fake


def bid_with_surfaces(
    c: TestClient, queue: FakeQueue, *, cctp: bytes = CCTP, sheet: bool = True
) -> str:
    files = {"DCE/RC.pdf": RC, "DCE/CCTP.pdf": cctp, "DCE/DQE.xlsx": rillieux_like()}
    bid = new_bid(c)
    assert deposit(c, bid, ("DCE.zip", zipped(files))).status_code == 202
    queue.drain_dce()
    if sheet:
        read(c, queue, bid)
    return bid


def read_surfaces(c: TestClient, queue: FakeQueue, bid: str) -> None:
    res = c.post(f"/bids/{bid}/surfaces/read")
    assert res.status_code == 202, res.text
    queue.drain_surface_reads()


def offered_lines(prompt: str) -> str:
    return prompt.split("<lignes>")[1].split("</lignes>")[0]


def row_of(db: Session, bid: str) -> SurfaceRead:
    db.expire_all()
    row = db.scalar(select(SurfaceRead).where(SurfaceRead.bid_id == uuid.UUID(bid)))
    assert row is not None
    return row


# ---------- the reading (paid) ---------------------------------------------------------------


def test_a_reading_takes_one_credit_and_keeps_each_source(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    c.put("/profile/cadences", json={"cadences": [{"name": "Salles de sport", "m2_per_hour": 600}]})
    bid = bid_with_surfaces(c, queue)
    before = credits_left(c)
    read_surfaces(c, queue, bid)
    assert credits_left(c) == before - 1
    row = row_of(db, bid)
    assert (row.status, row.error) == ("ready", None) and len(row.read_files) == 2
    assert [(z["room"], z["area"], z["passes"], z["page"]) for z in row.rows] == [
        ("Salle de sport", "900", "260", 2),
        ("Vestiaires et sanitaires", "80", "260", 2),
        ("Salle de sport", "450", "260", 3),
    ]
    assert row.rows[0]["file"] == "DCE/CCTP.pdf"
    assert row.rows[0]["line"] == "prestation quotidienne|gymnase a"
    assert len(row.warnings) == 1 and "1 zone proposée" in row.warnings[0]
    call = db.scalars(select(AiCall).where(AiCall.task == "surface_read")).one()
    assert call.bid_id == uuid.UUID(bid) and call.prompt_version == "0.1.0"
    prompt = model.surface_prompts[0]
    assert "<cadences>\n- Salles de sport\n</cadences>" in prompt
    assert "L1 · prestation quotidienne · Gymnase A · jour" in prompt
    assert "Nuit (21h-6h)" not in offered_lines(prompt)  # a price per hour needs no surface


def test_only_the_useful_pages_are_sent(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = bid_with_surfaces(c, queue)
    read_surfaces(c, queue, bid)
    prompt = model.surface_prompts[0]
    for page in (2, 3, 4):  # a surface, the page after it, a frequency
        assert f"[DCE/CCTP.pdf p.{page}]" in prompt
    assert "CCTP.pdf p.1]" not in prompt and "CCTP.pdf p.5]" not in prompt
    assert "RC.pdf" not in prompt


def test_a_long_dce_says_what_was_left_out(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel, db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    assert MAX_CHARS == 120_000
    monkeypatch.setattr("app.services.surfaces.MAX_CHARS", 160)
    c = signed_in_client(make_client, outbox)
    bid = bid_with_surfaces(c, queue)
    read_surfaces(c, queue, bid)
    prompt = model.surface_prompts[0]
    assert "[DCE/CCTP.pdf p.2]" in prompt and "p.4]" not in prompt  # the surfaces first
    assert any("DCE très long" in w for w in row_of(db, bid).warnings)


def test_a_small_dce_in_one_document(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel, db: Session
) -> None:
    """« RC valant CCAP et CCTP »: no other document has a surface, so this one is read."""
    c = signed_in_client(make_client, outbox)
    bid = new_bid(c)
    files = {"RC valant CCTP.pdf": CCTP, "DQE.xlsx": rillieux_like()}
    assert deposit(c, bid, ("DCE.zip", zipped(files))).status_code == 202
    queue.drain_dce()
    read(c, queue, bid)
    model.zones = [{**z, "file": "RC valant CCTP.pdf"} for z in ZONES[:2]]
    read_surfaces(c, queue, bid)
    assert "[RC valant CCTP.pdf p.2]" in model.surface_prompts[0]
    row = row_of(db, bid)
    assert row.status == "ready" and len(row.rows) == 2
    assert prices(c, bid)["surfaces"]["outdated"] is False


def test_refusals_cost_nothing(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel
) -> None:
    c = signed_in_client(make_client, outbox)
    unread = bid_with_surfaces(c, queue, sheet=False)
    res = c.post(f"/bids/{unread}/surfaces/read")
    assert (res.status_code, res.json()["error"]["code"]) == (409, "prices_first")
    bare = bid_with_surfaces(c, queue, cctp=make_pdf([["Nettoyage 5 fois par semaine"]]))
    before = credits_left(c)
    res = c.post(f"/bids/{bare}/surfaces/read")
    assert (res.status_code, res.json()["error"]["code"]) == (422, "no_surface")
    assert credits_left(c) == before and queue.pending_surface_reads == []
    other = signed_in_client(make_client, outbox, 2)
    assert other.post(f"/bids/{bare}/surfaces/read").status_code == 404


def test_two_clicks_pay_once(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = bid_with_surfaces(c, queue)
    before = credits_left(c)
    assert c.post(f"/bids/{bid}/surfaces/read").status_code == 202
    assert c.post(f"/bids/{bid}/surfaces/read").status_code == 202
    assert credits_left(c) == before - 1 and len(queue.pending_surface_reads) == 1
    assert db.scalar(select(func.count()).select_from(SurfaceRead)) == 1


def test_a_failure_gives_the_credit_back(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = bid_with_surfaces(c, queue)
    before = credits_left(c)
    model.surface_error = RuntimeError("provider down")
    read_surfaces(c, queue, bid)
    assert row_of(db, bid).status == "error" and "indisponible" in str(row_of(db, bid).error)
    assert credits_left(c) == before
    model.surface_error, model.zones = None, "pas une liste"  # twice: the corrective retry too
    read_surfaces(c, queue, bid)
    assert row_of(db, bid).status == "error" and credits_left(c) == before
    model.zones = []
    read_surfaces(c, queue, bid)
    assert "aucune zone" in str(row_of(db, bid).error) and credits_left(c) == before
    queue.down = True
    assert c.post(f"/bids/{bid}/surfaces/read").status_code == 202
    queue.down = False
    assert "File d'attente" in str(row_of(db, bid).error) and credits_left(c) == before
    model.zones = ZONES
    read_surfaces(c, queue, bid)
    assert row_of(db, bid).status == "ready" and credits_left(c) == before - 1


def test_a_reading_left_for_dead_is_closed(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel, db: Session
) -> None:
    from app.services.stale_works import sweep_stale_works

    c = signed_in_client(make_client, outbox)
    bid = bid_with_surfaces(c, queue)
    before = credits_left(c)
    c.post(f"/bids/{bid}/surfaces/read")
    assert sweep_stale_works(db, queue) == 0
    row = row_of(db, bid)
    row.updated_at = datetime.now(UTC) - timedelta(minutes=16)
    db.commit()
    assert sweep_stale_works(db, queue) == 1
    assert row_of(db, bid).status == "error" and credits_left(c) == before
    queue.drain_surface_reads()  # the worker wakes up late: nothing runs
    assert model.surface_prompts == []


def test_reading_again_keeps_the_zones_added_by_hand(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = bid_with_surfaces(c, queue)
    read_surfaces(c, queue, bid)
    row = row_of(db, bid)
    by_hand = {**row.rows[0], "id": "main-1", "room": "Hall", "file": None, "page": None}
    row.rows = [*row.rows, by_hand]
    db.commit()
    model.zones = ZONES[:1]
    read_surfaces(c, queue, bid)
    assert [z["room"] for z in row_of(db, bid).rows] == ["Salle de sport", "Hall"]
    # a failed reading leaves the table as it was
    model.surface_error = RuntimeError("down")
    read_surfaces(c, queue, bid)
    assert [z["room"] for z in row_of(db, bid).rows] == ["Salle de sport", "Hall"]


def test_lines_not_priced_are_not_offered(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = bid_with_surfaces(c, queue)
    sheet = prices(c, bid)["files"][0]["sheet"]
    c.put(f"/price-sheets/{sheet['id']}", json={"excluded_sections": ["prestation annuelle"]})
    read_surfaces(c, queue, bid)
    lines = offered_lines(model.surface_prompts[0])
    assert "prestation quotidienne" in lines and "prestation annuelle" not in lines


def test_the_model_sees_no_price_and_no_other_company(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel
) -> None:
    other = signed_in_client(make_client, outbox, 2)
    other.put(
        "/profile/cadences", json={"cadences": [{"name": "Secret du voisin", "m2_per_hour": 1}]}
    )
    c = signed_in_client(make_client, outbox)
    c.put("/profile/rates", json={"hourly_rate_cents": 2717})
    c.put("/profile/cadences", json={"cadences": [{"name": "Bureaux", "m2_per_hour": 313}]})
    bid = bid_with_surfaces(c, queue)
    read_surfaces(c, queue, bid)
    prompt = model.surface_prompts[0]
    assert "Secret du voisin" not in prompt and "27,17" not in prompt and "313" not in prompt
    assert "- Bureaux" in prompt


# ---------- the proposals, the corrections, « Reprendre toutes les heures » --------------------

CADENCES = [
    {"name": "Salles de sport", "m2_per_hour": 600},
    {"name": "Sanitaires", "m2_per_hour": 80},
]


def lines_of(c: TestClient, bid: str) -> dict[str, dict[str, Any]]:
    sheet = prices(c, bid)["files"][0]["sheet"]
    return {f"{ln['section'][:14].strip()}|{ln['label']}": ln for ln in sheet["lines"]}


def surfaces(c: TestClient, bid: str) -> dict[str, Any]:
    return dict(prices(c, bid)["surfaces"])


def edited(zone: dict[str, Any], **changes: Any) -> dict[str, Any]:
    keep = ("id", "site", "room", "kind", "area", "frequency", "passes", "line")
    return {**{k: zone[k] for k in keep}, **changes}


def put(c: TestClient, bid: str, zones: list[dict[str, Any]]) -> Any:
    return c.put(f"/bids/{bid}/surfaces", json={"zones": zones})


@pytest.fixture
def ready(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel
) -> tuple[TestClient, str]:
    """A dossier with its price file and its surfaces read, both cadences typed."""
    c = signed_in_client(make_client, outbox)
    c.put("/profile/rates", json={"hourly_rate_cents": 2500, "night_pct": 25})
    c.put("/profile/cadences", json={"cadences": CADENCES})
    bid = bid_with_surfaces(c, queue)
    read_surfaces(c, queue, bid)
    return c, bid


def test_nothing_yet(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = bid_with_surfaces(c, queue)
    body = prices(c, bid)
    assert body["cadences"] == []
    assert body["surfaces"] == {
        "status": "none",
        "error": None,
        "warnings": [],
        "outdated": False,
        "zones": [],
        "lines": [
            {"ref": "prestation quotidienne|gymnase a", "section": "prestation quotidienne",
             "label": "Gymnase A", "unit": "jour"},
            {"ref": "prestation quotidienne|gymnase b", "section": "prestation quotidienne",
             "label": "Gymnase B", "unit": "jour"},
            {"ref": "prestation annuelle|gymnase a", "section": "prestation annuelle",
             "label": "Gymnase A", "unit": "jour"},
        ],
        "area": "0",
        "year_hours": "0",
        "incomplete": 0,
        "missing_cadences": [],
        "to_fill": 0,
    }  # fmt: skip
    assert all(ln["estimate"] is None for ln in lines_of(c, bid).values())


def test_each_line_shows_its_proposal(ready: tuple[TestClient, str]) -> None:
    c, bid = ready
    lines = lines_of(c, bid)
    a = lines["prestation quo|Gymnase A"]
    assert a["estimate"] == {
        "hours": "2.5",
        "basis": "par jour",
        "detail": [
            "Salle de sport : 900 m² ÷ 600 m²/h = 1,5 h",
            "Vestiaires et sanitaires : 80 m² ÷ 80 m²/h = 1 h",
        ],
        "missing": [],
    }
    assert a["hours"] is None and a["price_cents"] is None  # only proposed
    assert lines["prestation ann|Gymnase A"]["estimate"] is None
    seen = surfaces(c, bid)
    assert (seen["status"], seen["area"], seen["year_hours"]) == ("ready", "1430", "845")
    assert (seen["incomplete"], seen["to_fill"], seen["outdated"]) == (0, 2, False)


def test_a_missing_cadence_is_asked_then_gives_the_proposal(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel
) -> None:
    c = signed_in_client(make_client, outbox)
    c.put("/profile/cadences", json={"cadences": CADENCES[:1]})
    bid = bid_with_surfaces(c, queue)
    read_surfaces(c, queue, bid)
    seen = surfaces(c, bid)
    assert (seen["missing_cadences"], seen["incomplete"], seen["to_fill"]) == (["Sanitaires"], 1, 1)
    a = lines_of(c, bid)["prestation quo|Gymnase A"]["estimate"]
    assert a["hours"] is None and a["missing"] == ["cadence « Sanitaires » à saisir"]
    c.post("/profile/cadences", json={"cadences": CADENCES[1:]})
    assert lines_of(c, bid)["prestation quo|Gymnase A"]["estimate"]["hours"] == "2.5"
    assert surfaces(c, bid)["missing_cadences"] == []


def test_corrections_keep_the_source(ready: tuple[TestClient, str]) -> None:
    c, bid = ready
    hall, wc, b = surfaces(c, bid)["zones"]
    changed = edited(hall, area="1200", passes="208", room="Grande salle")
    new = {"id": "nouvelle-1", "site": "Gymnase A", "room": "Hall", "kind": "Salles de sport",
           "area": 60, "frequency": "", "passes": 208,
           "line": "prestation quotidienne|gymnase a", "file": "faux.pdf", "page": 99}  # fmt: skip
    res = put(c, bid, [changed, edited(wc, line=None), new])
    assert res.status_code == 200, res.text
    zones = res.json()["surfaces"]["zones"]
    assert [(z["room"], z["area"], z["file"], z["page"]) for z in zones] == [
        ("Grande salle", "1200", "DCE/CCTP.pdf", 2),
        ("Vestiaires et sanitaires", "80", "DCE/CCTP.pdf", 2),
        ("Hall", "60", None, None),  # added by hand: no source, whatever is sent
    ]
    assert b["id"] not in {z["id"] for z in zones}
    lines = lines_of(c, bid)
    assert lines["prestation quo|Gymnase A"]["estimate"]["hours"] == "2.1"  # 1200/600 + 60/600
    assert lines["prestation quo|Gymnase B"]["estimate"] is None


def test_bad_corrections_change_nothing(
    ready: tuple[TestClient, str], make_client: Factory, outbox: Outbox, queue: FakeQueue
) -> None:
    c, bid = ready
    zones = surfaces(c, bid)["zones"]
    hall = zones[0]
    for bad in (
        {"area": "0"}, {"area": "-3"}, {"area": "douze"}, {"area": "10000001"}, {"passes": "0"},
        {"passes": "3661"}, {"room": "  "}, {"kind": "x" * 81}, {"line": "autre|ligne"},
        {"id": ""},
    ):  # fmt: skip
        assert put(c, bid, [edited(hall, **bad)]).status_code == 422, bad
    assert put(c, bid, [edited(hall), edited(hall)]).status_code == 422
    assert put(c, bid, [edited(hall, id=f"z{i}") for i in range(401)]).status_code == 422
    assert surfaces(c, bid)["zones"] == zones
    other = signed_in_client(make_client, outbox, 2)
    assert put(other, bid, []).status_code == 404
    assert other.post(f"/bids/{bid}/surfaces/apply").status_code == 404
    c.post(f"/bids/{bid}/surfaces/read")
    res = put(c, bid, [edited(hall)])
    assert (res.status_code, res.json()["error"]["code"]) == (409, "surfaces_reading")


def test_zones_by_hand_without_any_reading(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel
) -> None:
    c = signed_in_client(make_client, outbox)
    c.put("/profile/cadences", json={"cadences": CADENCES})
    bid = bid_with_surfaces(c, queue)
    before = credits_left(c)
    zone = {"id": "m1", "site": "", "room": "Salle", "kind": "Salles de sport", "area": "300",
            "frequency": "", "passes": None, "line": "prestation annuelle|gymnase a"}  # fmt: skip
    res = put(c, bid, [zone])
    assert res.status_code == 200, res.text
    assert res.json()["surfaces"]["status"] == "ready"
    assert credits_left(c) == before
    # one zone alone: a line per day needs no number of passes
    assert lines_of(c, bid)["prestation ann|Gymnase A"]["estimate"]["hours"] == "0.5"


def test_zones_by_hand_after_a_failed_reading(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel
) -> None:
    """The company went on by hand: the failure is no longer shown."""
    c = signed_in_client(make_client, outbox)
    bid = bid_with_surfaces(c, queue)
    model.surface_error = RuntimeError("down")
    read_surfaces(c, queue, bid)
    assert surfaces(c, bid)["status"] == "error"
    zone = {"id": "m1", "room": "Salle", "kind": "Bureaux", "area": "300"}
    assert put(c, bid, [zone]).status_code == 200
    seen = surfaces(c, bid)
    assert (seen["status"], seen["error"], len(seen["zones"])) == ("ready", None, 1)


def test_take_all_the_hours_fills_the_empty_lines_only(
    ready: tuple[TestClient, str], db: Session
) -> None:
    from app.db.models import Bid
    from app.services.pricing import bid_hours

    c, bid = ready
    sheet = prices(c, bid)["files"][0]["sheet"]
    zones = surfaces(c, bid)["zones"]
    yearly = edited(zones[0], id="y", passes="2", line="prestation annuelle|gymnase a")
    put(c, bid, [*(edited(z) for z in zones), yearly])
    c.put(f"/price-sheets/{sheet['id']}", json={"entries": {"DQE!B6": {"hours": "4"}}})
    c.put(f"/price-sheets/{sheet['id']}", json={"entries": {"DQE!B32": {"price_cents": 0}}})
    assert surfaces(c, bid)["to_fill"] == 1
    res = c.post(f"/bids/{bid}/surfaces/apply")
    assert res.status_code == 200, res.text
    lines = lines_of(c, bid)
    a, b = lines["prestation quo|Gymnase A"], lines["prestation quo|Gymnase B"]
    assert (a["hours"], a["price_cents"]) == ("2.5", 6250)  # 2,5 h × 25 €
    assert (b["hours"], b["estimate"]["hours"]) == ("4", "0.75")  # typed: kept, both shown
    assert lines["prestation ann|Gymnase A"]["price_cents"] == 0  # a typed price, even zero
    again = c.post(f"/bids/{bid}/surfaces/apply")
    assert (again.status_code, again.json()["error"]["code"]) == (409, "nothing_to_fill")
    # a new cadence changes the proposal, never the hours taken
    c.post("/profile/cadences", json={"cadences": [{"name": "Sanitaires", "m2_per_hour": 40}]})
    a = lines_of(c, bid)["prestation quo|Gymnase A"]
    assert (a["hours"], a["estimate"]["hours"]) == ("2.5", "3.5")
    # the memoir gets the hours taken, never a price
    db.expire_all()
    given = bid_hours(db, db.get_one(Bid, uuid.UUID(bid)))
    assert given is not None
    assert [r["heures_par_unite"] for r in given["lignes"]] == ["2.5", "4"]
    assert "prix" not in json.dumps(given) and "6250" not in json.dumps(given)


def test_a_rubrique_set_aside_has_no_proposal(ready: tuple[TestClient, str]) -> None:
    c, bid = ready
    sheet = prices(c, bid)["files"][0]["sheet"]
    aside = {"excluded_sections": ["prestation quotidienne"]}
    c.put(f"/price-sheets/{sheet['id']}", json=aside)
    assert lines_of(c, bid)["prestation quo|Gymnase A"]["estimate"] is None
    seen = surfaces(c, bid)
    assert seen["to_fill"] == 0 and len(seen["lines"]) == 1
    assert c.post(f"/bids/{bid}/surfaces/apply").status_code == 409
    # the zones keep their line: editing one of them is still accepted, and it comes back
    assert put(c, bid, [edited(z) for z in seen["zones"]]).status_code == 200
    c.put(f"/price-sheets/{sheet['id']}", json={"excluded_sections": []})
    assert lines_of(c, bid)["prestation quo|Gymnase A"]["estimate"]["hours"] == "2.5"


def test_the_dce_changed_since(ready: tuple[TestClient, str], queue: FakeQueue) -> None:
    c, bid = ready
    more = make_pdf([["Annexe : local velos 25 m2"]])
    assert send(c, bid, ("Annexe.pdf", more), mode="add").status_code == 202
    queue.drain_dce()
    assert surfaces(c, bid)["outdated"] is True
    read_surfaces(c, queue, bid)
    assert surfaces(c, bid)["outdated"] is False


def test_repeated_lines_of_twin_files_stay_apart(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, model: SurfaceModel
) -> None:
    """Two lines with the same rubrique and label, in the DQE and its BPU: each its hours."""
    c = signed_in_client(make_client, outbox)
    c.put("/profile/cadences", json={"cadences": CADENCES})
    model.lines = [LINES[0], {**LINES[1], "label": "Gymnase A"}]
    bid = new_bid(c)
    twin = {"DCE/CCTP.pdf": CCTP, "DCE/BPU.xlsx": rillieux_like(), "DCE/DQE.xlsx": rillieux_like()}
    assert deposit(c, bid, ("DCE.zip", zipped(twin))).status_code == 202
    queue.drain_dce()
    for f in prices(c, bid)["files"]:
        c.post(f"/bids/{bid}/prices/{f['dce_file_id']}/read")
    queue.drain_price_reads()
    key = "prestation quotidienne|gymnase a"
    assert [ln["ref"] for ln in surfaces(c, bid)["lines"]] == [key, f"{key}#2"]
    zone = {"id": "1", "site": "", "room": "Salle", "kind": "Salles de sport", "area": "600",
            "frequency": "", "passes": None, "line": key}  # fmt: skip
    put(c, bid, [zone, {**zone, "id": "2", "area": "1200", "line": f"{key}#2"}])
    assert surfaces(c, bid)["to_fill"] == 2
    c.post(f"/bids/{bid}/surfaces/apply")

    def hours() -> list[list[str | None]]:
        return [[ln["hours"] for ln in f["sheet"]["lines"]] for f in prices(c, bid)["files"]]

    assert hours() == [["1", "2"], ["1", "2"]]
    first = prices(c, bid)["files"][0]["sheet"]
    entry = {first["lines"][1]["id"]: {"hours": "7"}}
    c.put(f"/price-sheets/{first['id']}", json={"entries": entry})
    assert hours() == [["1", "7"], ["1", "7"]]  # its own twin follows, not the first line
