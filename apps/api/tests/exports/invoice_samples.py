"""Sample invoices for the Word and the Factur-X XML (lot 3): two VAT rates, a negative line,
a firm as client, bank details."""

from dataclasses import replace
from datetime import date
from typing import Any

from app.domain.crm_billing import totals, vat_breakdown
from app.exports.invoice_docx import InvoiceDocData

NS = {
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
    "qdt": "urn:un:unece:uncefact:data:standard:QualifiedDataType:100",
}
SELLER = {
    "name": "Net Pro",
    "legal_form": "SAS",
    "capital": "10 000 €",
    "address_line": "12 rue des Lilas",
    "postal_code": "69003",
    "city": "Lyon",
    "siret": "73282932000074",
    "siren": "732829320",
    "registry": "RCS Lyon",
    "vat_number": "FR44732829320",
    "phone": "04 78 00 00 00",
    "email": "contact@netpro.example",
    "iban": "FR76 3000 6000 0112 3456 7890 189",
    "bic": "AGRIFRPP",
    "insurer": None,
}
BUYER = {
    "name": "Résidence Les Tilleuls",
    "kind": "company",
    "address_line": "1 place Bellecour",
    "postal_code": "69002",
    "city": "Lyon",
    "siret": "40483304800022",
    "siren": "404833048",
    "vat_number": None,
    "email": None,
    "site": None,
}
LINES: list[dict[str, Any]] = [
    {
        "label": "Nettoyage des vitres",
        "unit": "forfait",
        "quantity": "1",
        "price_cents": 10_000,
        "vat_bp": 2000,
        "origin": "free",
        "flag": None,
    },
    {
        "label": "Produits",
        "unit": "heure",
        "quantity": "2",
        "price_cents": 2_500,
        "vat_bp": 1000,
        "origin": "free",
        "flag": None,
    },
    {
        "label": "Remise",
        "unit": "forfait",
        "quantity": "1",
        "price_cents": -1_000,
        "vat_bp": 2000,
        "origin": "deduction",
        "flag": None,
    },
]


def sample(
    *,
    regime: str = "normal",
    reverse_charge: bool = False,
    buyer_kind: str = "company",
    debits: bool = False,
) -> InvoiceDocData:
    zero = regime == "franchise" or reverse_charge
    lines = [{**line, "vat_bp": 0} if zero else dict(line) for line in LINES]
    ht, vat, ttc = totals(lines)
    return InvoiceDocData(
        number="F-2027-0001",
        credit=False,
        issued=date(2027, 1, 12),
        due=date(2027, 2, 11),
        period=(date(2027, 1, 1), date(2027, 1, 31)),
        title="Entretien des bureaux — janvier 2027",
        seller=SELLER,
        buyer={**BUYER, "kind": buyer_kind},
        terms={
            "payment_days": 30,
            "penalty_text": "trois fois le taux d'intérêt légal",
            "vat_regime": regime,
            "vat_on_debits": debits,
            "mediator": "CM2C",
            "footer": None,
            "indemnity": buyer_kind != "individual",
        },
        credited=None,
        lines=lines,
        vat=vat_breakdown(lines),
        total_ht_cents=ht,
        total_vat_cents=vat,
        total_ttc_cents=ttc,
        note=None,
        engagement_number="EJ-42",
        service_code="SERV1",
        reverse_charge=reverse_charge,
        brand_color=None,
        logo=None,
    )


def sample_credit() -> InvoiceDocData:
    lines = [{**line, "price_cents": -line["price_cents"], "origin": "credit"} for line in LINES]
    ht, vat, ttc = totals(lines)
    return replace(
        sample(),
        number="AV-2027-0001",
        credit=True,
        due=None,
        credited={"number": "F-2027-0001", "issued_on": "2027-01-12"},
        lines=lines,
        vat=vat_breakdown(lines),
        total_ht_cents=ht,
        total_vat_cents=vat,
        total_ttc_cents=ttc,
    )
