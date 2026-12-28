"""The whole program: the list, the notices one after the other, the files at Pilao."""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import httpx
import pytest

from pilao_dce.browser import Browser
from pilao_dce.desk import Desk
from pilao_dce.outbox import Parcel
from pilao_dce.pace import Pace
from pilao_dce.pilao import Notice, Pilao
from pilao_dce.robots import Robots
from pilao_dce.settings import Settings
from tests.fake_pilao import KEY, FakePilao, a_notice
from tests.fake_sites import CODE, Site


@pytest.fixture
def server() -> FakePilao:
    return FakePilao()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    found = Settings.load(tmp_path / "config")
    found.key = KEY
    return found


@pytest.fixture
async def desk(
    browser: Browser, server: FakePilao, settings: Settings, tmp_path: Path
) -> AsyncIterator[Desk]:
    found = Desk(
        browser,
        settings,
        tmp_path / "Pilao DCE",
        connect=lambda address, key: Pilao(
            address, key, server.client(), pauses=(0.01,), poll=0.01
        ),
        robots=Robots(httpx.AsyncClient(trust_env=False)),
        countdown=0.05,
        patience=1.5,
        rest=0,
        between=0,
    )
    task = asyncio.create_task(found.run())
    yield found
    found.close()
    async with asyncio.timeout(5):
        await task


async def until(true: Callable[[], object]) -> None:
    async with asyncio.timeout(20):
        while not true():
            await asyncio.sleep(0.02)


async def types_the_code(desk: Desk) -> None:
    await until(lambda: desk.visit is not None and desk.visit.stage == "code")
    page = desk.browser.page
    await page.fill("#texteCaptcha", CODE)
    await page.press("#texteCaptcha", "Enter")


async def test_two_notices_the_person_only_types_two_codes(
    desk: Desk, server: FakePilao, site: Site
) -> None:
    server.notices = [a_notice(1, page_url=site.aws(1)), a_notice(2, page_url=site.aws(2))]
    await desk.refresh()
    panel = desk.browser.panel
    await panel.click("text=Commencer")
    for n in (1, 2):
        await until(lambda n=n: desk.current == a_notice(n)["id"])  # type: ignore[misc]
        await types_the_code(desk)
    await until(lambda: not desk.running and not desk.outbox.waiting)
    one, two = a_notice(1)["id"], a_notice(2)["id"]
    assert sorted(server.files[one]) == ["CCTP lot 1.pdf", "DCE.zip", "RC.pdf"]
    assert list(server.files[two]) == ["DCE.zip"]
    assert server.finished == [one, two]
    await panel.wait_for_selector("text=2 DCE pris")
    assert await panel.locator("#rows tr[data-state=given]").count() == 2
    await panel.click("text=Pris (2)")
    await panel.wait_for_selector("text=2 DCE pris, 2 envoyés à Pilao")
    await panel.click("text=2 documents dans 1 ZIP : RC, CCTP")
    assert await panel.locator("#took details[open] li").all_inner_texts() == ["RC.pdf", "CCTP.pdf"]
    assert await panel.locator("#took tr", has_text="Envoyé, donné aux entreprises").count() == 2


async def test_without_a_key_the_panel_asks_for_it(
    desk: Desk, server: FakePilao, settings: Settings, site: Site
) -> None:
    server.notices = [a_notice(1, page_url=site.aws(1))]
    settings.key = "pilao_dce_old"
    await desk.refresh()
    panel = desk.browser.panel
    await panel.wait_for_selector("text=Clé refusée")
    await panel.fill("#key", f"  {KEY} ")
    await panel.press("#key", "Enter")
    await panel.wait_for_selector("text=Nettoyage 1")
    assert Settings.load(settings.folder).key == KEY  # kept for the next start
    assert KEY not in await panel.content()


async def test_a_notice_left_for_later_leaves_nothing_behind(
    desk: Desk, server: FakePilao, site: Site
) -> None:
    server.notices = [a_notice(1, page_url=site.aws(1)), a_notice(2, page_url=site.aws(2))]
    await desk.refresh()
    desk.start()
    await until(lambda: desk.visit is not None and desk.visit.stage == "code")
    assert desk.visit is not None
    desk.visit.press("later")
    await until(lambda: desk.current == a_notice(2)["id"])
    assert len(list(desk.root.iterdir())) == 1  # the second one's folder only
    assert server.skipped == [] and server.finished == []
    await until(lambda: desk.visit is not None and desk.visit.stage == "code")
    desk.visit.press("skip")
    await until(lambda: not desk.running)
    assert server.skipped == [a_notice(2)["id"]]


async def test_only_one_site_from_a_chosen_notice(
    desk: Desk, server: FakePilao, site: Site
) -> None:
    server.notices = [
        a_notice(1, page_url=site.aws(1)),
        a_notice(2, page_url=f"{site.url}/other", platform="other", site="Autre"),
        a_notice(3, page_url=site.aws(3)),
        a_notice(4, page_url=site.aws(4)),
    ]
    await desk.refresh()
    panel = desk.browser.panel
    await panel.click("#sites >> text=AWS (3)")
    assert await panel.locator("tbody tr").count() == 3
    await panel.locator("tbody tr", has_text="Nettoyage 3").get_by_role("button").click()
    await until(lambda: desk.current == a_notice(3)["id"])
    await until(lambda: desk.visit is not None and desk.visit.stage == "code")
    assert desk.visit is not None and desk.visit.said["where"].startswith("1 / 2")
    desk.visit.press("stop")
    await until(lambda: not desk.running)


async def test_the_other_trade(desk: Desk, server: FakePilao, settings: Settings) -> None:
    server.notices = [a_notice(1)]
    await desk.refresh()
    panel = desk.browser.panel
    await panel.select_option("#trade", "works")
    await panel.wait_for_selector("text=Aucun DCE à prendre")
    assert settings.trade == "works"


async def test_files_left_from_the_last_time_go_at_the_start(
    browser: Browser, server: FakePilao, settings: Settings, tmp_path: Path
) -> None:
    left = Parcel.open(tmp_path / "Pilao DCE", Notice.read(a_notice(7)))
    (left.folder / "RC.pdf").write_bytes(b"%PDF rc")
    left.close(True)
    desk = Desk(
        browser,
        settings,
        tmp_path / "Pilao DCE",
        connect=lambda address, key: Pilao(address, key, server.client(), poll=0.01),
    )
    task = asyncio.create_task(desk.run())
    await until(lambda: server.finished == [a_notice(7)["id"]])
    desk.close()
    await task


async def test_no_connection_is_said(desk: Desk, server: FakePilao) -> None:
    server.cuts = 1_000_000  # until we say so, however slow the panel is to open
    task = asyncio.create_task(desk.refresh())
    await desk.browser.panel.wait_for_selector("text=Pas de connexion")
    server.cuts = 0
    await task
    await desk.browser.panel.wait_for_selector("text=Pas de connexion", state="hidden")


async def test_another_page_in_the_panel_tab_commands_nothing(
    desk: Desk, server: FakePilao, site: Site
) -> None:
    server.notices = [a_notice(1, page_url=site.aws(1))]
    await desk.refresh()
    panel = desk.browser.panel
    await panel.wait_for_selector("text=Nettoyage 1")  # its own page is there
    await panel.goto(f"{site.url}/other")
    await panel.evaluate("window.pilaoDesk?.('start', '')")
    await asyncio.sleep(0.3)
    assert not desk.running


async def test_an_unexpected_answer_is_said_and_the_list_can_be_read_again(
    desk: Desk, server: FakePilao, site: Site, caplog: pytest.LogCaptureFixture
) -> None:
    """The program has no console: an error nobody expected would leave the person waiting."""
    await until(lambda: "GET /dce-desk" in server.asked)
    server.notices = [{"id": "x"}]
    panel = desk.browser.panel
    await panel.click("button:has-text('Actualiser')")
    await panel.wait_for_selector("text=Un problème inattendu", timeout=5000)
    assert "KeyError" in caplog.text  # for journal.txt
    server.notices = [a_notice(1, page_url=site.aws(1))]
    await panel.click("button:has-text('Actualiser')")
    await panel.wait_for_selector("text=Nettoyage 1")
    assert await panel.locator("text=Un problème inattendu").count() == 0


async def test_a_site_that_says_no_is_not_opened_again(
    desk: Desk, server: FakePilao, settings: Settings, site: Site
) -> None:
    other = f"{site.url}/other"
    server.notices = [
        a_notice(1, page_url=site.aws(1)),
        a_notice(2, page_url=site.aws(2)),
        a_notice(3, page_url=other, platform="other", site="Autre"),
    ]
    site.closed = 302
    await desk.refresh()
    desk.start()
    await until(lambda: not desk.running)
    panel = desk.browser.panel
    await panel.wait_for_selector("text=a fermé l'accès au programme")
    await panel.wait_for_selector("text=support-entreprises@aws-france.com")
    await panel.wait_for_selector("text=1 DCE à prendre")
    assert await panel.locator("tr[data-state=closed]").count() == 2
    assert await panel.locator("tr[data-state=closed] button").count() == 0
    assert list(desk.root.iterdir()) == []

    asked = len(site.asked)
    desk.start(a_notice(2)["id"])  # even asked for by name
    await until(lambda: desk.current == a_notice(3)["id"] or not desk.running)
    assert not any(a.startswith("/mpiaws/") for a in site.asked[asked:])
    if desk.visit is not None:
        desk.visit.press("stop")
    await until(lambda: not desk.running)
    assert "AWS (marches-publics.info)" in Settings.load(settings.folder).closed  # next start too

    site.closed = 0
    await panel.click("text=Le site a donné son accord")
    await panel.wait_for_selector("text=3 DCE à prendre")
    assert Settings.load(settings.folder).closed == {}


async def test_time_passes_between_two_dce_of_one_site(
    desk: Desk, server: FakePilao, site: Site
) -> None:
    server.notices = [
        a_notice(1, page_url=site.aws(1)),
        a_notice(2, page_url=site.aws(2)),
    ]
    desk.pace = Pace(rest=0, between=4)
    await desk.refresh()
    desk.start()
    await until(lambda: desk.current == a_notice(1)["id"])
    await types_the_code(desk)
    await until(lambda: desk.current == a_notice(2)["id"])
    last = max(at for at, path in site.when if path.startswith("/mpiaws/"))
    page = desk.browser.page
    await until(
        lambda: desk.visit is not None and "Prochain DCE dans" in desk.visit.said.get("text", "")
    )
    assert page.url == "about:blank"  # a file clicked there would go to the wrong notice
    await until(lambda: desk.visit is not None and desk.visit.stage == "code")
    opened = min(at for at, path in site.when if at > last and path.startswith("/mpiaws/"))
    assert opened - last >= 3.9
    assert desk.visit is not None
    desk.visit.press("stop")
    await until(lambda: not desk.running)


async def test_another_site_does_not_wait(desk: Desk, server: FakePilao, site: Site) -> None:
    other = f"http://localhost:{site.server_address[1]}/other"
    server.notices = [
        a_notice(1, page_url=site.aws(1)),
        a_notice(2, page_url=other, platform="other", site="Autre"),
        a_notice(3, page_url=site.aws(3)),
    ]
    desk.pace = Pace(rest=0, between=100)
    await desk.refresh()
    desk.start()
    await until(lambda: desk.visit is not None and desk.visit.stage == "code")
    assert desk.visit is not None
    desk.visit.press("later")
    await until(lambda: any(path == "/other" for _, path in site.when))
    await until(lambda: desk.current == a_notice(2)["id"])
    desk.visit.press("later")
    await until(lambda: desk.current == a_notice(3)["id"])
    await until(
        lambda: desk.visit is not None
        and "Prochain DCE dans 1 min" in desk.visit.said.get("text", "")
    )
    desk.visit.press("stop")  # the person never waits for the button
    await until(lambda: not desk.running)


async def test_what_was_taken_stays_in_view_after_a_restart(
    browser: Browser, server: FakePilao, settings: Settings, tmp_path: Path
) -> None:
    """The notes of the first version of the program said nothing of the documents."""
    root = tmp_path / "Pilao DCE"
    old = Parcel.open(root, Notice.read(a_notice(5)))
    (old.folder / "RC.pdf").write_bytes(b"%PDF rc")
    note = {"id": old.id, "title": old.title, "state": "given", "complete": True}
    (old.folder / "_pilao.json").write_text(json.dumps({**note, "sent": [], "problem": None}))
    desk = Desk(
        browser,
        settings,
        root,
        connect=lambda address, key: Pilao(address, key, server.client(), poll=0.01),
    )
    task = asyncio.create_task(desk.run())
    await browser.panel.click("text=Pris (1)")
    await browser.panel.wait_for_selector("text=1 document : RC")
    await browser.panel.wait_for_selector("text=Pas vu : CCTP")
    desk.close()
    await task


async def test_a_dce_removed_from_pilao_can_be_taken_again(
    desk: Desk, server: FakePilao, site: Site
) -> None:
    server.notices = [a_notice(2, page_url=site.aws(2))]
    await desk.refresh()
    desk.start()
    await types_the_code(desk)
    await until(lambda: not desk.running and not desk.outbox.waiting)
    panel = desk.browser.panel
    await panel.wait_for_selector("text=À prendre (0)")
    server.finished.clear()
    await panel.click("button:has-text('Actualiser')")
    await panel.wait_for_selector("text=À prendre (1)")


async def test_the_small_sites_are_together(desk: Desk, server: FakePilao) -> None:
    names = ["AWS"] * 12 + ["PLACE"] * 2 + ["Ville A", "Ville B", "Ville B"]
    server.notices = [a_notice(n, site=name) for n, name in enumerate(names, 1)]
    await desk.refresh()
    panel = desk.browser.panel
    await panel.wait_for_selector("text=17 DCE à prendre")
    assert await panel.locator("#sites button").all_inner_texts() == [
        "Tous (17)",
        "AWS (12)",
        "PLACE (2)",
        "Autres sites (3)",
    ]
    await panel.click("text=Autres sites (3)")
    await panel.wait_for_selector("text=3 DCE à prendre")


async def test_windows_calls_the_person(desk: Desk, server: FakePilao, site: Site) -> None:
    server.notices = [a_notice(1, page_url=site.aws(1), buyer_name="IMFPA")]
    await desk.refresh()
    panel = desk.browser.panel
    await panel.wait_for_selector("text=Nettoyage 1")
    await panel.evaluate("""() => { window.calls = []; const Real = Notification;
        window.Notification = class extends Real { constructor(t, o) { super(t, o);
        this.onshow = () => calls.push(`${t} | ${o.body}`); window.one = this; } }; }""")
    desk._away = 0
    desk.start()
    await until(lambda: desk.visit is not None and desk.visit.stage == "code")
    await panel.wait_for_function("() => window.calls.length > 0")  # shown, not only asked for
    [said] = await panel.evaluate("calls")
    assert said.startswith("IMFPA | Tapez le code")
    await panel.evaluate("one.onclick()")  # a click goes to the page of the code
    assert desk.visit is not None
    desk.visit.press("stop")
    await until(lambda: not desk.running)
    page = await desk.browser.context.new_page()
    await page.goto(site.aws(1))
    assert await page.evaluate("Notification.permission") != "granted"  # for us, not for the sites
    await page.close()
