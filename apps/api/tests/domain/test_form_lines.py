"""The lines of the pre-filled documents (ADR-078): explained, and filed in the profile."""

import pytest

from app.domain.company import vat_number
from app.domain.form_lines import euro_cents, goes_to_profile, hint, profile_change
from app.domain.memoir_checks import marker_key
from app.exports.dc_forms import (
    ALONE,
    CANDIDACY,
    FORMS,
    GROUPING,
    RECEIVERSHIP,
    SUBCONTRACTING,
    Company,
    FormData,
    Sourced,
)


def empty(**more: object) -> FormData:
    company = Company("A", "12345678900011", "123456789", vat_number("123456789"))
    return FormData(company=company, buyer=Sourced(None), title=Sourced(None), **more)  # type: ignore[arg-type]


def test_every_line_a_document_can_ask_is_explained() -> None:
    data = empty(
        trades=["nettoyage_locaux"],
        answers={marker_key(ALONE): "Le candidat est un groupement d'entreprises"},
    )
    asked = {k: line for _, build in FORMS.values() for k, line in build(data).lines.items()}
    assert len(asked) > 30
    unexplained = [
        line.text for key, line in asked.items() if line.value is None and hint(key) is None
    ]
    assert unexplained == ["objet de la consultation"]  # a dossier always has a title


def test_boxes_are_ticked_only_by_the_company() -> None:
    form = FORMS["dc1"][1](empty())
    text = "\n".join(p.text for p in form.doc.paragraphs)
    assert "☒" not in text
    assert {CANDIDACY, ALONE} <= set(form.to_complete) and GROUPING not in form.to_complete

    answers = {
        marker_key(ALONE): "Le candidat est un groupement d'entreprises",
        marker_key(GROUPING): "solidaire",
        marker_key(CANDIDACY): "Lot 1 : Bureaux\nLot 3 : Vitres",
    }
    lots = ["Lot 1 : Bureaux", "Lot 2 : Écoles", "Lot 3 : Vitres"]
    form = FORMS["dc1"][1](empty(lots=lots, answers=answers))
    text = "\n".join(p.text for p in form.doc.paragraphs)
    assert "☐ Le candidat se présente seul     ☒ Le candidat est un groupement" in text
    assert "☐ conjoint     ☒ solidaire" in text
    assert "☒ Lot 1 : Bureaux\n☐ Lot 2 : Écoles\n☒ Lot 3 : Vitres" in text
    assert "Lot visé : Lot 1 : Bureaux\nLot 3 : Vitres" in text  # what was ticked, not asked again
    assert "☐ Le candidat déclare sur l'honneur" in text  # never ticked by Pilao
    assert not {CANDIDACY, ALONE, GROUPING} & set(form.to_complete)

    # a box that no longer exists (the lots changed): asked again, nothing ticked
    form = FORMS["dc1"][1](empty(lots=["Lot 1 : Autre"], answers=answers))
    assert CANDIDACY in form.to_complete
    assert "☒ Lot" not in "\n".join(p.text for p in form.doc.paragraphs)


def test_an_answer_is_written_word_for_word_and_wins() -> None:
    answers = {
        marker_key("nom de l'acheteur"): "Ville *de* Lyon",
        marker_key(RECEIVERSHIP): "Non",
        marker_key(SUBCONTRACTING): "Le candidat n'envisage pas de sous-traiter",
        marker_key("part du chiffre d'affaires N-1 pour ce type de prestations"): "90 %",
    }
    data = empty(answers=answers)
    data.buyer = Sourced("Mairie", "RC.pdf p. 1")
    form = FORMS["dc2"][1](data)
    text = "\n".join(p.text for p in form.doc.paragraphs)
    assert "Acheteur : Ville *de* Lyon" in text and "RC.pdf" not in text
    assert "☐ Oui (joindre la copie du jugement)     ☒ Non" in text
    assert "☒ Le candidat n'envisage pas de sous-traiter" in text
    cells = [c.text for row in form.doc.tables[0].rows for c in row.cells]
    assert "90 %" in cells
    line = form.lines[marker_key("nom de l'acheteur")]
    assert line.label == "Acheteur" and line.answered and line.source is None


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("850 000 €", 85_000_000),
        ("850\u202f000,50 € HT", 85_000_050),
        ("850.000", 85_000_000),
        ("1,2 M€", 120_000_000),
        ("850 k€", 85_000_000),
        ("2 millions d'euros", 200_000_000),
        ("environ 850 000", None),
        ("90 %", None),
    ],
)
def test_an_amount_is_read_or_left(text: str, cents: int | None) -> None:
    assert euro_cents(text) == cents


def test_what_an_answer_changes_in_the_profile() -> None:
    def change(text: str, answer: str) -> dict[str, str | int] | None:
        return profile_change(marker_key(text), answer)

    assert change("adresse du siège social", "12 rue de la Paix, 69001 Lyon") == {
        "address_line": "12 rue de la Paix",
        "postal_code": "69001",
        "city": "Lyon",
    }
    assert change("adresse du siège social", "rue de la Paix") is None
    assert change("personne habilitée à engager l'entreprise", "Karim Martin, gérant") == {
        "signatory_name": "Karim Martin",
        "signatory_role": "gérant",
    }
    assert change("personne habilitée à engager l'entreprise", "Karim Martin") == {
        "signatory_name": "Karim Martin"
    }
    assert change("code NAF", "8121z") == {"naf_code": "81.21Z"}
    assert change("chiffre d'affaires N-2", "850 000 €") == {"revenue_y2_cents": 85_000_000}
    assert change("lieu et date de signature", "Lyon, demain") is None
    assert goes_to_profile(marker_key("forme juridique"))
    assert not goes_to_profile(marker_key("nom de l'acheteur"))


def test_the_part_of_the_activity_is_kept_in_euros_only() -> None:
    """The DC2 asks it for three years (ADR-099); a percentage stays in the dossier."""
    key = marker_key("part du chiffre d'affaires N-2 pour ce type de prestations")
    assert goes_to_profile(key)
    assert profile_change(key, "600 000 €") == {"activity_y2_cents": 60_000_000}
    assert profile_change(key, "90 %") is None
