"""The rules of the CRM's planning (lot 2): holidays, the dates of a slot, the state of a visit,
hours and margin."""

from datetime import UTC, date, datetime, time, timedelta

from app.domain.crm_schedule import (
    french_holidays,
    last_planned_day,
    margin_bp,
    monthly_planned_minutes,
    period_revenue_cents,
    slot_dates,
    visit_state,
    worked_minutes,
)


def test_french_holidays_2027() -> None:
    h = french_holidays(2027)
    assert len(h) == 11
    assert {
        date(2027, 3, 29),
        date(2027, 5, 6),
        date(2027, 5, 17),
    } <= h  # Pâques, Ascension, Pentecôte
    assert {date(2027, 1, 1), date(2027, 7, 14), date(2027, 12, 25)} <= h
    assert {date(2026, 4, 6), date(2026, 5, 14), date(2026, 5, 25)} <= french_holidays(2026)


def test_slot_dates_every_two_weeks_from_the_start_week() -> None:
    days = slot_dates(
        weekday=1,
        every_weeks=2,
        starts_on=date(2027, 1, 4),
        last_day=None,
        window_start=date(2027, 1, 1),
        window_end=date(2027, 2, 1),
        skip_holidays=True,
    )
    assert days == [date(2027, 1, 5), date(2027, 1, 19)]


def test_slot_dates_stop_at_the_last_day_and_skip_holidays() -> None:
    days = slot_dates(
        weekday=0,
        every_weeks=1,
        starts_on=date(2027, 3, 1),
        last_day=date(2027, 4, 5),
        window_start=date(2027, 3, 20),
        window_end=date(2027, 5, 1),
        skip_holidays=True,
    )
    assert days == [date(2027, 3, 22), date(2027, 4, 5)]  # 29/03 lundi de Pâques sauté
    kept = slot_dates(
        weekday=0,
        every_weeks=1,
        starts_on=date(2027, 3, 1),
        last_day=None,
        window_start=date(2027, 3, 29),
        window_end=date(2027, 3, 29),
        skip_holidays=False,
    )
    assert kept == [date(2027, 3, 29)]


def test_slot_dates_never_before_the_start() -> None:
    days = slot_dates(
        weekday=2,
        every_weeks=1,
        starts_on=date(2027, 1, 14),
        last_day=None,
        window_start=date(2027, 1, 1),
        window_end=date(2027, 1, 21),
        skip_holidays=True,
    )
    assert days == [date(2027, 1, 20)]


def test_last_planned_day() -> None:
    assert last_planned_day(date(2027, 6, 30), False) == date(2027, 6, 30)
    assert last_planned_day(date(2027, 6, 30), True) is None
    assert last_planned_day(None, False) is None


def test_late_is_read_in_paris_time_winter_and_summer() -> None:
    winter = datetime(2027, 1, 12, 6, 16, tzinfo=UTC)  # 07:16 à Paris
    summer = datetime(2027, 7, 12, 5, 16, tzinfo=UTC)  # 07:16 à Paris
    assert visit_state("planned", date(2027, 1, 12), time(7), [(None, None)], winter) == "late"
    assert visit_state("planned", date(2027, 7, 12), time(7), [(None, None)], summer) == "late"
    early = datetime(2027, 7, 12, 5, 14, tzinfo=UTC)
    assert visit_state("planned", date(2027, 7, 12), time(7), [(None, None)], early) == "upcoming"


def test_visit_states() -> None:
    now = datetime(2027, 1, 12, 9, tzinfo=UTC)
    t = datetime(2027, 1, 12, 6, tzinfo=UTC)
    day = date(2027, 1, 12)
    assert visit_state("cancelled", day, time(7), [], now) == "cancelled"
    assert visit_state("done", day, time(7), [], now) == "done"
    assert visit_state("planned", day, time(7), [(t, None), (None, None)], now) == "in_progress"
    assert visit_state("planned", day, time(7), [(t, t + timedelta(hours=2))], now) == "done"
    assert visit_state("planned", date(2027, 1, 13), time(7), [], now) == "upcoming"


def test_hours_and_margin() -> None:
    a = datetime(2027, 1, 12, 6, tzinfo=UTC)
    assert worked_minutes(a, a + timedelta(minutes=125)) == 125
    assert worked_minutes(a, None) == 0
    assert worked_minutes(None, a) == 0
    assert monthly_planned_minutes([(120, 2), (60, 0)], 1) == 1300  # (240 + 60) × 52 ÷ 12
    assert monthly_planned_minutes([(120, 1)], 2) == 260
    assert period_revenue_cents(365_000, 30) == 30_000
    assert margin_bp(10_000, 7_500) == 2500
    assert margin_bp(0, 100) is None
    assert margin_bp(10_000, 12_000) == -2000
