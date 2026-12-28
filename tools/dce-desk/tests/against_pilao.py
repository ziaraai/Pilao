"""The program against a real Pilao (the browser journey, apps/web/e2e): the sites are stand-ins,
the code is typed as the person does, the files really go to Pilao.

    PILAO_DCE_KEY=… python -m tests.against_pilao http://localhost:8000 "Nettoyage du collège"
"""

import asyncio
import dataclasses
import os
import sys
import tempfile
from pathlib import Path

import httpx

from pilao_dce.browser import Browser
from pilao_dce.desk import Desk
from pilao_dce.pilao import Notice, Pilao, ToTake
from pilao_dce.robots import Robots
from pilao_dce.settings import Settings
from tests.conftest import PATH
from tests.fake_sites import CODE, Site

PAGES = (1, 2)  # of the stand-in for AWS: separate files, then one ZIP


class Diverted(Pilao):
    """Pilao's own list, its AWS pages replaced by the stand-in."""

    site: Site
    wanted: str

    async def to_take(self, trade: str, days: int = 30) -> ToTake:
        found = await super().to_take(trade, days)
        mine = [n for n in found.notices if self.wanted in n.title]
        return ToTake(found.trades, [self._divert(n, i) for i, n in enumerate(mine)])

    def _divert(self, notice: Notice, i: int) -> Notice:
        assert notice.platform == "aws", notice
        return dataclasses.replace(notice, page_url=self.site.aws(PAGES[i % len(PAGES)]))


async def main(address: str, wanted: str) -> None:
    Diverted.site, Diverted.wanted = Site(), wanted
    with tempfile.TemporaryDirectory() as folder:
        settings = Settings.load(Path(folder) / "config")
        settings.address, settings.key = address, os.environ["PILAO_DCE_KEY"]
        async with Browser(Path(folder) / "profile", PATH, headless=True) as browser:
            robots = Robots(httpx.AsyncClient(trust_env=False))
            desk = Desk(
                browser,
                settings,
                Path(folder) / "DCE",
                Diverted,
                robots,
                0.2,
                1.5,
                rest=0.2,
                between=1,
            )
            running = asyncio.create_task(desk.run())
            async with asyncio.timeout(60):
                while not desk.notices:
                    await asyncio.sleep(0.05)
                desk.start()
                done = ""
                while desk.running:
                    await asyncio.sleep(0.05)
                    visit = desk.visit
                    if visit and visit.stage == "code" and visit.notice.id != done:
                        done = visit.notice.id
                        await browser.page.fill("#texteCaptcha", CODE)
                        await browser.page.press("#texteCaptcha", "Enter")
                while desk.outbox.waiting:
                    await asyncio.sleep(0.2)
            for p in desk.outbox.parcels:
                print(f"{p.state} · {p.title} · {p.holds} · {p.unseen or p.problem or ''}")
            desk.close()
            await running


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2]))
