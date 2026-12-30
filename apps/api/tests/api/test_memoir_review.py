"""The reader who did not write the memoir (ADR-108): its scores, its findings, its cost."""

import json
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.db.models import AiCall
from tests.api.helpers import signed_in_client
from tests.api.test_memoir_drafting import (
    Factory,
    WriterModel,
    add_knowledge,
    latest,
    model,
    quote_everything,
    section,
)
from tests.api.test_memoir_drafting import drafted as written
from tests.conftest import FakeQueue, Outbox

__all__ = ["model"]
SAME = "Nous plaçons la satisfaction de nos clients au centre de tout notre travail."


class ReadingModel(WriterModel):
    def __init__(self) -> None:
        super().__init__()
        self.matrix = quote_everything
        self.reviews: list[str] = []
        self.review_down = False
        self.review: Any = {
            "scores": [
                {
                    "criterion": 1,
                    "score": 7,
                    "quote": "nous assurons le nettoyage quotidien des bureaux avant 8h",
                    "why": "Le planning manque.",
                    "improve": "Donnez les heures de passage.",
                }
            ],
            "findings": [
                {"kind": "generic", "quotes": [SAME], "text": "Vrai partout.", "fix": "Retirez-la."}
            ],
        }

    def __call__(
        self, model: str, messages: list[dict[str, Any]], max_tokens: int | None = None
    ) -> tuple[str, int, int, float]:
        user = str(messages[1]["content"])
        if "<criteria>" not in user:
            return super().__call__(model, messages, max_tokens)
        self.reviews.append(user)
        if self.review_down:
            raise ConnectionError("provider down")
        return json.dumps(self.review), 900, 300, 0.03


@pytest.fixture
def reader(model: WriterModel, monkeypatch: pytest.MonkeyPatch) -> ReadingModel:
    fake = ReadingModel()
    fake.sentence = f"\n\n{SAME}"
    monkeypatch.setattr(llm, "_call_provider", fake)
    return fake


def test_the_memoir_is_read_by_someone_else_once_written(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: ReadingModel, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    add_knowledge(c, queue, "Mémoire 2024", "Nos agents utilisent des produits écolabellisés.")
    m = written(c, queue)
    assert m["review_status"] == "ready" and len(reader.reviews) == 1
    shown = reader.reviews[0]
    assert SAME in shown.split("<memoir>")[1] and "1. " in shown.split("<criteria>")[1]
    # what the chapters were written from is no unsupported claim
    assert "produits écolabellisés" in shown.split("<company_excerpts>")[1]
    assert db.scalars(select(AiCall.task).where(AiCall.task == "memoir_review")).all()

    out = c.get(f"/memoirs/{m['id']}/review").json()
    assert out["status"] == "ready" and out["scores"][0]["score"] == 7
    kinds = [f["kind"] for f in out["findings"]]
    assert "generic" in kinds and "repeated" in kinds  # the second one is found by a rule
    generic = next(f for f in out["findings"] if f["kind"] == "generic")
    quote = generic["quotes"][0]
    assert quote["passage"] == SAME and quote["section_title"] == "1. Moyens"

    # it is corrected as any passage of the memoir
    res = c.post(
        f"/memoir-sections/{quote['section_id']}/comments",
        json={"text": generic["fix"], "passage": quote["passage"], "place": quote["place"]},
    )
    assert res.status_code == 202, res.text


def test_a_changed_memoir_is_read_again_on_a_click(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: ReadingModel
) -> None:
    c = signed_in_client(make_client, outbox)
    m = written(c, queue)
    again = c.post(f"/memoirs/{m['id']}/review")
    assert again.status_code == 409 and again.json()["error"]["code"] == "review_up_to_date"

    first = section(m, "1. Moyens")
    body = first["content_md"].replace(SAME, "Le chef d'équipe passe chaque matin.")
    edited = c.put(
        f"/memoir-sections/{first['id']}",
        json={"body_md": body, "base_revision": first["revision"]},
    )
    assert edited.json()["review_status"] == "stale"
    # corrected in one chapter, neither the finding nor the repeat is left
    left = c.get(f"/memoirs/{m['id']}/review").json()["findings"]
    assert {f["kind"] for f in left} == {"repeated"} and SAME not in str(left)
    assert c.post(f"/memoirs/{m['id']}/review").status_code == 202
    queue.drain_memoir()
    assert latest(c, m["id"])["review_status"] == "ready" and len(reader.reviews) == 2


def test_a_chapter_written_again_does_not_pay_for_a_new_reading(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: ReadingModel
) -> None:
    c = signed_in_client(make_client, outbox)
    m = written(c, queue)
    c.post(f"/memoir-sections/{section(m, '1. Moyens')['id']}/regenerate", json={})
    queue.drain_memoir()
    assert latest(c, m["id"])["review_status"] == "stale" and len(reader.reviews) == 1


def test_a_reading_that_fails_says_so_and_blocks_nothing(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: ReadingModel
) -> None:
    reader.review_down = True
    c = signed_in_client(make_client, outbox)
    m = written(c, queue)
    assert m["status"] == "ready" and m["conformity_status"] == "ready"
    assert m["review_status"] == "error"
    out = c.get(f"/memoirs/{m['id']}/review").json()
    assert out["scores"] == [] and {f["kind"] for f in out["findings"]} == {"repeated"}
    reader.review_down = False
    assert c.post(f"/memoirs/{m['id']}/review").status_code == 202
    queue.drain_memoir()
    assert latest(c, m["id"])["review_status"] == "ready"


def test_another_company_never_reads_it(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, reader: ReadingModel
) -> None:
    a, b = signed_in_client(make_client, outbox, 1), signed_in_client(make_client, outbox, 2)
    m = written(a, queue)
    assert b.get(f"/memoirs/{m['id']}/review").status_code == 404
    assert b.post(f"/memoirs/{m['id']}/review").status_code == 404
    assert b.get(f"/memoirs/{m['id']}/preparation").status_code == 404
