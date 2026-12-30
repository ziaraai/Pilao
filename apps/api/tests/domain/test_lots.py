"""Which lots the company answers, and what of a DCE speaks only of the others (ADR-107)."""

import pytest

from app.domain.lots import (
    ALL,
    Lot,
    chosen,
    lots_of,
    names_only_others,
    only_for_others,
    said_in,
    written,
)

LOTS = [
    Lot("1", "Gros œuvre", 90_000_000),
    Lot("2", "Peinture", None),
    Lot("15", "Nettoyage de fin de chantier", 2_500_000),
]
CLEANING = LOTS[2]


def test_the_lots_as_the_analysis_read_them() -> None:
    data = {
        "key_info": {
            "lots": [
                {"number": "01", "title": "Gros œuvre", "estimated_amount_eur_ht": 900_000},
                {"number": None, "title": "Vitrerie"},
            ]
        }
    }
    first, second = lots_of(data)
    assert (first.number, first.label, first.amount_cents) == (
        "1",
        "Lot 1 : Gros œuvre",
        90_000_000,
    )
    assert (second.label, second.amount_cents) == ("Vitrerie", None)
    assert lots_of({}) == [] and lots_of(None) == []


@pytest.mark.parametrize(
    "label",
    [
        "Lot 15 : Nettoyage de fin de chantier",
        "lot n° 15",
        "Lot n°15 nettoyage",
        "15",
        "15 - Nettoyage",
        "Nettoyage de fin de chantier",
    ],
)
def test_a_lot_is_recognised_however_it_was_written(label: str) -> None:
    assert chosen(LOTS, label) == [CLEANING]


def test_several_lots_or_all_of_them() -> None:
    assert chosen(LOTS, written(LOTS[1:])) == LOTS[1:]
    assert chosen(LOTS, "Lots 2 et 15") == LOTS[1:]
    assert chosen(LOTS, "Lots 1, 2") == LOTS[:2]
    assert chosen(LOTS, ALL) == LOTS
    assert written(LOTS, LOTS) == ALL


def test_what_is_not_recognised_is_not_guessed() -> None:
    assert chosen(LOTS, None) is None and chosen(LOTS, "  ") is None
    assert chosen(LOTS, "Lot 7") == []  # said, but none of these
    two = [Lot("1", "Bâtiment 2", None), Lot("2", "Bâtiment 1", None)]
    assert chosen(two, "Lot 1 : Bâtiment 2") == two[:1]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Nous répondons seulement au lot 15 (Nettoyage de fin de chantier).", [CLEANING]),
        ("on répond au lot 15 uniquement", [CLEANING]),
        ("Répondre aux lots 2 et 15", LOTS[1:]),
        ("Nous répondons seulement au lot « Peinture ».", LOTS[1:2]),
        ("Nous ne répondons pas au lot 1", None),
        ("Le lot 1 demande une visite", None),
        ("Mettre en avant notre matériel", None),
    ],
)
def test_the_lot_said_in_a_comment(text: str, expected: list[Lot] | None) -> None:
    assert said_in(LOTS, text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Lot 1 : visite obligatoire du site", True),
        ("Qualification Qualibat exigée pour les lots 1 et 2", True),
        ("Lots 1 et 15 : visite obligatoire", False),
        ("Lots 1 à 2 : visite obligatoire", True),
        ("Lots 2 à 15 : visite obligatoire", False),
        ("Pénalités de 500 € par jour de retard", False),
        ("Lot n° 15 : nettoyage en deux phases", False),
        ("Voir le lot 3 du RC", False),  # not a lot of this market: nothing is dropped on a doubt
    ],
)
def test_what_speaks_only_of_the_other_lots(text: str, expected: bool) -> None:
    assert only_for_others(LOTS, [CLEANING], text) is expected


def test_nothing_is_dropped_when_every_lot_is_answered() -> None:
    assert not only_for_others(LOTS, LOTS, "Lot 1 : visite obligatoire")
    assert not only_for_others(LOTS, [], "Lot 1 : visite obligatoire")


@pytest.mark.parametrize(
    ("name", "others"),
    [
        ("CCTP LOT 3.pdf", True),
        ("CCTP_Lot03_Peinture.pdf", True),
        ("CCTP LOT 15.pdf", False),
        ("CCTP Lots 1 à 15.pdf", False),
        ("CCTP commun.pdf", False),
        ("Plan du lotissement 3.pdf", False),
    ],
)
def test_a_piece_named_after_another_lot(name: str, others: bool) -> None:
    assert names_only_others("Lot 15 : Nettoyage de fin de chantier", name) is others
    assert not names_only_others(None, name) and not names_only_others(ALL, name)
