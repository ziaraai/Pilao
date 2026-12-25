"""The company's quote as a Word file (ADR-052), laid out as French quotes are (ADR-090)."""

import io
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from docx import Document
from docx.table import Table, _Cell

from app.domain.quote import ADDED_SECTION, QuoteRow, QuoteTable
from app.exports.commercial_docx import TEMPLATES, Look
from app.exports.quote_docx import QuoteDocData, build_quote, money, quantity

ROWS = [
    QuoteRow("12.1 Nettoyage avant OPR", "Bâtiment A", "m²", Decimal(1250), 150, 187_500),
    QuoteRow("12.1 Nettoyage avant OPR", "Bâtiment B", "m²", Decimal("800.5"), 150, 120_075),
    QuoteRow("12.2 Nettoyage avant réception", "Ensemble", "forfait", Decimal(1), 90_000, 90_000),
]
INCLUSION = {
    "text": "Nettoyage des sols et des menuiseries avant les OPR.",
    "file": "CCTP lot 16.pdf",
    "page": 41,
}
OPTION = QuoteRow("Options", "Vitrerie haute", "m²", Decimal(100), 300, 30_000)
SELLER = {
    "name": "ENG PRO",
    "legal_form": "SAS",
    "capital": "10 000 €",
    "address_line": "20 boulevard Exemple",
    "postal_code": "42000",
    "city": "Saint-Étienne",
    "siret": "12345678900012",
    "registry": "RCS Saint-Étienne",
    "vat_number": "FR12123456789",
    "phone": "04 00 00 00 00",
    "email": "contact@exemple.fr",
    "iban": "FR76 3000 6000 0112 3456 7890 189",
    "bic": "AGRIFRPP",
    "insurer": None,
    "signatory_name": "M. Exemple",
    "signatory_role": "gérant",
}
BUYER = {
    "name": "Entreprise générale Exemple",
    "contact": "Mme Exemple",
    "address": ["12 rue des Tilleuls", "69003 Lyon"],
    "phone": "06 00 00 00 00",
    "email": "contact@eg-exemple.fr",
    "site": "Lycée Exemple, 3 rue du Stade, 69100 Villeurbanne",
}


LEGAL = (
    "ENG PRO, SAS au capital de 10 000 € — SIRET 123 456 789 00012 — RCS Saint-Étienne "
    "— TVA FR12123456789"
)


def data(**changes: Any) -> QuoteDocData:
    base: dict[str, Any] = {
        "number": "D-2026-0001",
        "issued": date(2026, 11, 17),
        "validity_days": 30,
        "vat_bp": 2000,
        "seller": SELLER,
        "buyer": BUYER,
        "subject": "Annexe du lycée — nettoyage",
        "reference": "Lot 16 — Plâtrerie, peinture, plafonds",
        "inclusions": [INCLUSION],
        "table": QuoteTable(ROWS, [OPTION], 397_575, 30_000),
    }
    return QuoteDocData(**{**base, **changes})


def _blocks(parent: Any) -> Iterator[str]:
    """Every text in the order it is read, the tables that only place things included."""
    for item in parent.iter_inner_content():
        if isinstance(item, Table):
            for row in item.rows:
                cells: list[_Cell] = []
                for cell in row.cells:  # a merged cell is given once per place it takes
                    if not any(c._tc is cell._tc for c in cells):
                        cells.append(cell)
                yield " | ".join("\n".join(p.text for p in c.paragraphs) for c in cells)
        else:
            yield item.text


def text_of(content: bytes) -> str:
    doc = Document(io.BytesIO(content))
    section = doc.sections[0]
    foot = [p.text for p in section.first_page_footer.paragraphs]
    head = [p.text for p in section.header.paragraphs]
    return "\n".join([*_blocks(doc), *head, *foot])


def written(d: QuoteDocData) -> str:
    return text_of(build_quote(d).to_bytes())


def test_money_and_quantities_are_written_the_french_way() -> None:
    assert money(187_500) == "1 875,00 €"
    assert money(5) == "0,05 €"
    assert money(-12_345) == "-123,45 €"
    assert quantity(Decimal(1250)) == "1 250"
    assert quantity(Decimal("800.50")) == "800,5"
    assert quantity(None) == "—"


@pytest.mark.parametrize("template", TEMPLATES)
def test_the_quote_says_who_what_how_much_and_where_it_comes_from(template: Any) -> None:
    text = written(data(look=Look(template=template)))
    for part in (
        "DEVIS",
        "N° D-2026-0001",
        "Date\t17/11/2026",
        "Valable jusqu'au\t17/12/2026",
        "Référence\tLot 16 — Plâtrerie, peinture, plafonds",
        "Lieu\tLycée Exemple, 3 rue du Stade, 69100 Villeurbanne",
        "ENG PRO",
        "42000 Saint-Étienne",
        "Entreprise générale Exemple",
        "À l'attention de Mme Exemple",
        "12 rue des Tilleuls",
        "contact@eg-exemple.fr",
        "Objet : Annexe du lycée — nettoyage",
        "N° | Désignation | Qté | Unité | PU HT | Total HT",
        "1 | 12.1 Nettoyage avant OPR",
        "1.2 | Bâtiment B | 800,5 | m² | 1,50 € | 1 200,75 €",
        "Sous-total |  |  |  | 3 075,75 €",
        "2.1 | Ensemble | 1 | forfait | 900,00 € | 900,00 €",
        "Total HT | 3 975,75 €",
        "TVA 20 % | 795,15 €",
        "Total TTC | 4 770,90 €",
        "Vitrerie haute",
        "Options (non comprises dans le total)",
        "Nettoyage des sols et des menuiseries avant les OPR. (CCTP lot 16.pdf, p. 41)",
        "« Bon pour accord »",
        "Pour ENG PRO : M. Exemple, gérant",
        # the legal line at the foot of every page
        LEGAL,
    ):
        assert part in text, part
    assert "[À COMPLÉTER" not in text


def test_the_company_chooses_what_the_table_shows() -> None:
    plain = written(data(look=Look(line_numbers=False, section_totals=False)))
    assert "Désignation | Qté | Unité | PU HT | Total HT" in plain and "N° | Dés" not in plain
    assert "Bâtiment B | 800,5 | m²" in plain and "Sous-total" not in plain


def test_typed_lines_alone_are_numbered_without_a_rubrique() -> None:
    rows = [
        QuoteRow(ADDED_SECTION, "Nettoyage des vitres", "forfait", Decimal(1), 10_000, 10_000),
        QuoteRow(ADDED_SECTION, "Remise", "forfait", Decimal(1), -1_000, -1_000),
    ]
    text = written(data(table=QuoteTable(rows, [], 9_000, 0), inclusions=[], client_file=False))
    assert ADDED_SECTION not in text and "Sous-total" not in text
    assert "1 | Nettoyage des vitres | 1 | forfait | 100,00 € | 100,00 €" in text
    assert "2 | Remise | 1 | forfait | -10,00 € | -10,00 €" in text
    assert "Prestations comprises" not in text and "dossier de consultation" not in text


def test_the_place_to_sign_is_never_cut_in_two() -> None:
    doc = Document(io.BytesIO(build_quote(data()).to_bytes()))
    [table] = [t for t in doc.tables if "Bon pour accord" in t.rows[0].cells[-1].text]
    assert table.rows[0]._tr.trPr.xpath("w:cantSplit")


def test_what_is_missing_is_asked_for_never_guessed() -> None:
    seller = {"name": "ENG PRO", "siret": "12345678900012"}
    built = build_quote(data(seller=seller, buyer={}, inclusions=[]))
    text = text_of(built.to_bytes())
    assert "[À COMPLÉTER : adresse de l'entreprise]" in text
    assert "[À COMPLÉTER : nom du client]" in text
    assert set(built.to_complete) == {"adresse de l'entreprise", "nom du client"}
    assert "capital" not in text and "RCS" not in text and "TVA FR" not in text


def test_unit_prices_only_give_no_totals() -> None:
    rows = [QuoteRow("Bordereau", "Heure de régie", "heure", None, 3500, None)]
    text = written(data(table=QuoteTable(rows, [], 0, 0)))
    assert "Heure de régie | — | heure | 35,00 € | —" in text
    assert "Total TTC" not in text and "selon les quantités commandées" in text


def test_a_lump_sum_quote_shows_one_price() -> None:
    text = written(data(global_price=True))
    assert "N° | Désignation | Qté | Unité" in text and "PU HT" not in text.split("Options")[0]
    assert "Prix global et forfaitaire HT | 3 975,75 €" in text


def test_a_reduced_vat_rate_is_written_with_its_decimal() -> None:
    assert "TVA 5,5 % | 218,67 €" in written(data(vat_bp=550))


def test_a_company_without_vat_says_so() -> None:
    text = written(data(vat_bp=0, franchise=True))
    assert "TVA non applicable, art. 293 B du CGI" in text
    assert "TVA 0 %" not in text and "Total TTC" not in text
    assert "Net à payer | 3 975,75 €" in text


def test_the_deposit_and_the_terms_of_the_company() -> None:
    text = written(
        data(deposit_bp=3000, terms="Solde à réception de la facture.", payment_methods="virement")
    )
    assert "Acompte 30 % | 1 431,27 €" in text  # of the total with VAT
    assert "Conditions de règlement : Solde à réception de la facture." in text
    assert "Modes de règlement : virement" in text
    assert "IBAN FR76 3000 6000 0112 3456 7890 189 · BIC AGRIFRPP" in text  # where to pay it
    assert "Acompte" not in written(data()) and "IBAN" not in written(data())


def test_a_quote_to_a_person_names_the_mediator() -> None:
    text = written(data(mediator="CM2C, 75017 Paris"))
    assert "Médiateur de la consommation : CM2C, 75017 Paris" in text
    assert "Médiateur" not in written(data())


def test_the_insurance_is_said_when_the_company_gave_it() -> None:
    seller = {**SELLER, "insurer": "AXA, contrat 123, France entière"}
    assert "Assurance professionnelle : AXA, contrat 123" in written(data(seller=seller))
