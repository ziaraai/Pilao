from datetime import UTC, datetime, timedelta

import pytest

from app.domain.deadlines import differs, follows

FIRST = datetime(2026, 12, 24, 11, 0, tzinfo=UTC)
LATER = datetime(2027, 1, 15, 11, 0, tzinfo=UTC)


@pytest.mark.parametrize("decided_by", [None, "dce", "comment", "notice"])
def test_a_postponement_moves_the_dossier(decided_by: str | None) -> None:
    assert follows(FIRST, LATER, decided_by)


@pytest.mark.parametrize("decided_by", ["user", "platform"])
def test_what_the_user_or_the_platform_said_is_only_discussed(decided_by: str) -> None:
    assert not follows(FIRST, LATER, decided_by)


def test_an_empty_date_is_filled() -> None:
    assert follows(None, FIRST, None) and follows(None, FIRST, "user")


def test_an_earlier_or_absurd_date_never_moves_it_alone() -> None:
    assert not follows(LATER, FIRST, None)
    assert not follows(FIRST, FIRST + timedelta(days=400), None)  # the end of the contract
    assert not follows(FIRST, FIRST + timedelta(seconds=30), None)


def test_differs() -> None:
    assert differs(FIRST, LATER) and differs(None, FIRST)
    assert not differs(None, None) and not differs(FIRST, FIRST + timedelta(seconds=59))
