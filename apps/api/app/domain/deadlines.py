"""The deadline of a dossier follows what the buyer says last (ADR-075), without any AI.

A postponement read in the DCE moves the dossier's date by itself, and always leaves a trace:
the former date, and the page that says so. An earlier date is only proposed: the notice may
have been corrected since the DCE was made. What the user decided, or what the platform shows,
never moves without them.
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

SAME = timedelta(minutes=1)
FAR = timedelta(days=365)  # further than any postponement: more likely a misread date
FIRM = frozenset({"user", "platform"})
PARIS = ZoneInfo("Europe/Paris")


def parse_datetime(value: str | None) -> datetime | None:
    """ISO 8601 from the model; a date without time means end of day, Paris time."""
    if not value:
        return None
    text = value.strip()
    try:
        if len(text) == 10:  # "2026-12-15": a whole day, not midnight
            parsed = datetime.combine(date.fromisoformat(text), time(23, 59))
        else:
            parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=PARIS)


def differs(one: datetime | None, other: datetime | None) -> bool:
    if one is None or other is None:
        return one is not other
    return abs(one - other) > SAME


def follows(current: datetime | None, read: datetime, decided_by: str | None) -> bool:
    """Whether the dossier takes, by itself, the date read in the DCE."""
    if current is None:
        return True
    if decided_by in FIRM or not differs(current, read):
        return False
    return timedelta(0) < read - current <= FAR
