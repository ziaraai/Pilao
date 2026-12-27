"""« Qui a gagné avant » on a notice and in a dossier (US-2.6, ADR-096)."""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AiCall, BidPastAwards, TenderPastAwards
from app.domain.past_awards import Award, Subject, Winner
from app.services import past_award_searches as searches
from app.services.past_awards import Reading, SourcesUnavailable
from tests.api.test_price_right import colleague_of
from tests.api.test_tenders import (  # noqa: F401 (scorer: fixture)
    Factory,
    ScoreModel,
    company,
    load,
    notice,
    scorer,
    tender_id,
)
from tests.conftest import FakeQueue, Outbox

BEFORE = Award(
    "decp",
    "2023-1",
    "NETTOYAGE DES LOCAUX",
    date(2023, 2, 20),
    48,
    400_000_00,
    ceiling=True,
    offers=8,
    winners=(Winner("PROPRE NET", "55210055400013"),),
    lot="1",
    url="https://data.economie.gouv.fr/x",
)
OTHER = Award("boamp", "24-9", "Nettoyage des vitres", date(2024, 5, 2), note="Lot 1 : VITRES")


class Reader:
    """Stands in for the reading of the two public lists."""

    def __init__(self) -> None:
        self.asked: list[tuple[Subject, str | None]] = []
        self.answer: Reading | Exception = Reading(
            "219102017", "VILLE DE LYON", [BEFORE], [OTHER], ()
        )

    def __call__(self, subject: Subject, idweb: str | None, sources: Any) -> Reading:
        self.asked.append((subject, idweb))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def reader(monkeypatch: pytest.MonkeyPatch) -> Reader:
    fake = Reader()
    monkeypatch.setattr(searches, "read", fake)
    return fake


@pytest.fixture
def annonce(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    scorer: ScoreModel,  # noqa: F811
    db: Session,
) -> tuple[Any, str]:
    c = company(make_client, outbox, queue)
    load(db, queue, outbox, notice("26-1", title="Nettoyage des locaux"))
    return c, tender_id(db, "26-1")


def test_the_contract_before_a_notice(
    annonce: tuple[Any, str], queue: FakeQueue, reader: Reader, db: Session
) -> None:
    c, tid = annonce
    first = c.post(f"/tenders/{tid}/past-awards")
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "searching" and first.json()["before"] == []
    # the page asks again while it is searched: one search only
    assert c.post(f"/tenders/{tid}/past-awards").json()["status"] == "searching"
    queue.drain_past_awards()
    out = c.post(f"/tenders/{tid}/past-awards").json()
    assert out["status"] == "ready"
    assert (out["buyer_name"], out["buyer_known"], out["missing"]) == ("VILLE DE LYON", True, [])
    [one] = out["before"]
    assert (one["title"], one["lot"], one["source"]) == ("NETTOYAGE DES LOCAUX", "1", "decp")
    assert one["dated_by"] == "contract"
    assert (one["signed_on"], one["ends_on"], one["months"]) == ("2023-02-20", "2027-02-20", 48)
    assert (one["published_amount_cents"], one["published_yearly_cents"]) == (
        400_000_00,
        100_000_00,
    )
    assert (one["ceiling"], one["offers"]) == (True, 8)
    assert one["winners"] == [{"name": "PROPRE NET", "siret": "55210055400013"}]
    assert out["others"][0]["note"] == "Lot 1 : VITRES"
    [(subject, idweb)] = reader.asked
    assert idweb == "26-1" and subject.title == "Nettoyage des locaux"
    assert subject.buyer_name == "Ville de Lyon" and subject.cpv_codes == ("90911200",)
    assert db.scalars(select(AiCall).where(AiCall.task == "past_awards")).all() == []


def test_another_company_reads_the_same_search(
    annonce: tuple[Any, str],
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    reader: Reader,
) -> None:
    c, tid = annonce
    other = company(make_client, outbox, queue, 2)
    c.post(f"/tenders/{tid}/past-awards")
    queue.drain_past_awards()
    assert other.post(f"/tenders/{tid}/past-awards").json()["status"] == "ready"
    assert len(reader.asked) == 1


def test_a_notice_outside_the_watch_is_not_found(
    annonce: tuple[Any, str], make_client: Factory, outbox: Outbox, queue: FakeQueue
) -> None:
    _, tid = annonce
    far = company(make_client, outbox, queue, 3, departments=["33"])
    assert far.post(f"/tenders/{tid}/past-awards").status_code == 404
    assert far.post(f"/tenders/{uuid.uuid4()}/past-awards").status_code == 404
    assert queue.pending_past_awards == []


def test_no_source_answers_then_tried_again(
    annonce: tuple[Any, str], queue: FakeQueue, reader: Reader
) -> None:
    c, tid = annonce
    reader.answer = SourcesUnavailable()
    c.post(f"/tenders/{tid}/past-awards")
    queue.drain_past_awards()
    assert c.post(f"/tenders/{tid}/past-awards").json()["status"] == "error"
    reader.answer = Reading("219102017", "VILLE DE LYON", [BEFORE], [], ())
    assert c.post(f"/tenders/{tid}/past-awards?again=true").json()["status"] == "searching"
    queue.drain_past_awards()
    assert c.post(f"/tenders/{tid}/past-awards").json()["status"] == "ready"


def test_a_bug_is_an_error_not_an_endless_search(
    annonce: tuple[Any, str], queue: FakeQueue, reader: Reader
) -> None:
    c, tid = annonce
    reader.answer = RuntimeError("odd")
    c.post(f"/tenders/{tid}/past-awards")
    queue.drain_past_awards()
    assert c.post(f"/tenders/{tid}/past-awards").json()["status"] == "error"


def test_what_is_kept_grows_old(
    annonce: tuple[Any, str], queue: FakeQueue, reader: Reader, db: Session
) -> None:
    c, tid = annonce

    def again(age: timedelta, **k: Any) -> str:
        row = db.scalar(select(TenderPastAwards))
        assert row is not None
        db.refresh(row)
        row.asked_at = datetime.now(UTC) - age
        for name, value in k.items():
            setattr(row, name, value)
        db.commit()
        status = str(c.post(f"/tenders/{tid}/past-awards").json()["status"])
        queue.drain_past_awards()
        return status

    c.post(f"/tenders/{tid}/past-awards")
    queue.drain_past_awards()
    assert again(timedelta(days=6)) == "ready"
    assert again(timedelta(days=8)) == "searching"  # new contracts were published since
    # a search lost by the queue is taken again
    assert again(timedelta(minutes=2), status="searching") == "searching"
    assert len(reader.asked) == 2
    assert again(timedelta(minutes=6), status="searching") == "searching"
    assert len(reader.asked) == 3
    # one list did not answer: what was found is shown, and read again an hour later
    reader.answer = Reading("219102017", "VILLE DE LYON", [BEFORE], [], ("decp",))
    again(timedelta(days=8))
    out = c.post(f"/tenders/{tid}/past-awards").json()
    assert (out["status"], out["missing"]) == ("ready", ["decp"])
    assert again(timedelta(minutes=70)) == "searching"


def test_the_queue_is_down(annonce: tuple[Any, str], queue: FakeQueue, reader: Reader) -> None:
    c, tid = annonce
    queue.down = True
    assert c.post(f"/tenders/{tid}/past-awards").json()["status"] == "error"


def test_an_account_without_the_prices_sees_what_a_buyer_published(
    annonce: tuple[Any, str],
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    reader: Reader,
) -> None:
    c, tid = annonce
    blind = colleague_of(c, make_client, outbox, sees_prices=False)
    c.post(f"/tenders/{tid}/past-awards")
    queue.drain_past_awards()
    out = blind.post(f"/tenders/{tid}/past-awards").json()
    assert out["before"][0]["published_amount_cents"] == 400_000_00


# ---------- a dossier ------------------------------------------------------------------------


def test_a_dossier_opened_from_a_notice_reads_the_notice(
    annonce: tuple[Any, str], queue: FakeQueue, reader: Reader, db: Session
) -> None:
    c, tid = annonce
    bid = c.post(f"/tenders/{tid}/track").json()["bid"]
    assert c.post(f"/bids/{bid['id']}/past-awards").json()["status"] == "searching"
    queue.drain_past_awards()
    assert c.post(f"/bids/{bid['id']}/past-awards").json()["status"] == "ready"
    assert c.post(f"/tenders/{tid}/past-awards").json()["status"] == "ready"
    assert len(reader.asked) == 1 and db.scalars(select(BidPastAwards)).all() == []


def test_a_dossier_opened_by_hand(
    annonce: tuple[Any, str],
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    reader: Reader,
) -> None:
    c, _ = annonce
    bid = c.post(
        "/bids", json={"title": "Nettoyage des écoles", "buyer_name": "Ville de Tours"}
    ).json()
    url = f"/bids/{bid['id']}/past-awards"
    assert c.post(url).json()["status"] == "searching"
    queue.drain_past_awards()
    assert c.post(url).json()["status"] == "ready"
    [(subject, idweb)] = reader.asked
    assert idweb is None
    assert (subject.title, subject.buyer_name) == ("Nettoyage des écoles", "Ville de Tours")
    # the buyer is corrected: searched again
    assert c.patch(f"/bids/{bid['id']}", json={"buyer_name": "Ville de Blois"}).status_code == 200
    assert c.post(url).json()["status"] == "searching"
    queue.drain_past_awards()
    assert reader.asked[-1][0].buyer_name == "Ville de Blois"
    # another company never reads this dossier
    other = company(make_client, outbox, queue, 2)
    assert other.post(url).status_code == 404


def test_a_dossier_without_buyer_asks_for_it(
    annonce: tuple[Any, str], queue: FakeQueue, reader: Reader
) -> None:
    c, _ = annonce
    bid = c.post("/bids", json={"title": "Nettoyage des écoles"}).json()
    assert c.post(f"/bids/{bid['id']}/past-awards").json()["status"] == "no_buyer"
    assert queue.pending_past_awards == []


def test_a_consultation_has_no_contract_before(
    annonce: tuple[Any, str], queue: FakeQueue, reader: Reader
) -> None:
    c, _ = annonce
    bid = c.post(
        "/bids", json={"title": "Devis nettoyage", "buyer_name": "SARL X", "kind": "consultation"}
    ).json()
    res = c.post(f"/bids/{bid['id']}/past-awards")
    assert res.status_code == 404 and queue.pending_past_awards == []
