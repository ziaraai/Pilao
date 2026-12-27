"""The public body a notice speaks of, found by its name (ADR-096): real ways of writing it."""

import pytest

from app.domain.public_buyer import is_the_body, same_body, spoken


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("VILLE DE SAINT-DENIS", "Commune de St Denis"),
        ("Mairie de Wingles", "COMMUNE DE WINGLES"),
        ("Commune d&#039;Izernore", "Mairie d'Izernore"),
        ("Conseil Départemental de l'Essonne", "DEPARTEMENT DE L'ESSONNE"),
        ("Ville de Vineuil (41)", "Ville de Vineuil"),
        ("SDIS 60", "SDIS 60"),
        ("CNFPT - Direction de l'achat public", "CNFPT"),
        ("Mairie La Grand'Croix", "COMMUNE DE LA GRAND CROIX"),
    ],
)
def test_two_ways_of_writing_one_body(a: str, b: str) -> None:
    assert same_body(a, b)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Ville de Tours", "Tours Métropole"),
        ("Ville de Tours", "Commune de Joué-lès-Tours"),
        ("Rennes Métropole", "Ville de Rennes"),
        ("VILLE DE SAINT-DENIS", "COMMUNE DE L'ILE-SAINT-DENIS"),
        ("Département de la Loire", "Département de la Haute-Loire"),
        ("", ""),
    ],
)
def test_two_bodies(a: str, b: str) -> None:
    assert not same_body(a, b)


def test_a_club_that_bears_the_name_of_a_body_is_not_the_body() -> None:
    # nature: the registry's code of the legal form (7 = public law)
    assert is_the_body("Rennes Métropole", ["RENNES METROPOLE"], "7344")
    assert not is_the_body("Rennes Métropole", ["RENNES METROPOLE HANDBALL"], "9220")
    assert not is_the_body("Rennes Métropole", ["RENNES METROPOLE"], "9220")
    assert not is_the_body(
        "Université Rennes 2", ["FEDERATION DES ASSOCIATIONS UNIVERSITE DE RENNES 2"], "9220"
    )


def test_a_town_is_only_a_town() -> None:
    assert is_the_body("Ville de Draveil", ["COMMUNE DE DRAVEIL"], "7210")
    assert not is_the_body("Ville de Draveil", ["DRAVEIL"], "7361")  # its social centre


def test_a_company_buying_as_a_public_body_needs_its_whole_name() -> None:
    assert is_the_body("OPH Var Habitat", ["OPH VAR HABITAT"], "4110")
    assert not is_the_body("SEMNA", ["SEMNA"], "5499")  # one word: too many companies


def test_what_is_asked_to_the_registry() -> None:
    assert spoken("Mairie de Wingles") == "commune de wingles"
    assert spoken("SDIS 60") == "service departemental d incendie et de secours 60"
    assert spoken("Conseil Départemental de l'Essonne") == "departement de l essonne"
