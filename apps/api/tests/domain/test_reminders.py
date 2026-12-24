"""When a reminder is due (ADR-086)."""

from datetime import UTC, date, datetime, time

import pytest

from app.domain.reminders import NotADate, due

NOW = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)  # 10:00 in Paris


def test_a_day_without_an_hour_is_the_morning() -> None:
    assert due(date(2027, 1, 4), None, NOW) == datetime(2027, 1, 4, 7, 30, tzinfo=UTC)
    assert due(date(2027, 7, 5), time(14), NOW) == datetime(2027, 7, 5, 12, 0, tzinfo=UTC)


def test_an_hour_alone_is_the_next_one() -> None:
    assert due(None, time(15), NOW) == datetime(2026, 12, 24, 14, 0, tzinfo=UTC)
    assert due(None, time(9), NOW) == datetime(2026, 12, 25, 8, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("day", "clock", "asked"),
    [
        (None, None, "Quel jour"),
        (date(2026, 12, 23), None, "date est passée"),
        (date(2026, 12, 24), None, "heure est passée"),  # this morning
        (date(2026, 12, 24), time(9, 30), "heure est passée"),
        (date(2030, 1, 1), None, "deux ans"),
    ],
)
def test_what_is_not_a_time_to_come_is_asked(
    day: date | None, clock: time | None, asked: str
) -> None:
    with pytest.raises(NotADate, match=asked):
        due(day, clock, NOW)
