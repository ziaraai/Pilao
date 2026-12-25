"""An invoice or a credit note of the CRM, as a Word file (ADR-060), laid out as French invoices
are (ADR-090).

Everything in it comes from the invoice's frozen ``mentions`` (the company, the client and the
terms of the day it was issued) and its lines: nothing is read again in the Profil."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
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
    place,
    seller_party,
    where,
)
from app.exports.quote_docx import FRANCHISE, money, vat_label

__all__ = ["FRANCHISE", "REVERSE_CHARGE", "InvoiceDocData", "build_invoice"]
REVERSE_CHARGE = "Autoliquidation"


@dataclass(frozen=True)
class InvoiceDocData:
    number: str
    credit: bool  # an « avoir »
    issued: date
    due: date | None
    period: tuple[date, date] | None
    title: str
    seller: Mapping[str, Any]
    buyer: Mapping[str, Any]
    terms: Mapping[str, Any]
    credited: Mapping[str, Any] | None  # an avoir: {"number", "issued_on"} of the invoice
    lines: list[Mapping[str, Any]]
    vat: list[tuple[int, int, int]]  # (rate, base, VAT), highest rate first
    total_ht_cents: int
    total_vat_cents: int
    total_ttc_cents: int
    note: str | None
    engagement_number: str | None
    service_code: str | None
    reverse_charge: bool
    look: Look = field(default_factory=Look)


def day(d: date) -> str:
    return f"{d:%d/%m/%Y}"


def _facts(d: InvoiceDocData) -> list[tuple[str, str]]:
    out = [("Date", day(d.issued))]
    if d.credit and d.credited:
        on = d.credited.get("issued_on")
        when = f" du {day(date.fromisoformat(str(on)))}" if on else ""
        out.append(("Annule", f"la facture {d.credited.get('number')}{when}"))
    if d.due and not d.credit:
        out.append(("Échéance", day(d.due)))
    if d.period:
        out.append(("Période", f"du {day(d.period[0])} au {day(d.period[1])}"))
    out.append(("Nature", "Prestation de services"))
    if d.engagement_number:
        out.append(("N° d'engagement", d.engagement_number))
    if d.service_code:
        out.append(("Code service", d.service_code))
    if site := where(d.buyer.get("site"), d.buyer):
        out.append(("Lieu", site))
    return out


def _buyer(c: Mapping[str, Any]) -> Party:
    lines = place(c)
    lines += [f"SIREN {c['siren']}"] if c.get("siren") else []
    lines += [f"TVA {c['vat_number']}"] if c.get("vat_number") else []
    return Party(str(c.get("name") or ""), tuple(lines))


def _columns(numbered: bool) -> list[Column]:
    after = [
        Column("Qté", 1.6, RIGHT),
        Column("Unité", 1.8, CENTER),
        Column("PU HT", 2.4, RIGHT),
        Column("TVA", 1.3, CENTER),
        Column("Total HT", 2.5, RIGHT),
    ]
    first = [Column("N°", 1.0, CENTER)] if numbered else []
    width = 18.0 - sum(c.width for c in first + after)
    return [*first, Column("Désignation", width), *after]


def _rows(d: InvoiceDocData) -> list[Row]:
    out: list[Row] = []
    for i, line in enumerate(d.lines, 1):
        cells = (
            str(line["label"]),
            str(line["quantity"]).replace(".", ","),
            str(line["unit"]),
            money(int(line["price_cents"])),
            vat_label(int(line["vat_bp"])),
            money(line_total_cents(line["quantity"], line["price_cents"])),
        )
        out.append(Row((str(i), *cells) if d.look.line_numbers else cells))
    return out


def _totals(d: InvoiceDocData) -> list[Total]:
    out = [Total("Total HT", money(d.total_ht_cents))]
    if d.terms.get("vat_regime") == "franchise" or d.reverse_charge:  # no VAT to pay
        return [*out, Total("Net à payer", money(d.total_ttc_cents), strong=True)]
    for rate, base, vat in d.vat:
        of = f" sur {money(base)}" if len(d.vat) > 1 else ""
        out.append(Total(f"TVA {vat_label(rate)}{of}", money(vat)))
    return [*out, Total("Total TTC", money(d.total_ttc_cents), strong=True)]


def _conditions(d: InvoiceDocData) -> list[tuple[str, str]]:
    s, terms = d.seller, d.terms
    out: list[tuple[str, str]] = []
    if terms.get("vat_regime") == "franchise":
        out.append(("", FRANCHISE))
    elif d.reverse_charge:
        text = f"{REVERSE_CHARGE} : TVA due par le preneur (art. 283-2 nonies du CGI)"
        out.append(("", text))
    elif terms.get("vat_on_debits"):
        out.append(("", "TVA acquittée sur les débits"))
    if not d.credit:
        if terms.get("payment_methods"):
            out.append(("Modes de règlement", str(terms["payment_methods"])))
        if s.get("iban"):
            bic = f" · BIC {s['bic']}" if s.get("bic") else ""
            out.append(("Virement", f"IBAN {s['iban']}{bic}"))
    if d.note:
        out.append(("", d.note))
    return out


def build_invoice(d: InvoiceDocData) -> CommercialDoc:
    s, terms = d.seller, d.terms
    kind, name = "Avoir" if d.credit else "Facture", str(s.get("name") or "")
    b = CommercialDoc(d.look, name)
    b.every_page(legal_line(s), f"{name} — {kind} n° {d.number}")
    b.top(kind, d.number, _facts(d), seller_party(s), _buyer(d.buyer))
    b.subject(d.title)
    b.detail(_columns(d.look.line_numbers), _rows(d), int(d.look.line_numbers))
    b.closing(_conditions(d), _totals(d))

    b.small(f"Pénalités de retard : {terms.get('penalty_text')}. "
            "Pas d'escompte pour paiement anticipé.")  # fmt: skip
    if terms.get("indemnity"):
        b.small("Indemnité forfaitaire pour frais de recouvrement : 40 €.")
    if d.buyer.get("kind") == "individual" and terms.get("mediator"):
        b.small(f"Médiateur de la consommation : {terms['mediator']}")
    if s.get("insurer"):
        b.small(f"Assurance professionnelle : {s['insurer']}")
    if terms.get("footer"):
        b.small(str(terms["footer"]))
    return b
