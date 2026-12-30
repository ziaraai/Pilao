"""One total headcount, given once, never guessed from lines that may count people twice."""

import pytest

from app.domain.headcount import (
    Team,
    TeamLine,
    alike,
    doubtful,
    fits,
    notice,
    range_text,
)


def line(name: str, count: int, *, crm: bool = False, apart: bool = False) -> TeamLine:
    return TeamLine(name, name, count, from_crm=crm, apart=apart)


def names(groups: list[list[TeamLine]]) -> list[list[str]]:
    return [[x.name for x in group] for group in groups]


def test_the_code_of_the_register_is_said_in_words() -> None:
    assert range_text("11") == "10 à 19 salariés"
    assert range_text("01") == "1 ou 2 salariés"
    assert range_text("00") == "aucun salarié"
    assert range_text("53") == "10 000 salariés et plus"
    assert range_text("NN") is None  # not given by the register
    assert range_text(None) is None
    assert range_text("99") is None  # a code we do not know is not shown raw


@pytest.mark.parametrize(
    ("total", "code", "expected"),
    [(13, "11", True), (25, "11", False), (9, "11", False), (25, None, True), (25, "NN", True)],
)
def test_a_total_is_compared_with_the_register(total: int, code: str | None, expected: bool):
    assert fits(total, code) is expected


def test_two_spellings_of_one_trade_look_alike() -> None:
    lines = [
        line("Agent de propreté", 10),
        line("Agents de service", 10),
        line("Agents de propreté (AS1)", 3),
        line("Chef d'équipe", 2),
    ]
    assert names(alike(lines)) == [
        ["Agent de propreté", "Agents de service", "Agents de propreté (AS1)"]
    ]


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Agent de service AS1", "Agent de service AS2"),  # two levels: two teams
        ("Chef d'équipe", "Agent de service"),
        ("Laveur de vitres", "Agent de propreté"),
        ("Agent de propreté", "Agent de propreté spécialisé en vitrerie"),
    ],
)
def test_two_teams_are_not_confused(one: str, other: str) -> None:
    assert alike([line(one, 3), line(other, 4)]) == []


def test_lines_the_company_said_are_different_people_are_left_alone() -> None:
    said = [line("Agent de propreté", 10, apart=True), line("Agents de service", 10, apart=True)]
    assert alike(said) == []
    # a line added later is asked again
    assert len(alike([*said, line("Agent d'entretien", 2)])) == 1


def test_two_lines_of_the_crm_count_different_people() -> None:
    """Its agents are counted one by one: the same person is never in two lines."""
    crm = [line("Agent de propreté", 4, crm=True), line("Agents de service", 3, crm=True)]
    assert alike(crm) == []
    assert names(alike([*crm, line("Agents d'entretien", 7)])) == [
        ["Agent de propreté", "Agents de service", "Agents d'entretien"]
    ]


def test_without_a_total_the_lines_make_one_only_when_nothing_is_doubtful() -> None:
    clear = [line("Agent de service", 12), line("Chef d'équipe", 2)]
    assert not doubtful(Team(clear, total=None, code="11"))
    assert not doubtful(Team(clear, total=None, code=None))
    assert doubtful(Team(clear, total=None, code="21"))  # the register says 50 to 99
    twice = [line("Agent de propreté", 6), line("Agents de service", 6)]
    assert doubtful(Team(twice, total=None, code="11"))
    assert not doubtful(Team(twice, total=12, code="11"))  # said by the company
    assert not doubtful(Team([], total=None, code="11"))


def test_what_is_doubtful_is_said_with_the_figures() -> None:
    twice = [line("Agent de propreté", 10), line("Agents de service", 15)]
    said = notice(Team(twice, total=None, code="11"))
    assert said is not None
    assert "25 personnes" in said and "10 à 19 salariés" in said
    given = notice(Team(twice, total=13, code="11"))
    assert given is not None and "25 personnes" in given and "13" in given
    outside = notice(Team([line("Agent de service", 20)], total=25, code="11"))
    assert outside is not None and "10 à 19 salariés" in outside
    # office staff is not always listed: fewer people in the lines is normal
    assert notice(Team([line("Agent de service", 10)], total=13, code="11")) is None
    assert notice(Team([line("Agent de service", 12)], total=None, code="11")) is None
    assert notice(Team([], total=None, code="11")) is None
