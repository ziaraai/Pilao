"""The Word of an invoice (lot 3): the mandatory mentions, read from its frozen mentions, laid
out as French invoices are (ADR-090)."""

from dataclasses import replace
from typing import Any

import pytest

from app.exports.commercial_docx import TEMPLATES, Look
from app.exports.invoice_docx import InvoiceDocData, build_invoice
from tests.exports.invoice_samples import sample, sample_credit
from tests.exports.test_quote_docx import text_of

LEGAL = (
    "Net Pro, SAS au capital de 10 000 € — SIRET 732 829 320 00074 — RCS Lyon — TVA FR44732829320"
)


def written(d: InvoiceDocData) -> str:
    return text_of(build_invoice(d).to_bytes())


@pytest.mark.parametrize("template", TEMPLATES)
def test_the_invoice_carries_the_mentions(template: Any) -> None:
    text = written(replace(sample(), look=Look(template=template)))
    for part in (
        "FACTURE",
        "N° F-2027-0001",
        "Date\t12/01/2027",
        "Échéance\t11/02/2027",
        "Période\tdu 01/01/2027 au 31/01/2027",
        "N° d'engagement\tEJ-42",
        "Code service\tSERV1",
        "Nature\tPrestation de services",
        "Résidence Les Tilleuls",
        "1 place Bellecour",
        "69002 Lyon",
        "SIREN 404833048",
        "Objet : Entretien des bureaux — janvier 2027",
        "N° | Désignation | Qté | Unité | PU HT | TVA | Total HT",
        "1 | Nettoyage des vitres | 1 | forfait | 100,00 € | 20 % | 100,00 €",
        "3 | Remise | 1 | forfait | -10,00 € | 20 % | -10,00 €",
        "Total HT | 140,00 €",
        "TVA 20 % sur 90,00 € | 18,00 €",  # one line per rate, its base with it
        "TVA 10 % sur 50,00 € | 5,00 €",
        "Total TTC | 163,00 €",
        "Virement : IBAN FR76 3000 6000 0112 3456 7890 189 · BIC AGRIFRPP",
        "Pas d'escompte pour paiement anticipé",
        "Indemnité forfaitaire pour frais de recouvrement : 40 €",
        "Pénalités de retard : trois fois le taux d'intérêt légal",
        LEGAL,
    ):
        assert part in text, part


def test_one_rate_needs_no_base() -> None:
    base = sample()
    lines = [base.lines[0]]
    text = written(
        replace(base, lines=lines, vat=[(2000, 10_000, 2_000)], total_ht_cents=10_000,
                total_vat_cents=2_000, total_ttc_cents=12_000)
    )  # fmt: skip
    assert "TVA 20 % | 20,00 €" in text


def test_special_mentions() -> None:
    franchise = written(sample(regime="franchise"))
    assert "TVA non applicable, art. 293 B du CGI" in franchise
    assert "Net à payer | 140,00 €" in franchise and "TVA 0 %" not in franchise
    reverse = written(sample(reverse_charge=True))
    assert "Autoliquidation : TVA due par le preneur" in reverse
    assert "Net à payer | 140,00 €" in reverse
    person = written(sample(buyer_kind="individual"))
    assert "Médiateur de la consommation : CM2C" in person and "40 €" not in person
    assert "TVA acquittée sur les débits" in written(sample(debits=True))


def test_a_credit_note_names_the_invoice_it_cancels() -> None:
    credit = written(sample_credit())
    assert "AVOIR" in credit and "N° AV-2027-0001" in credit
    assert "Annule\tla facture F-2027-0001 du 12/01/2027" in credit
    assert "Échéance" not in credit and "IBAN" not in credit


def test_where_the_work_was_done_and_how_to_pay() -> None:
    base = sample()
    site = {"name": "Annexe", "address_line": "3 rue du Stade", "postal_code": "69100",
            "city": "Villeurbanne"}  # fmt: skip
    text = written(
        replace(
            base,
            buyer={**base.buyer, "site": site},
            terms={**base.terms, "payment_methods": "virement ou chèque", "footer": "Merci."},
            note="Merci de rappeler le numéro de la facture.",
        )
    )
    assert "Lieu\tAnnexe, 3 rue du Stade, 69100 Villeurbanne" in text
    assert "Modes de règlement : virement ou chèque" in text
    assert "Merci de rappeler le numéro de la facture." in text and "Merci." in text
    same = {**site, "address_line": "1 place Bellecour", "postal_code": "69002", "city": "Lyon"}
    assert "Lieu" not in written(replace(base, buyer={**base.buyer, "site": same}))
