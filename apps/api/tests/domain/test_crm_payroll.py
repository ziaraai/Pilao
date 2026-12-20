"""The hours for the payroll (lot 3, ADR-060): night, Sunday and public-holiday minutes read in
Paris time, minute by minute; the total is the time really spent."""

from datetime import UTC, datetime, timedelta

from app.domain.crm_payroll import HoursSplit, split_minutes
from app.services.documents import PARIS


def paris(*a: int) -> datetime:
    return datetime(*a, tzinfo=PARIS)  # type: ignore[misc]


def test_evening_night_and_sunday() -> None:
    assert split_minutes(paris(2027, 1, 11, 20), paris(2027, 1, 11, 23)) == HoursSplit(
        180, 120, 0, 0
    )
    assert split_minutes(paris(2027, 1, 16, 22), paris(2027, 1, 17, 2)) == HoursSplit(
        240, 240, 120, 0
    )
    assert split_minutes(paris(2027, 1, 18, 5), paris(2027, 1, 18, 8)) == HoursSplit(180, 60, 0, 0)


def test_a_public_holiday() -> None:
    assert split_minutes(paris(2027, 7, 14, 9), paris(2027, 7, 14, 12)) == HoursSplit(
        180, 0, 0, 180
    )


def test_the_spring_clock_change_counts_the_real_time() -> None:
    start = datetime(2027, 3, 28, 0, 30, tzinfo=UTC)  # 01:30 in Paris
    split = split_minutes(start, start + timedelta(hours=2))
    assert split.total == 120 and split.night == 120


def test_nothing_or_backwards_is_zero_and_a_day_at_most() -> None:
    at = paris(2027, 1, 11, 8)
    assert split_minutes(at, at) == HoursSplit(0, 0, 0, 0)
    assert split_minutes(at, at - timedelta(hours=1)) == HoursSplit(0, 0, 0, 0)
    assert split_minutes(at, at + timedelta(hours=30)).total == 24 * 60
