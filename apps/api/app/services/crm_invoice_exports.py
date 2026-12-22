"""The exports of the CRM invoices (lot 3, ADR-060): the list in Excel, and the accountant's
file — the sales of a period, one line per invoice and VAT rate, and the payments received — in
Excel or in CSV (« ; », decimal comma, UTF-8 with its BOM, as French office software reads it)."""

import csv
import io
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import CrmClient, CrmInvoice, CrmInvoicePayment
from app.domain.crm_billing import vat_breakdown
from app.schemas.crm_billing import InvoiceFilter
from app.services.crm_invoices import list_invoices

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_DAYS = 366
BAD_RANGE = "Choisissez une période d'un an au plus, la fin après le début."

STATE_LABELS = {
    "draft": "Brouillon",
    "issued": "Émise",
    "sent": "Envoyée",
    "partly_paid": "Payée en partie",
    "paid": "Payée",
    "cancelled": "Annulée",
}
METHOD_LABELS = {
    "transfer": "Virement",
    "cheque": "Chèque",
    "cash": "Espèces",
    "card": "Carte",
    "direct_debit": "Prélèvement",
}
SALES_HEADERS = (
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
PAYMENT_HEADERS = ("Date", "Numéro", "Client", "Montant", "Moyen")
LIST_HEADERS = (
    "Numéro",
    "État",
    "Client",
    "Objet",
    "Date",
    "Échéance",
    "TTC",
    "Reste à payer",
)


@dataclass(frozen=True)
class SaleRow:
    day: date
    number: str
    kind: str  # « Facture » or « Avoir »
    client: str
    siren: str
    vat_bp: int
    base_cents: int
    vat_cents: int


@dataclass(frozen=True)
class PaymentRow:
    day: date
    number: str
    client: str
    amount_cents: int
    method: str  # its French label


def check_range(start: date, end: date) -> None:
    if end < start or (end - start) > timedelta(days=MAX_DAYS - 1):
        raise ApiError(422, "bad_range", BAD_RANGE)


def _buyer(invoice: CrmInvoice, clients: dict[uuid.UUID, CrmClient]) -> tuple[str, str]:
    buyer = (invoice.mentions or {}).get("buyer") or {}
    client = clients.get(invoice.client_id)
    name = str(buyer.get("name") or (client.name if client else ""))
    return name, str(buyer.get("siren") or "")


def sales_rows(db: Session, org_id: uuid.UUID, start: date, end: date) -> list[SaleRow]:
    """The invoices and credit notes issued in the period (a cancelled invoice too: its
    credit note offsets it), one line per VAT rate."""
    invoices = db.scalars(
        select(CrmInvoice)
        .where(
            CrmInvoice.org_id == org_id,
            CrmInvoice.status != "draft",
            CrmInvoice.issued_on.between(start, end),
        )
        .order_by(CrmInvoice.issued_on, CrmInvoice.series.desc(), CrmInvoice.seq)
    ).all()
    clients = {c.id: c for c in db.scalars(select(CrmClient).where(CrmClient.org_id == org_id))}
    rows: list[SaleRow] = []
    for invoice in invoices:
        name, siren = _buyer(invoice, clients)
        for rate, base, vat in vat_breakdown(invoice.lines):
            rows.append(
                SaleRow(
                    day=invoice.issued_on or start,
                    number=invoice.number or "",
                    kind="Avoir" if invoice.kind == "credit" else "Facture",
                    client=name,
                    siren=siren,
                    vat_bp=rate,
                    base_cents=base,
                    vat_cents=vat,
                )
            )
    return rows


def payment_rows(db: Session, org_id: uuid.UUID, start: date, end: date) -> list[PaymentRow]:
    rows = db.execute(
        select(CrmInvoicePayment, CrmInvoice)
        .join(CrmInvoice, CrmInvoice.id == CrmInvoicePayment.invoice_id)
        .where(CrmInvoicePayment.org_id == org_id, CrmInvoicePayment.paid_on.between(start, end))
        .order_by(CrmInvoicePayment.paid_on, CrmInvoicePayment.created_at)
    ).all()
    clients = {c.id: c for c in db.scalars(select(CrmClient).where(CrmClient.org_id == org_id))}
    return [
        PaymentRow(
            day=payment.paid_on,
            number=invoice.number or "",
            client=_buyer(invoice, clients)[0],
            amount_cents=payment.amount_cents,
            method=METHOD_LABELS.get(payment.method, payment.method),
        )
        for payment, invoice in rows
    ]


def _euros(cents: int) -> float:
    return round(cents / 100, 2)


def _fill(sheet: Worksheet, headers: Sequence[str], rows: Sequence[Sequence[object]]) -> None:
    sheet.append(list(headers))
    for row in rows:
        sheet.append(list(row))
    for column in sheet.iter_cols(min_row=2):
        for cell in column:
            if isinstance(cell.value, date):
                cell.number_format = "DD/MM/YYYY"
    for letter in "ABCDEFGHI":
        sheet.column_dimensions[letter].width = 16


def _sale_cells(r: SaleRow) -> list[object]:
    return [
        r.day,
        r.number,
        r.kind,
        r.client,
        r.siren,
        r.vat_bp / 10_000,
        _euros(r.base_cents),
        _euros(r.vat_cents),
        _euros(r.base_cents + r.vat_cents),
    ]


def _payment_cells(r: PaymentRow) -> list[object]:
    return [r.day, r.number, r.client, _euros(r.amount_cents), r.method]


def _bytes(book: Workbook) -> bytes:
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def accounting_xlsx(db: Session, org_id: uuid.UUID, start: date, end: date) -> bytes:
    book = Workbook()
    sales = book.active
    assert sales is not None
    sales.title = "Ventes"
    _fill(sales, SALES_HEADERS, [_sale_cells(r) for r in sales_rows(db, org_id, start, end)])
    for cell in sales["F"][1:]:
        cell.number_format = "0.0%"
    payments = book.create_sheet("Encaissements")
    _fill(
        payments,
        PAYMENT_HEADERS,
        [_payment_cells(r) for r in payment_rows(db, org_id, start, end)],
    )
    return _bytes(book)


def _comma(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    euros, rest = divmod(abs(cents), 100)
    return f"{sign}{euros},{rest:02d}"


def _rate(vat_bp: int) -> str:
    """2000 → « 20 % », 550 → « 5,5 % »."""
    whole, rest = divmod(vat_bp, 100)
    return f"{whole} %" if not rest else f"{whole},{str(rest).rjust(2, '0').rstrip('0')} %"


def accounting_csv(
    db: Session, org_id: uuid.UUID, start: date, end: date, part: Literal["sales", "payments"]
) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";", lineterminator="\r\n")
    if part == "sales":
        writer.writerow(SALES_HEADERS)
        for s in sales_rows(db, org_id, start, end):
            writer.writerow(
                [
                    s.day.strftime("%d/%m/%Y"),
                    s.number,
                    s.kind,
                    s.client,
                    s.siren,
                    _rate(s.vat_bp),
                    _comma(s.base_cents),
                    _comma(s.vat_cents),
                    _comma(s.base_cents + s.vat_cents),
                ]
            )
    else:
        writer.writerow(PAYMENT_HEADERS)
        for p in payment_rows(db, org_id, start, end):
            writer.writerow(
                [p.day.strftime("%d/%m/%Y"), p.number, p.client, _comma(p.amount_cents), p.method]
            )
    return out.getvalue().encode("utf-8-sig")


def accounting_name(prefix: str, start: date, end: date, ext: str) -> str:
    return f"{prefix}-{start.isoformat()}-{end.isoformat()}.{ext}"


def list_xlsx(
    db: Session,
    filter_: InvoiceFilter,
    q: str | None,
    *,
    client_id: uuid.UUID | None = None,
    contract_id: uuid.UUID | None = None,
    quote_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    start: date | None = None,
    end: date | None = None,
) -> bytes:
    """The list as shown (same filters): « factures.xlsx »."""
    items = list_invoices(
        db,
        filter_,
        q,
        client_id=client_id,
        contract_id=contract_id,
        quote_id=quote_id,
        project_id=project_id,
        start=start,
        end=end,
    ).items
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Factures"
    _fill(
        sheet,
        LIST_HEADERS,
        [
            [
                i.number or "",
                STATE_LABELS[i.state],
                i.client_name,
                i.title,
                i.issued_on,
                i.due_on,
                _euros(i.total_ttc_cents),
                _euros(i.remaining_cents),
            ]
            for i in items
        ],
    )
    return _bytes(book)
