"""The browser already on the PC (Edge, else Chrome), in a window of its own with its own profile.

It is an ordinary automated browser and says so to the sites: nothing here hides it.
"""

import asyncio
import contextlib
import json
import logging
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Self

from playwright.async_api import (
    BrowserContext,
    CDPSession,
    Download,
    Error,
    Page,
    Playwright,
    Route,
    async_playwright,
)

logger = logging.getLogger("pilao_dce")
CHANNELS = ("msedge", "chrome")
NO_BROWSER = "Il faut Microsoft Edge ou Google Chrome sur cet ordinateur."
PDF = "application/pdf"
PANEL = "https://pilao-dce.localhost"  # our own page: the browser asks nobody for it
OWN = ("edge:", "chrome:", "devtools:")  # the browser's own pages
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


def _to_save(headers: list[dict[str, str]]) -> list[dict[str, str]] | None:
    """The headers that make the browser save this answer. None: they are fine as they are."""
    said = {h["name"].lower(): h["value"].strip() for h in headers}
    if not said.get("content-type", "").lower().startswith(PDF):
        return None
    how = said.get("content-disposition", "")
    if how.lower().startswith("attachment"):
        return None
    _, _, name = how.partition(";")
    kept = [h for h in headers if h["name"].lower() != "content-disposition"]
    value = f"attachment;{name}" if name else "attachment"
    return [*kept, {"name": "Content-Disposition", "value": value}]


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
        self._saving: dict[Page, asyncio.Task[None]] = {}
        self._answers: set[asyncio.Task[None]] = set()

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

    async def open_panel(self, html: str) -> None:
        """At an address of its own: a page opened from the disk may not call the person."""

        async def ours(route: Route) -> None:
            await route.fulfill(body=html, content_type="text/html; charset=utf-8")

        await self.panel.route(f"{PANEL}/**", ours)
        with contextlib.suppress(Error):  # without it, the panel works and stays silent
            await self.context.grant_permissions(["notifications"], origin=PANEL)
        await self.panel.goto(f"{PANEL}/")

    def _listen(self, page: Page) -> None:
        page.on("download", lambda download: self.on_download(download))
        # a question of the site is the person's to answer: without this, it closes by itself
        page.on("dialog", lambda dialog: None)

    def _opened(self, page: Page) -> None:
        self._listen(page)
        self.popups.append(page)
        self._saving[page] = asyncio.create_task(self._save_what_it_shows(page))

    async def _save_what_it_shows(self, page: Page) -> None:
        """Edge on Windows shows a PDF, whatever ``_prefer`` says: the site's answer is marked as
        a file to save, on its way to the page. Nothing else of it changes."""
        if page.url.startswith(OWN):
            return
        try:
            cdp = await self.context.new_cdp_session(page)
            main = (await cdp.send("Page.getFrameTree"))["frameTree"]["frame"]["id"]

            def paused(event: dict[str, Any]) -> None:
                task = asyncio.create_task(self._pass(cdp, event, event["frameId"] == main))
                self._answers.add(task)
                task.add_done_callback(self._answers.discard)

            cdp.on("Fetch.requestPaused", paused)
            pattern = {"resourceType": "Document", "requestStage": "Response"}
            await cdp.send("Fetch.enable", {"patterns": [pattern]})
            if not page.url.startswith("http"):
                return
            # a link that opens a tab: its PDF was there before us, we ask for it again
            if await asyncio.wait_for(page.evaluate("document.contentType"), 5) == PDF:
                async with page.expect_download(timeout=60_000) as coming:
                    with contextlib.suppress(Error):  # « aborted »: it is being saved
                        await page.reload(timeout=60_000)
                await (await coming.value).path()  # a tab closed too early would cut it
                await page.close()
        except (Error, TimeoutError) as no:  # closed meanwhile
            logger.info("tab: %s", str(no).splitlines()[0] if str(no) else type(no).__name__)

    async def _pass(self, cdp: CDPSession, event: dict[str, Any], main: bool) -> None:
        answer: dict[str, Any] = {"requestId": event["requestId"]}
        status = event.get("responseStatusCode")
        if main and status == 200 and (headers := _to_save(event.get("responseHeaders") or [])):
            answer |= {"responseCode": status, "responseHeaders": headers}
        with contextlib.suppress(Error):  # the page went elsewhere, or was closed
            await cdp.send("Fetch.continueResponse", answer)

    async def new_page(self) -> None:
        """The person may have closed the last one."""
        self.page = await self.context.new_page()
        await self._saving[self.page]
        self.popups = [p for p in self.popups if p is not self.page]
        page = self.page

        def pressed(source: dict[str, Any], token: object, action: object) -> None:
            if source["frame"] == page.main_frame:
                self.on_button(str(token), str(action))

        await page.expose_binding("pilaoDce", pressed)
