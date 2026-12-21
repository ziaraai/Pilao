"""Estimated hours (ADR-062): the zones read in a DCE, checked, and the hours of a price line
from the surfaces and the company's own cadences."""

from dataclasses import replace
from decimal import Decimal as D
from typing import Any

import pytest

from app.domain.pricing import PriceLine, fold
from app.domain.surface_hours import (
    MAX_ZONES,
    Zone,
    ZoneIn,
    check_zones,
    estimate,
    line_refs,
    passes_per_year,
    year_hours,
)

CAD = {fold("Salles de sport"): D(600), fold("Sanitaires"): D(80), fold("Vitrerie"): D(50)}


def zone(room: str, kind: str, area: str | None, passes: str | None, **more: Any) -> Zone:
    values: dict[str, Any] = {
        "id": f"z-{room}",
        "site": "Gymnase A",
        "room": room,
        "kind": kind,
        "area": None if area is None else D(area),
        "frequency": "5 fois par semaine",
        "passes": None if passes is None else D(passes),
        "line": "a",
        "file": "CCTP.pdf",
        "page": 2,
    }
    return Zone(**{**values, **more})


HALL = zone("Salle", "Salles de sport", "900", "260")
WC = zone("Vestiaires", "sanitaires ", "80", "260")
WINDOWS = zone("Vitres", "Vitrerie", "100", "12", frequency="1 fois par mois")


def line(unit: str, quantity: int | None = 1, **more: Any) -> PriceLine:
    values: dict[str, Any] = {
        "id": "DQE!B5",
        "sheet": "DQE",
        "section": "Quotidien",
        "label": "Gymnase A",
        "unit": unit,
        "quantity": None if quantity is None else D(quantity),
        "price_cell": "B5",
        "hours_cell": None,
        "rate_cell": None,
        "hourly": False,
        "surcharge": "none",
    }
    return PriceLine(**{**values, **more})


@pytest.mark.parametrize(
    ("unit", "quantity", "zones", "hours", "basis"),
    [
        ("jour", 208, [HALL, WC], "2.5", "par jour"),
        ("Jours", 208, [HALL, WC], "2.5", "par jour"),
        ("passage", 260, [HALL, WC, WINDOWS], "2.59", "par passage"),  # windows: 2 h × 12/260
        ("semaine", 52, [HALL, WC], "12.5", "par semaine"),
        ("mois", 12, [HALL, WC], "54.17", "par mois"),  # 2,5 × 260 ÷ 12
        ("forfait mensuel", 12, [HALL, WC], "54.17", "par mois"),
        ("trimestre", 4, [WINDOWS], "6", "par trimestre"),
        ("semestre", 2, [WINDOWS], "12", "par semestre"),
        ("an", 1, [HALL, WC], "650", "par an"),
        ("Forfait annuel", 1, [HALL, WC], "650", "par an"),
        ("forfait", 1, [HALL, WC], "650", "par an"),
        ("ens", None, [HALL, WC], "650", "par an"),
        ("Ens.", 12, [HALL, WC], "54.17", "par mois"),
        ("m²", 980, [HALL, WC], "0.0026", "par m² et par passage"),
        ("m2/mois", 980, [HALL, WC], "0.0553", "par m² et par mois"),
        ("m²/an", 980, [HALL, WC], "0.6633", "par m² et par an"),
    ],
)
def test_hours_of_a_line(
    unit: str, quantity: int | None, zones: list[Zone], hours: str, basis: str
) -> None:
    found = estimate(line(unit, quantity), zones, CAD)
    assert found is not None
    assert (found.hours, found.basis, found.missing) == (hours, basis, [])


def test_the_calculation_is_said() -> None:
    found = estimate(line("passage"), [HALL, WC, WINDOWS], CAD)
    assert found is not None and found.detail == [
        "Salle : 900 m² ÷ 600 m²/h = 1,5 h",
        "Vestiaires : 80 m² ÷ 80 m²/h = 1 h",
        "Vitres : 100 m² ÷ 50 m²/h = 2 h × 12/260 passages",
    ]
    monthly = estimate(line("mois"), [HALL], CAD)
    assert monthly is not None
    assert monthly.detail == ["Salle : 900 m² ÷ 600 m²/h = 1,5 h × 260 passages par an ÷ 12"]


def test_all_or_nothing() -> None:
    hallway = zone("Couloir", "Circulations", "50", "260")
    found = estimate(line("jour"), [HALL, hallway], CAD)
    assert found is not None
    assert found.hours is None and found.missing == ["cadence « Circulations » à saisir"]
    unknown = [replace(HALL, area=None), replace(WC, kind=""), replace(WINDOWS, passes=None)]
    found = estimate(line("mois"), unknown, CAD)
    assert found is not None and found.hours is None
    assert found.missing == [
        "surface « Salle » à saisir",
        "type de local « Vestiaires » à choisir",
        "nombre de passages « Vitres » à saisir",
    ]


def test_same_written_frequency_needs_no_number_on_a_line_per_pass() -> None:
    daily = [replace(HALL, passes=None, frequency="Quotidien"),
             replace(WC, passes=None, frequency="quotidien")]  # fmt: skip
    per_day = estimate(line("jour"), daily, CAD)
    assert per_day is not None and per_day.hours == "2.5"
    per_month = estimate(line("mois"), daily, CAD)
    assert per_month is not None and per_month.hours is None
    # one frequency known, the other not: nobody can tell how they mix
    mixed = estimate(line("jour"), [HALL, replace(WINDOWS, passes=None)], CAD)
    assert mixed is not None and mixed.missing == ["nombre de passages « Vitres » à saisir"]
    alone = estimate(line("jour"), [replace(HALL, passes=None, frequency="")], CAD)
    assert alone is not None and alone.hours == "1.5"


@pytest.mark.parametrize(("unit", "quantity"), [("U", 1), ("", 1), ("kg", 3), ("forfait", 4)])
def test_a_unit_that_says_nothing_gives_both_figures(unit: str, quantity: int) -> None:
    found = estimate(line(unit, quantity), [HALL, WC], CAD)
    assert found is not None and found.hours is None
    assert "2,5 h par passage, 650 h par an" in found.missing[0]


def test_no_estimate() -> None:
    assert estimate(line("jour"), [], CAD) is None
    assert estimate(line("heure", hourly=True), [HALL], CAD) is None
    huge = estimate(line("an"), [replace(HALL, area=D(9_000_000))], CAD)
    assert huge is not None and huge.hours is None and huge.missing
    dust = estimate(line("m²"), [replace(HALL, area=D(1), kind="k")], {"k": D(100_000)})
    assert dust is not None and dust.hours is None and dust.missing


@pytest.mark.parametrize(
    ("times", "per", "weeks", "passes"),
    [
        (5, "week", None, D(260)),
        (5, "week", 36, D(180)),
        (1, "month", None, D(12)),
        (1, "quarter", None, D(4)),
        (2, "half", None, D(4)),
        (3, "year", None, D(3)),
        (1, "once", None, D(1)),
        (0.5, "week", None, D(26)),
        (None, "week", None, None),
        (5, "day", None, None),
        (5, "", None, None),
        (0, "week", None, None),
        (100, "week", None, None),  # over ten a day
        (5, "week", 60, None),
    ],
)
def test_passes_per_year(
    times: float | None, per: str, weeks: float | None, passes: D | None
) -> None:
    assert passes_per_year(times, per, weeks) == passes


def test_line_refs_tell_repeats_apart() -> None:
    lines = [
        line("jour", id="1"),
        line("jour", id="2", label="GYMNASE  A"),
        line("jour", id="3", label="Gymnase B"),
    ]
    assert line_refs(lines) == {
        "1": "quotidien|gymnase a",
        "2": "quotidien|gymnase a#2",
        "3": "quotidien|gymnase b",
    }


PAGES = {
    ("CCTP.pdf", 2): "Gymnase A | Salle de sport | 12 | 450 | 5 fois par semaine\n"
    "WC | 8,50 m²\nTotal | 1 250,50\nVestiaire hommes 32 m2",
    ("Annexe.xlsx", 1): "Feuille : Surfaces\nSalle de sport | 450\nBureau | 12\nBureau | 12",
}
REFS = {"L1": "quotidien|gymnase a"}


def read(room: str, surface: str | None, **more: Any) -> ZoneIn:
    values: dict[str, Any] = {
        "site": "Gymnase A",
        "room": room,
        "kind": "Salles de sport",
        "surface": surface,
        "frequency": "5 fois par semaine",
        "times": 5,
        "per": "week",
        "line": "L1",
        "file": "CCTP.pdf",
        "page": 2,
    }
    return ZoneIn(**{**values, **more})


def test_a_zone_keeps_its_source_and_its_line() -> None:
    zones, warnings = check_zones([read("Salle de sport", "450")], PAGES, REFS)
    assert warnings == []
    kept = zones[0]
    assert (kept.area, kept.passes, kept.line) == (D(450), D(260), "quotidien|gymnase a")
    assert (kept.file, kept.page, kept.kind) == ("CCTP.pdf", 2, "Salles de sport")
    assert Zone.from_dict(kept.to_dict()) == kept
    assert len({z.id for z in zones}) == 1


def test_what_the_page_does_not_say_is_dropped() -> None:
    proposed = [
        read("Salle de sport", "12 450"),  # « 12 | 450 » may also be one number
        read("WC", "8,50 m²"),  # two letters: nothing to check but the surface
        read("Vestiaire hommes", "32"),
        read("Vestiaire hommes", "320"),  # not written
        read("Local technique", "450"),  # the room is not on the page
        read("Salle de sport", "450", page=9),
        read("Salle de sport", "450", file="Autre.pdf"),
        read("Total", "1 250,50"),  # a total is not a zone: nothing lost
        read("Sous-total vestiaires", "32"),
    ]
    zones, warnings = check_zones(proposed, PAGES, REFS)
    assert [(z.room, z.area) for z in zones] == [
        ("Salle de sport", D(12450)),
        ("WC", D("8.50")),
        ("Vestiaire hommes", D(32)),
    ]
    assert len(warnings) == 1 and warnings[0].startswith("4 zones proposées")


def test_no_surface_written_or_unknown_line() -> None:
    zones, warnings = check_zones(
        [read("Salle de sport", None, line="L9", times=None, kind="  ")], PAGES, REFS
    )
    assert (zones[0].area, zones[0].line, zones[0].passes, zones[0].kind) == (None, None, None, "")
    assert warnings == ["1 zone sans surface écrite : saisissez-la dans le tableau."]


def test_the_same_zone_in_two_files_counts_once() -> None:
    office = {"file": "Annexe.xlsx", "page": 1, "kind": "Bureaux"}
    zones, warnings = check_zones(
        [
            read("Salle de sport", "450"),
            read("Salle de  Sport", "450", file="Annexe.xlsx", page=1),
            read("Bureau", "12", **office),
            read("Bureau", "12", **office),  # two real offices of the same file
        ],
        PAGES,
        REFS,
    )
    assert [z.room for z in zones] == ["Salle de sport", "Bureau", "Bureau"]
    assert len({z.id for z in zones}) == 3
    assert warnings == ["1 zone écrite dans deux documents : comptée une seule fois."]


def test_too_many_zones() -> None:
    zones, warnings = check_zones([read("WC", "8,5")] * (MAX_ZONES + 1), PAGES, REFS)
    assert len(zones) == MAX_ZONES == 400
    assert any("400" in w for w in warnings)


def test_year_hours() -> None:
    hallway = zone("Couloir", "Circulations", "50", "260")
    assert year_hours([HALL, WC, hallway], CAD) == (D(650), 1)
    assert year_hours([replace(HALL, passes=None)], CAD) == (D(0), 1)


def test_the_pages_sent() -> None:
    from app.domain.surface_hours import useful_pages

    pages = [
        ("CCTP.pdf", 1, "Objet du marché"),
        ("CCTP.pdf", 2, "Bureaux 120 m²"),
        ("CCTP.pdf", 3, "la suite du tableau"),
        ("CCTP.pdf", 4, "Les sols : tous les jours"),
        ("CCTP.pdf", 5, "Pénalités"),
        ("Annexe.pdf", 1, "Surface totale"),
        ("Annexe.pdf", 2, "   "),
    ]
    sent, cut = useful_pages(pages, 10_000)
    assert list(sent) == [("CCTP.pdf", 2), ("CCTP.pdf", 3), ("CCTP.pdf", 4), ("Annexe.pdf", 1)]
    assert not cut
    sent, cut = useful_pages(pages, 90)  # the surfaces before the frequencies
    assert cut and ("CCTP.pdf", 4) not in sent and ("CCTP.pdf", 2) in sent
    assert useful_pages(pages[3:5], 10_000) == ({}, False)  # no surface at all
