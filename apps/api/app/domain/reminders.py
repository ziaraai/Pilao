"""When a reminder is due (ADR-086): the day and the hour a person says, in Paris."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")
MORNING = time(8, 30)  # no hour said
FURTHEST = timedelta(days=366 * 2)


class NotADate(Exception):
    """What to ask the person, in French."""


def due(day: date | None, clock: time | None, now: datetime) -> datetime:
    """Neither said: nothing is guessed. An hour alone is the next time it comes."""
    here = now.astimezone(PARIS)
    if day is None and clock is None:
        raise NotADate("Quel jour, et à quelle heure ?")
    if day is None:
        assert clock is not None
        today = datetime.combine(here.date(), clock, PARIS)
        day = here.date() if today > here else here.date() + timedelta(days=1)
    at = datetime.combine(day, clock or MORNING, PARIS)
    if at <= here:
        if day == here.date():
            raise NotADate(
                "Cette heure est passée. À quelle heure aujourd'hui, ou quel autre jour ?"
            )
        raise NotADate("Cette date est passée. Quel jour ?")
    if at - here > FURTHEST:
        raise NotADate("C'est dans plus de deux ans. Quel jour, au plus tard dans deux ans ?")
    return at.astimezone(UTC)
