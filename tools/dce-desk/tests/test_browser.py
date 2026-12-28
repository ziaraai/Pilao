"""A file of a site is saved, whatever the browser would do with it by itself. Edge on Windows shows
a PDF in place of saving it, and does not look at the setting Chromium has for that."""

import asyncio
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest
from playwright.async_api import Download

from pilao_dce.browser import Browser
from tests.conftest import PATH
from tests.fake_sites import Site


@pytest.fixture
async def got(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator["Got"]:
    monkeypatch.setattr("pilao_dce.browser._prefer", lambda profile: None)
    async with Browser(tmp_path / "profile", executable_path=PATH, headless=True) as browser:
        yield Got(browser)


class Got:
    def __init__(self, browser: Browser) -> None:
        self.browser = browser
        self.names: list[str] = []
        browser.on_download = self._arrived

    def _arrived(self, download: Download) -> None:
        self.names.append(download.suggested_filename)

    async def until(self, true: Callable[[], object]) -> None:
        async with asyncio.timeout(10):
            while not true():
                await asyncio.sleep(0.05)


async def test_a_pdf_the_browser_would_show_is_saved(got: Got, site: Site) -> None:
    page = got.browser.page
    await page.goto(f"{site.url}/other")
    await page.click("text=CCTP", no_wait_after=True)
    await got.until(lambda: got.names == ["cctp.pdf"])
    assert page.url == f"{site.url}/other"


async def test_a_pdf_opened_in_a_tab_is_saved_and_the_tab_closed(got: Got, site: Site) -> None:
    page = got.browser.page
    await page.goto(f"{site.url}/other")
    await page.evaluate("document.querySelectorAll('a').forEach(a => a.target = '_blank')")
    await page.click("text=CCTP", no_wait_after=True)
    await got.until(lambda: got.names == ["cctp.pdf"])
    await got.until(lambda: got.browser.popups[0].is_closed())


async def test_the_name_the_site_gives_is_kept(got: Got, site: Site) -> None:
    page = got.browser.page
    await page.goto(f"{site.url}/other")
    await page.evaluate("location.href = '/download/inline.pdf'")
    await got.until(lambda: got.names == ["Règlement du lot 15.pdf"])


async def test_a_word_file_is_saved(got: Got, site: Site) -> None:
    page = got.browser.page
    await page.goto(f"{site.url}/other")
    await page.evaluate("location.href = '/download/ae.docx'")
    await got.until(lambda: got.names == ["ae.docx"])


async def test_a_pdf_inside_a_page_is_not_a_file_to_take(got: Got, site: Site) -> None:
    """What a site shows in its page, its terms of use for instance."""
    page = got.browser.page
    await page.goto(f"{site.url}/framed")
    await asyncio.sleep(1)
    assert got.names == []
