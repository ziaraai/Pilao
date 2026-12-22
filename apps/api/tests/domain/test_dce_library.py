"""« Tous les DCE » (admin, ADR-063): trades of a notice, where its DCE stands, folder names."""

from datetime import UTC, datetime

import pytest

from app.domain.dce_library import folder_name, night_end, state_of, trades_of

DEADLINE = datetime(2027, 1, 21, 23, 30, tzinfo=UTC)  # the 22nd in Paris


@pytest.mark.parametrize(
    ("cpv", "title", "expected"),
    [
        (["90911200"], "Entretien", {"cleaning"}),
        (["90610000"], "Voirie", {"cleaning"}),
        (["45210000"], "Construction d'une école", {"works"}),
        (["45210000", "90911300"], "Travaux et vitrerie", {"works", "cleaning"}),
        (["30200000"], "Nettoyage de serveurs informatiques", {"others"}),  # the code decides
        ([], "Prestations de NETTOYAGE du siège", {"cleaning"}),
        ([], "Bio-nettoyage des blocs", {"cleaning"}),
        ([], "Propreté urbaine", {"cleaning"}),
        ([], "Achat de copieurs", {"others"}),
    ],
)
def test_trades(cpv: list[str], title: str, expected: set[str]) -> None:
    assert trades_of(cpv, title) == expected


@pytest.mark.parametrize(
    ("status", "outcome", "attempts", "robot_can", "expected"),
    [
        (None, None, 0, True, "robot"),
        (None, None, 0, False, "manual"),
        ("running", None, 0, True, "robot"),
        ("done", "ok", 1, True, "done"),
        ("skipped", None, 0, True, "skipped"),
        ("error", "unavailable", 1, True, "robot"),  # another evening
        ("error", "unavailable", 3, True, "manual"),
        ("error", "unavailable", 1, False, "manual"),  # the robot was switched off
        ("error", "captcha", 1, True, "manual"),
    ],
)
def test_states(
    status: str | None, outcome: str | None, attempts: int, robot_can: bool, expected: str
) -> None:
    assert state_of(status, outcome, attempts, robot_can) == expected


def test_folder_names() -> None:
    used: set[str] = set()
    first = folder_name(DEADLINE, "Ville de Lyon", "Nettoyage : écoles / crèches ?", used)
    assert first == "2027-01-22 - Ville de Lyon - Nettoyage écoles crèches"
    assert folder_name(DEADLINE, "Ville de Lyon", "Nettoyage : écoles / crèches ?", used) == (
        "2027-01-22 - Ville de Lyon - Nettoyage écoles crèches (2)"
    )
    assert folder_name(None, None, "CON.", used) == "sans date - acheteur inconnu - CON"
    long = folder_name(DEADLINE, "a" * 300, "Marché. " + "b" * 300, used)
    assert len(long) <= 130 and not long.endswith((" ", "."))


def test_folder_names_differ_whatever_the_case() -> None:
    """Windows and Mac: « Lyon » and « LYON » are the same folder."""
    used: set[str] = set()
    folder_name(DEADLINE, "Lyon", "Nettoyage", used)
    assert folder_name(DEADLINE, "LYON", "NETTOYAGE", used).endswith("(2)")


def test_the_night_ends_at_five() -> None:
    evening = datetime(2026, 12, 22, 20, 10, tzinfo=UTC)
    assert night_end(evening) == datetime(2026, 12, 23, 5, 0, tzinfo=UTC)
    assert night_end(evening.replace(hour=2)) == datetime(2026, 12, 22, 5, 0, tzinfo=UTC)
