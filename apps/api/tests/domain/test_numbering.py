"""How a company numbers its documents (ADR-090): what is written, what comes next."""

import pytest

from app.domain.numbering import NumberFormat, following, prefix_problem


@pytest.mark.parametrize(
    ("form", "prefix", "written"),
    [
        (NumberFormat(), "F", "F-2027-0042"),
        (NumberFormat(year="yy", digits=3), "FAC", "FAC-27-042"),
        (NumberFormat(year="none", digits=5), "DEV", "DEV-00042"),
        (NumberFormat(separator="", digits=3), "F", "F2027042"),
        (NumberFormat(), "", "2027-0042"),  # no prefix: the year alone
    ],
)
def test_a_number_is_written_the_company_s_way(
    form: NumberFormat, prefix: str, written: str
) -> None:
    assert form.write(prefix, 2027, 42) == written


def test_a_number_longer_than_its_zeros_is_never_cut() -> None:
    assert NumberFormat(digits=3).write("F", 2027, 1234) == "F-2027-1234"


def test_what_comes_next() -> None:
    # nothing yet: the first number asked for, else 1
    assert following(None, None) == 1
    assert following(None, 119) == 119
    # numbers never go back, and the first number asked for only counts until it is passed
    assert following(7, None) == 8
    assert following(7, 119) == 119
    assert following(120, 119) == 121


@pytest.mark.parametrize(
    ("prefix", "separator", "ok"),
    [
        ("F", "-", True),
        ("EG", "", True),
        ("", "-", True),
        ("FA.B", "-", True),
        ("F1", "-", True),
        ("F1", "", False),  # « F1 » then « 2027 »: nobody could tell them apart
        ("F/X", "-", False),
        ("ABCDEFGHIJK", "-", False),
    ],
)
def test_which_prefixes_are_taken(prefix: str, separator: str, ok: bool) -> None:
    assert (prefix_problem(prefix, NumberFormat(separator=separator)) is None) is ok


def test_no_prefix_needs_the_year() -> None:
    assert prefix_problem("", NumberFormat(year="none")) is not None
