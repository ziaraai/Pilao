"""« Devis et factures » (ADR-090): how the company's documents look, how they are numbered,
what a new quote starts with."""

import io
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfWriter
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.models import CrmContract, CrmInvoice, Quote
from app.exports.pdf import get_pdf_converter
from app.main import app
from tests.api.crm_helpers import (
    BILLING,
    Factory,
    billing_ready,
    crm_company,
    downloaded_crm,
    invoice_client,
    issued,
    new_client,
    new_invoice,
    paris_today,
)
from tests.api.test_crm_contracts import contract_body, new_contract
from tests.api.test_crm_orders import draft_with_line
from tests.api.test_crm_quotes import lump, new_quote, stage
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, MemoryStorage, Outbox
from tests.exports.test_quote_docx import text_of

YEAR = paris_today().year
PATH = "/document-settings"


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db)


def body(c: TestClient, **changes: Any) -> dict[str, Any]:
    """The settings as the screen sends them back, with these changes."""
    now = c.get(PATH).json()
    series = {
        name: {"prefix": now[name]["prefix"], "next": None}
        for name in ("quote", "invoice", "credit", "order", "contract")
    }
    kept = {k: v for k, v in now.items() if k not in series}
    out: dict[str, Any] = {**kept, **series}
    for name, value in changes.items():
        out[name] = {**out[name], **value} if name in series else value
    return out


def save(c: TestClient, **changes: Any) -> dict[str, Any]:
    res = c.put(PATH, json=body(c, **changes))
    assert res.status_code == 200, res.text
    return dict(res.json())


def refused(c: TestClient, **changes: Any) -> str:
    res = c.put(PATH, json=body(c, **changes))
    assert res.status_code == 422, res.text
    said = res.json()
    return str(said["error"]["message"] if "error" in said else said["detail"][0]["msg"])


def test_what_a_company_starts_with(c: TestClient) -> None:
    s = c.get(PATH).json()
    assert (s["template"], s["line_numbers"], s["section_totals"]) == ("classique", True, True)
    assert (s["number_year"], s["number_digits"], s["number_separator"]) == ("yyyy", 4, "-")
    assert s["quote"] == {"prefix": "D", "next": 1, "next_number": f"D-{YEAR}-0001",
                          "last_number": None, "follows": None}  # fmt: skip
    assert s["invoice"]["next_number"] == f"F-{YEAR}-0001"
    assert s["credit"]["next_number"] == f"AV-{YEAR}-0001"
    assert s["order"]["next_number"] == f"BC-{YEAR}-0001"
    assert s["contract"]["next_number"] == f"C-{YEAR}-0001"
    assert (s["quote_validity_days"], s["quote_vat_bp"], s["quote_deposit_bp"]) == (30, 2000, 0)
    assert s["quote_terms"] is None and s["payment_methods"] is None


def test_the_quotes_start_where_the_company_says(c: TestClient) -> None:
    client = new_client(c, "Résidence Les Tilleuls")
    old = new_quote(c, client)
    assert old["number"] == f"D-{YEAR}-0001"
    s = save(c, number_digits=3, quote={"prefix": "eg", "next": 119})
    assert s["quote"]["next_number"] == f"EG-{YEAR}-119"
    assert new_quote(c, client)["number"] == f"EG-{YEAR}-119"
    assert new_quote(c, client)["number"] == f"EG-{YEAR}-120"
    # a quote keeps the number it was given, whatever the settings become
    assert c.get(f"/crm/quotes/{old['id']}").json()["number"] == f"D-{YEAR}-0001"
    s = c.get(PATH).json()["quote"]
    assert s["last_number"] == f"EG-{YEAR}-120" and s["next"] == 121


def test_a_number_already_passed_is_refused(c: TestClient) -> None:
    client = new_client(c, "Résidence Les Tilleuls")
    save(c, quote={"next": 50})
    new_quote(c, client)
    message = refused(c, quote={"next": 50})
    assert f"D-{YEAR}-0050" in message
    assert save(c, quote={"next": 51})["quote"]["next"] == 51


def test_the_number_typed_leads_until_the_settings_say_otherwise(c: TestClient) -> None:
    client = new_client(c, "Résidence Les Tilleuls")
    new_quote(c, client, number="EG-2026-118")
    s = c.get(PATH).json()["quote"]
    assert (s["next_number"], s["follows"]) == ("EG-2026-119", "EG-2026-118")
    save(c, template="moderne")  # something else: the numbers are left alone
    assert new_quote(c, client)["number"] == "EG-2026-119"
    s = save(c, quote={"prefix": "DEV", "next": 200})["quote"]
    assert (s["next_number"], s["follows"]) == (f"DEV-{YEAR}-0200", None)
    assert new_quote(c, client)["number"] == f"DEV-{YEAR}-0200"


def test_the_number_proposed_sent_back_is_the_one_of_the_series(
    c: TestClient, queue: FakeQueue, converter: FakeConverter
) -> None:
    """A dossier's page fills the field with the number proposed, and sends it."""
    client = new_client(c, "Résidence Les Tilleuls")
    proposed = save(c, quote={"prefix": "DEV", "next": 118})["quote"]["next_number"]
    quote = new_quote(c, client, number=proposed)
    assert quote["number"] == quote["proposed_number"] == f"DEV-{YEAR}-0118"
    s = c.get(PATH).json()["quote"]
    assert (s["next"], s["last_number"], s["follows"]) == (119, proposed, None)
    # its own number typed afterwards: the one of the series stays, to come back to
    queue.drain_quotes(converter)
    fields = {"client_id": client, "title": "Vitres", "lines": [lump(100)], "number": "EG-2026-7"}
    renamed = c.put(f"/crm/quotes/{quote['id']}", json=fields)
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["proposed_number"] == proposed


def test_a_quote_with_its_own_number_takes_none_of_the_series(c: TestClient) -> None:
    client = new_client(c, "Résidence Les Tilleuls")
    save(c, quote={"next": 119})
    own = new_quote(c, client, number="2019/45")
    assert own["proposed_number"] is None
    c.delete(f"/crm/quotes/{own['id']}")
    mine = new_quote(c, client, number="VIEUX")
    save(c, quote={"next": 119})  # « VIEUX » no longer leads
    assert new_quote(c, client)["number"] == f"D-{YEAR}-0119"  # no hole
    # its own number erased: the next one of the series
    changed = c.put(
        f"/crm/quotes/{mine['id']}",
        json={"client_id": client, "title": "Vitres", "lines": [lump(100)], "number": ""},
    )
    assert changed.status_code in (200, 202, 409), changed.text


def test_an_emptied_number_takes_the_next_one(
    c: TestClient, queue: FakeQueue, converter: FakeConverter
) -> None:
    client = new_client(c, "Résidence Les Tilleuls")
    mine = new_quote(c, client, number="VIEUX")
    queue.drain_quotes(converter)
    fields = {"client_id": client, "title": "Vitres", "lines": [lump(100)], "number": ""}
    changed = c.put(f"/crm/quotes/{mine['id']}", json=fields)
    assert changed.status_code == 200, changed.text
    assert changed.json()["number"] == f"D-{YEAR}-0001"


def test_invoices_credits_and_orders_follow_their_settings(c: TestClient, db: Session) -> None:
    billing_ready(c)
    cl = invoice_client(c)
    save(
        c,
        number_year="yy",
        invoice={"prefix": "FAC", "next": 42},
        credit={"prefix": "A", "next": 7},
        order={"prefix": "CDE"},
    )
    yy = f"{YEAR % 100:02d}"
    bill = issued(c, new_invoice(c, cl))
    assert bill["number"] == f"FAC-{yy}-0042"
    res = c.post(f"/crm/invoices/{bill['id']}/cancel")
    assert res.status_code in (200, 201), res.text
    credit = db.scalar(select(CrmInvoice.number).where(CrmInvoice.kind == "credit"))
    assert credit == f"A-{yy}-0007"
    assert c.post(f"/crm/orders/{draft_with_line(c)}/place").json()["number"] == f"CDE-{yy}-0001"
    assert c.get("/crm/billing-settings").json()["next_number"] == f"FAC-{yy}-0043"
    assert f"FAC-{yy}-0042" in refused(c, invoice={"next": 42})
    # the billing settings, saved apart, leave the numbering alone
    c.put("/crm/billing-settings", json=BILLING)
    assert c.get(PATH).json()["invoice"]["next_number"] == f"FAC-{yy}-0043"


def test_contracts_follow_their_settings_and_keep_their_number(c: TestClient) -> None:
    client = new_client(c, "Résidence Les Tilleuls")
    before = new_contract(c, client)
    assert before["number"] == f"C-{YEAR}-0001"
    assert save(c)["contract"] == {
        "prefix": "C",
        "next": 2,
        "next_number": f"C-{YEAR}-0002",
        "last_number": f"C-{YEAR}-0001",
        "follows": None,
    }
    out = save(c, contract={"prefix": "ct", "next": 45}, number_year="yy", number_digits=3)
    assert out["contract"]["next_number"] == f"CT-{YEAR % 100}-045"
    assert new_contract(c, client)["number"] == f"CT-{YEAR % 100}-045"
    assert new_contract(c, client)["number"] == f"CT-{YEAR % 100}-046"
    # the one made before keeps its own, saved again or emptied
    path = f"/crm/contracts/{before['id']}"
    for number in (before["number"], "ENT-7", ""):
        res = c.put(path, json=contract_body(client, number=number))
        assert res.status_code == 200, res.text
        assert res.json()["number"] == (number or before["number"])
        assert res.json()["proposed_number"] == before["number"]
    assert refused(c, contract={"next": 46}) == (
        f"Le numéro CT-{YEAR % 100}-046 est déjà donné : choisissez un numéro plus grand."
    )


def test_a_contract_jumps_over_a_number_typed_by_hand(c: TestClient) -> None:
    client = new_client(c, "Résidence Les Tilleuls")
    new_contract(c, client, number=f"c-{YEAR}-0002")
    assert c.get(PATH).json()["contract"]["next_number"] == f"C-{YEAR}-0003"
    assert new_contract(c, client)["number"] == f"C-{YEAR}-0003"


def test_contracts_without_the_year_go_on_from_one_year_to_the_next(
    c: TestClient, db: Session
) -> None:
    client = new_client(c, "Résidence Les Tilleuls")
    new_contract(c, client)
    new_contract(c, client)
    was = func.replace(CrmContract.base_number, str(YEAR), str(YEAR - 1))
    db.execute(update(CrmContract).values(year=YEAR - 1, base_number=was))
    db.commit()
    assert new_contract(c, client)["number"] == f"C-{YEAR}-0001"  # a year of its own
    assert save(c, number_year="none")["contract"]["next_number"] == "C-0003"
    assert new_contract(c, client)["number"] == "C-0003"


def test_without_the_year_the_series_goes_on_forever(c: TestClient, db: Session) -> None:
    client = new_client(c, "Résidence Les Tilleuls")
    new_quote(c, client)
    db.execute(update(Quote).values(year=YEAR - 1, seq=8, base_number="D-0008"))
    db.commit()
    assert c.get(PATH).json()["quote"]["next_number"] == f"D-{YEAR}-0001"
    assert save(c, number_year="none")["quote"]["next_number"] == "D-0009"
    assert new_quote(c, client)["number"] == "D-0009"


def test_a_number_already_there_is_jumped_over(c: TestClient) -> None:
    client = new_client(c, "Résidence Les Tilleuls")
    new_quote(c, client, number=f"D-{YEAR}-0003")
    save(c, quote={"next": 2})
    assert [new_quote(c, client)["number"] for _ in range(2)] == [
        f"D-{YEAR}-0002",
        f"D-{YEAR}-0004",
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"invoice": {"prefix": "AV"}},  # the credit notes' own
        {"quote": {"prefix": "D/"}},
        {"number_separator": "", "order": {"prefix": "BC2"}},
        {"number_year": "none", "quote": {"prefix": ""}},
        {"quote": {"next": 0}},
        {"number_digits": 2},
        {"template": "autre"},
        {"quote_deposit_bp": 10_001},
    ],
)
def test_what_cannot_be_is_refused(c: TestClient, changes: dict[str, Any]) -> None:
    assert refused(c, **changes)
    assert c.get(PATH).json()["quote"]["next_number"] == f"D-{YEAR}-0001"


def test_the_refusal_says_which_series(c: TestClient) -> None:
    assert "Numéros des devis" in refused(c, quote={"prefix": "D/"})
    assert "Les avoirs et les factures" in refused(c, invoice={"prefix": "av"})


def test_a_new_quote_starts_with_the_company_s_terms(
    c: TestClient, queue: FakeQueue, converter: FakeConverter, storage: MemoryStorage
) -> None:
    c.put("/crm/billing-settings", json=BILLING)
    save(
        c,
        quote_validity_days=60,
        quote_vat_bp=1000,
        quote_deposit_bp=3000,
        quote_terms="Solde à réception de la facture.",
        payment_methods="virement, chèque",
    )
    client = new_client(c, "Résidence Les Tilleuls", address_line="1 place Bellecour",
                        postal_code="69002", city="Lyon")  # fmt: skip
    quote = new_quote(c, client, lump(100_000))
    assert (quote["validity_days"], quote["vat_bp"], quote["deposit_bp"]) == (60, 1000, 3000)
    queue.drain_quotes(converter)
    text = text_of(downloaded_crm(c, storage, quote["id"], "docx"))
    for part in (
        "1 place Bellecour",
        "Total TTC | 1 100,00 €",
        "Acompte 30 % | 330,00 €",
        "Conditions de règlement : Solde à réception de la facture.",
        "Modes de règlement : virement, chèque",
        "IBAN FR76 3000 6000 0112 3456 7890 189",
        "au capital de 10 000 €",
        "RCS Lyon",
    ):
        assert part in text, part
    # what the form says wins
    chosen = new_quote(c, client, validity_days=15, vat_bp=2000, deposit_bp=0)
    assert (chosen["validity_days"], chosen["vat_bp"], chosen["deposit_bp"]) == (15, 2000, 0)


def test_a_company_without_vat_makes_quotes_without_vat(
    c: TestClient, queue: FakeQueue, converter: FakeConverter, storage: MemoryStorage
) -> None:
    c.put("/crm/billing-settings", json={**BILLING, "vat_number": None, "vat_regime": "franchise"})
    quote = new_quote(c, new_client(c, "Résidence Les Tilleuls"), lump(100_000))
    assert quote["vat_bp"] == 0
    queue.drain_quotes(converter)
    text = text_of(downloaded_crm(c, storage, quote["id"], "docx"))
    assert "TVA non applicable, art. 293 B du CGI" in text and "Net à payer | 1 000,00 €" in text


def test_another_look_remakes_the_drafts_and_nothing_else(
    c: TestClient, queue: FakeQueue, converter: FakeConverter, db: Session
) -> None:
    client = new_client(c, "Résidence Les Tilleuls")
    draft, sent = (new_quote(c, client) for _ in range(2))
    queue.drain_quotes(converter)
    assert stage(c, sent["id"], "sent").status_code == 200
    made = dict(db.execute(select(Quote.id, Quote.docx_file_id)).all())  # type: ignore[arg-type]
    calls = converter.calls
    save(c, quote_terms="Comptant")  # nothing of the look: no file to make
    assert not queue.pending_restyles
    save(c, template="epure")
    queue.drain_restyles(converter)
    assert converter.calls == calls + 1
    db.expire_all()
    after = {q.id: q.docx_file_id for q in db.scalars(select(Quote))}
    changed = {str(k) for k in made if made[k] != after[k]}
    assert changed == {draft["id"]}


class Pages:
    """A converter that gives a real page: what LibreOffice would make."""

    def __init__(self) -> None:
        self.seen = b""

    def convert(self, docx: bytes) -> bytes:
        self.seen = docx
        writer = PdfWriter()
        writer.add_blank_page(595, 842)
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()


def test_a_look_is_seen_before_it_is_chosen(c: TestClient, db: Session) -> None:
    billing_ready(c)
    pages = Pages()
    app.dependency_overrides[get_pdf_converter] = lambda: pages
    try:
        for kind, title in (("quote", "DEVIS"), ("invoice", "FACTURE")):
            res = c.post(f"{PATH}/preview", json={**body(c, template="moderne"), "kind": kind})
            assert res.status_code == 200, res.text
            assert res.headers["content-type"] == "image/webp"
            image = Image.open(io.BytesIO(res.content))
            assert image.height > image.width > 600
            text = text_of(pages.seen)
            assert title in text and "Entreprise 1" in text and "Client exemple" in text
    finally:
        app.dependency_overrides.pop(get_pdf_converter, None)
    assert c.get(PATH).json()["template"] == "classique"  # nothing was saved
    assert db.scalar(select(Quote.id)) is None


def test_who_may_see_and_change_them(
    make_client: Factory, outbox: Outbox, db: Session, c: TestClient
) -> None:
    save(c, template="epure")
    without = colleague_of(c, make_client, outbox, sees_prices=False)
    assert without.get(PATH).status_code == 403
    other = crm_company(make_client, outbox, db, n=2, modules=("reponse",))  # no CRM needed
    assert other.get(PATH).json()["template"] == "classique"
    assert save(other, template="moderne")["template"] == "moderne"
    assert c.get(PATH).json()["template"] == "epure"


def test_the_moment_the_settings_lead_is_kept(c: TestClient, db: Session) -> None:
    before = datetime.now(UTC)
    save(c, quote={"prefix": "EG"})
    from app.db.models import OrgBillingSettings

    row = db.scalar(select(OrgBillingSettings))
    assert row is not None and row.quotes_from is not None and row.quotes_from >= before
