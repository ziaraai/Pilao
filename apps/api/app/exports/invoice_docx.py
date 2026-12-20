"""An invoice or a credit note of the CRM, as a Word file (ADR-060), in the quote's style.

Everything in it comes from the invoice's frozen ``mentions`` (the company, the client and the
terms of the day it was issued) and its lines: nothing is read again in the Profil."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from app.domain.crm_billing import line_total_cents
from app.exports.dc_forms import MONTHS
from app.exports.docx_builder import DocBuilder
from app.exports.quote_docx import money, vat_label

HEADERS = ("Désignation", "Unité", "Quantité", "Prix unitaire HT", "TVA", "Total HT")
WIDTHS = (6.0, 1.8, 2.2, 2.6, 1.4, 2.6)  # cm, as wide as the quote (16.6)
FRANCHISE = "TVA non applicable, art. 293 B du CGI"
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
    brand_color: str | None
    logo: bytes | None


def day(d: date) -> str:
    """« 1er janvier 2027 », « 11 février 2027 »."""
    first = "1er" if d.day == 1 else str(d.day)
    return f"{first} {MONTHS[d.month - 1]} {d.year}"


def _siret(siret: str) -> str:
    s = siret.replace(" ", "")
    return f"{s[:3]} {s[3:6]} {s[6:9]} {s[9:]}" if len(s) == 14 else s


def _quantity(value: str) -> str:
    return str(value).replace(".", ",")


def _address(party: Mapping[str, Any]) -> str:
    place = " ".join(x for x in (party.get("postal_code"), party.get("city")) if x)
    return ", ".join(x for x in (party.get("address_line"), place) if x)


def _rows(lines: Sequence[Mapping[str, Any]]) -> list[list[str]]:
    return [
        [
            str(line["label"]),
            str(line["unit"]),
            _quantity(str(line["quantity"])),
            money(int(line["price_cents"])),
            vat_label(int(line["vat_bp"])),
            money(line_total_cents(line["quantity"], line["price_cents"])),
        ]
        for line in lines
    ]


def _seller(b: DocBuilder, s: Mapping[str, Any]) -> None:
    b.heading("Entreprise", 2)
    form = f", {s['legal_form']}" if s.get("legal_form") else ""
    capital = f" au capital de {s['capital']}" if s.get("capital") else ""
    b.paragraph(f"**{s.get('name') or ''}**{form}{capital}")
    if _address(s):
        b.paragraph(_address(s))
    ids = [f"SIRET {_siret(str(s['siret']))}"] if s.get("siret") else []
    if s.get("registry"):
        ids.append(str(s["registry"]))
    if s.get("vat_number"):
        ids.append(f"TVA {s['vat_number']}")
    if ids:
        b.paragraph(" · ".join(ids))
    contact = " · ".join(str(x) for x in (s.get("phone"), s.get("email")) if x)
    if contact:
        b.paragraph(contact)


def _buyer(b: DocBuilder, c: Mapping[str, Any]) -> None:
    b.heading("Client", 2)
    b.paragraph(f"**{c.get('name') or ''}**")
    if _address(c):
        b.paragraph(_address(c))
    ids = [f"SIREN {c['siren']}"] if c.get("siren") else []
    if c.get("vat_number"):
        ids.append(f"TVA {c['vat_number']}")
    if ids:
        b.paragraph(" · ".join(ids))
    site = c.get("site")
    if site and _address(site) != _address(c):
        where = " — ".join(x for x in (site.get("name"), _address(site)) if x)
        b.field("Adresse d'intervention", where, "adresse d'intervention")


def build_invoice(d: InvoiceDocData) -> DocBuilder:
    s, terms = d.seller, d.terms
    kind = "Avoir" if d.credit else "Facture"
    b = DocBuilder(brand_color=d.brand_color, logo=d.logo, company=str(s.get("name") or ""))
    b.header_footer(str(s.get("name") or ""), f"{kind} n° {d.number}")
    b.title(f"{kind} n° {d.number}", f"Du {day(d.issued)}")
    if d.credit and d.credited:
        issued_on = d.credited.get("issued_on")
        when = f" du {day(date.fromisoformat(str(issued_on)))}" if issued_on else ""
        b.paragraph(f"**Annule la facture {d.credited.get('number')}{when}.**")

    _seller(b, s)
    _buyer(b, d.buyer)

    b.heading("Objet", 2)
    b.paragraph(d.title)
    b.paragraph("Nature : Prestation de services")
    if d.period:
        b.paragraph(f"Période : du {day(d.period[0])} au {day(d.period[1])}")
    if d.engagement_number:
        b.field("N° d'engagement", d.engagement_number, "n° d'engagement")
    if d.service_code:
        b.field("Code service", d.service_code, "code service")

    b.heading("Détail", 1)
    b.table(HEADERS, _rows(d.lines), WIDTHS)
    rows = [[f"Base TVA {vat_label(r)}", money(base), money(v)] for r, base, v in d.vat]
    b.table(("Taux", "Base HT", "TVA"), rows, (8.0, 4.0, 4.0))
    b.table(
        ("Montant", ""),
        [
            ["Total HT", money(d.total_ht_cents)],
            ["TVA", money(d.total_vat_cents)],
            ["**Total TTC**", f"**{money(d.total_ttc_cents)}**"],
        ],
        (12.0, 4.6),
    )
    if terms.get("vat_regime") == "franchise":
        b.paragraph(FRANCHISE)
    elif d.reverse_charge:
        b.paragraph(f"{REVERSE_CHARGE} : TVA due par le preneur (art. 283-2 nonies du CGI).")
    elif terms.get("vat_on_debits"):
        b.paragraph("TVA acquittée sur les débits")
    if d.note:
        b.paragraph(d.note)

    b.heading("Paiement", 2)
    if d.due and not d.credit:
        b.paragraph(f"Échéance : {day(d.due)}")
    if s.get("iban") and not d.credit:
        bic = f" · BIC {s['bic']}" if s.get("bic") else ""
        b.paragraph(f"Paiement par virement : IBAN {s['iban']}{bic}")
    b.paragraph(f"Pénalités de retard : {terms.get('penalty_text')}")
    b.paragraph("Pas d'escompte pour paiement anticipé")
    if terms.get("indemnity"):
        b.paragraph("Indemnité forfaitaire pour frais de recouvrement : 40 €")
    if d.buyer.get("kind") == "individual" and terms.get("mediator"):
        b.paragraph(f"Médiateur de la consommation : {terms['mediator']}")
    if s.get("insurer"):
        b.paragraph(f"Assurance professionnelle : {s['insurer']}")
    if terms.get("footer"):
        b.note(str(terms["footer"]))
    return b
