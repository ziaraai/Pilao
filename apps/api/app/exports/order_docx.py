"""The bon de commande of the CRM (ADR-061), as a Word file on the same page as the company's
quotes and invoices (ADR-090): what the supplier needs to deliver, and the number to recall on
its delivery note and its invoice."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from app.domain.crm_billing import line_total_cents
from app.exports.commercial_docx import (
    CENTER,
    RIGHT,
    Column,
    CommercialDoc,
    Look,
    Party,
    Row,
    Total,
    legal_line,
    seller_party,
)
from app.exports.quote_docx import money, quantity

COLUMNS = (
    Column("Référence", 2.6),
    Column("Désignation", 6.7),
    Column("Qté", 1.7, RIGHT),
    Column("Unité", 1.9, CENTER),
    Column("PU HT", 2.5, RIGHT),
    Column("Total HT", 2.6, RIGHT),
)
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
    look: Look = field(default_factory=Look)


def _row(line: Mapping[str, Any]) -> Row:
    count, cost = str(line["quantity"]), int(line["unit_cost_cents"])
    return Row(
        (
            str(line.get("supplier_ref") or ""),
            str(line["label"]),
            quantity(Decimal(count)),
            str(line["unit"]),
            money(cost),
            money(line_total_cents(count, cost)),
        )
    )


def build_order(d: OrderDocData) -> CommercialDoc:
    s, f = d.seller, d.supplier
    name = str(s.get("name") or "")
    b = CommercialDoc(d.look, name)
    b.every_page(legal_line(s), f"{name} — Bon de commande n° {d.number}")
    facts = [("Date", f"{d.ordered_on:%d/%m/%Y}")]
    if d.expected_on:
        facts.append(("Souhaitée le", f"{d.expected_on:%d/%m/%Y}"))
    facts.append(("Livraison", d.delivery_address or "à convenir"))
    contact = [f"À l'attention de {f['contact_name']}"] if f.get("contact_name") else []
    contact += [str(f[k]) for k in ("phone", "email") if f.get(k)]
    b.top(
        "Bon de commande",
        d.number,
        facts,
        seller_party(s),
        Party(str(f.get("name") or ""), tuple(contact)),
        "Fournisseur",
    )
    b.detail(COLUMNS, [_row(line) for line in d.lines], 1)
    b.closing(
        [("", d.note)] if d.note else [],
        [Total("Total HT", money(d.total_ht_cents), strong=True)],
    )
    b.paragraph(f"**{RECALL}**")
    return b
