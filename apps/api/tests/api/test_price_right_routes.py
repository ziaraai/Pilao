"""What an account without the prices gets from the whole API (ADR-066).

The walk goes through every route of the API: a route is either CLOSED (403 ``prices_hidden``) or
answers without any amount of the company. A route added tomorrow is in the walk by itself."""

import io
import json
import re
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AssistantCall,
    AssistantConversation,
    AssistantEntry,
    CrmOrder,
    CrmProduct,
    PriceSheet,
    Quote,
)
from app.main import app
from tests.api.crm_helpers import (
    ALL,
    ArchiveFake,
    Factory,
    PdfFake,
    accepted_quote,
    billing_ready,
    crm_company,
    invoice_client,
    issued,
    new_agent,
    new_invoice,
    new_product,
    paris_today,
    placed_order,
    visit_on,
)
from tests.api.test_crm_contracts import new_contract
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.api.test_pricing import PriceModel, bid_with_prices, read, reader  # noqa: F401
from tests.conftest import FakeQueue, MemoryStorage, Outbox
from tests.documents_helpers import make_docx

# what the company charges, pays or earns: closed, reading and writing
CLOSED = {
    "/crm/quotes",
    "/crm/quotes/{quote_id}",
    "/crm/quotes/{quote_id}/copy",
    "/crm/quotes/{quote_id}/stage",
    "/crm/quotes/{quote_id}/email",
    "/crm/quotes/{quote_id}/send",
    "/crm/quotes/{quote_id}/link",
    "/crm/quotes/{quote_id}/seen",
    "/crm/quotes/{quote_id}/questions/{question_id}/answered",
    "/crm/quotes/{quote_id}/download",
    "/crm/quotes/{quote_id}/contract",
    "/crm/quotes/{quote_id}/project",
    "/crm/quotes/{quote_id}/billing",
    "/crm/quotes/{quote_id}/invoices",
    "/crm/quote-imports",
    "/crm/quote-imports/{import_id}",
    "/crm/quote-imports/{import_id}/read",
    "/crm/quote-imports/{import_id}/save",
    "/crm/billing-settings",
    "/document-settings",  # ADR-090
    "/document-settings/preview",
    "/crm/invoices",
    "/crm/invoices/export.xlsx",
    "/crm/invoices/accounting",
    "/crm/invoices/{invoice_id}",
    "/crm/invoices/{invoice_id}/issue",
    "/crm/invoices/{invoice_id}/file",
    "/crm/invoices/{invoice_id}/download",
    "/crm/invoices/{invoice_id}/payments",
    "/crm/invoices/{invoice_id}/payments/{payment_id}",
    "/crm/invoices/{invoice_id}/cancel",
    "/crm/invoices/{invoice_id}/copy",
    "/crm/invoices/{invoice_id}/email",
    "/crm/invoices/{invoice_id}/send",
    "/crm/invoices/{invoice_id}/reminders",
    "/crm/invoices/{invoice_id}/mark-sent",
    "/crm/contracts/{contract_id}/invoices",
    "/crm/projects/{project_id}/time",
    "/crm/projects/{project_id}/invoices",
    "/crm/requests",  # ADR-095: a request comes with its quote
    "/crm/requests/settings",
    "/crm/requests/{offer_id}",
    "/crm/requests/{offer_id}/files/{file_id}",
    "/crm/requests/{offer_id}/send",
    "/crm/requests/{offer_id}/decline",
    "/crm/suppliers",
    "/crm/suppliers/{supplier_id}",
    "/crm/orders",
    "/crm/orders/prepare",
    "/crm/orders/{order_id}",
    "/crm/orders/{order_id}/place",
    "/crm/orders/{order_id}/terms",
    "/crm/orders/{order_id}/cancel",
    "/crm/orders/{order_id}/receive",
    "/crm/orders/{order_id}/lines/{line_id}/received",
    "/crm/orders/{order_id}/close",
    "/crm/orders/{order_id}/file",
    "/crm/orders/{order_id}/download",
    "/crm/orders/{order_id}/email",
    "/crm/orders/{order_id}/send",
    "/crm/orders/{order_id}/ordered-other",
    "/crm/projects/{project_id}/orders",
    "/crm/stats",
    "/crm/stats.xlsx",
    "/profile/rates",
    "/profile/services",
    "/bids/{bid_id}/contract",
    "/bids/{bid_id}/prices",
    "/bids/{bid_id}/prices/{dce_file_id}/read",
    "/price-sheets/{sheet_id}",
    "/price-sheets/{sheet_id}/export",
    "/bids/{bid_id}/surfaces",
    "/bids/{bid_id}/surfaces/read",
    "/bids/{bid_id}/surfaces/apply",
    "/bids/{bid_id}/quote",
    "/bids/{bid_id}/quote/download",
}
# read by everyone, written with a price in it
CLOSED_WRITES = {("POST", "/crm/contracts"), ("PUT", "/crm/contracts/{contract_id}")}

AGENT_COST, ARTICLE_COST, ARTICLE_PRICE = 1_913, 1_117, 2_223
YEARLY, LUMP, OFFER, ORDERED = 8_341_957, 987_654, 7_654_321, 1_217
FREE = 456_789
AMOUNTS = (AGENT_COST, ARTICLE_COST, ARTICLE_PRICE, YEARLY, LUMP, OFFER, ORDERED, FREE)


def euros(cents: int) -> set[str]:
    """The ways an amount is written in a sentence: 12 345,67 — 12345,67 — 12345.67."""
    whole, rest = divmod(cents, 100)
    spaced = f"{whole:,}"
    return {f"{w},{rest:02d}" for w in (str(whole), *(spaced.replace(",", s) for s in "    "))} | {
        f"{whole}.{rest:02d}"
    }


# identifiers, prints of files and hours: their digits are not amounts, whatever they fall on
NOT_AMOUNTS = re.compile(
    r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}|[0-9a-f]{32,}|\d{4}-\d\d-\d\dT[\d:.]+"
)


def test_the_digits_of_an_identifier_are_not_an_amount() -> None:
    sha = "ab2223cd" * 8
    chance = f"d2223000-1913-4aaa-8bbb-000000001117 {sha} 2026-12-22T21:36:27.222317Z"
    assert amounts_in(chance) == []
    assert amounts_in(f'{chance} "price": 2223') == ["2223"]


def amounts_in(text: str) -> list[str]:
    text = NOT_AMOUNTS.sub("", text)
    written = [w for a in AMOUNTS for w in (str(a), *euros(a))]
    return [w for w in written if w in text]


def filled_keys(value: Any) -> Iterator[str]:
    """The amounts and rates that still hold something, wherever they are."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key.endswith(("_cents", "_bp")) and inner is not None:
                yield key
            yield from filled_keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from filled_keys(inner)


class Company:
    """A company with an amount of its own in every corner of Pilao."""

    def __init__(
        self,
        c: TestClient,
        db: Session,
        queue: FakeQueue,
        make_client: Factory,
        outbox: Outbox,
    ) -> None:
        self.admin = c
        billing_ready(c)
        rates = {"hourly_rate_cents": ARTICLE_PRICE, "labour_cost_cents": AGENT_COST}
        assert c.put("/profile/rates", json=rates).status_code == 200
        listed = [{"name": "Remise en état", "unit": "forfait", "price_cents": LUMP}]
        assert c.put("/profile/services", json={"services": listed}).status_code == 200
        # what the company declares to the buyers is hidden too (ADR-099)
        turnover = {f"revenue_y{n}_cents": YEARLY for n in (1, 2, 3)}
        assert c.put("/profile", json=turnover).status_code == 200
        done = {
            "client_name": "Ville de Lyon",
            "client_type": "public",
            "title": "Écoles",
            "amount_cents": YEARLY,
        }
        assert c.post("/profile/references", json=done).status_code == 201
        self.agent = new_agent(c, "Karim", hourly_cost_cents=AGENT_COST)
        self.product = new_product(
            c, "Détergent", "litre", cost_cents=ARTICLE_COST, price_cents=ARTICLE_PRICE
        )
        c.post(f"/crm/products/{self.product}/count", json={"quantity": "3"})
        self.client = invoice_client(c)
        self.contract = str(new_contract(c, self.client, annual_price_cents=YEARLY)["id"])
        self.visit = visit_on(
            c, f"/crm/contracts/{self.contract}/visits", paris_today(), [self.agent]
        )
        used = {"product_id": self.product, "quantity": "1"}
        assert c.post(f"/crm/visits/{self.visit}/usages", json=used).status_code == 201
        line = {
            "label": "Remise en état",
            "unit": "forfait",
            "quantity": "1",
            "price_cents": LUMP,
            "cost_cents": ARTICLE_COST,
        }
        converter = FakeConverter()
        self.quote = accepted_quote(c, queue, converter, self.client, lines=[line])
        self.project = str(c.post(f"/crm/quotes/{self.quote}/project").json()["id"])
        visit_on(c, f"/crm/projects/{self.project}/visits", paris_today(), [self.agent])
        free = {"label": "Vitres", "unit": "u", "quantity": "1", "price_cents": FREE}
        self.invoice = new_invoice(c, self.client, [{**free, "vat_bp": 2000}])
        issued(c, self.invoice)
        queue.drain_invoice_files(ArchiveFake())
        self.draft = new_invoice(c, self.client, [{**free, "vat_bp": 2000}])
        self.order = placed_order(c, [(self.product, "4", ORDERED)], project_id=self.project)
        queue.drain_order_files(PdfFake())
        self.supplier = str(c.get("/crm/suppliers").json()[0]["id"])
        self.bid = bid_with_prices(c, queue)
        self.sheet = str(read(c, queue, self.bid)["id"])
        c.post(f"/price-sheets/{self.sheet}/export", json={})
        assert (
            c.patch(
                f"/bids/{self.bid}", json={"status": "won", "submitted_amount_cents": OFFER}
            ).status_code
            == 200
        )
        self.dce_file = str(c.get(f"/bids/{self.bid}/dce").json()[0]["files"][0]["id"])
        # a machine's notice given to fill the profile (ADR-101), not saved yet
        notice = ("notice.docx", make_docx([("Normal", "Autolaveuse Nilfisk SC401")]))
        given = c.post("/profile/reads", data={"kind": "equipment"}, files={"files": notice})
        assert given.status_code == 201, given.text
        self.read = str(given.json()["id"])
        self.blind = colleague_of(c, make_client, outbox, sees_prices=False)
        # a conversation with the assistant (ADR-069) from when this account saw the prices
        self.talk = str(
            self.blind.post("/assistant/conversations", json={"channel": "text"}).json()["id"]
        )
        asked = AssistantEntry(
            org_id=db.get_one(Quote, uuid.UUID(self.quote)).org_id,
            conversation_id=uuid.UUID(self.talk),
            kind="assistant",
            text="Le devis est à 9 876,54 € HT.",
            cards=[
                {
                    "kind": "quote",
                    "id": self.quote,
                    "title": "Remise en état",
                    "detail": "9 876,54 € HT",
                    "href": f"/crm/devis/{self.quote}",
                }
            ],
        )
        db.add(asked)
        db.flush()
        # and the live conversation (ADR-073) in which it was said
        call = AssistantCall(
            org_id=asked.org_id,
            user_id=db.get_one(AssistantConversation, asked.conversation_id).user_id,
            conversation_id=asked.conversation_id,
            number="conv_1",
            turn=1,
            answer_id=asked.id,
        )
        db.add(call)
        db.commit()
        self.call = str(call.id)

    def url(self, path: str) -> str:
        """The route's address, with the company's own things in it."""
        known = {
            "client_id": self.client,
            "contract_id": self.contract,
            "project_id": self.project,
            "visit_id": self.visit,
            "quote_id": self.quote,
            "invoice_id": self.invoice,
            "order_id": self.order,
            "supplier_id": self.supplier,
            "product_id": self.product,
            "agent_id": self.agent,
            "bid_id": self.bid,
            "sheet_id": self.sheet,
            "dce_file_id": self.dce_file,
            "read_id": self.read,
            "conversation_id": self.talk,
            "call_id": self.call,
            "version": "1",
        }
        for name in [p[1:].split("}")[0] for p in path.split("/") if p.startswith("{")]:
            path = path.replace(f"{{{name}}}", known.get(name, str(uuid.uuid4())))
        return path


@pytest.fixture
def company(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    queue: FakeQueue,
    storage: MemoryStorage,
    reader: PriceModel,  # noqa: F811
) -> Company:
    c = crm_company(make_client, outbox, db, modules=(*ALL, "demandes", "assistant"))
    return Company(c, db, queue, make_client, outbox)


def routes() -> list[tuple[str, str]]:
    """Every route of a company's API: the administration has its own accounts, the sign-in,
    the agent's page and the client's page of a quote have no company account. ``/_test`` is what other tests add to the app when
    they run in the same process."""
    return [
        (method.upper(), path)
        for path, item in app.openapi()["paths"].items()
        for method in item
        if not path.startswith(("/admin", "/dce-desk", "/auth", "/agent", "/quote-page", "/_test"))
    ]


# the State's register of companies: nothing of the company in it
OUTSIDE = {
    "/crm/companies/search",
    "/companies/lookup",
    "/companies/search",
    # a client's own page (ADR-095): its address is the key, no account is read there
    "/client-requests/towns",
    "/client-requests/{token}",
}
# the query of the routes that need one
QUERY = {
    "/crm/payroll": f"?month={paris_today():%Y-%m}",
    "/crm/payroll.xlsx": f"?month={paris_today():%Y-%m}",
    "/crm/visits": f"?from={paris_today()}&to={paris_today()}",
    "/crm/picks": f"?day={paris_today()}",
}
# amounts a buyer published, or the range of the watch
DECLARED = {
    "estimated_amount_cents",
    "published_amount_cents",
    "published_yearly_cents",
    "min_amount_cents",
    "max_amount_cents",
}


def test_an_account_without_the_prices_gets_no_amount_anywhere(company: Company) -> None:
    hidden, shown, unread, empty = [], [], [], set()
    for method, path in routes():
        closed = path in CLOSED or (method, path) in CLOSED_WRITES
        if (method != "GET" and not closed) or path in OUTSIDE:
            continue
        url = company.url(path) + QUERY.get(path, "")
        res = company.blind.request(method, url)
        refused = res.status_code == 403 and res.json()["error"]["code"] == "prices_hidden"
        if closed and not refused:
            hidden.append((method, path, res.status_code))
        elif not closed and res.status_code == 403:
            unread.append((method, path, res.text[:80]))
        elif not closed and res.headers.get("content-type", "").startswith("application/json"):
            kept = [k for k in filled_keys(res.json()) if k not in DECLARED]
            if res.status_code != 200:
                empty.add(path)
            if kept or amounts_in(res.text):
                shown.append((method, path, kept, amounts_in(res.text)))
    assert hidden == [], "these routes should be closed"
    assert shown == [], "these answers hold an amount"
    # the answers this company has nothing for: none of them is about the CRM or a price
    assert not [p for p in empty if p.startswith("/crm")]
    # (« content » and « workbook » of a price file: closed too, tests/api/test_file_view.py)
    # (the preparation and the reading of a memoir: they say no more than its text, open too)
    assert len(empty) <= 30, sorted(empty)
    # what stays forbidden is the administrators' part, never the prices
    assert {p for _, p, _ in unread} <= {"/organization/data-requests"}


def test_the_assistant_gives_no_amount_without_the_prices(company: Company) -> None:
    """Every tool, on every record of the company (ADR-069): the model of an account without the
    prices is given none, so it cannot say any."""
    records = {
        "client": company.client,
        "contract": company.contract,
        "project": company.project,
        "quote": company.quote,
        "invoice": company.invoice,
        "order": company.order,
        "bid": company.bid,
        "agent": company.agent,
        "product": company.product,
    }
    calls: list[tuple[str, dict[str, Any]]] = [
        ("read", {"what": f"r-{uuid.UUID(i).hex[:8]}", "kind": kind}) for kind, i in records.items()
    ]
    calls += [("list", {"kind": k}) for k in records if k not in ("agent", "product")]
    calls += [
        ("find", {"what": "Remise en état"}),
        ("planning", {}),
        ("to_do", {}),
        ("figures", {}),
        ("hours", {}),
        ("stock", {}),
        ("price_list", {}),
        ("draft_invoice", {"what": "Remise en état", "basis": "time"}),
    ]

    def priced(c: TestClient, talk: str) -> set[str]:
        """The calls that answer with an amount: one of the company's, or a total in euros."""
        out = set()
        for name, args in calls:
            res = c.post(
                f"/assistant/conversations/{talk}/tools", json={"name": name, "args": args}
            )
            assert res.status_code == 200, res.text
            if amounts_in(res.text) or "€" in res.text:
                out.add(f"{name} {args.get('kind', '')}".strip())
        return out

    assert priced(company.blind, company.talk) == set()
    own = str(company.admin.post("/assistant/conversations", json={"channel": "text"}).json()["id"])
    # the same calls do answer with amounts for an account that sees them
    assert {
        "read contract",
        "read project",
        "read quote",
        "read invoice",
        "read order",
        "list contract",
        "list quote",
        "list invoice",
        "list order",
        "figures",
        "price_list",
    } - priced(company.admin, own) == set()


def test_no_open_route_changes_a_price(company: Company) -> None:
    """The routes that write and stay open are known: a new one is looked at, then listed."""
    writes = {
        (m, p) for m, p in routes() if m != "GET" and p not in CLOSED and p.startswith("/crm")
    } - CLOSED_WRITES
    with_amounts = []
    schemas = app.openapi()["components"]["schemas"]
    for method, path in sorted(writes):
        body = app.openapi()["paths"][path][method.lower()].get("requestBody")
        if body and "_cents" in json.dumps(
            [
                schemas[ref.rsplit("/", 1)[1]]
                for ref in _refs(body)
                if ref.rsplit("/", 1)[1] in schemas
            ]
        ):
            with_amounts.append((method, path))
    # these keep the amounts they had (the tests below)
    assert with_amounts == [
        ("POST", "/crm/agents"),
        ("POST", "/crm/products"),
        ("PUT", "/crm/agents/{agent_id}"),
        ("PUT", "/crm/products/{product_id}"),
    ]


def _refs(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, inner in value.items():
            if key == "$ref":
                yield inner
            else:
                yield from _refs(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _refs(inner)


def test_an_administrator_still_reads_everything(company: Company) -> None:
    c = company.admin
    assert c.get(f"/crm/contracts/{company.contract}").json()["annual_price_cents"] == YEARLY
    assert c.get("/crm/agents").json()[0]["hourly_cost_cents"] == AGENT_COST
    assert c.get(f"/bids/{company.bid}").json()["submitted_amount_cents"] == OFFER
    assert c.get("/crm/stats").status_code == 200
    kinds = {t["kind"] for t in c.get("/crm/dashboard").json()["todo"]}
    assert "won_without_contract" in kinds


def test_an_agent_edited_without_the_prices_keeps_its_cost(company: Company) -> None:
    c, agent = company.blind, company.agent
    seen = c.get("/crm/agents").json()[0]
    assert seen["hourly_cost_cents"] is None
    body = {**seen, "name": "Karim B.", "hourly_cost_cents": None}
    assert c.put(f"/crm/agents/{agent}", json=body).json()["name"] == "Karim B."
    assert company.admin.get("/crm/agents").json()[0]["hourly_cost_cents"] == AGENT_COST
    c.put(f"/crm/agents/{agent}", json={**body, "hourly_cost_cents": 1})  # by hand: ignored
    assert company.admin.get("/crm/agents").json()[0]["hourly_cost_cents"] == AGENT_COST
    made = c.post("/crm/agents", json={"name": "Léa", "hourly_cost_cents": 5}).json()
    listed = {a["id"]: a for a in company.admin.get("/crm/agents").json()}
    assert listed[made["id"]]["hourly_cost_cents"] is None  # « à compléter » by the manager


def test_an_article_edited_without_the_prices_keeps_them(company: Company, db: Session) -> None:
    c, path = company.blind, f"/crm/products/{company.product}"
    seen = next(p for p in c.get("/crm/products").json() if p["id"] == company.product)
    assert seen["cost_cents"] is None and seen["price_cents"] is None
    body = {"name": "Détergent sols", "unit": "litre", "cost_cents": 0, "price_cents": None}
    assert c.put(path, json=body).status_code == 200
    kept = db.scalars(select(CrmProduct).where(CrmProduct.id == uuid.UUID(company.product))).one()
    db.refresh(kept)
    assert (kept.name, kept.cost_cents, kept.price_cents) == (
        "Détergent sols",
        ARTICLE_COST,
        ARTICLE_PRICE,
    )
    made = c.post("/crm/products", json={"name": "Raclette", "unit": "u", "cost_cents": 900})
    new = db.get_one(CrmProduct, uuid.UUID(made.json()["id"]))
    assert (new.cost_cents, new.price_cents) == (0, None)


def test_a_dossier_edited_without_the_prices_keeps_the_offer(company: Company) -> None:
    path = f"/bids/{company.bid}"
    res = company.blind.patch(path, json={"title": "Écoles", "submitted_amount_cents": None})
    assert res.status_code == 200 and res.json()["submitted_amount_cents"] is None
    kept = company.admin.get(path).json()
    assert (kept["title"], kept["submitted_amount_cents"]) == ("Écoles", OFFER)


def test_the_files_of_the_prices_do_not_leave(company: Company, db: Session) -> None:
    quote = db.get_one(Quote, uuid.UUID(company.quote))
    order = db.get_one(CrmOrder, uuid.UUID(company.order))
    sheet = db.get_one(PriceSheet, uuid.UUID(company.sheet))
    invoice = company.admin.get("/files").json()
    files = [quote.docx_file_id, quote.file_id, order.docx_file_id, sheet.filled_file_id]
    names = {f["id"]: f["filename"] for f in invoice}
    files += [uuid.UUID(i) for i, name in names.items() if name.startswith("Facture")]
    assert len([f for f in files if f is not None]) >= 5
    listed = {f["id"] for f in company.blind.get("/files", params={"limit": 200}).json()}
    for file_id in files:
        if file_id is None:
            continue
        assert str(file_id) not in listed
        for method, path in (
            ("GET", f"/files/{file_id}"),
            ("GET", f"/files/{file_id}/download-url"),
            ("GET", f"/files/{file_id}/view"),
            ("GET", f"/files/{file_id}/pages/1"),
            ("DELETE", f"/files/{file_id}"),
        ):
            res = company.blind.request(method, path)
            assert res.status_code == 403 and res.json()["error"]["code"] == "prices_hidden"
        assert company.admin.get(f"/files/{file_id}/download-url").status_code == 200
    # the documents received stay readable
    dce = company.blind.get(f"/bids/{company.bid}/dce").json()[0]["files"]
    assert dce and company.blind.get(f"/files/{dce[0]['file_id']}/download-url").status_code == 200


def test_the_payroll_file_holds_hours_only(company: Company) -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    hours = {
        "arrived_at": (now - timedelta(hours=2)).isoformat(),
        "left_at": (now - timedelta(hours=1)).isoformat(),
    }
    clock = f"/crm/visits/{company.visit}/clock/{company.agent}"
    assert company.blind.put(clock, json=hours).status_code == 200
    res = company.blind.get(f"/crm/payroll.xlsx?month={paris_today():%Y-%m}")
    assert res.status_code == 200
    cells = [
        str(cell)
        for sheet in load_workbook(io.BytesIO(res.content))
        for row in sheet.iter_rows(values_only=True)
        for cell in row
        if cell is not None
    ]
    assert "Karim" in " ".join(cells) and not amounts_in(" ".join(cells))


def test_the_crm_dashboard_keeps_what_the_person_can_do(company: Company) -> None:
    every = {t["kind"] for t in company.admin.get("/crm/dashboard").json()["todo"]}
    mine = {t["kind"] for t in company.blind.get("/crm/dashboard").json()["todo"]}
    prices = {
        "quote_follow_up",
        "quote_expiring",
        "quote_accepted",
        "quote_refused",
        "quote_question",
        "won_without_contract",
        "invoice_ready",
        "invoice_late",
        "project_to_invoice",
        "stock_to_order",
        "order_late",
    }
    assert mine == every - prices and every & prices
