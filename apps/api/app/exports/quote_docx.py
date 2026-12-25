"""The company's own quote, as a Word file (ADR-052), laid out as French quotes are (ADR-090).

Everything in it comes from the profile, the company's settings, the dossier, the « Prix » tab or
a cited CCTP page; a missing fact is written ``[À COMPLÉTER : …]``, never guessed.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from itertools import groupby
from typing import Any

from app.domain.quote import ADDED_SECTION, QuoteRow, QuoteTable, signature_line, vat_of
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
from app.exports.docx_builder import todo

FRANCHISE = "TVA non applicable, art. 293 B du CGI"


def money(cents: int) -> str:
    """« 1 875,00 € »."""
    sign = "-" if cents < 0 else ""
    euros, rest = divmod(abs(cents), 100)
    return f"{sign}{euros:,}".replace(",", " ") + f",{rest:02d} €"


def quantity(value: Decimal | None) -> str:
    if value is None:
        return "—"
    plain = value.quantize(Decimal(1)) if value == value.to_integral() else value.normalize()
    return format(plain, ",f").replace(",", " ").replace(".", ",")


def vat_label(vat_bp: int) -> str:
    whole, rest = divmod(vat_bp, 100)
    return f"{whole} %" if rest == 0 else f"{whole},{rest:02d}".rstrip("0") + " %"


@dataclass(frozen=True)
class QuoteDocData:
    number: str
    issued: date
    validity_days: int
    vat_bp: int
    # the company: name, legal_form, capital, address_line, postal_code, city, siret, registry,
    # vat_number, phone, email, iban, bic, insurer, signatory_name, signatory_role
    seller: Mapping[str, Any]
    # the client: name, contact, address (lines), phone, email, site (one line)
    buyer: Mapping[str, Any]
    subject: str
    reference: str | None
    inclusions: Sequence[Mapping[str, Any]]
    table: QuoteTable
    look: Look = field(default_factory=Look)
    # 30/11: the services listed without unit prices, one « Prix global et forfaitaire HT »
    global_price: bool = False
    # the prices follow the client's file and its quantities (a lump-sum quote has none)
    client_file: bool = True
    # a quote to a person: the consumer mediator (the settings' text, or « [À COMPLÉTER : …] »)
    mediator: str | None = None
    franchise: bool = False  # a company that charges no VAT (art. 293 B)
    deposit_bp: int = 0  # asked with the order, a share of the total with VAT
    terms: str | None = None  # the company's own payment terms
    payment_methods: str | None = None


def _columns(d: QuoteDocData, prices: bool) -> list[Column]:
    after = [Column("Qté", 1.7, RIGHT), Column("Unité", 1.8, CENTER)]
    if prices:
        after += [Column("PU HT", 2.5, RIGHT), Column("Total HT", 2.6, RIGHT)]
    first = [Column("N°", 1.2, CENTER)] if d.look.line_numbers else []
    width = 18.0 - sum(c.width for c in first + after)
    return [*first, Column("Désignation", width), *after]


def _rows(d: QuoteDocData, rows: Sequence[QuoteRow], prices: bool) -> list[Row]:
    """« 1 » a rubrique, « 1.1 » its lines, then its subtotal; « 1 », « 2 » without rubrique
    (typed lines alone make no rubrique of their own)."""
    groups = [(name, list(found)) for name, found in groupby(rows, key=lambda r: r.section)]
    if [name for name, _ in groups] == [ADDED_SECTION]:
        groups = [("", groups[0][1])]
    numbered = d.look.line_numbers
    out: list[Row] = []

    def add(number: str, cells: tuple[str, ...], kind: Any = "line") -> None:
        shown = cells if prices else cells[:3]
        out.append(Row((number, *shown) if numbered else shown, kind))

    count = 0
    for name, found in groups:
        if name:
            count += 1
            add(str(count), (name, "", "", "", ""), "section")
        for i, r in enumerate(found, 1):
            if not name:
                count += 1
            add(
                f"{count}.{i}" if name else str(count),
                (
                    r.label or r.section,
                    quantity(r.quantity),
                    r.unit or "—",
                    money(r.price_cents) if r.price_cents is not None else "—",
                    money(r.total_cents) if r.total_cents is not None else "—",
                ),
            )
        totals = [r.total_cents for r in found if r.total_cents is not None]
        if name and prices and totals and len(groups) > 1 and d.look.section_totals:
            add("", ("Sous-total", "", "", "", money(sum(totals))), "subtotal")
    return out


def _address(buyer: Mapping[str, Any]) -> list[str]:
    lines = [f"À l'attention de {buyer['contact']}"] if buyer.get("contact") else []
    lines += [str(x) for x in buyer.get("address") or ()]
    return lines + [str(buyer[k]) for k in ("phone", "email") if buyer.get(k)]


def _totals(d: QuoteDocData) -> list[Total]:
    ht = d.table.total_ht_cents
    label = "Prix global et forfaitaire HT" if d.global_price else "Total HT"
    if d.franchise and d.vat_bp == 0:
        due = ht
        out = [Total(label, money(ht)), Total("Net à payer", money(ht), strong=True)]
    else:
        vat = vat_of(ht, d.vat_bp)
        due = ht + vat
        out = [
            Total(label, money(ht)),
            Total(f"TVA {vat_label(d.vat_bp)}", money(vat)),
            Total("Total TTC", money(due), strong=True),
        ]
    if d.deposit_bp:
        out.append(Total(f"Acompte {vat_label(d.deposit_bp)}", money(vat_of(due, d.deposit_bp))))
    return out


def _conditions(d: QuoteDocData) -> list[tuple[str, str]]:
    s = d.seller
    out: list[tuple[str, str]] = []
    if d.deposit_bp:
        out.append(("Acompte", f"{vat_label(d.deposit_bp)} à la commande"))
    if d.terms:
        out.append(("Conditions de règlement", d.terms))
    if d.payment_methods:
        out.append(("Modes de règlement", d.payment_methods))
    if d.deposit_bp and s.get("iban"):  # where to pay it
        bic = f" · BIC {s['bic']}" if s.get("bic") else ""
        out.append(("", f"IBAN {s['iban']}{bic}"))
    if d.franchise and d.vat_bp == 0:
        out.append(("", FRANCHISE))
    return out


def build_quote(d: QuoteDocData) -> CommercialDoc:
    s, t = d.seller, d.table
    name = str(s.get("name") or "")
    b = CommercialDoc(d.look, name)
    b.every_page(legal_line(s), f"{name} — Devis n° {d.number}")
    until = d.issued + timedelta(days=d.validity_days)
    facts = [("Date", f"{d.issued:%d/%m/%Y}"), ("Valable jusqu'au", f"{until:%d/%m/%Y}")]
    if d.reference:
        facts.append(("Référence", d.reference))
    if d.buyer.get("site"):
        facts.append(("Lieu", str(d.buyer["site"])))
    client = Party(str(d.buyer.get("name") or todo("nom du client")), tuple(_address(d.buyer)))
    b.top("Devis", d.number, facts, seller_party(s), client)
    b.subject(d.subject or todo("objet"))

    prices = not d.global_price
    b.detail(_columns(d, prices), _rows(d, t.rows, prices), int(d.look.line_numbers))
    if t.has_totals:
        b.closing(_conditions(d), _totals(d))
    else:
        b.small("Prix unitaires HT : le montant sera établi selon les quantités commandées.")
        b.gap(6)
    if t.options:
        b.titled("Options (non comprises dans le total)")
        b.detail(_columns(d, True), _rows(d, t.options, True), int(d.look.line_numbers))
        if any(r.total_cents is not None for r in t.options):
            b.paragraph(f"Total des options HT : {money(t.options_cents)}")
            b.gap(6)
    if d.inclusions:
        b.block(
            "Prestations comprises",
            [f"{i['text']} ({i['file']}, p. {i['page']})" for i in d.inclusions],
        )
    b.signature(signature_line(name, s.get("signatory_name"), s.get("signatory_role")))
    b.small(
        "Prix en euros, établis d'après le dossier de consultation du client et ses quantités."
        if d.client_file
        else "Prix en euros."
    )
    if s.get("insurer"):
        b.small(f"Assurance professionnelle : {s['insurer']}")
    if d.mediator:
        b.small(f"Médiateur de la consommation : {d.mediator}")
    return b
