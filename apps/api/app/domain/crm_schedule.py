"""The rules of the CRM's planning (lot 2, ADR-059), without database: the French holidays, the
dates a slot of a contract's rhythm gives, the state of a visit, the hours and the margin.

A visit's day and start are Paris time; ``now`` and the clocks are aware datetimes."""

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")
LATE_AFTER = timedelta(minutes=15)

VisitState = Literal["upcoming", "in_progress", "done", "late", "cancelled"]


def _easter(year: int) -> date:
    """Easter Sunday (Gregorian calendar, Meeus/Jones/Butcher)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


def french_holidays(year: int) -> frozenset[date]:
    """The 11 public holidays of metropolitan France."""
    easter = _easter(year)
    fixed = [(1, 1), (5, 1), (5, 8), (7, 14), (8, 15), (11, 1), (11, 11), (12, 25)]
    moving = [
        easter + timedelta(days=n) for n in (1, 39, 50)
    ]  # Monday, Ascension, Pentecost Monday
    return frozenset([date(year, m, d) for m, d in fixed] + moving)


def last_planned_day(ends_on: date | None, tacit_renewal: bool) -> date | None:
    """The last day a contract's visits may fall on; None when there is no end (no end date, or a
    tacit renewal that carries it on)."""
    return None if tacit_renewal else ends_on


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def slot_dates(
    *,
    weekday: int,
    every_weeks: int,
    starts_on: date,
    last_day: date | None,
    window_start: date,
    window_end: date,
    skip_holidays: bool,
) -> list[date]:
    """The dates of a slot inside the window: its weekday, every ``every_weeks`` weeks counted from
    the week of the start, never before the start or after the last day, holidays skipped when
    asked."""
    first = max(window_start, starts_on)
    last = window_end if last_day is None else min(window_end, last_day)
    day = first + timedelta(days=(weekday - first.weekday()) % 7)
    origin = _monday(starts_on)
    found: list[date] = []
    while day <= last:
        weeks = (_monday(day) - origin).days // 7
        holiday = skip_holidays and day in french_holidays(day.year)
        if weeks % every_weeks == 0 and not holiday:
            found.append(day)
        day += timedelta(days=7)
    return found


def visit_state(
    status: str,
    day: date,
    start: time,
    clocks: Sequence[tuple[datetime | None, datetime | None]],
    now: datetime,
) -> VisitState:
    """What a visit is now: cancelled or done by its status; in progress when someone arrived and
    someone has not left yet; done when everyone left; late when nobody arrived 15 minutes after
    its start (read in Paris time, summer and winter alike); else upcoming."""
    if status == "cancelled":
        return "cancelled"
    if status == "done":
        return "done"
    arrived = [c for c in clocks if c[0] is not None]
    if arrived:
        if clocks and all(c[0] is not None and c[1] is not None for c in clocks):
            return "done"
        return "in_progress"
    begins = datetime.combine(day, start, PARIS)
    if now.astimezone(PARIS) > begins + LATE_AFTER:
        return "late"
    return "upcoming"


def worked_minutes(arrived: datetime | None, left: datetime | None) -> int:
    """The whole minutes between an arrival and a departure; 0 until both are there."""
    if arrived is None or left is None or left <= arrived:
        return 0
    return int((left - arrived).total_seconds() // 60)


def monthly_planned_minutes(slots: Sequence[tuple[int, int]], every_weeks: int) -> int:
    """Minutes planned in a month by a rhythm: Σ duration × agents (a slot without agent counts
    one), × 52 weeks ÷ 12 months ÷ every N weeks."""
    weekly = sum(duration * max(agents, 1) for duration, agents in slots)
    return round(weekly * 52 / 12 / every_weeks)


def period_revenue_cents(annual_price_cents: int, days: int) -> int:
    """The part of a yearly price that a period of ``days`` days earns."""
    return round(annual_price_cents * days / 365)


def margin_bp(revenue_cents: int, cost_cents: int) -> int | None:
    """The margin in basis points; None without revenue (never a made-up figure)."""
    if revenue_cents <= 0:
        return None
    return round((revenue_cents - cost_cents) * 10_000 / revenue_cents)
