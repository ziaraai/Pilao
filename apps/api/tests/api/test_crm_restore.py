"""What is archived in the CRM comes back (ADR-102): a client, an agent, an article, a supplier."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog
from app.services import crm_suppliers, crm_team
from tests.api.crm_helpers import Factory, crm_company, new_client
from tests.conftest import Outbox

KINDS = {
    "clients": {"kind": "company", "name": "Résidence du Parc"},
    "agents": {"name": "Karim"},
    "products": {"name": "Détergent", "unit": "L"},
    "suppliers": {"name": "Hygiène Pro"},
}


def names(c: TestClient, kind: str, archived: bool = False) -> list[str]:
    res = c.get(f"/crm/{kind}", params={"archived": archived})
    assert res.status_code == 200, res.text
    return [r["name"] for r in res.json()]


def made(c: TestClient, kind: str) -> str:
    res = c.post(f"/crm/{kind}", json=KINDS[kind])
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


@pytest.mark.parametrize("kind", KINDS)
def test_what_is_archived_comes_back(
    make_client: Factory, outbox: Outbox, db: Session, kind: str
) -> None:
    c = crm_company(make_client, outbox, db)
    name, record = KINDS[kind]["name"], made(c, kind)
    assert c.delete(f"/crm/{kind}/{record}").status_code == 204
    assert (names(c, kind), names(c, kind, archived=True)) == ([], [name])
    res = c.post(f"/crm/{kind}/{record}/restore")
    assert res.status_code == 200 and res.json()["name"] == name, res.text
    assert (names(c, kind), names(c, kind, archived=True)) == ([name], [])
    assert c.post(f"/crm/{kind}/{record}/restore").status_code == 200  # twice: nothing more
    done = db.scalars(select(AuditLog.action).where(AuditLog.entity_id == uuid.UUID(record)))
    assert [a for a in done if a == "restore"] == ["restore"]


@pytest.mark.parametrize("kind", KINDS)
def test_another_company_puts_nothing_back(
    make_client: Factory, outbox: Outbox, db: Session, kind: str
) -> None:
    mine, other = (crm_company(make_client, outbox, db, n) for n in (1, 2))
    record = made(mine, kind)
    mine.delete(f"/crm/{kind}/{record}")
    assert other.post(f"/crm/{kind}/{record}/restore").status_code == 404
    assert names(mine, kind) == []


def test_a_full_team_or_stock_takes_nobody_back(
    make_client: Factory, outbox: Outbox, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = crm_company(make_client, outbox, db)
    gone = {kind: made(c, kind) for kind in ("agents", "products", "suppliers")}
    for kind, record in gone.items():
        c.delete(f"/crm/{kind}/{record}")
    monkeypatch.setattr(crm_team, "MAX_AGENTS", 0)
    monkeypatch.setattr(crm_team, "MAX_PRODUCTS", 0)
    monkeypatch.setattr(crm_suppliers, "MAX_SUPPLIERS", 0)
    for kind, code in (
        ("agents", "team_full"),
        ("products", "products_full"),
        ("suppliers", "suppliers_full"),
    ):
        res = c.post(f"/crm/{kind}/{gone[kind]}/restore")
        assert (res.status_code, res.json()["error"]["code"]) == (422, code)


def test_an_agent_put_back_has_no_link_any_more(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    agent = made(c, "agents")
    assert c.post(f"/crm/agents/{agent}/link").status_code == 201
    c.delete(f"/crm/agents/{agent}")
    assert c.post(f"/crm/agents/{agent}/restore").json()["has_link"] is False


def test_the_same_client_is_found_among_the_archived_ones(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    """Its SIRET is taken by a client nobody sees any more: say where it is."""
    c = crm_company(make_client, outbox, db)
    siret = "73282932000074"
    c.delete(f"/crm/clients/{new_client(c, 'Résidence du Parc', siret=siret)}")
    res = c.post("/crm/clients", json={"kind": "company", "name": "Parc", "siret": siret})
    assert res.status_code == 409
    assert "Archivés" in res.json()["error"]["message"]
