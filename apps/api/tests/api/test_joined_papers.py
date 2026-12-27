"""The CVs, trainings and sheets the RC asks for (ADR-099): in the ZIP, never without need."""

import io
import zipfile
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api import test_vault as papers
from tests.api.helpers import signed_in_client
from tests.api.test_analysis_comments import P1
from tests.api.test_exports import FakeConverter, content, converter, exported  # noqa: F401
from tests.api.test_memoir import Factory
from tests.api.test_memoir_drafting import WriterModel, drafted, model  # noqa: F401
from tests.api.test_required_pieces import pieces
from tests.conftest import FakeQueue, MemoryStorage, Outbox
from tests.documents_helpers import make_pdf

ASKED = ("CV des encadrants", "Attestations SST", "Fiches techniques des produits")


def paper(c: TestClient, name: str) -> str:
    files = {"file": (name, make_pdf([[name]]), "application/pdf")}
    res = c.post("/files", files=files)
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def trained(c: TestClient, who: str, **more: Any) -> str:
    doc = c.post("/vault", files={"file": ("sst.pdf", papers.PDF, "application/pdf")}).json()["id"]
    body = {"kind": "person_certificate", "person_name": who, "training": "SST",
            "valid_until": papers.day(400), **more}  # fmt: skip
    res = c.put(f"/vault/{doc}/confirm", json=body)
    assert res.status_code == 200, res.text
    return str(doc)


@pytest.fixture
def c(make_client: Factory, outbox: Outbox) -> TestClient:
    c = signed_in_client(make_client, outbox)
    person = {"role": "site_manager", "name": "Ana Silva", "cv_file_id": paper(c, "ana.pdf")}
    c.post("/profile/people", json={**person, "agreed": True})
    c.post(
        "/profile/people", json={"role": "deputy", "name": "Bob", "cv_file_id": paper(c, "b.pdf")}
    )
    trained(c, "Chloé")
    trained(c, "Driss", valid_until=papers.day(-2))
    c.post("/profile/products", json={"name": "Détergent", "sheet_file_id": paper(c, "fds.pdf")})
    return c


def zip_of(
    c: TestClient, queue: FakeQueue, made: FakeConverter, storage: MemoryStorage, db: Session
) -> tuple[list[str], str, str]:
    m = drafted(c, queue)
    doc = exported(c, queue, made, m["id"], "zip")
    archive = zipfile.ZipFile(io.BytesIO(content(storage, db, doc["file_id"])))
    names = [n for n in archive.namelist() if not n.startswith(("01", "02"))]
    return names, archive.read("LISEZ-MOI.txt").decode("utf-8-sig"), c.get("/bids").json()[0]["id"]


def test_what_the_rc_asks_leaves_in_the_zip(
    c: TestClient,
    queue: FakeQueue,
    model: WriterModel,  # noqa: F811
    converter: FakeConverter,  # noqa: F811
    storage: MemoryStorage,
    db: Session,
) -> None:
    asked = [{"name": n, "phase": "offre", "source": P1} for n in ASKED]
    model.extra = {"required_documents": asked}
    names, readme, bid = zip_of(c, queue, converter, storage, db)
    assert names == [
        "04 - CV/CV - Ana Silva.pdf",
        "05 - Attestations du personnel/SST (Chloé).pdf",
        "06 - Fiches techniques et de sécurité/Détergent.pdf",
        "LISEZ-MOI.txt",
    ]
    assert "1 CV non joint(s) : l'accord de la personne" in readme
    found = pieces(c, bid)
    assert [found[name]["state"] for name in ASKED] == ["complete", "ready", "ready"]
    assert found["Attestations SST"]["parts"][0]["detail"] == "1 document part dans le ZIP."
    # it must still be valid the day the offer is handed in
    late = (datetime.now(UTC) + timedelta(days=500)).isoformat()
    c.patch(f"/bids/{bid}", json={"deadline_at": late})
    assert pieces(c, bid)["Attestations SST"]["state"] == "check"


def test_nobody_s_papers_leave_when_the_rc_does_not_ask(
    c: TestClient,
    queue: FakeQueue,
    model: WriterModel,  # noqa: F811
    converter: FakeConverter,  # noqa: F811
    storage: MemoryStorage,
    db: Session,
) -> None:
    names, readme, _ = zip_of(c, queue, converter, storage, db)
    assert names == ["LISEZ-MOI.txt"]
    assert "Chloé" not in readme and "SST" not in readme
