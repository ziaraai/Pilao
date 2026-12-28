"""One notice, from its page to its files: a real browser, two sites shaped like the real ones, and
the test plays the person: it types the code, it clicks. The program never does."""

import asyncio
import itertools
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from playwright.async_api import Page, Route

from pilao_dce.browser import Browser
from pilao_dce.outbox import Parcel
from pilao_dce.pace import Pace
from pilao_dce.pilao import Notice
from pilao_dce.robots import Robots
from pilao_dce.visit import Visit
from tests.fake_pilao import a_notice
from tests.fake_sites import CODE, Site


class Person:
    """What the person sees and does, on the page and on the bar."""

    def __init__(self, visit: Visit, page: Page) -> None:
        self.visit, self.page = visit, page

    async def until(self, stage: str) -> dict[str, Any]:
        async with asyncio.timeout(20):
            while self.visit.stage != stage:
                await asyncio.sleep(0.02)
        return self.visit.said

    async def types_the_code(self, code: str = CODE) -> None:
        await self.until("code")
        await self.page.fill("#texteCaptcha", code)
        await self.page.press("#texteCaptcha", "Enter")

    async def says(self, action: str) -> None:
        self.visit.press(action)


async def run(
    browser: Browser,
    tmp_path: Path,
    url: str,
    platform: str = "aws",
    countdown: float = 0.05,
    home_only: bool = False,
    rest: float = 0,
    call: Callable[[str], None] = lambda text: None,
    away: float = 20,
) -> tuple[Visit, Person, asyncio.Task[str]]:
    notice = Notice.read(a_notice(page_url=url, platform=platform, home_only=home_only))
    parcel = Parcel.open(tmp_path / "Pilao DCE", notice)
    visit = Visit(
        browser,
        Robots(httpx.AsyncClient(trust_env=False)),
        notice,
        parcel,
        place="1 / 3",
        countdown=countdown,
        patience=1.5,
        start_patience=6,
        pace=Pace(rest),
        call=call,
        away=away,
    )
    return visit, Person(visit, browser.page), asyncio.create_task(visit.run())


async def done(task: "asyncio.Task[str]") -> str:
    async with asyncio.timeout(20):
        return await task


def names(visit: Visit) -> list[str]:
    return [p.name for p in visit.parcel.files()]


async def test_the_person_types_the_code_and_every_file_comes(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(1))
    await person.until("code")
    # it went there alone, wrote nothing, and put the cursor where the code goes
    assert await person.page.input_value("#texteCaptcha") == ""
    assert await person.page.evaluate("document.activeElement.id") == "texteCaptcha"
    assert site.forms == []
    await person.types_the_code()
    assert await done(task) == "complete"
    assert names(visit) == ["CCTP lot 1.pdf", "DCE.zip", "RC.pdf"]
    assert visit.missed == []
    assert not any("/trap" in path or "/doc/" in path for path in site.asked)
    assert [f["captchaVal"] for f in site.forms] == [CODE]


async def test_a_wrong_code_is_typed_again(browser: Browser, site: Site, tmp_path: Path) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(1))
    await person.types_the_code("RATÉ")
    await person.page.wait_for_selector("text=Code incorrect")
    assert visit.stage == "code"
    await person.types_the_code()
    assert await done(task) == "complete"


async def test_the_zip_of_everything_is_enough(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(2))
    await person.types_the_code()
    assert await done(task) == "complete"
    assert names(visit) == ["DCE.zip"]


async def test_the_files_one_by_one_when_the_zip_does_not_come(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(6))
    await person.types_the_code()
    assert await done(task) == "complete"
    assert names(visit) == ["CCTP.pdf", "RC.pdf"]


async def test_one_more_page_before_the_files(browser: Browser, site: Site, tmp_path: Path) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(5))
    await person.types_the_code()
    assert await done(task) == "complete"
    assert len(names(visit)) == 3


async def test_every_lot_is_ticked_and_the_files_come(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    """AWS sends a contract in lots to such a page after its code (« dce.verifLotsDCE »)."""
    visit, person, task = await run(browser, tmp_path, site.aws(7))
    await person.types_the_code()
    assert await done(task) == "complete"
    sent = [a for a in site.asked if "dce.liste" in a]
    assert len(sent) == 1 and "lot=1" in sent[0] and "lot=2" in sent[0]
    assert len(names(visit)) == 3


async def test_the_files_to_tick_and_nothing_else(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(17))
    await person.types_the_code()
    assert await done(task) == "complete"
    [asked] = [a for a in site.asked if "dce.fichier" in a]
    assert "id=zip" in asked and "ok=1" not in asked  # the site's letter is not for us
    assert names(visit) == ["DCE.zip"]


async def test_the_same_button_on_every_line(browser: Browser, site: Site, tmp_path: Path) -> None:
    """« Télécharger » three times, all alike: each one is clicked, not three times the first."""
    visit, person, task = await run(browser, tmp_path, site.aws(16))
    await person.types_the_code()
    assert await done(task) == "complete"
    assert names(visit) == ["CCTP.pdf", "RC.pdf"]


async def test_what_the_zip_of_everything_does_not_hold(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(14))
    await person.types_the_code()
    assert await done(task) == "complete"
    assert names(visit) == ["Annexe 1.pdf", "DCE.zip"]  # RC.pdf is in the ZIP


async def test_a_file_the_page_names_and_that_did_not_come(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(15))
    await person.types_the_code()
    said = await person.until("asks")
    assert "2 documents dans 1 ZIP (RC, CCTP)" in said["text"]
    assert "Pas vu : BPU lot 3.xlsx." in said["text"]  # and not « .pdf, .zip »
    assert said["buttons"][0] == "draft"
    await person.says("draft")
    assert await done(task) == "draft"
    visit.close(complete=False)
    kept = Parcel.load(visit.parcel.folder)
    assert kept.docs == ["RC.pdf", "CCTP.pdf"] and kept.unseen == ["BPU lot 3.xlsx"]


async def test_the_person_is_called_when_it_is_their_turn(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    calls: list[str] = []
    visit, person, task = await run(browser, tmp_path, site.aws(11), call=calls.append, away=0.4)
    await person.until("code")
    assert len(calls) == 1 and "code" in calls[0]
    await asyncio.sleep(1)
    assert len(calls) == 1  # once, not for ever
    await person.types_the_code()
    await person.until("asks")
    assert "Pas vu : CCTP" in calls[-1]
    await person.says("draft")
    assert await done(task) == "draft"


async def test_a_file_that_does_not_come_waits_for_the_person(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(3))
    await person.types_the_code()
    said = await person.until("asks")
    assert names(visit) == ["RC.pdf"] and visit.missed == ["CCTP.pdf"]
    assert "CCTP.pdf" in said["text"]
    assert said["buttons"][0] == "draft"  # not « complete » first when a file is missing
    asked = len(site.asked)
    await asyncio.sleep(0.6)
    assert visit.stage == "asks" and len(site.asked) == asked  # it does not try for ever
    await person.says("draft")
    assert await done(task) == "draft"


async def test_what_did_not_come_is_not_forgotten_on_the_next_page(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(8))
    await person.types_the_code()
    await person.until("asks")
    await person.page.click("text=Page suivante")
    async with asyncio.timeout(15):
        while len(names(visit)) < 3:
            await asyncio.sleep(0.02)
    said = await person.until("asks")
    await asyncio.sleep(0.6)
    assert not task.done()  # never « complete » by itself
    assert "CCTP.pdf" in said["text"] and said["buttons"][0] == "draft"
    await person.says("later")
    await done(task)


async def test_another_contract_of_the_site_is_never_touched(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(9))
    await person.types_the_code()
    await person.until("asks")
    await person.says("take")
    await asyncio.sleep(0.6)
    assert names(visit) == [] and not [p for p in site.asked if "IDM=77" in p]
    await person.says("later")
    await done(task)


async def test_the_person_finds_the_consultation_then_it_goes_on_alone(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    """The notice only gives the site's home page."""
    url = f"{site.url}/home"
    visit, person, task = await run(browser, tmp_path, url, home_only=True)
    said = await person.until("asks")
    assert "Cherchez la consultation" in said["text"]
    assert not [p for p in site.asked if "dce.fichier" in p]  # nothing taken on a home page
    await person.page.click("text=Nettoyage")
    await person.types_the_code()
    assert await done(task) == "complete"
    assert len(names(visit)) == 3


async def test_an_empty_answer_is_not_a_dce(browser: Browser, site: Site, tmp_path: Path) -> None:
    """With a file kept from an earlier try: that one alone is not the whole DCE."""
    visit, person, task = await run(browser, tmp_path, site.aws(10))
    (visit.parcel.folder / "RC.pdf").write_bytes(b"%PDF-1.4 before")
    await person.types_the_code()
    said = await person.until("asks")
    assert said["buttons"][0] == "draft"
    await asyncio.sleep(0.3)
    assert not task.done()
    await person.says("later")
    await done(task)


async def test_a_file_robots_txt_forbids_is_left_to_the_person(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    site.robots = "User-agent: *\nDisallow: /download"
    visit, person, task = await run(browser, tmp_path, f"{site.url}/other", "other")
    await person.until("guide")
    await person.says("take")
    await asyncio.sleep(1)
    assert names(visit) == [] and not [p for p in site.asked if "/download" in p]
    await person.says("later")
    await done(task)


async def test_what_the_person_downloads_is_taken_when_nothing_is_recognised(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(4))
    await person.types_the_code()
    await person.until("asks")
    assert names(visit) == []
    page = visit.parcel.folder / "_page.html"
    assert "Vos documents" in page.read_text("utf-8")  # to correct the rules later
    await person.page.click("text=cliquez ici")
    async with asyncio.timeout(10):
        while names(visit) != ["RC.pdf"]:
            await asyncio.sleep(0.02)
    await person.says("complete")
    assert await done(task) == "complete"


async def test_the_second_site_hides_the_way_in_a_tab(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, f"{site.url}/emp", "e_marchespublics")
    await person.until("code")
    assert site.forms == []
    await person.page.click("#human")  # the site sends the ZIP at once, its page does not change
    assert await done(task) == "complete"
    assert names(visit) == ["DCE_1.zip"]


async def test_where_robots_are_refused_nothing_is_clicked(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    site.robots = "User-agent: *\nDisallow: /"
    visit, person, task = await run(browser, tmp_path, site.aws(1))
    said = await person.until("guide")
    await asyncio.sleep(0.5)
    assert [p for p in site.asked if "avertissement" in p] == []
    assert "take" not in said["buttons"]  # not even on demand
    # the person goes there alone, and what they download is kept
    await person.page.click("text=mode anonyme")
    await person.page.fill("#texteCaptcha", CODE)
    await person.page.press("#texteCaptcha", "Enter")
    await person.page.click("text=RC.pdf")
    async with asyncio.timeout(10):
        while names(visit) != ["RC.pdf"]:
            await asyncio.sleep(0.02)
    assert len([p for p in site.asked if "dce.fichier" in p]) == 1
    await person.says("complete")
    assert await done(task) == "complete"


async def test_an_unknown_site_waits_for_the_order(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, f"{site.url}/other", "other")
    said = await person.until("guide")
    assert "take" in said["buttons"] and names(visit) == []
    await person.says("take")
    said = await person.until("asks")  # it never says « complete » alone there
    assert names(visit) == ["cctp.pdf", "rc.pdf"]  # PDF saved, not opened in a tab
    assert "complete" in said["buttons"]
    await person.says("complete")
    assert await done(task) == "complete"


async def test_the_person_can_stop_while_the_site_prepares_a_file(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    site.ready.clear()
    _, person, task = await run(browser, tmp_path, f"{site.url}/other", "other")
    await person.until("guide")
    await person.says("take")
    await person.until("taking")
    await asyncio.sleep(0.5)  # the click is made, the site answers nothing yet
    await person.says("stop")
    async with asyncio.timeout(3):
        assert await task == "stop"
    site.ready.set()


async def test_a_file_that_never_comes_is_said(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    site.ready.clear()  # each click has 6 seconds here, a minute in the program
    visit, person, task = await run(browser, tmp_path, f"{site.url}/other", "other")
    await person.until("guide")
    await person.says("take")
    await person.until("taking")
    said = await person.until("guide")
    assert "Aucun fichier" in said["text"] and names(visit) == []
    await person.says("later")
    assert await done(task) == "later"
    site.ready.set()


async def test_a_page_of_the_browser_itself_is_left_alone(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    """Edge opens its own page of downloads, and never lets a program close it."""
    site.ready.clear()
    visit, person, task = await run(browser, tmp_path, f"{site.url}/other", "other")
    await person.until("guide")
    await person.says("take")
    await person.until("taking")
    await asyncio.sleep(0.5)  # the click is made, the file is on its way
    own = await browser.context.new_page()
    await own.goto("chrome://version")
    await asyncio.sleep(3)
    site.ready.set()
    await person.until("asks")
    assert names(visit) == ["cctp.pdf", "rc.pdf"] and visit.missed == []
    assert not own.is_closed()
    await person.says("complete")
    assert await done(task) == "complete"


@pytest.mark.parametrize("action", ["later", "skip"])
async def test_a_notice_is_left(browser: Browser, site: Site, tmp_path: Path, action: str) -> None:
    _, person, task = await run(browser, tmp_path, site.aws(1))
    await person.until("code")
    await person.says(action)
    assert await done(task) == action


async def test_the_person_can_stop_the_countdown(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    _, person, task = await run(browser, tmp_path, site.aws(1), countdown=30)
    await person.types_the_code()
    said = await person.until("leaving")
    assert "4 documents" in said["text"]
    await person.says("wait")
    await person.until("asks")
    await person.says("complete")
    assert await done(task) == "complete"


async def test_the_same_file_twice_is_kept_once(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(1), countdown=30)
    await person.types_the_code()
    await person.until("leaving")
    await person.page.click("text=RC.pdf")
    await asyncio.sleep(1)
    assert names(visit) == ["CCTP lot 1.pdf", "DCE.zip", "RC.pdf"]
    await person.says("complete")
    await done(task)


async def test_the_bar_is_on_the_page_and_its_buttons_work(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    """Even where the site forbids inline styles; and the site cannot press them itself."""
    visit, person, task = await run(browser, tmp_path, site.aws(1))
    await person.until("code")
    host = person.page.locator("#pilao-dce-bar")
    await host.wait_for()
    box = await host.bounding_box()
    assert box is not None and box["y"] == 0 and box["height"] >= 40
    await person.page.evaluate("window.pilaoDce('guess', 'later')")
    await asyncio.sleep(0.2)
    assert not task.done()
    # the last button is « Arrêter »
    await person.page.mouse.click(box["x"] + box["width"] - 40, box["y"] + box["height"] / 2)
    assert await done(task) == "stop"


async def test_a_site_that_does_not_answer_is_said(browser: Browser, tmp_path: Path) -> None:
    _, person, task = await run(browser, tmp_path, "http://127.0.0.1:9/dce")
    said = await person.until("guide")
    assert "ne répond pas" in said["text"]
    await person.says("later")
    assert await done(task) == "later"


@pytest.mark.parametrize("how", [302, 403, 429])
async def test_a_site_that_says_no_is_left_at_once(
    browser: Browser, site: Site, tmp_path: Path, how: int
) -> None:
    """The page AWS shows to a program that opened too many of its pages (seen on 2026-12-28)."""
    site.closed = how
    visit, _, task = await run(browser, tmp_path, site.aws(1))
    assert await done(task) == "closed"
    assert len([a for a in site.asked if a.startswith("/mpiaws/")]) == 1  # not tried again
    assert names(visit) == []


async def test_a_site_that_says_no_after_the_code(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    _, person, task = await run(browser, tmp_path, site.aws(1))
    await person.until("code")
    site.closed = 302
    await browser.page.goto(site.aws(1))
    assert await done(task) == "closed"


def _between(site: Site) -> list[float]:
    pages = ("dematEnt", "avertis", "fich")
    ours = [at for at, path in site.when if any(word in path for word in pages)]
    assert len(ours) == 5  # the notice, the way to the code, three files
    return [b - a for a, b in itertools.pairwise(ours)]


async def test_the_time_counts_from_the_page_not_from_the_click(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    """A slow PC sends its first request a second after it was told to (seen on Windows)."""

    async def late(route: Route) -> None:
        await asyncio.sleep(1.2)
        await route.continue_()

    await browser.page.route("**/*dematEnt*", late)
    _, person, task = await run(browser, tmp_path, site.aws(1), rest=1.5)
    await person.types_the_code()
    assert await done(task) == "complete"
    assert min(_between(site)) >= 1.4


async def test_the_program_leaves_time_between_two_pages(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(1), rest=1.5)
    await person.types_the_code()
    assert await done(task) == "complete"
    assert min(_between(site)) >= 1.4
    assert len(names(visit)) == 3


async def test_what_was_taken_is_said(browser: Browser, site: Site, tmp_path: Path) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(1), countdown=30)
    await person.types_the_code()
    said = await person.until("leaving")
    assert "4 documents (RC, CCTP)" in said["text"]  # two files, and a ZIP of two
    await person.says("next")
    assert await done(task) == "complete"


async def test_without_a_cctp_it_is_never_complete_alone(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(11))
    await person.types_the_code()
    said = await person.until("asks")
    assert names(visit) == ["Annexe 1.pdf", "RC.pdf"]
    assert "Pas vu : CCTP" in said["text"] and said["buttons"][0] == "draft"
    await person.says("complete")  # the person looked: there is none
    assert await done(task) == "complete"


async def test_a_zip_cut_on_its_way_did_not_come(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(12))
    await person.types_the_code()
    await until_quiet(person)
    assert names(visit) == [] and visit.missed != []
    await person.says("later")
    assert await done(task) == "later"


async def until_quiet(person: Person) -> None:
    async with asyncio.timeout(20):
        while person.visit.stage not in ("asks", "guide") or not person.visit.missed:
            await asyncio.sleep(0.02)


async def test_a_file_the_person_takes_that_is_cut_is_said(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    visit, person, task = await run(browser, tmp_path, site.aws(4))
    await person.types_the_code()
    await person.until("asks")
    await browser.page.evaluate("location.href = '/mpiaws/index.cfm?fuseaction=dce.fichier&id=cut'")
    async with asyncio.timeout(20):
        while visit.missed != ["DCE.zip"]:
            await asyncio.sleep(0.02)
    assert names(visit) == []
    await person.says("later")
    assert await done(task) == "later"


async def test_the_rest_begins_once_the_file_is_there(
    browser: Browser, site: Site, tmp_path: Path
) -> None:
    """A big ZIP takes its time: the next click still waits after it."""
    site.ready.clear()
    _, person, task = await run(browser, tmp_path, site.aws(13), rest=1.5)
    await person.types_the_code()
    async with asyncio.timeout(20):
        while not any("id=slow" in path for _, path in site.when):
            await asyncio.sleep(0.02)
    await asyncio.sleep(2)
    site.ready.set()
    there = time.monotonic()
    assert await done(task) == "complete"
    after = [at for at, path in site.when if "id=noname" in path]
    assert after and after[0] - there >= 1.4
