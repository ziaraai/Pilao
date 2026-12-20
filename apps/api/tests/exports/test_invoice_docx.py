"""The Word of an invoice (lot 3): the mandatory mentions, read from its frozen mentions."""

from app.exports.invoice_docx import build_invoice
from tests.exports.invoice_samples import sample, sample_credit
from tests.exports.test_quote_docx import text_of


def test_the_invoice_carries_the_mentions() -> None:
    text = text_of(build_invoice(sample()).to_bytes())
    for part in (
        "Facture n° F-2027-0001",
        "SIRET 732 829 320 00074",
        "RCS Lyon",
        "FR44732829320",
        "Prestation de services",
        "du 1er janvier 2027 au 31 janvier 2027",
        "Pas d'escompte pour paiement anticipé",
        "Indemnité forfaitaire pour frais de recouvrement : 40 €",
        "Pénalités de retard : trois fois le taux d'intérêt légal",
        "FR76 3000 6000 0112 3456 7890 189",
        "Échéance : 11 février 2027",
        "N° d'engagement : EJ-42",
        "163,00 €",
        "-10,00 €",
    ):
        assert part in text, part


def test_special_mentions() -> None:
    franchise = text_of(build_invoice(sample(regime="franchise")).to_bytes())
    assert "TVA non applicable, art. 293 B du CGI" in franchise
    assert "Autoliquidation" in text_of(build_invoice(sample(reverse_charge=True)).to_bytes())
    person = text_of(build_invoice(sample(buyer_kind="individual")).to_bytes())
    assert "Médiateur de la consommation : CM2C" in person and "40 €" not in person
    debits = text_of(build_invoice(sample(debits=True)).to_bytes())
    assert "TVA acquittée sur les débits" in debits
    credit = text_of(build_invoice(sample_credit()).to_bytes())
    assert "Avoir n° AV-2027-0001" in credit and "Annule la facture F-2027-0001" in credit
    assert "Échéance" not in credit


def test_no_header_word_is_cut() -> None:
    """« Quantité » broke into « Quantit / é » at 1.8 cm: each column is at least as wide as
    the quote's column of the same name, and the table keeps the page's width."""
    from app.exports import invoice_docx, quote_docx

    quote = dict(zip(quote_docx.HEADERS, quote_docx.WIDTHS, strict=True))
    for header, width in zip(invoice_docx.HEADERS, invoice_docx.WIDTHS, strict=True):
        if header in quote and header != "Désignation":
            assert width >= quote[header], header
    assert sum(invoice_docx.WIDTHS) == sum(quote_docx.WIDTHS)
