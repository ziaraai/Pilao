"""The towns of France with their centre: found by their name or postal code, and how far apart."""

from app.domain import towns


def test_a_town_is_found_by_its_postal_code_and_name() -> None:
    found = towns.find("42000", "ST ETIENNE")
    assert found is not None and (found.name, found.postal_code) == ("Saint-Étienne", "42000")
    assert towns.find("42000", None) == found  # the only one there
    assert towns.find("42000", "Lyon") is None
    assert towns.find("99999", None) is None


def test_a_postal_code_shared_by_several_towns_needs_the_name() -> None:
    several = towns.at("42400")
    assert [t.name for t in several] == ["Saint-Chamond"]
    shared = towns.at("01400")
    assert len(shared) > 1
    assert towns.find("01400", None) is None
    assert towns.find("01400", "abergement clemenciat") == next(
        t for t in shared if t.name == "L'Abergement-Clémenciat"
    )


def test_what_is_typed_proposes_towns() -> None:
    assert [t.name for t in towns.search("42000")] == ["Saint-Étienne"]
    names = [t.name for t in towns.search("saint etien")]
    assert "Saint-Étienne" in names and len(names) <= 8
    assert towns.search("lyon")[0].name == "Lyon"
    assert towns.search("4") == [] and towns.search("  ") == []


def test_the_distance_between_two_towns() -> None:
    lyon, etienne = towns.find("69003", "Lyon"), towns.find("42000", "Saint-Étienne")
    denis = towns.find("97400", "Saint-Denis")
    assert lyon and etienne and denis
    km = towns.km_between(lyon, etienne)
    assert km is not None and 45 < km < 55
    assert towns.km_between(lyon, lyon) == 0
    noumea = towns.find("98800", "Nouméa")
    assert noumea is not None and towns.km_between(noumea, lyon) is None  # its centre is unknown
