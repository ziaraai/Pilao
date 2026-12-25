"""Two invoices issued at the same instant (two clicks served by two API workers): real
commits on two connections, never the same number (lot 3, ADR-060)."""

import threading
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.models import CrmClient, Organization, OrgBillingSettings, User
from app.domain.numbering import Series
from app.services import crm_invoices, numbers
from app.services.crm_billing_settings import paris_today
from tests.api.test_credits_race import NullQueue

LINE = {
    "label": "Vitres",
    "unit": "forfait",
    "quantity": "1",
    "price_cents": 10_000,
    "vat_bp": 2000,
    "origin": "free",
    "flag": None,
}


@dataclass
class Company:
    org_id: uuid.UUID
    user_id: uuid.UUID
    drafts: tuple[uuid.UUID, uuid.UUID]


@pytest.fixture
def company(engine: Engine) -> Iterator[Company]:
    with Session(engine) as db:
        siret = f"9{uuid.uuid4().int % 10**13:013d}"
        org = Organization(
            siren=siret[:9],
            siret=siret,
            name="Course",
            legal_form="SAS",
            address_line="12 rue des Lilas",
            postal_code="69003",
            city="Lyon",
        )
        db.add(org)
        db.flush()
        user = User(
            org_id=org.id, email=f"course-{uuid.uuid4().hex[:8]}@example.fr", role="org_admin"
        )
        db.add(user)
        db.add(
            OrgBillingSettings(
                org_id=org.id,
                vat_number="FR44732829320",
                capital="10 000 €",
                trade_registry="RCS Lyon",
            )
        )
        client = CrmClient(
            org_id=org.id,
            kind="company",
            name="Client",
            siret="73282932000074",
            address_line="1 place Bellecour",
            postal_code="69002",
            city="Lyon",
        )
        db.add(client)
        db.flush()
        drafts = tuple(
            crm_invoices.new_draft(db, None, client, kind="free", title=f"F{i}", lines=[LINE]).id
            for i in range(2)
        )
        db.commit()
        made = Company(org.id, user.id, (drafts[0], drafts[1]))
    yield made
    with engine.begin() as conn:  # every row of the company goes with it
        conn.execute(text("DELETE FROM crm_invoices WHERE org_id = :id"), {"id": made.org_id})
        conn.execute(text("DELETE FROM crm_clients WHERE org_id = :id"), {"id": made.org_id})
        conn.execute(text("DELETE FROM organizations WHERE id = :id"), {"id": made.org_id})


@pytest.fixture(autouse=True)
def meet_at_the_last_number(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both clicks read the last number together, unless the company's lock holds one back
    (then the first one waits 2 s at most and goes on alone)."""
    barrier = threading.Barrier(2)
    real = numbers.last_of

    def last_of(db: Session, row: OrgBillingSettings, series: Series, year: int) -> int | None:
        try:
            barrier.wait(timeout=2)
        except threading.BrokenBarrierError:
            pass
        return real(db, row, series, year)

    monkeypatch.setattr(numbers, "last_of", last_of)


def test_two_issues_at_once_take_two_numbers(engine: Engine, company: Company) -> None:
    given: list[str] = []

    def run(i: int) -> None:
        with Session(engine, expire_on_commit=False) as db:
            scope_session(db, company.org_id)
            user = db.get_one(User, company.user_id)
            try:
                out = crm_invoices.issue(db, user, company.drafts[i], NullQueue())
                given.append(str(out.number))
            except ApiError as exc:
                given.append(exc.code)
            except Exception as exc:  # noqa: BLE001 — a duplicate number, reported as such
                given.append(type(exc).__name__)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    year = paris_today().year
    assert sorted(given) == [f"F-{year}-0001", f"F-{year}-0002"]
