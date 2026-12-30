"""The preparation of a memoir (ADR-108): one reading of the facts before the chapters."""

import json
import re
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.db.models import AiCall, Job, Memoir
from tests.api.helpers import signed_in_client
from tests.api.test_memoir import add_reference
from tests.api.test_memoir_drafting import Factory, WriterModel, latest, model, prepared
from tests.conftest import FakeQueue, Outbox

__all__ = ["model"]


class PreparingModel(WriterModel):
    """Prepares from the facts the prompt shows, then writes like ``WriterModel``."""

    def __init__(self) -> None:
        super().__init__()
        self.preparations: list[str] = []
        self.answer: Any = None  # None: a careful model
        self.preparation_down = False

    def __call__(
        self, model: str, messages: list[dict[str, Any]], max_tokens: int | None = None
    ) -> tuple[str, int, int, float]:
        user = str(messages[1]["content"])
        if "<facts>" not in user:
            return super().__call__(model, messages, max_tokens)
        self.preparations.append(user)
        if self.preparation_down:
            raise ConnectionError("provider down")
        return json.dumps(self.answer or self._careful(user)), 900, 300, 0.02

    @staticmethod
    def _careful(user: str) -> dict[str, Any]:
        facts = dict(re.findall(r"^\[(F\d+)\] (.+)$", user, re.MULTILINE))
        daily = next(ref for ref, text in facts.items() if "avant 8h" in text)
        windows = next(ref for ref, text in facts.items() if "Vitrerie intérieure" in text)
        return {
            "guiding_line": "Des bureaux prêts avant 8h",
            "crossings": [
                {
                    "subject": "Vitrerie et horaires",
                    "kind": "contradiction",
                    "facts": [daily, windows],
                    "consequence": "La vitrerie ne tient pas avant 8h.",
                    "action": "ask",
                    "text": "La vitrerie peut-elle être faite après 8h ?",
                }
            ],
            "commitments": [
                {"text": "Les bureaux sont prêts avant 8h", "check": "Pointage", "chapter": 2}
            ],
            "chapters": [{"chapter": 2, "angle": "Le nettoyage du matin"}],
            "tables": {"references": 1},
        }


@pytest.fixture
def writer(model: WriterModel, monkeypatch: pytest.MonkeyPatch) -> PreparingModel:
    fake = PreparingModel()
    monkeypatch.setattr(llm, "_call_provider", fake)
    return fake


def test_the_memoir_is_prepared_once_then_written(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, writer: PreparingModel, db: Session
) -> None:
    c = signed_in_client(make_client, outbox)
    add_reference(c, title="Nettoyage de la médiathèque", year=2025)
    m = prepared(c, queue)
    c.post(f"/memoirs/{m['id']}/generate")
    assert not queue.pending_sections and len(queue.pending_preparations) == 1
    queue.drain_memoir()

    done = latest(c, m["id"])
    assert done["status"] == "ready" and len(writer.preparations) == 1
    kept = db.scalars(select(Memoir)).one().preparation
    assert kept is not None and kept["guiding_line"] == "Des bureaux prêts avant 8h"
    [crossing] = kept["crossings"]
    assert crossing["facts"][0] == {
        "text": "Nettoyage quotidien des bureaux avant 8h",
        "file": "DCE/CCTP.pdf",
        "page": 1,
    }
    shown = writer.preparations[0]
    assert "2. 2. Méthodologie" not in shown  # the number of the chapter, said once
    assert "Nettoyage de la médiathèque" in shown.split("<references>")[1]

    chapters = {
        title: next(p for p in writer.chapter_prompts if f"**{title}**" in p)
        for title in ("1. Moyens", "2. Méthodologie")
    }
    told = {t: p.split("<preparation>")[1].split("</preparation>")[0] for t, p in chapters.items()}
    assert all("Des bureaux prêts avant 8h" in text for text in told.values())
    assert "Angle de ce chapitre : Le nettoyage du matin" in told["2. Méthodologie"]
    assert "Engagements des autres chapitres" in told["1. Moyens"]
    # a question for the buyer is for the company, never for the memoir
    assert not any("après 8h ?" in text for text in told.values())
    tasks = list(db.scalars(select(AiCall.task).order_by(AiCall.created_at)))
    assert tasks.count("memoir_preparation") == 1
    [job] = db.scalars(select(Job).where(Job.kind == "prepare_memoir")).all()
    assert job.status == "done"


def test_a_memoir_is_written_even_without_its_preparation(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, writer: PreparingModel, db: Session
) -> None:
    writer.preparation_down = True
    c = signed_in_client(make_client, outbox)
    m = prepared(c, queue)
    c.post(f"/memoirs/{m['id']}/generate")
    queue.drain_memoir()
    assert latest(c, m["id"])["status"] == "ready"
    assert db.scalars(select(Memoir)).one().preparation is None
    assert all("(aucune préparation)" in p for p in writer.chapter_prompts)
    [job] = db.scalars(select(Job).where(Job.kind == "prepare_memoir")).all()
    assert job.status == "error"


def test_a_chapter_written_again_keeps_the_preparation(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, writer: PreparingModel
) -> None:
    c = signed_in_client(make_client, outbox)
    m = prepared(c, queue)
    c.post(f"/memoirs/{m['id']}/generate")
    queue.drain_memoir()
    section = latest(c, m["id"])["sections"][1]
    writer.chapter_prompts.clear()
    res = c.post(f"/memoir-sections/{section['id']}/regenerate", json={"instruction": "plus court"})
    assert res.status_code in (200, 202), res.text
    queue.drain_memoir()
    assert len(writer.preparations) == 1  # prepared once for the whole memoir
    assert "Le nettoyage du matin" in writer.chapter_prompts[0]


def test_the_zones_reach_each_chapter_and_their_planning_is_added_by_pilao(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, writer: PreparingModel
) -> None:
    writer.extra = {
        "zones": [
            {
                "name": name,
                "start": start,
                "end": end,
                "surface_m2": 300,
                "source": {"file": "DCE/CCTP.pdf", "page": 1},
            }
            for name, start, end in (
                ("Hall", "2027-02-22", "2027-02-26"),
                ("Pharmacie", "2027-02-08", "2027-02-19"),
            )
        ],
        "supports": [
            {
                "name": "Sol PVC",
                "forbidden": "disques verts",
                "source": {"file": "DCE/CCTP.pdf", "page": 2},
            }
        ],
    }
    c = signed_in_client(make_client, outbox)
    m = prepared(c, queue)
    c.post(f"/memoirs/{m['id']}/generate")
    queue.drain_memoir()

    # what Pilao noticed opens the very page of the DCE
    noticed = c.get(f"/memoirs/{m['id']}/preparation").json()
    sourced = [f for x in noticed["crossings"] for f in x["facts"] if f["file"]]
    assert sourced and all(
        c.get(f"/dce-files/{f['dce_file_id']}/pages?from={f['page']}&count=1").status_code == 200
        for f in sourced
    )

    facts = writer.preparations[0]
    assert "Zone « Pharmacie » : du 08/02/2027 au 19/02/2027, 300 m² (DCE/CCTP.pdf p. 1)" in facts
    assert "Pharmacie : 10 jours ouvrés, soit 30 m² par jour" in facts
    for prompt in writer.chapter_prompts:
        site = prompt.split("<site>")[1].split("</site>")[0]
        assert "Support « Sol PVC » : interdit : disques verts (source : DCE/CCTP.pdf p. 2)" in site
        assert "Total des surfaces des zones : 600 m² (2 zones)" in site
    texts = {s["title"]: s["content_md"] for s in latest(c, m["id"])["sections"]}
    with_table = [t for t, text in texts.items() if "### Planning par zone" in text]
    assert len(with_table) == 1  # one chapter shows it
    table = texts[with_table[0]].split("### Planning par zone")[1]
    assert table.index("Pharmacie") < table.index("Hall") and "22/02/2027" in table
    # dates and surfaces of the DCE: nothing to check there
    section = next(s for s in latest(c, m["id"])["sections"] if s["title"] == with_table[0])
    assert not any("2027" in (f["term"] or "") for f in section["flags"])
