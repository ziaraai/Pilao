"""Helpers of the CRM tests (module CRM, lot 1)."""

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.documents import PARIS
from tests.api.helpers import signed_in_client
from tests.api.test_modules import set_modules
from tests.conftest import Outbox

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
