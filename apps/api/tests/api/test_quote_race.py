"""A quote changed while its files are being made (ADR-083): the assistant writes one, then changes
it a few seconds later. Real commits on real connections."""

import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from app.db.models import CrmClient, File, Job, Organization, Quote, User
from app.schemas.crm import CrmQuoteIn
from app.schemas.quotes import AddedLineIn
from app.services import crm_quotes
from app.services.quotes import run_draft_quote
from tests.api.test_credits_race import NullQueue
from tests.api.test_exports import FakeConverter
from tests.conftest import MemoryStorage
from tests.exports.test_quote_docx import text_of


@pytest.fixture
def org(engine: Engine) -> Iterator[uuid.UUID]:
    with Session(engine) as db:
        siret = f"9{uuid.uuid4().int % 10**13:013d}"
        company = Organization(siren=siret[:9], siret=siret, name="Course", modules=["crm"])
        db.add(company)
        db.flush()
        email = f"course-{uuid.uuid4().hex[:8]}@example.fr"
        db.add(User(org_id=company.id, email=email, role="org_admin"))
        db.add(CrmClient(org_id=company.id, name="Martin", kind="company"))
        db.commit()
        made = company.id
    yield made
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM organizations WHERE id = :id"), {"id": made})


def wanted(client: uuid.UUID, price_cents: int) -> CrmQuoteIn:
    line = AddedLineIn(label="Remise en état", unit="forfait", price_cents=price_cents)
    return CrmQuoteIn(client_id=client, title="Bureaux", lines=[line])


def test_the_files_are_those_of_the_last_version(engine: Engine, org: uuid.UUID) -> None:
    storage, queue, seen = MemoryStorage(), NullQueue(), []
    with Session(engine) as db:
        user = db.scalars(select(User).where(User.org_id == org)).one()
        client = db.scalars(select(CrmClient.id).where(CrmClient.org_id == org)).one()
        quote = crm_quotes.create_quote(db, user, wanted(client, 10_000), queue).id

    def change() -> None:
        with Session(engine) as other:
            user = other.scalars(select(User).where(User.org_id == org)).one()
            data = wanted(client, 25_000)
            crm_quotes.update_quote(other, user, quote, data, queue, making=True)

    class Slow(FakeConverter):
        def convert(self, docx: bytes) -> bytes:
            seen.append("250,00" if "250,00" in text_of(docx) else "100,00")
            if len(seen) == 1:
                change()
            return super().convert(docx)

    with Session(engine) as db:
        run_draft_quote(db, quote, storage, Slow(), False)
    with Session(engine) as db:
        assert db.get_one(Quote, quote).status == "drafting" and storage.objects == {}
        run_draft_quote(db, quote, storage, Slow(), False)
    with Session(engine) as db:
        made = db.get_one(Quote, quote)
        assert (made.status, made.total_ht_cents) == ("ready", 25_000)
        assert seen == ["100,00", "250,00"]
        assert len(storage.objects) == len(db.scalars(select(File).where(File.org_id == org)).all())
        waiting = select(Job).where(Job.org_id == org, Job.status.in_(("pending", "running")))
        assert db.scalars(waiting).all() == []
