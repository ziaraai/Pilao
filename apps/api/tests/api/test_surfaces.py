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
    assert (row.status, row.error) == ("ready", None) and row.read_at is not None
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


assert LINES[0]["label"] == "Gymnase A"  # the lines the zones above are tied to
