"""Where a program may click: robots.txt, read on the site itself."""

from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

AGENT = "PilaoDCE"


class Robots:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http
        self._sites: dict[str, RobotFileParser | None] = {}  # None: no answer, no click

    async def allow(self, url: str) -> bool:
        """No robots.txt (404): nothing is forbidden. Any other failure: we do not know, so no."""
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            return False
        site = f"{parts.scheme}://{parts.netloc}"
        if site not in self._sites:
            self._sites[site] = await self._read(site)
        rules = self._sites[site]
        return rules is not None and rules.can_fetch(AGENT, url)

    async def _read(self, site: str) -> RobotFileParser | None:
        try:
            res = await self._http.get(f"{site}/robots.txt", follow_redirects=True, timeout=15)
        except httpx.HTTPError:
            return None
        rules = RobotFileParser()
        if res.status_code in (404, 410):
            rules.parse([])
        elif res.status_code == 200:
            rules.parse(res.text.splitlines())
        else:
            return None
        return rules
