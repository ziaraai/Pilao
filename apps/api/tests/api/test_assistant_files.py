"""« Ouvre-moi le CCTP » (ADR-077): the file opens on the screen, at its page."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CrmInvoice, File, GeneratedDocument, Quote
from tests.api.crm_helpers import (
    ArchiveFake,
    Factory,
    billing_ready,
    crm_company,
    invoice_client,
    issued,
    new_client,
    new_invoice,
)
from tests.api.test_analysis import CCTP, RC, SRC_CCTP, SRC_RC
from tests.api.test_assistant_dossier import HOSPITAL
from tests.api.test_assistant_tools import ALL, offered, use
from tests.api.test_bids import deposit, new_bid, zipped
from tests.api.test_crm_quotes import lump, new_quote
from tests.api.test_exports import FakeConverter
from tests.api.test_modules import set_modules
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


@pytest.fixture
def bid(c: TestClient, queue: FakeQueue) -> str:
    made = new_bid(c, title=HOSPITAL)
    deposit(c, made, ("dce.zip", zipped({SRC_RC: RC, SRC_CCTP: CCTP})))
    queue.drain_dce()
    return made


def pieces(c: TestClient, bid: str) -> dict[str, str]:
    files = c.get(f"/bids/{bid}/dce").json()[0]["files"]
    return {f["path"].rsplit("/")[-1]: f["file_id"] for f in files}


def test_a_piece_of_the_dce_opens(c: TestClient, bid: str) -> None:
    ids = pieces(c, bid)
    out = use(c, "open_file", what="hospitalier", piece="le CCTP")
    assert out["ok"] and out["open"] == f"/fichier/{ids['CCTP.pdf']}"
    assert out["facts"]["fichier_ouvert"] == "CCTP.pdf"
    assert c.get(f"/files/{ids['CCTP.pdf']}/view").json()["pages"] == out["facts"]["pages"]
    at = use(c, "open_file", what="hospitalier", piece="règlement", page=2)
    assert at["open"] == f"/fichier/{ids['RC.pdf']}?page=2"
    found = use(c, "open_file", what="hospitalier", piece="CCTP", words="vitrerie")
    assert found["open"] == f"/fichier/{ids['CCTP.pdf']}?page=2"
    lost = use(c, "open_file", what="hospitalier", piece="CCTP", words="hélicoptère")
    assert lost["open"].endswith(ids["CCTP.pdf"]) and lost["facts"]["mots_absents"] is True


def test_a_piece_not_there_is_asked(c: TestClient, bid: str) -> None:
    out = use(c, "open_file", what="hospitalier", piece="bordereau des prix")
    assert not out["ok"] and out["open"] is None
    assert set(out["facts"]["choix"]) == {"RC.pdf", "CCTP.pdf"}
    which = use(c, "open_file", what="hospitalier")
    assert "quelle pièce" in which["facts"]["a_demander"]
    empty = new_bid(c, title="Mairie de Bron")
    none = use(c, "open_file", what="Bron", piece="CCTP")
    assert empty and not none["ok"]


def test_the_memoir_made_by_pilao_opens(c: TestClient, bid: str, db: Session) -> None:
    before = use(c, "open_file", what="hospitalier", piece="le mémoire technique")
    assert "pas encore préparé" in before["facts"]["probleme"]
    file = db.scalars(select(File)).first()
    assert file is not None
    for kind in ("memoir_docx", "memoir_pdf"):
        made = {"kind": kind, "status": "ready", "file_id": file.id}
        db.add(GeneratedDocument(org_id=file.org_id, bid_id=bid, **made))
    db.commit()
    out = use(c, "open_file", what="hospitalier", piece="le mémoire technique")
    assert out["open"] == f"/fichier/{file.id}"
    assert out["facts"]["fichier_ouvert"] == "le mémoire technique"
    assert not use(c, "open_file", what="hospitalier", piece="le DC1")["ok"]


def test_a_quote_and_an_invoice_open_by_their_pdf(
    c: TestClient, queue: FakeQueue, db: Session
) -> None:
    new_quote(c, new_client(c, "Dupont SA"), lump(10_000))
    making = use(c, "open_file", what="Dupont", kind="quote")
    assert not making["ok"] and "se prépare" in making["facts"]["probleme"]
    queue.drain_quotes(FakeConverter())
    out = use(c, "open_file", what="le devis Dupont")
    assert out["open"] == f"/fichier/{db.scalars(select(Quote.file_id)).one()}"
    billing_ready(c)
    invoice = new_invoice(c, invoice_client(c))
    draft = use(c, "open_file", what="Tilleuls", kind="invoice")
    assert not draft["ok"] and "brouillon" in draft["facts"]["probleme"]
    issued(c, invoice)
    queue.drain_invoice_files(ArchiveFake())
    out = use(c, "open_file", what="la facture des Tilleuls")
    assert out["open"] == f"/fichier/{db.scalars(select(CrmInvoice.pdf_file_id)).one()}"


def test_a_paper_of_the_vault_opens(c: TestClient) -> None:
    out = use(c, "open_file", what="Kbis", kind="paper")
    assert not out["ok"] and "coffre-fort" in out["facts"]["probleme"]
    res = c.post(
        "/vault",
        files={"file": ("extrait.pdf", RC, "application/pdf")},
        data={"kind": "kbis"},
    )
    assert res.status_code == 201, res.text
    for said in ({"what": "Kbis", "kind": "paper"}, {"what": "le Kbis"}):
        out = use(c, "open_file", **said)
        assert out["ok"] and out["open"] == f"/fichier/{res.json()['file_id']}"


def kinds(c: TestClient) -> Any:
    tools = {t["name"]: t for t in c.get("/assistant/tools").json()}
    return tools["open_file"]["parameters"]["properties"]["kind"]["enum"]


def test_only_what_the_account_may_see(
    c: TestClient, make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    new_quote(c, new_client(c, "Dupont SA"), lump(10_000))
    queue.drain_quotes(FakeConverter())
    colleague = colleague_of(c, make_client, outbox, sees_prices=False)
    assert kinds(colleague) == ["bid", "paper"]
    for said in ({"what": "Dupont", "kind": "quote"}, {"what": "le devis Dupont"}):
        out = use(colleague, "open_file", **said)
        assert not out["ok"] and out["open"] is None and not out["cards"]
    set_modules(db, "user1@example.fr", ["crm", "assistant"])
    assert kinds(c) == ["quote", "invoice", "order"] and "open_file" in offered(c)
