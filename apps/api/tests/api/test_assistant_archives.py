"""What is put aside and put back, by the assistant (ADR-102)."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import Bid, Quote
from tests.api.crm_helpers import Factory, crm_company, new_agent, new_client, new_supplier
from tests.api.test_assistant_tools import ALL, use
from tests.api.test_bids import new_bid
from tests.api.test_price_right import colleague_of
from tests.conftest import Outbox


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


def test_a_dossier_is_put_aside_then_put_back(c: TestClient) -> None:
    bid = new_bid(c, title="Nettoyage des écoles")
    out = use(c, "tender_details", what="écoles", step="archive")
    assert out["ok"] and out["open"] == "/dossiers?filtre=archives"  # one click gives it back
    assert c.get(f"/bids/{bid}").json()["archived_at"] is not None
    assert use(c, "list", kind="bid")["facts"]["nombre"] == 0
    aside = use(c, "list", kind="bid", state="archived")
    assert aside["facts"]["nombre"] == 1 and aside["open"] == "/dossiers?filtre=archives"

    back = use(c, "put_back", step="restore", what="écoles")
    assert back["ok"] and back["open"] == f"/dossiers/{bid}"
    assert c.get(f"/bids/{bid}").json()["archived_at"] is None


def test_the_records_of_the_crm_come_back_too(c: TestClient) -> None:
    gone = {
        "clients": new_client(c, "Résidence du Parc"),
        "agents": new_agent(c, "Karim"),
        "suppliers": new_supplier(c, "Hygiène Pro"),
    }
    for kind, record in gone.items():
        c.delete(f"/crm/{kind}/{record}")
    told = use(c, "put_back", step="list")  # « qu'est-ce qui est archivé ? »
    assert {r["nom"] for r in told["facts"]["archives"]} == {
        "Résidence du Parc",
        "Karim",
        "Hygiène Pro",
    }
    for name, kind in (("parc", "clients"), ("Karim", "agents"), ("hygiène", "suppliers")):
        out = use(c, "put_back", step="restore", what=name)
        assert out["ok"], out
        assert [r["id"] for r in c.get(f"/crm/{kind}").json()] == [gone[kind]]
    assert not use(c, "put_back", step="restore", what="Karim")[
        "ok"
    ]  # nothing of that name is archived


def test_a_colleague_without_prices_never_hears_of_a_supplier(
    c: TestClient, make_client: Factory, outbox: Outbox
) -> None:
    c.delete(f"/crm/suppliers/{new_supplier(c, 'Hygiène Pro')}")
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    assert "Hygiène" not in str(use(office, "put_back", step="list"))
    assert not use(office, "put_back", step="restore", what="Hygiène")["ok"]


def test_a_quote_sent_keeps_its_dossier_and_no_question_is_asked(
    c: TestClient, db: Session
) -> None:
    bid = new_bid(c, title="Gymnases", kind="consultation")
    row = db.get_one(Bid, uuid.UUID(bid))
    db.add(Quote(org_id=row.org_id, bid_id=row.id, year=2026, seq=7, status="ready", stage="sent"))
    db.commit()
    out: dict[str, Any] = use(c, "tender_details", what="Gymnases", step="delete")
    assert not out["ok"] and "Archivez" in str(out["facts"])
    assert "a_confirmer" not in out["facts"]
