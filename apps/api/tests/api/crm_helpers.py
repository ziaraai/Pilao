"""Helpers of the CRM tests (module CRM, lot 1)."""

import io
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time, timedelta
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


ONE_LUMP = {"label": "Remise en état", "unit": "forfait", "quantity": "1", "price_cents": 1_000_000}
# the unit of the products the tests use (any other name: « u »)
PRODUCT_UNITS = {"Détergent": "litre"}


def accepted_quote(
    c: TestClient,
    queue: FakeQueue,
    converter: object,
    client_id: str,
    lines: Sequence[dict[str, object]] | None = None,
) -> str:
    """A quote of the CRM (one lump sum of 10 000 € by default), its files made, sent then
    accepted: its id."""
    body = {"client_id": client_id, "title": "Remise en état", "lines": list(lines or [ONE_LUMP])}
    res = c.post("/crm/quotes", json=body)
    assert res.status_code == 201, res.text
    queue.drain_quotes(converter)
    quote = str(res.json()["id"])
    for name in ("sent", "accepted"):
        res = c.put(f"/crm/quotes/{quote}/stage", json={"stage": name})
        assert res.status_code == 200, res.text
    return quote


def project_from_quote(
    c: TestClient,
    queue: FakeQueue,
    converter: object,
    hour_price: int,
    hour_cost: int | None = None,
    hours: str = "10",
) -> str:
    """A project made from an accepted quote with one hour line: its id."""
    if hour_cost is not None:
        c.put("/profile/rates", json={"labour_cost_cents": hour_cost})
    line = {"label": "Nettoyage", "unit": "heure", "quantity": hours, "price_cents": hour_price}
    quote = accepted_quote(c, queue, converter, invoice_client(c), lines=[line])
    res = c.post(f"/crm/quotes/{quote}/project")
    assert res.status_code in (200, 201), res.text
    return str(res.json()["id"])


def bare_project(c: TestClient) -> str:
    """A project without a quote (its own client): its id."""
    client = invoice_client(c, "Copropriété du Parc", siret="40483304800022")
    res = c.post("/crm/projects", json={"client_id": client, "title": "Vitrerie"})
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def clocked_on(
    c: TestClient,
    url: str,
    minutes: int,
    products: Sequence[tuple[str, int, int | None, str]] = (),
    hourly_cost_cents: int | None = None,
    day: str = "2027-01-10",
) -> str:
    """A visit made with ``url`` (a contract's or a project's visits) that day at 08:00 (Paris),
    clocked ``minutes`` by one agent, with the products (name, cost, sale price | None,
    quantity) used: its id."""
    fields = {} if hourly_cost_cents is None else {"hourly_cost_cents": hourly_cost_cents}
    agent = new_agent(c, f"Agent {minutes} {day} {url[-6:]}", **fields)
    body = {
        "day": day,
        "start_time": "08:00",
        "duration_minutes": minutes,
        "agent_ids": [agent],
    }
    res = c.post(url, json=body)
    assert res.status_code == 201, res.text
    visit = str(res.json()["id"])
    arrived = datetime.combine(date.fromisoformat(day), time(8), PARIS)
    left = arrived + timedelta(minutes=minutes)
    res = c.put(
        f"/crm/visits/{visit}/clock/{agent}",
        json={
            "arrived_at": arrived.astimezone(UTC).isoformat(),
            "left_at": left.astimezone(UTC).isoformat(),
        },
    )
    assert res.status_code == 200, res.text
    for name, cost, price, quantity in products:
        product = c.post(
            "/crm/products",
            json={
                "name": name,
                "unit": PRODUCT_UNITS.get(name, "u"),
                "cost_cents": cost,
                "price_cents": price,
            },
        )
        assert product.status_code == 201, product.text
        res = c.post(
            f"/crm/visits/{visit}/usages",
            json={"product_id": product.json()["id"], "quantity": quantity},
        )
        assert res.status_code == 201, res.text
    return visit


def clocked_visit(
    c: TestClient,
    db: Session,
    project: str,
    minutes: int,
    products: Sequence[tuple[str, int, int | None, str]] = (),
    hourly_cost_cents: int | None = None,
    day: str = "2027-01-10",
) -> str:
    """A visit of the project, clocked (see ``clocked_on``): its id."""
    url = f"/crm/projects/{project}/visits"
    return clocked_on(c, url, minutes, products, hourly_cost_cents, day)


def contract_with_clocked_hours(
    c: TestClient, db: Session, minutes: int, hourly_cost_cents: int
) -> str:
    """A contract of ``invoice_client`` begun on the 1st of January, with a visit clocked today:
    its id."""
    today = paris_today()
    res = c.post(
        "/crm/contracts",
        json={
            "client_id": invoice_client(c),
            "title": "Entretien des bureaux",
            "annual_price_cents": 1_200_000,
            "billing": "monthly",
            "starts_on": today.replace(month=1, day=1).isoformat(),
        },
    )
    assert res.status_code == 201, res.text
    contract = str(res.json()["id"])
    url = f"/crm/contracts/{contract}/visits"
    clocked_on(c, url, minutes, hourly_cost_cents=hourly_cost_cents, day=today.isoformat())
    return contract


def clocked(
    c: TestClient, db: Session, agent_id: str, arrived: datetime, left: datetime | None
) -> str:
    """A visit of the company's first contract (made when there is none) for this agent, clocked
    at these instants (``left`` None: still there): its id."""
    contracts = c.get("/crm/contracts").json()["items"]
    if contracts:
        contract = str(contracts[0]["id"])
    else:
        client = new_client(c, "Résidence du Parc")
        res = c.post(
            "/crm/contracts",
            json={
                "client_id": client,
                "title": "Entretien des parties communes",
                "annual_price_cents": 600_000,
                "billing": "monthly",
                "starts_on": "2026-01-01",
            },
        )
        assert res.status_code == 201, res.text
        contract = str(res.json()["id"])
    local = arrived.astimezone(PARIS)
    body = {
        "day": local.date().isoformat(),
        "start_time": local.strftime("%H:%M"),
        "duration_minutes": 60,
        "agent_ids": [agent_id],
    }
    res = c.post(f"/crm/contracts/{contract}/visits", json=body)
    assert res.status_code == 201, res.text
    visit = str(res.json()["id"])
    res = c.put(
        f"/crm/visits/{visit}/clock/{agent_id}",
        json={
            "arrived_at": arrived.astimezone(UTC).isoformat(),
            "left_at": left.astimezone(UTC).isoformat() if left else None,
        },
    )
    assert res.status_code == 200, res.text
    return visit


# ---------- lot 4 « Logistique » (ADR-061) -------------------------------------------------


def new_product(
    c: TestClient, name: str = "Sac poubelle 90 l", unit: str = "rouleau", **fields: object
) -> str:
    """An article of the stock (a product, 4,50 € by default): its id."""
    body: dict[str, object] = {"name": name, "unit": unit, "cost_cents": 450, **fields}
    res = c.post("/crm/products", json=body)
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def product(c: TestClient, product_id: str) -> dict[str, object]:
    """The article as ``GET /crm/products`` gives it."""
    found = [p for p in c.get("/crm/products").json() if p["id"] == product_id]
    assert found, product_id
    return dict(found[0])


def new_supplier(c: TestClient, name: str = "Hygiène Pro", **fields: object) -> str:
    """A supplier of the company (lot 4): its id."""
    body = {"name": name, "email": "commandes@hygiene-pro.fr", "delay_days": 3, **fields}
    res = c.post("/crm/suppliers", json=body)
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


class PdfFake:
    """The PDF conversion of a Word (bon de commande): a real one-page PDF, or the error given."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def convert(self, docx: bytes) -> bytes:
        return ArchiveFake(self.error).convert_archive(docx)


def placed_order(
    c: TestClient, lines: Sequence[tuple[str | None, str, int]], **fields: object
) -> str:
    """An order to « Hygiène Pro », to the depot unless told, with the lines (article or None,
    quantity, price): placed, its id. A line without an article is « Gants nitrile » by the box."""
    supplier = new_supplier(c)
    body: dict[str, object] = {"supplier_id": supplier, "destination": "depot", **fields}
    res = c.post(
        "/crm/orders",
        json={k: body[k] for k in ("supplier_id", "destination", "project_id") if k in body},
    )
    assert res.status_code == 201, res.text
    draft = res.json()
    order_id = str(draft["id"])
    known = {p["id"]: p for p in c.get("/crm/products").json()}
    rows = []
    for product_id, quantity, price in lines:
        if product_id is None:
            rows.append(
                {
                    "label": "Gants nitrile",
                    "unit": "boîte",
                    "quantity": quantity,
                    "unit_cost_cents": price,
                }
            )
        else:
            p = known[product_id]
            rows.append(
                {
                    "product_id": product_id,
                    "label": p["name"],
                    "supplier_ref": p["supplier_ref"],
                    "unit": p["unit"],
                    "quantity": quantity,
                    "unit_cost_cents": price,
                }
            )
    res = c.put(
        f"/crm/orders/{order_id}",
        json={**draft, **body, "supplier_id": supplier, "lines": rows},
    )
    assert res.status_code == 200, res.text
    res = c.post(f"/crm/orders/{order_id}/place")
    assert res.status_code == 200, res.text
    return order_id


def contract_for(c: TestClient, name: str = "Résidence Les Pins") -> str:
    """A contract of a new client (lot 4): its id."""
    from tests.api.test_crm_contracts import new_contract

    return str(new_contract(c, new_client(c, name))["id"])


def visit_on(
    c: TestClient, url: str, day: date, agent_ids: Sequence[str] = (), start: str = "08:00"
) -> str:
    """A visit added by hand with ``url`` (a contract's or a work's visits), 60 minutes: its id."""
    body = {
        "day": day.isoformat(),
        "start_time": start,
        "duration_minutes": 60,
        "agent_ids": list(agent_ids),
    }
    res = c.post(url, json=body)
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def next_monday() -> date:
    """The coming Monday (never today): a week of visits all in the future."""
    today = paris_today()
    return today + timedelta(days=7 - today.weekday())
