"""The hours for the payroll (lot 3, ADR-060): how many minutes of a clock fall at night (21 h to
6 h), on a Sunday, on a public holiday — each minute read in Paris time, so a clock that crosses
midnight or the change of hour is split right. The three are « dont »: they may overlap. The
total is the time really spent (UTC minutes)."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from app.domain.crm_schedule import PARIS, french_holidays

NIGHT_FROM = 21
NIGHT_TO = 6
MAX_MINUTES = 24 * 60  # a clock longer than a day is a forgotten departure, counted a day


@dataclass(frozen=True)
class HoursSplit:
    total: int
    night: int
    sunday: int
    holiday: int


def split_minutes(arrived: datetime, left: datetime) -> HoursSplit:
    start = arrived.astimezone(UTC).replace(second=0, microsecond=0)
    minutes = min(max(0, int((left - arrived).total_seconds() // 60)), MAX_MINUTES)
    night = sunday = holiday = 0
    holidays: dict[int, frozenset[date]] = {}
    for n in range(minutes):
        local = (start + timedelta(minutes=n)).astimezone(PARIS)
        if local.hour >= NIGHT_FROM or local.hour < NIGHT_TO:
            night += 1
        if local.weekday() == 6:
            sunday += 1
        year = local.year
        if year not in holidays:
            holidays[year] = french_holidays(year)
        if local.date() in holidays[year]:
            holiday += 1
    return HoursSplit(minutes, night, sunday, holiday)
