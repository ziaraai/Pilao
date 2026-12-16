"""Helpers of the CRM tests (module CRM, lot 1)."""

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.documents import PARIS
from tests.api.helpers import signed_in_client
from tests.api.test_modules import set_modules
from tests.conftest import MemoryStorage, Outbox

Factory = Callable[[], TestClient]
ALL = ("veille", "reponse", "crm")


def crm_company(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    n: int = 1,
    modules: Sequence[str] = ALL,
) -> TestClient:
    """A signed-in company with the given modules (the CRM by default)."""
    c = signed_in_client(make_client, outbox, n)
    set_modules(db, f"user{n}@example.fr", list(modules))
    return c


def paris_today() -> date:
    return datetime.now(UTC).astimezone(PARIS).date()


def new_client(c: TestClient, name: str, **fields: object) -> str:
    """A client of the company (a firm by default): its id."""
    res = c.post("/crm/clients", json={"kind": "company", "name": name, **fields})
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def downloaded_crm(c: TestClient, storage: MemoryStorage, quote_id: str, fmt: str) -> bytes:
    """The file of a CRM quote, as the browser would get it."""
    res = c.post(f"/crm/quotes/{quote_id}/download", json={"format": fmt})
    assert res.status_code == 200, res.text
    key = res.json()["url"].split("https://storage.test/")[1].split("?")[0]
    return storage.objects[key]


def new_agent(c: TestClient, name: str, **fields: object) -> str:
    """A person of the team: its id."""
    res = c.post("/crm/agents", json={"name": name, **fields})
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def agent_link(c: TestClient, agent_id: str) -> str:
    """A new personal link of an agent: its token, read in the address."""
    res = c.post(f"/crm/agents/{agent_id}/link")
    assert res.status_code == 201, res.text
    return str(res.json()["url"]).rsplit("/", 1)[1]


def public_client(make_client: Factory) -> TestClient:
    """A browser without account (the agent's phone): no cookie."""
    return make_client()
