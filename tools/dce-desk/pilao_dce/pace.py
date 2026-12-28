"""The program is never in a hurry on a site: AWS refused it on its first day (2026-12-28)."""

import time
from urllib.parse import urlsplit

REST = 10.0  # seconds, as for Pilao's own robot (ADR-045)


class Pace:
    """The time between two pages the program opens on one site, whatever the notice."""

    def __init__(self, rest: float = REST) -> None:
        self._rest = rest
        self._last: dict[str, float] = {}

    def left(self, url: str) -> float:
        last = self._last.get(urlsplit(url).netloc)
        return 0 if last is None else max(0, last + self._rest - time.monotonic())

    def opened(self, url: str) -> None:
        self._last[urlsplit(url).netloc] = time.monotonic()
