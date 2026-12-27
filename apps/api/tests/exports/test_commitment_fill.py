"""What Pilao writes in the buyer's act: the profile, the price file, the answers (ADR-098)."""

from dataclasses import replace

import pytest

from app.domain.commitment import ADVANCE, ALONE, ALONE_OPTIONS
from app.domain.form_lines import ADDRESS, AMOUNT, CAPITAL, LEGAL_FORM, SIGNATORY
from app.domain.memoir_checks import marker_key
from app.exports.commitment_fill import Facts, Price, fill, split_name
from app.exports.docx_builder import Line
from tests.acts import act_docx, lines_of

FACTS = Facts(
    name="NET EXEMPLE",
    siret="123 456 789 00012",
    siren="123 456 789",
    legal_form="SARL",
    address_line="4 rue des Lilas",
    postal_code="44000",
    city="Nantes",
    phone="02 40 00 00 00",
    email="contact@net-exemple.fr",
    naf="81.21Z",
    vat_number="FR12 123456789",
    capital="10 000 €",
    registry="RCS Nantes 123 456 789",
    signatory_name="Camille MARTIN",
    signatory_role="Gérante",
    vat_bp=2000,
    price=Price(4_825_050, "DPGF.xlsx"),
)
SEUL = {marker_key(ALONE): ALONE_OPTIONS[0]}


def keys(lines: list[Line]) -> dict[str, Line]:
    return {line.text: line for line in lines}


def test_the_act_is_filled_from_the_profile_and_the_price_file() -> None:
    out = fill(act_docx(), replace(FACTS, answers=SEUL))
    said = lines_of(out.content)
    for expected in (
        "☒ Le candidat, se présentant seul",
        "M. Camille MARTIN agissant en qualité de Gérante ;",
        "engage la société NET EXEMPLE, sur la base de son offre ;",
        "Forme juridique | SARL",
        "Capital social | 10 000 €",
        "Adresse du siège social | 4 rue des Lilas, 44000 Nantes",
        "Code APE | 81.21Z",
        "Inscription au registre du commerce (RCS) | Nantes 123 456 789",
        "Montant hors TVA : 48\u00a0250,50 €",
        "Taux de la TVA : 20 %",
        "Montant de la TVA : 9\u00a0650,10 €",
        "Montant TTC : 57\u00a0900,60 €",
        "Montant TTC (en lettres) : cinquante-sept mille neuf cents euros et soixante centimes",
        "☐ Le groupement solidaire, dont le mandataire est désigné ci-dessous",
    ):
        assert expected in said
    amount = keys(out.lines)[AMOUNT]
    assert (amount.value, amount.source) == ("48\u00a0250,50 €", "DPGF.xlsx")
    assert (out.ht_cents, out.vat_bp) == (4_825_050, 2000)
    # what stays with the company is told, never asked
    assert out.left == ["bank", "sign"]
    assert not [t for t in out.to_complete if "IBAN" in t or "Fait" in t]


def test_what_is_missing_is_asked_and_written_in_the_act() -> None:
    bare = Facts(name="NET EXEMPLE", siret="123 456 789 00012", siren="123 456 789")
    out = fill(act_docx(), bare)
    said = lines_of(out.content)
    assert "Forme juridique | [À COMPLÉTER : forme juridique]" in said
    assert f"M. [À COMPLÉTER : {SIGNATORY}] agissant en qualité de" in "\n".join(said)
    assert f"Montant hors TVA : [À COMPLÉTER : {AMOUNT}] €" in said
    assert {LEGAL_FORM, SIGNATORY, ADDRESS, CAPITAL, AMOUNT, ALONE, ADVANCE} <= set(out.to_complete)
    assert len(set(out.to_complete)) == len(out.to_complete)  # one question for the same thing
    assert (out.ht_cents, out.vat_bp) == (None, None)
    assert "Délai d'intervention en cas d'urgence proposé : [À COMPLÉTER] heures" in said
    missing = keys(out.lines)[SIGNATORY]
    assert missing.value is None and missing.label == "Nom et qualité du signataire"


def test_the_answers_of_the_dossier_come_first() -> None:
    said = {
        SIGNATORY: "Dominique DUPONT, directeur général",
        ADDRESS: "8 quai de la Loire, 44100 Nantes",
        AMOUNT: "50 000 €",
        ADVANCE: "Renoncer à l'avance",
        "délai d'intervention en cas d'urgence proposé … heures": "4",
    }
    out = fill(act_docx(), replace(FACTS, answers={marker_key(k): v for k, v in said.items()}))
    text = "\n".join(lines_of(out.content))
    assert "M. Dominique DUPONT agissant en qualité de directeur général ;" in text
    assert "Adresse du siège social | 8 quai de la Loire, 44100 Nantes" in text
    assert "Montant hors TVA : 50\u00a0000,00 €" in text and "TTC : 60\u00a0000,00 €" in text
    assert "Délai d'intervention en cas d'urgence proposé : 4 heures" in text
    assert "l'avance :\n☒ Oui\n☐ Non" in text  # « refuse de percevoir »
    assert out.ht_cents == 5_000_000
    assert keys(out.lines)[AMOUNT].answered is True


def test_a_group_is_left_to_the_company() -> None:
    out = fill(act_docx(), replace(FACTS, answers={marker_key(ALONE): ALONE_OPTIONS[1]}))
    assert lines_of(out.content) == lines_of(act_docx())
    assert out.group and out.to_complete == [] and out.ht_cents is None
    assert [line.text for line in out.lines] == [ALONE]  # still there, to take it back


def test_a_company_outside_vat() -> None:
    out = fill(act_docx(), replace(FACTS, vat_bp=0))
    text = "\n".join(lines_of(out.content))
    assert "Taux de la TVA : 0 %" in text and "Montant TTC : 48\u00a0250,50 €" in text


def test_an_amount_of_one_year_is_said() -> None:
    assert fill(act_docx(yearly=True), FACTS).yearly
    assert not fill(act_docx(), FACTS).yearly


@pytest.mark.parametrize(
    ("name", "parts"),
    [
        ("Camille MARTIN", ("MARTIN", "Camille")),
        ("LE GALL Jean-Marc", ("LE GALL", "Jean-Marc")),
        ("Mme Camille MARTIN", ("MARTIN", "Camille")),
        ("Camille Martin", None),  # which one is the family name?
        ("CAMILLE MARTIN", None),
        ("MARTIN", None),
    ],
)
def test_the_family_name_is_only_known_when_it_shows(
    name: str, parts: tuple[str, str] | None
) -> None:
    assert split_name(name) == parts
