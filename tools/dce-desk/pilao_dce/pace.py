"""The program is never in a hurry on a site: AWS refused it on its first day (2026-12-28)."""

import time
from urllib.parse import urlsplit

REST = 10.0  # seconds between two pages, as for Pilao's own robot (ADR-045)
BETWEEN = 120.0  # between two DCE of one site


class Pace:
    """The time between two pages the program opens on one site, and between two DCE."""

    def __init__(self, rest: float = REST, between: float = BETWEEN) -> None:
        self._rest, self._between = rest, max(rest, between)
        self._last: dict[str, float] = {}

    def left(self, url: str, next_dce: bool = False) -> float:
        last = self._last.get(urlsplit(url).netloc)
        rest = self._between if next_dce else self._rest
        return 0 if last is None else max(0, last + rest - time.monotonic())

    def opened(self, url: str) -> None:
        self._last[urlsplit(url).netloc] = time.monotonic()
