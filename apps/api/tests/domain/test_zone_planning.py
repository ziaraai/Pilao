"""The dated planning of a memoir, made by Pilao from the zones of the DCE (ADR-108)."""

from typing import Any

from app.domain.zone_planning import TITLE, planned_zones, with_planning

ZONES: list[dict[str, Any]] = [
    {"name": "Hall", "start": "2027-02-22", "end": "2027-02-26"},
    {"name": "Pharmacie | stock", "start": "2027-02-08", "end": "2027-02-19", "surface_m2": 1240.5},
    {"name": "Cour", "when": "à la fin de la phase 2"},
    {"name": "Toiture", "start": "2027-03-20", "end": "2027-03-01"},  # read backwards: left out
]
TEXT = "## 2. Planning\n\nNous livrons zone par zone.\n\n### Nos engagements\n\n- Un"


def test_the_table_is_in_the_order_of_the_dates() -> None:
    text = with_planning(TEXT, ZONES)
    table = text.split(TITLE)[1].split("### Nos engagements")[0]
    rows = [line for line in table.splitlines() if line.startswith("|")]
    assert rows[0] == "| Zone | Début | Fin | Jours ouvrés | Surface |"
    assert rows[2] == "| Pharmacie / stock | 08/02/2027 | 19/02/2027 | 10 | 1 240,5 m² |"
    assert rows[3] == "| Hall | 22/02/2027 | 26/02/2027 | 5 | non précisée |"
    assert "Cour : à la fin de la phase 2" in table  # no day is written: none is made up
    assert "Toiture" not in table
    assert text.endswith("### Nos engagements\n\n- Un")


def test_the_table_is_not_added_twice() -> None:
    once = with_planning(TEXT, ZONES)
    assert with_planning(once, ZONES) == once
    # the dates changed since (a new version of the DCE): the old table goes
    later = [{**ZONES[0], "end": "2027-02-27"}, *ZONES[1:]]
    again = with_planning(once, later)
    assert again.count(TITLE) == 1 and "27/02/2027" in again and "26/02/2027" not in again


def test_without_two_dated_zones_there_is_no_table() -> None:
    assert with_planning(TEXT, ZONES[:1]) == TEXT
    assert with_planning(TEXT, []) == TEXT


def test_the_table_is_read_back_from_the_text() -> None:
    """A date the company corrected in the text is the one the bars of the Word show."""
    text = with_planning(TEXT, ZONES).replace("26/02/2027", "27/02/2027")
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in text.splitlines()
        if line.startswith("|") and "---" not in line
    ]
    found = planned_zones(rows[0], rows[1:])
    assert found is not None and [z.name for z in found] == ["Pharmacie / stock", "Hall"]
    assert found[1].end.isoformat() == "2027-02-27"
    assert planned_zones(["Local", "Fréquence"], [["Hall", "1 fois"]]) is None
