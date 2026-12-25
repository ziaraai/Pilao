"""ADR-089: a page asks the database the same number of questions whatever the size of the
company. It used to ask some for each quote, contract, dossier or work of the list."""

import re
import uuid
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, event, select
from sqlalchemy.orm import Session

from app.db.models import (
    Bid,
    CrmAgent,
    CrmClient,
    CrmContract,
    CrmInvoice,
    CrmPickExtra,
    CrmProduct,
    CrmProject,
    CrmSite,
    CrmVisit,
    CrmVisitAgent,
    DceFile,
    DceVersion,
    File,
    PriceSheet,
    PricingRates,
    Quote,
    QuoteImport,
    User,
)
from tests.api.crm_helpers import ALL, Factory, crm_company, paris_today
from tests.conftest import Outbox

PAGES = (
    "/dashboard",
    "/bids",
    "/assistant/brief",
    "/crm/dashboard",
    "/crm/quotes",
    "/crm/quote-imports",
    "/crm/contracts",
    "/crm/projects",
    "/crm/invoices",
    "/crm/clients",
    "/crm/visits/today",
    "/crm/stock",
    "/crm/stats",
    "/crm/search?q=client",
)


_LIST = re.compile(r"IN \([^()]*(?:\(\w+\)[^()]*)*\)")


@contextmanager
def questions(conn: Connection) -> Iterator[Counter[str]]:
    """What is asked to the database, and how many times."""
    seen: Counter[str] = Counter()

    def note(_c: Any, _cu: Any, sql: str, *_: Any) -> None:
        if sql.startswith("SELECT"):
            seen[_LIST.sub("IN (…)", " ".join(sql.split()))] += 1  # a longer list, one question

    event.listen(conn, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(conn, "before_cursor_execute", note)


def _line(cost: int = 4000) -> dict[str, Any]:
    return {
        "label": "Vitres",
        "unit": "forfait",
        "quantity": "1",
        "price_cents": 10_000,
        "cost_cents": cost,
        "option": False,
    }


def _file(db: Session, org_id: uuid.UUID) -> File:
    file = File(
        org_id=org_id,
        storage_key=str(uuid.uuid4()),
        filename="dpgf.xlsx",
        mime="application/pdf",
        size_bytes=1,
        sha256="0" * 64,
    )
    db.add(file)
    db.flush()
    return file


def one_more(db: Session, org_id: uuid.UUID, i: int) -> None:
    """One more of everything a company has: a client and its contract, a consultation priced
    from the buyer's file and its quote, two works, a visit, a missing product, an import."""
    today = paris_today()
    now = datetime.now(UTC)

    def add(row: Any) -> Any:
        row.org_id = org_id
        db.add(row)
        db.flush()
        return row

    client = add(CrmClient(kind="company", name=f"Client {i}"))
    site = add(CrmSite(client_id=client.id, name=f"Site {i}"))
    bid = add(Bid(kind="consultation", title=f"Consultation {i}", buyer_name=f"Donneur {i}"))
    add(Bid(title=f"Marché {i}", status="won"))
    version = add(DceVersion(bid_id=bid.id, version=1, status="ready"))
    dce_file = add(
        DceFile(
            dce_version_id=version.id,
            file_id=_file(db, org_id).id,
            path="DPGF.xlsx",
            sha256="0" * 64,
            detected_kind="dpgf",
        )
    )
    add(
        PriceSheet(
            bid_id=bid.id,
            dce_file_id=dce_file.id,
            status="ready",
            lines=[
                {
                    "id": "Feuille!B5",
                    "sheet": "Feuille",
                    "label": "Nettoyage",
                    "unit": "forfait",
                    "quantity": "1",
                    "price_cell": "C5",
                }
            ],
            entries={"Feuille!B5": {"price_cents": 5000 + i}},
        )
    )
    seq = 10 * i
    add(Quote(bid_id=bid.id, year=2026, seq=seq, status="ready", stage="sent", sent_at=now))
    done, going, sold = (
        add(
            Quote(
                client_id=client.id,
                site_id=site.id,
                title=f"Devis {i}-{k}",
                year=2026,
                seq=seq + k,
                status="ready",
                stage="accepted",
                decided_at=now,
                sent_at=now - timedelta(days=3),
                issued_on=today,
                added_lines=[_line()],
            )
        )
        for k in (1, 2, 3)
    )
    contract = add(
        CrmContract(
            client_id=client.id,
            site_id=site.id,
            year=2026,
            seq=seq,
            base_number=f"C-2026-{seq:04d}",
            title=f"Contrat {i}",
            annual_price_cents=120_000,
            starts_on=today - timedelta(days=60),
            quote_id=sold.id,
        )
    )
    add(CrmProject(client_id=client.id, title=f"Fini {i}", quote_id=done.id, status="done"))
    work = add(
        CrmProject(
            client_id=client.id, title=f"En cours {i}", quote_id=going.id, status="in_progress"
        )
    )
    agent = add(CrmAgent(name=f"Agent {i}", hourly_cost_cents=2000))
    for of in ({"contract_id": contract.id}, {"project_id": work.id}):
        visit = add(
            CrmVisit(day=today, start_time=time(8), duration_minutes=60, status="planned", **of)
        )
        add(
            CrmVisitAgent(
                visit_id=visit.id,
                agent_id=agent.id,
                arrived_at=now - timedelta(hours=2),
                left_at=now - timedelta(hours=1),
            )
        )
    product = add(CrmProduct(name=f"Produit {i}", unit="u", cost_cents=100))
    for owner in ({"contract_id": contract.id}, {"project_id": work.id}):
        add(CrmPickExtra(product_id=product.id, quantity=Decimal(1), kind="missing", **owner))
    add(
        CrmInvoice(
            kind="contract",
            client_id=client.id,
            contract_id=contract.id,
            title=f"Facture {i}",
            total_ht_cents=10_000,
        )
    )
    add(
        QuoteImport(
            file_id=_file(db, org_id).id,
            status="ready",
            found={
                "client": {"name": f"Client {i}"},
                "site_address": None,
                "title": "Vitres",
                "number": f"D-2026-{seq + 1:04d}",
                "issued_on": str(date(2026, 1, 5)),
                "validity_days": 30,
                "lines": [],
                "vat_bp": 2000,
                "total_ht_cents": 0,
                "written_ht_cents": None,
                "written_ttc_cents": None,
                "notes": [],
            },
        )
    )


@pytest.fixture
def company(make_client: Factory, outbox: Outbox, db: Session) -> tuple[TestClient, uuid.UUID]:
    c = crm_company(make_client, outbox, db, modules=(*ALL, "assistant"))
    org_id = db.scalars(select(User.org_id)).one()
    db.add(PricingRates(org_id=org_id, hourly_rate_cents=3000, labour_cost_cents=2200))
    db.commit()
    return c, org_id


@pytest.mark.parametrize("page", PAGES)
def test_a_larger_company_asks_no_more_questions(
    company: tuple[TestClient, uuid.UUID], db: Session, conn: Connection, page: str
) -> None:
    c, org_id = company

    def asked() -> tuple[Counter[str], int]:
        with questions(conn) as seen:
            res = c.get(page)
        assert res.status_code == 200, res.text
        return seen, len(res.content)

    for i in (1, 2):
        one_more(db, org_id, i)
    db.commit()
    asked()  # what is only read once by a server
    few, small = asked()
    for i in (3, 4, 5, 6):
        one_more(db, org_id, i)
    db.commit()
    many, large = asked()
    more = {sql[:200]: n for sql, n in (many - few).items()}
    assert more == {}
    assert large > small or page == "/assistant/brief"  # the page did show what was added


def test_a_quote_of_the_list_reads_as_on_its_own_page(
    company: tuple[TestClient, uuid.UUID], db: Session
) -> None:
    """Read together or alone, a quote says the same: total, margin, client, contract."""
    c, org_id = company
    for i in (1, 2, 3):
        one_more(db, org_id, i)
    db.commit()
    items = c.get("/crm/quotes").json()["items"]
    assert len(items) == 12
    assert {i["total_ht_cents"] for i in items} == {5001, 5002, 5003, 10_000}
    assert sum(1 for i in items if i["contract_id"]) == 3
    assert {i["margin_bp"] for i in items} == {None, 6000}
    for item in items:
        assert c.get(f"/crm/quotes/{item['id']}").json() == item
