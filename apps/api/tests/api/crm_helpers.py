"""Helpers of the CRM tests (module CRM, lot 1)."""

import io
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy.orm import Session

from app.services.documents import PARIS
from tests.api.helpers import signed_in_client
from tests.api.test_modules import set_modules
from tests.conftest import FakeQueue, MemoryStorage, Outbox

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


# ---------- lot 3: invoices ----------------------------------------------------------------

BILLING = {
    "vat_number": "FR44732829320",
    "capital": "10 000 €",
    "registry": "RCS Lyon",
    "iban": "FR7630006000011234567890189",
    "bic": "AGRIFRPP",
    "penalty_text": "trois fois le taux d'intérêt légal",
}


def billing_ready(c: TestClient) -> None:
    """The company's identity and billing settings, enough to issue an invoice."""
    res = c.put(
        "/profile/company",
        json={
            "name": "Entreprise 1",
            "legal_form": "SAS",
            "address_line": "12 rue des Lilas",
            "postal_code": "69003",
            "city": "Lyon",
        },
    )
    assert res.status_code == 200, res.text
    res = c.put("/crm/billing-settings", json=BILLING)
    assert res.status_code == 200, res.text


def invoice_client(c: TestClient, name: str = "Résidence Les Tilleuls", **fields: object) -> str:
    """A client with everything an invoice needs: a firm, its SIRET and its address."""
    return new_client(
        c,
        name,
        **{
            "siret": "73282932000074",
            "address_line": "1 place Bellecour",
            "postal_code": "69002",
            "city": "Lyon",
            **fields,
        },
    )


LINES = [
    {
        "label": "Nettoyage des vitres",
        "unit": "forfait",
        "quantity": "1",
        "price_cents": 10_000,
        "vat_bp": 2000,
    },
    {"label": "Produits", "unit": "u", "quantity": "2", "price_cents": 2_500, "vat_bp": 1000},
]


def new_invoice(
    c: TestClient, client_id: str, lines: Sequence[object] = tuple(LINES), **fields: object
) -> str:
    """A free invoice (a draft): its id."""
    body = {"client_id": client_id, "title": "Prestation", "lines": list(lines), **fields}
    res = c.post("/crm/invoices", json=body)
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def issued(c: TestClient, invoice_id: str) -> dict[str, object]:
    """Issue a draft; its JSON."""
    res = c.post(f"/crm/invoices/{invoice_id}/issue")
    assert res.status_code == 200, res.text
    body: dict[str, object] = res.json()
    return body


class ArchiveFake:
    """The PDF/A conversion: a real one-page PDF, or the error given."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def convert_archive(self, docx: bytes) -> bytes:
        if self.error is not None:
            raise self.error
        writer = PdfWriter()
        writer.add_blank_page(595, 842)
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()


def downloaded_invoice(
    c: TestClient, storage: MemoryStorage, invoice_id: str, fmt: str
) -> tuple[bytes, str]:
    """The file of an invoice as the browser would get it, and its name."""
    res = c.post(f"/crm/invoices/{invoice_id}/download", json={"format": fmt})
    assert res.status_code == 200, res.text
    url = res.json()["url"]
    key = url.split("https://storage.test/")[1].split("?")[0]
    name = parse_qs(urlparse(url).query)["name"][0]
    return storage.objects[key], name


def ready_invoice(c: TestClient, queue: FakeQueue) -> dict[str, object]:
    """An issued invoice whose file is made: its JSON, read again."""
    inv = issued(c, new_invoice(c, invoice_client(c)))
    queue.drain_invoice_files(ArchiveFake())
    body: dict[str, object] = c.get(f"/crm/invoices/{inv['id']}").json()
    return body
