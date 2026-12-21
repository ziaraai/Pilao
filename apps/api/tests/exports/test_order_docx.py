"""The bon de commande (lot 4, ADR-061) as a Word file."""

from datetime import date

from app.exports import invoice_docx, order_docx
from app.exports.order_docx import OrderDocData, build_order
from tests.exports.test_quote_docx import text_of


def sample(**changes: object) -> OrderDocData:
    data: dict[str, object] = {
        "number": "BC-2026-0001",
        "ordered_on": date(2026, 12, 21),
        "expected_on": date(2026, 12, 24),
        "seller": {
            "name": "Entreprise 1",
            "address_line": "4 rue Garon",
            "postal_code": "69007",
            "city": "Lyon",
            "siret": "73282932000074",
            "phone": "04 72 00 00 00",
            "email": "contact@entreprise1.fr",
        },
        "supplier": {
            "name": "Hygiène Pro",
            "contact_name": "Mme Durand",
            "email": "commandes@hygiene-pro.fr",
            "phone": "04 78 11 22 33",
        },
        "delivery_address": "12 rue des Lilas, 69003 Lyon",
        "lines": [
            {
                "supplier_ref": "SAC90",
                "label": "Sac poubelle 90 l",
                "unit": "rouleau",
                "quantity": "12.00",
                "unit_cost_cents": 1860,
            }
        ],
        "total_ht_cents": 22320,
        "note": "Livrer avant 10 h",
        "brand_color": None,
        "logo": None,
    }
    data.update(changes)
    return OrderDocData(**data)  # type: ignore[arg-type]


def test_the_order_says_what_the_supplier_needs() -> None:
    text = text_of(build_order(sample()).to_bytes())
    for part in (
        "Bon de commande BC-2026-0001",
        "Date : 21/12/2026",
        "Hygiène Pro",
        "Mme Durand",
        "commandes@hygiene-pro.fr",
        "Livraison : 12 rue des Lilas, 69003 Lyon",
        "Souhaitée le 24/12/2026",
        "SAC90",
        "Sac poubelle 90 l",
        "12",
        "18,60 €",
        "223,20 €",
        "Total HT",
        "Livrer avant 10 h",
        "Merci de rappeler ce numéro sur le bon de livraison et la facture.",
        "SIRET 732 829 320 00074",
    ):
        assert part in text, part
    assert "12,00" not in text  # a whole quantity without its « ,00 »


def test_without_a_date_nor_a_note() -> None:
    text = text_of(build_order(sample(expected_on=None, note=None)).to_bytes())
    assert "Souhaitée le" not in text


def test_no_header_word_is_cut() -> None:
    """Each column at least as wide as the invoice's column of the same name, the table as
    wide as the page (16.6 cm)."""
    invoice = dict(zip(invoice_docx.HEADERS, invoice_docx.WIDTHS, strict=True))
    for header, width in zip(order_docx.HEADERS, order_docx.WIDTHS, strict=True):
        if header in invoice and header != "Désignation":
            assert width >= invoice[header], header
    assert round(sum(order_docx.WIDTHS), 1) == 16.6
