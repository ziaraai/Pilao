"""The browser already on the PC (Edge, else Chrome), in a window of its own with its own profile.

It is an ordinary automated browser and says so to the sites: nothing here hides it.
"""

import contextlib
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Self

from playwright.async_api import (
    BrowserContext,
    Download,
    Error,
    Page,
    Playwright,
    async_playwright,
)

CHANNELS = ("msedge", "chrome")
NO_BROWSER = "Il faut Microsoft Edge ou Google Chrome sur cet ordinateur."
IN_USE = "Pilao DCE est déjà ouvert. Fermez son autre fenêtre, puis recommencez."


class NoBrowser(Exception):
    pass


def _prefer(profile: Path) -> None:
    """A PDF is saved like any other file, not opened in a tab."""
    path = profile / "Default" / "Preferences"
    try:
        prefs: dict[str, Any] = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        prefs = {}
    prefs.setdefault("plugins", {})["always_open_pdf_externally"] = True
    prefs["credentials_enable_service"] = False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(prefs), "utf-8")


class Browser:
    page: Page  # where the sites are opened, one at a time
    panel: Page  # our own page
    context: BrowserContext

    def __init__(
        self, profile: Path, executable_path: str | None = None, headless: bool = False
    ) -> None:
        self._profile, self._path, self._headless = profile, executable_path, headless
        self._playwright: Playwright | None = None
        self.on_download: Callable[[Download], None] = lambda download: None
        self.on_button: Callable[[str, str], None] = lambda token, action: None
        self.on_closed: Callable[[], None] = lambda: None
        self.popups: list[Page] = []

    async def __aenter__(self) -> Self:
        _prefer(self._profile)
        self._playwright = await async_playwright().start()
        try:
            self.context = await self._launch(self._playwright)
        except BaseException:
            await self._playwright.stop()
            raise
        self.context.on("close", lambda _: self.on_closed())
        self.context.on("page", self._opened)
        self.panel = self.context.pages[0]
        self._listen(self.panel)
        await self.new_page()
        return self

    async def __aexit__(self, *_: object) -> None:
        with contextlib.suppress(Error):  # closed by the person
            await self.context.close()
        if self._playwright is not None:
            await self._playwright.stop()

    async def _launch(self, playwright: Playwright) -> BrowserContext:
        options: dict[str, Any] = {
            "headless": self._headless,
            "accept_downloads": True,
            "no_viewport": True,
            "locale": "fr-FR",
            "chromium_sandbox": sys.platform == "win32",
        }
        if self._path:
            return await playwright.chromium.launch_persistent_context(
                self._profile, executable_path=self._path, **options
            )
        for channel in CHANNELS:
            try:
                return await playwright.chromium.launch_persistent_context(
                    self._profile, channel=channel, **options
                )
            except Error as no:
                if "is not found" in no.message or "not found at" in no.message:
                    continue
                if "ProcessSingleton" in no.message or "existing browser session" in no.message:
                    raise NoBrowser(IN_USE) from no
                raise
        raise NoBrowser(NO_BROWSER)

    def _listen(self, page: Page) -> None:
        page.on("download", lambda download: self.on_download(download))
        # a question of the site is the person's to answer: without this, it closes by itself
        page.on("dialog", lambda dialog: None)

    def _opened(self, page: Page) -> None:
        self._listen(page)
        self.popups.append(page)

    async def new_page(self) -> None:
        """The person may have closed the last one."""
        self.page = await self.context.new_page()
        self.popups = [p for p in self.popups if p is not self.page]
        page = self.page

        def pressed(source: dict[str, Any], token: object, action: object) -> None:
            if source["frame"] == page.main_frame:
                self.on_button(str(token), str(action))

        await page.expose_binding("pilaoDce", pressed)
