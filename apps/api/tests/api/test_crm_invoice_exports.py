"""The exports of the CRM invoices (lot 3, ADR-060): the list in Excel, and the accountant's
file (sales per rate and payments) in Excel or CSV."""

import io

from openpyxl import load_workbook
from sqlalchemy.orm import Session

from tests.api.crm_helpers import (
    Factory,
    billing_ready,
    crm_company,
    invoice_client,
    issued,
    new_invoice,
    paris_today,
)
from tests.conftest import Outbox


def test_the_accountant_gets_one_line_per_invoice_and_rate(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    pay = {"paid_on": paris_today().isoformat(), "amount_cents": 5_000, "method": "cheque"}
    assert c.post(f"/crm/invoices/{inv['id']}/payments", json=pay).status_code == 201
    span = {"from": paris_today().replace(day=1).isoformat(), "to": paris_today().isoformat()}
    res = c.get("/crm/invoices/accounting", params={**span, "format": "xlsx"})
    assert res.status_code == 200, res.text
    assert "comptabilite-" in res.headers["content-disposition"]
    book = load_workbook(io.BytesIO(res.content))
    assert book.sheetnames == ["Ventes", "Encaissements"]
    rows = list(book["Ventes"].iter_rows(values_only=True))
    assert rows[0] == (
        "Date",
        "Numéro",
        "Type",
        "Client",
        "SIREN du client",
        "Taux de TVA",
        "Base HT",
        "TVA",
        "TTC",
    )
    assert [r[5:] for r in rows[1:]] == [(0.2, 100.0, 20.0, 120.0), (0.1, 50.0, 5.0, 55.0)]
    assert rows[1][1:5] == (inv["number"], "Facture", "Résidence Les Tilleuls", "732829320")
    assert list(book["Encaissements"].iter_rows(values_only=True))[1][1:] == (
        inv["number"],
        "Résidence Les Tilleuls",
        50.0,
        "Chèque",
    )
    csv = c.get("/crm/invoices/accounting", params={**span, "format": "csv", "part": "sales"})
    assert csv.headers["content-type"].startswith("text/csv")
    assert "ventes-" in csv.headers["content-disposition"]
    assert csv.content.startswith(b"\xef\xbb\xbfDate;Num")
    assert ";100,00;20,00;120,00" in csv.content.decode("utf-8-sig")
    pay_csv = c.get(
        "/crm/invoices/accounting", params={**span, "format": "csv", "part": "payments"}
    )
    assert "encaissements-" in pay_csv.headers["content-disposition"]
    assert ";50,00;Chèque" in pay_csv.content.decode("utf-8-sig")


def test_a_credit_note_is_negative_for_the_accountant(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    assert c.post(f"/crm/invoices/{inv['id']}/cancel").status_code == 201
    span = {"from": paris_today().isoformat(), "to": paris_today().isoformat(), "format": "xlsx"}
    book = load_workbook(io.BytesIO(c.get("/crm/invoices/accounting", params=span).content))
    rows = list(book["Ventes"].iter_rows(values_only=True))[1:]
    assert [(r[2], r[8]) for r in rows] == [
        ("Facture", 120.0),
        ("Facture", 55.0),
        ("Avoir", -120.0),
        ("Avoir", -55.0),
    ]


def test_drafts_are_not_for_the_accountant(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    new_invoice(c, invoice_client(c))
    span = {"from": "2026-01-01", "to": paris_today().isoformat(), "format": "xlsx"}
    book = load_workbook(io.BytesIO(c.get("/crm/invoices/accounting", params=span).content))
    assert book["Ventes"].max_row == 1


def test_the_period_is_a_year_at_most(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    res = c.get("/crm/invoices/accounting", params={"from": "2025-01-01", "to": "2026-12-31"})
    assert res.status_code == 422 and res.json()["error"]["code"] == "bad_range"
    res = c.get("/crm/invoices/accounting", params={"from": "2026-12-31", "to": "2026-01-01"})
    assert res.status_code == 422 and res.json()["error"]["code"] == "bad_range"


def test_the_list_exports_to_excel(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    new_invoice(c, invoice_client(c), title="Vitres")
    res = c.get("/crm/invoices/export.xlsx")
    assert res.status_code == 200, res.text
    assert "factures.xlsx" in res.headers["content-disposition"]
    sheet = load_workbook(io.BytesIO(res.content)).active
    assert sheet is not None
    assert [cell.value for cell in sheet[1]] == [
        "Numéro",
        "État",
        "Client",
        "Objet",
        "Date",
        "Échéance",
        "TTC",
        "Reste à payer",
    ]
    assert sheet["B2"].value == "Brouillon" and sheet["D2"].value == "Vitres"
    assert sheet["G2"].value == 175.0


def test_exports_stay_in_their_company(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    issued(c, new_invoice(c, invoice_client(c)))
    c2 = crm_company(make_client, outbox, db, n=2)
    span = {"from": paris_today().replace(day=1).isoformat(), "to": paris_today().isoformat()}
    book = load_workbook(
        io.BytesIO(c2.get("/crm/invoices/accounting", params={**span, "format": "xlsx"}).content)
    )
    assert book["Ventes"].max_row == 1
    sheet = load_workbook(io.BytesIO(c2.get("/crm/invoices/export.xlsx").content)).active
    assert sheet is not None and sheet.max_row == 1


def test_exports_need_the_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("veille", "reponse"))
    assert c.get("/crm/invoices/export.xlsx").json()["error"]["code"] == "module_disabled"
