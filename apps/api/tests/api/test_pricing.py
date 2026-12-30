"""Chiffrage (ADR-049): rates, reading the price file, typing hours, the filled file."""

import io
import json
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import llm
from app.core.config import get_settings
from app.db.models import File, PriceSheet
from tests.api.helpers import signed_in_client
from tests.api.test_analysis import RC, zipped
from tests.api.test_bids import deposit, new_bid
from tests.conftest import FakeQueue, MemoryStorage, Outbox
from tests.domain.test_price_quantities import dpgf
from tests.domain.test_pricing import rillieux_like

Factory = Callable[[], TestClient]

LINES = [
    {"sheet": "DQE", "section": "prestation quotidienne", "label": "Gymnase A", "unit": "jour",
     "quantity_cell": "I5", "price_cell": "B5", "hours_cell": "C5", "rate_cell": "D5"},
    {"sheet": "DQE", "section": "prestation quotidienne", "label": "Gymnase B", "unit": "jour",
     "quantity_cell": "I6", "price_cell": "B6", "hours_cell": "C6", "rate_cell": "D6"},
    {"sheet": "DQE", "section": "prestation annuelle", "label": "Gymnase A", "unit": "jour",
     "quantity_cell": "I32", "price_cell": "B32"},
    {"sheet": "DQE", "section": "interventions", "label": "Nuit (21h-6h)", "unit": "heure",
     "quantity_cell": "I42", "price_cell": "B42", "hourly": True, "surcharge": "night"},
]  # fmt: skip


class PriceModel:
    def __init__(self) -> None:
        self.lines: list[dict[str, Any]] = LINES
        self.error: Exception | None = None
        self.prompts: list[str] = []

    def __call__(
        self, model: str, messages: list[dict[str, Any]], max_tokens: int | None = None
    ) -> tuple[str, int, int, float]:
        if self.error is not None:
            raise self.error
        self.prompts.append(messages[-1]["content"])
        reply = {"lines": self.lines, "notes": ["Prix en euros HT"]}
        return json.dumps(reply), 1000, 300, 0.002


@pytest.fixture
def reader(monkeypatch: pytest.MonkeyPatch) -> PriceModel:
    fake = PriceModel()
    monkeypatch.setattr(get_settings(), "llm_model_extraction", "test/extraction")
    monkeypatch.setattr(llm, "_call_provider", fake)
    return fake


def bid_with_prices(
    c: TestClient, queue: FakeQueue, *, pdf_twin: bool = True, kind: str = "tender"
) -> str:
    files = {"DCE/RC.pdf": RC, "DCE/26020M_DQE.xlsx": rillieux_like()}
    if pdf_twin:
        files["DCE/26020M_DQE.pdf"] = RC  # the same table printed: hidden behind the Excel
    bid = new_bid(c, kind=kind)
    assert deposit(c, bid, ("DCE.zip", zipped(files))).status_code == 202
    queue.drain_dce()
    return bid


def prices(c: TestClient, bid: str) -> dict[str, Any]:
    res = c.get(f"/bids/{bid}/prices")
    assert res.status_code == 200, res.text
    return dict(res.json())


def credits_left(c: TestClient) -> int:
    return int(c.get("/credits").json()["total"])


def read(c: TestClient, queue: FakeQueue, bid: str) -> dict[str, Any]:
    file_id = prices(c, bid)["files"][0]["dce_file_id"]
    res = c.post(f"/bids/{bid}/prices/{file_id}/read")
    assert res.status_code == 202, res.text
    queue.drain_price_reads()
    sheet = prices(c, bid)["files"][0]["sheet"]
    assert sheet is not None
    return dict(sheet)


def test_rates_saved_and_read(make_client: Factory, outbox: Outbox) -> None:
    c = signed_in_client(make_client, outbox)
    empty = c.get("/profile/rates").json()
    assert empty == {
        "hourly_rate_cents": None,
        "night_pct": None,
        "sunday_pct": None,
        "holiday_pct": None,
        "labour_cost_cents": None,
    }
    body = {"hourly_rate_cents": 2500, "night_pct": 25, "sunday_pct": None, "holiday_pct": 100}
    saved = {**body, "labour_cost_cents": None}  # the CRM's field (ADR-058), untouched here
    assert c.put("/profile/rates", json=body).json() == saved
    assert c.get("/profile/rates").json() == saved
    assert c.put("/profile/rates", json={"hourly_rate_cents": 0}).status_code == 422


def test_read_type_hours_and_download_the_filled_file(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    reader: PriceModel,
    storage: MemoryStorage,
    db: Session,
) -> None:
    c = signed_in_client(make_client, outbox)
    c.put("/profile/rates", json={"hourly_rate_cents": 2500, "night_pct": 25})
    bid = bid_with_prices(c, queue)
    listed = prices(c, bid)
    assert [f["path"] for f in listed["files"]] == ["DCE/26020M_DQE.xlsx"]  # PDF twin hidden
    assert listed["files"][0]["fillable"] and listed["files"][0]["sheet"] is None
    before = credits_left(c)
    sheet = read(c, queue, bid)
    assert credits_left(c) == before - 1
    assert sheet["status"] == "ready" and sheet["notes"] == ["Prix en euros HT"]
    assert [ln["label"] for ln in sheet["lines"]] == [
        "Gymnase A",
        "Gymnase B",
        "Gymnase A",
        "Nuit (21h-6h)",
    ]
    assert any("H32" in w for w in sheet["warnings"])  # the broken link of the yearly table
    assert "B5: 0" in reader.prompts[0] and "H5: =B5" in reader.prompts[0]
    night = sheet["lines"][3]
    assert night["price_cents"] == 3125 and night["source"] == "hourly"  # 25 € + 25 %
    assert sheet["missing_count"] == 3

    res = c.put(
        f"/price-sheets/{sheet['id']}",
        json={"entries": {"DQE!B5": {"hours": "2,5"}, "DQE!B32": {"price_cents": 40000}}},
    )
    assert res.status_code == 200, res.text
    out = res.json()
    first = out["lines"][0]
    assert (first["hours"], first["price_cents"], first["total_cents"]) == ("2.5", 6250, 1300000)
    assert out["missing_count"] == 1  # Gymnase B still has nothing
    assert out["total_cents"] == 6250 * 208 + 40000 * 2 + 3125 * 2

    link = c.post(f"/price-sheets/{sheet['id']}/export")
    assert link.status_code == 200, link.text
    key = link.json()["url"].split("https://storage.test/")[1].split("?")[0]
    ws = load_workbook(io.BytesIO(storage.objects[key]))["DQE"]
    assert (ws["B5"].value, ws["C5"].value, ws["D5"].value) == (62.5, 2.5, 25)
    assert ws["B32"].value == 400 and ws["H32"].value == 400  # the broken link repaired
    assert ws["B6"].value == 0  # missing: left as the buyer gave it
    assert ws["H5"].value == "=B5" and ws["J47"].value == "=SUM(J5:J42)"
    assert c.get(f"/files/{link.json()['file_id']}/view").json()["shown"] == "sheets"
    files = db.scalar(select(func.count()).select_from(File))
    assert c.post(f"/price-sheets/{sheet['id']}/export").status_code == 200
    assert db.scalar(select(func.count()).select_from(File)) == files  # the old copy is gone


def test_dossier_rate_replaces_the_company_rate(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: PriceModel
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = bid_with_prices(c, queue)
    sheet = read(c, queue, bid)
    out = c.put(
        f"/price-sheets/{sheet['id']}",
        json={"entries": {"DQE!B5": {"hours": "2"}}, "rate_cents": 3000, "set_rate": True},
    ).json()
    assert out["rate_cents"] == 3000 and out["lines"][0]["price_cents"] == 6000
    cleared = c.put(f"/price-sheets/{sheet['id']}", json={"set_rate": True}).json()
    assert cleared["rate_cents"] is None and cleared["lines"][0]["price_cents"] is None


def test_bad_entries_refused(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: PriceModel
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = bid_with_prices(c, queue)
    sheet = read(c, queue, bid)
    url = f"/price-sheets/{sheet['id']}"
    unknown = c.put(url, json={"entries": {"DQE!Z9": {"hours": "1"}}})
    assert unknown.status_code == 422 and unknown.json()["error"]["code"] == "unknown_line"
    for hours in ("abc", "-2", "0"):
        bad = c.put(url, json={"entries": {"DQE!B5": {"hours": hours}}})
        assert bad.status_code == 422, hours
    assert c.put(url, json={"entries": {"DQE!B5": {"price_cents": -1}}}).status_code == 422


def test_a_pdf_without_text_cannot_be_read(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: PriceModel
) -> None:
    """A PDF price file is read from its pages (25/11); one with no text at all (a scan the
    OCR could not read) is refused, and nothing is charged."""
    from tests.documents_helpers import make_blank_pdf

    c = signed_in_client(make_client, outbox)
    bid = new_bid(c)
    deposit(c, bid, ("DCE.zip", zipped({"DCE/RC.pdf": RC, "DCE/DPGF.pdf": make_blank_pdf(1)})))
    queue.drain_dce()
    listed = prices(c, bid)["files"]
    assert [(f["path"], f["fillable"], f["readable"]) for f in listed] == [
        ("DCE/DPGF.pdf", False, False)
    ]
    before = credits_left(c)
    res = c.post(f"/bids/{bid}/prices/{listed[0]['dce_file_id']}/read")
    assert res.status_code == 422 and res.json()["error"]["code"] == "not_fillable"
    assert credits_left(c) == before


def test_failed_reading_gives_the_credit_back(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: PriceModel
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = bid_with_prices(c, queue)
    before = credits_left(c)
    reader.error = RuntimeError("provider down")
    sheet = read(c, queue, bid)
    assert sheet["status"] == "error" and "indisponible" in sheet["error"]
    assert credits_left(c) == before
    reader.error = None
    reader.lines = [{**LINES[0], "price_cell": "H5"}]  # only a formula: nothing to fill
    sheet = read(c, queue, bid)
    assert sheet["status"] == "error" and "aucune ligne" in sheet["error"]
    assert credits_left(c) == before
    assert c.post(f"/price-sheets/{sheet['id']}/export").status_code == 409


def test_second_click_is_not_charged_twice(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: PriceModel, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = bid_with_prices(c, queue)
    file_id = prices(c, bid)["files"][0]["dce_file_id"]
    before = credits_left(c)
    assert c.post(f"/bids/{bid}/prices/{file_id}/read").status_code == 202
    assert c.post(f"/bids/{bid}/prices/{file_id}/read").status_code == 202
    assert credits_left(c) == before - 1 and len(queue.pending_price_reads) == 1
    assert db.scalar(select(func.count()).select_from(PriceSheet)) == 1


def test_entries_kept_when_read_again(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: PriceModel
) -> None:
    c = signed_in_client(make_client, outbox)
    c.put("/profile/rates", json={"hourly_rate_cents": 2000})
    bid = bid_with_prices(c, queue)
    sheet = read(c, queue, bid)
    c.put(f"/price-sheets/{sheet['id']}", json={"entries": {"DQE!B5": {"hours": "3"}}})
    reader.lines = LINES[:1]  # the new reading finds only the first line
    again = read(c, queue, bid)
    assert again["id"] == sheet["id"] and len(again["lines"]) == 1
    assert again["lines"][0]["price_cents"] == 6000


def test_other_company_sees_nothing(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: PriceModel
) -> None:
    a = signed_in_client(make_client, outbox, 1)
    bid = bid_with_prices(a, queue)
    sheet = read(a, queue, bid)
    b = signed_in_client(make_client, outbox, 2)
    assert b.get(f"/bids/{bid}/prices").status_code == 404
    assert b.put(f"/price-sheets/{sheet['id']}", json={}).status_code == 404
    assert b.post(f"/price-sheets/{sheet['id']}/export").status_code == 404


def test_a_dead_reading_is_closed_refunded_and_a_new_one_can_start(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: PriceModel, db: Session
) -> None:
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from app.services.stale_works import sweep_stale_works

    c = signed_in_client(make_client, outbox)
    bid = bid_with_prices(c, queue)
    file_id = prices(c, bid)["files"][0]["dce_file_id"]
    before = credits_left(c)
    assert c.post(f"/bids/{bid}/prices/{file_id}/read").status_code == 202
    queue.pending_price_reads.clear()  # the worker died with it
    db.execute(update(PriceSheet).values(updated_at=datetime.now(UTC) - timedelta(minutes=20)))
    db.commit()
    assert sweep_stale_works(db, queue) == 1
    sheet = prices(c, bid)["files"][0]["sheet"]
    assert sheet["status"] == "error" and "interrompue" in sheet["error"]
    assert credits_left(c) == before
    assert read(c, queue, bid)["status"] == "ready"


def test_typed_hours_reach_the_memoir_never_the_prices(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: PriceModel, db: Session
) -> None:
    import uuid

    from app.db.models import Bid, Organization
    from app.services.memoir_drafting import company_data_for_bid

    c = signed_in_client(make_client, outbox)
    c.put("/profile/rates", json={"hourly_rate_cents": 2500})
    bid_id = bid_with_prices(c, queue)
    sheet = read(c, queue, bid_id)
    bid = db.get_one(Bid, uuid.UUID(bid_id))
    org = db.get_one(Organization, bid.org_id)
    assert "dossier_hours" not in company_data_for_bid(db, org, bid)
    c.put(f"/price-sheets/{sheet['id']}", json={"entries": {"DQE!B5": {"hours": "2.5"}}})
    db.expire_all()
    data = company_data_for_bid(db, org, bid)
    assert data["dossier_hours"]["heures_totales"] == "520"
    assert data["dossier_hours"]["lignes"][0]["libelle"] == "Gymnase A"
    assert "6250" not in json.dumps(data) and "62.5" not in json.dumps(data)


def test_the_same_line_in_the_other_price_file_follows(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: PriceModel
) -> None:
    """Rillieux: the BPM and the DQE hold the same lines and must carry the same prices; what
    is typed in one goes to the same line of the other (same section, same label)."""
    c = signed_in_client(make_client, outbox)
    c.put("/profile/rates", json={"hourly_rate_cents": 2500})
    files = {
        "DCE/RC.pdf": RC,
        "DCE/26020M_DQE.xlsx": rillieux_like(),
        "DCE/BPM.xlsx": rillieux_like(),
    }
    bid = new_bid(c)
    deposit(c, bid, ("DCE.zip", zipped(files)))
    queue.drain_dce()
    listed = prices(c, bid)["files"]
    assert sorted(f["path"] for f in listed) == ["DCE/26020M_DQE.xlsx", "DCE/BPM.xlsx"]
    first, second = listed
    c.post(f"/bids/{bid}/prices/{first['dce_file_id']}/read")
    queue.drain_price_reads()
    sheet = next(
        f["sheet"] for f in prices(c, bid)["files"] if f["dce_file_id"] == first["dce_file_id"]
    )
    c.put(f"/price-sheets/{sheet['id']}", json={"entries": {"DQE!B5": {"hours": "3"}}})
    # read later: the second file starts with what was typed in the first
    c.post(f"/bids/{bid}/prices/{second['dce_file_id']}/read")
    queue.drain_price_reads()
    other = next(
        f["sheet"] for f in prices(c, bid)["files"] if f["dce_file_id"] == second["dce_file_id"]
    )
    assert other["lines"][0]["hours"] == "3" and other["lines"][0]["price_cents"] == 7500
    assert any("repris" in w for w in other["warnings"])
    # typed afterwards in the second: the first follows
    c.put(f"/price-sheets/{other['id']}", json={"entries": {"DQE!B6": {"price_cents": 9000}}})
    again = next(
        f["sheet"] for f in prices(c, bid)["files"] if f["dce_file_id"] == first["dce_file_id"]
    )
    assert again["lines"][1]["price_cents"] == 9000


def test_an_option_is_shown_apart_from_the_total(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: PriceModel
) -> None:
    """A PSE or « OPTION : … » line: priced and written, but the offer's total leaves it out."""
    c = signed_in_client(make_client, outbox)
    c.put("/profile/rates", json={"hourly_rate_cents": 2500, "night_pct": 25})
    reader.lines = [dict(ln) for ln in LINES]
    reader.lines[2]["option"] = True  # the yearly service, as a PSE
    sheet = read(c, queue, bid_with_prices(c, queue))
    assert [ln["option"] for ln in sheet["lines"]] == [False, False, True, False]
    res = c.put(
        f"/price-sheets/{sheet['id']}",
        json={"entries": {"DQE!B5": {"hours": "2,5"}, "DQE!B32": {"price_cents": 40000}}},
    )
    out = res.json()
    assert out["total_cents"] == 6250 * 208 + 3125 * 2
    assert out["options_total_cents"] == 40000 * 2
    assert out["lines"][2]["total_cents"] == 40000 * 2


def test_the_dossier_knows_its_price_file_and_when_it_is_priced(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: PriceModel
) -> None:
    """The guided dossier shows « Prix » only with a price file, done once nothing is left."""
    c = signed_in_client(make_client, outbox)
    c.put("/profile/rates", json={"hourly_rate_cents": 2500, "night_pct": 25})
    bid = bid_with_prices(c, queue)
    progress = c.get(f"/bids/{bid}").json()["progress"]
    assert (progress["price_files"], progress["prices_ready"]) == (1, False)  # PDF twin hidden
    sheet = read(c, queue, bid)
    entries = {"DQE!B5": {"hours": "2"}, "DQE!B32": {"price_cents": 40000}}
    c.put(f"/price-sheets/{sheet['id']}", json={"entries": entries})
    assert c.get(f"/bids/{bid}").json()["progress"]["prices_ready"] is False  # Gymnase B left
    entries["DQE!B6"] = {"hours": "2"}
    c.put(f"/price-sheets/{sheet['id']}", json={"entries": entries})
    assert c.get(f"/bids/{bid}").json()["progress"]["prices_ready"] is True


# ---------- a quantity the buyer left empty (ADR-107) ------------------------------------------


def lump_sum_bid(c: TestClient, queue: FakeQueue, *rows: tuple[str, str, object]) -> str:
    data = dpgf(*rows)
    bid = new_bid(c)
    zipped_dce = zipped({"DCE/RC.pdf": RC, "DCE/DPGF.xlsx": data})
    assert deposit(c, bid, ("DCE.zip", zipped_dce)).status_code == 202
    queue.drain_dce()
    return bid


def dpgf_line(row: int, label: str, unit: str) -> dict[str, Any]:
    return {"sheet": "DPGF", "label": label, "label_cell": f"B{row}", "unit": unit,
            "quantity_cell": f"D{row}", "price_cell": f"E{row}"}  # fmt: skip


def exported(c: TestClient, sheet: dict[str, Any], storage: MemoryStorage) -> Any:
    link = c.post(f"/price-sheets/{sheet['id']}/export")
    assert link.status_code == 200, link.text
    key = link.json()["url"].split("https://storage.test/")[1].split("?")[0]
    return load_workbook(io.BytesIO(storage.objects[key]))["DPGF"]


def test_a_lump_sum_without_quantity_has_its_total(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    reader: PriceModel,
    storage: MemoryStorage,
) -> None:
    c = signed_in_client(make_client, outbox)
    c.put("/profile/rates", json={"hourly_rate_cents": 5500})
    bid = lump_sum_bid(c, queue, ("Nettoyage de fin de chantier", "Forfait", None))
    reader.lines = [dpgf_line(2, "Nettoyage de fin de chantier", "Forfait")]
    sheet = read(c, queue, bid)
    line = sheet["lines"][0]
    assert (line["quantity"], line["quantity_from"]) == ("1", "lump_sum")
    body = {"entries": {line["id"]: {"hours": "720"}}}
    out = c.put(f"/price-sheets/{sheet['id']}", json=body).json()
    assert out["total_cents"] == 3_960_000 and out["missing_count"] == 0
    ws = exported(c, sheet, storage)
    assert (ws["D2"].value, ws["E2"].value) == (1, 39600)


def test_another_quantity_is_asked_and_typed(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    reader: PriceModel,
    storage: MemoryStorage,
) -> None:
    c = signed_in_client(make_client, outbox)
    bid = lump_sum_bid(c, queue, ("Vitres", "m²", None), ("Sols", "m²", 40))
    reader.lines = [dpgf_line(2, "Vitres", "m²"), dpgf_line(3, "Sols", "m²")]
    sheet = read(c, queue, bid)
    url = f"/price-sheets/{sheet['id']}"
    vitres, sols = (ln["id"] for ln in sheet["lines"])
    prices_only = {vitres: {"price_cents": 200}, sols: {"price_cents": 100}}
    out = c.put(url, json={"entries": prices_only}).json()
    assert out["lines"][0]["quantity_from"] == "missing" and out["lines"][0]["total_cents"] is None
    assert (out["missing_count"], out["missing_quantities"], out["missing_prices"]) == (1, 1, 0)

    typed = c.put(url, json={"entries": {vitres: {"price_cents": 200, "quantity": "12,5"}}}).json()
    assert typed["lines"][0]["quantity"] == "12.5" and typed["missing_count"] == 0
    assert typed["total_cents"] == 2500 + 4000
    # a price typed after, without a word on the quantity, keeps it
    kept = c.put(url, json={"entries": {vitres: {"price_cents": 400}}}).json()
    assert kept["total_cents"] == 5000 + 4000
    assert exported(c, sheet, storage)["D2"].value == 12.5
    gone = c.put(url, json={"entries": {vitres: {"price_cents": 400, "quantity": None}}}).json()
    assert gone["lines"][0]["quantity_from"] == "missing"

    bad = c.put(url, json={"entries": {vitres: {"quantity": "beaucoup"}}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "bad_quantity"
    given = c.put(url, json={"entries": {sols: {"quantity": "50"}}})
    assert given.status_code == 422 and given.json()["error"]["code"] == "quantity_given"


def test_the_files_read_before_get_their_quantities(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    reader: PriceModel,
    storage: MemoryStorage,
    db: Session,
) -> None:
    from app.services.pricing import complete_old_readings

    c = signed_in_client(make_client, outbox)
    c.put("/profile/rates", json={"hourly_rate_cents": 5500})
    bid = lump_sum_bid(c, queue, ("Nettoyage de fin de chantier", "Forfait", None))
    reader.lines = [dpgf_line(2, "Nettoyage de fin de chantier", "Forfait")]
    sheet = read(c, queue, bid)
    c.put(f"/price-sheets/{sheet['id']}", json={"entries": {"DPGF!E2": {"hours": "720"}}})
    row = db.scalars(select(PriceSheet)).one()
    before = [dict(ln) for ln in row.lines]
    for ln in before:
        del ln["quantity_cell"], ln["quantity_asked"]
    row.lines = before
    db.commit()
    asked_before = len(reader.prompts)
    assert prices(c, bid)["files"][0]["sheet"]["total_cents"] == 0
    assert complete_old_readings(db, storage) == 1
    now = prices(c, bid)["files"][0]["sheet"]
    assert now["total_cents"] == 3_960_000 and now["lines"][0]["hours"] == "720"
    assert complete_old_readings(db, storage) == 0  # once
    assert len(reader.prompts) == asked_before  # without the AI, nor a credit
