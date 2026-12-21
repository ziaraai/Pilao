"""The bon de commande of the CRM (ADR-061), as a Word file in the invoice's style: what the
supplier needs to deliver, and the number to recall on its delivery note and its invoice."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from app.domain.crm_billing import line_total_cents
from app.exports.docx_builder import DocBuilder
from app.exports.invoice_docx import _address, _siret
from app.exports.quote_docx import money, quantity

HEADERS = ("Référence", "Désignation", "Unité", "Quantité", "Prix unitaire HT", "Total HT")
WIDTHS = (2.2, 5.2, 1.8, 2.2, 2.6, 2.6)  # cm, as wide as the invoice (16.6)
RECALL = "Merci de rappeler ce numéro sur le bon de livraison et la facture."


@dataclass(frozen=True)
class OrderDocData:
    number: str
    ordered_on: date
    expected_on: date | None
    seller: Mapping[str, Any]
    supplier: Mapping[str, Any]
    delivery_address: str | None
    lines: list[Mapping[str, Any]]  # supplier_ref, label, unit, quantity, unit_cost_cents
    total_ht_cents: int
    note: str | None
    brand_color: str | None
    logo: bytes | None


def _fr(day: date) -> str:
    return day.strftime("%d/%m/%Y")


def _rows(lines: Sequence[Mapping[str, Any]]) -> list[list[str]]:
    return [
        [
            str(line.get("supplier_ref") or ""),
            str(line["label"]),
            str(line["unit"]),
            quantity(Decimal(str(line["quantity"]))),
            money(int(line["unit_cost_cents"])),
            money(line_total_cents(str(line["quantity"]), int(line["unit_cost_cents"]))),
        ]
        for line in lines
    ]


def _seller(b: DocBuilder, s: Mapping[str, Any]) -> None:
    b.heading("Entreprise", 2)
    form = f", {s['legal_form']}" if s.get("legal_form") else ""
    b.paragraph(f"**{s.get('name') or ''}**{form}")
    if _address(s):
        b.paragraph(_address(s))
    if s.get("siret"):
        b.paragraph(f"SIRET {_siret(str(s['siret']))}")
    contact = " · ".join(str(x) for x in (s.get("phone"), s.get("email")) if x)
    if contact:
        b.paragraph(contact)


def _supplier(b: DocBuilder, f: Mapping[str, Any]) -> None:
    b.heading("Fournisseur", 2)
    b.paragraph(f"**{f.get('name') or ''}**")
    if f.get("contact_name"):
        b.paragraph(f"À l'attention de {f['contact_name']}")
    contact = " · ".join(str(x) for x in (f.get("phone"), f.get("email")) if x)
    if contact:
        b.paragraph(contact)


def build_order(d: OrderDocData) -> DocBuilder:
    s = d.seller
    company = str(s.get("name") or "")
    b = DocBuilder(brand_color=d.brand_color, logo=d.logo, company=company)
    b.header_footer(company, f"Bon de commande {d.number}")
    b.title(f"Bon de commande {d.number}", f"Date : {_fr(d.ordered_on)}")
    _seller(b, s)
    _supplier(b, d.supplier)

    b.heading("Livraison", 2)
    b.paragraph(f"Livraison : {d.delivery_address or 'à convenir'}")
    if d.expected_on:
        b.paragraph(f"Souhaitée le {_fr(d.expected_on)}")

    b.heading("Détail", 1)
    b.table(HEADERS, _rows(d.lines), WIDTHS)
    b.table(("Montant", ""), [["**Total HT**", f"**{money(d.total_ht_cents)}**"]], (12.0, 4.6))
    if d.note:
        b.paragraph(d.note)
    b.paragraph(f"**{RECALL}**")
    return b
