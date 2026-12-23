import pytest

from app.domain.company_names import bare, looks_public


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Atlas Propreté SARL", "ATLAS PROPRETE"),
        ("S.A.S. Dupont", "DUPONT"),
        ("Mairie de Bron", "COMMUNE DE BRON"),
        ("Ville de Saint-Étienne", "COMMUNE DE SAINT-ETIENNE"),
    ],
)
def test_the_same_company(one: str, other: str) -> None:
    assert bare(one) == bare(other)


def test_another_company() -> None:
    assert bare("Atlas") != bare("Atlas Services")
    assert bare("SARL") == "sarl"  # never nothing


@pytest.mark.parametrize(
    "name", ["Consulat d'Algérie", "Mairie de Bron", "Lycée Jean Moulin", "Préfecture du Rhône"]
)
def test_public_names(name: str) -> None:
    assert looks_public(name)


@pytest.mark.parametrize("name", ["Dupont SA", "Atlas Propreté", "Pharmacie de l'Hôpital"])
def test_private_names(name: str) -> None:
    assert not looks_public(name)
