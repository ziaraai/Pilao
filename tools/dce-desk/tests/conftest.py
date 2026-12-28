"""A real browser (Chromium here, the PC's Edge on Windows) and the fake sites."""

import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest

from pilao_dce.browser import Browser
from tests.fake_sites import Site

CHROMIUM = Path("/opt/pw-browsers/chromium")
PATH = os.environ.get("PILAO_DCE_BROWSER") or (str(CHROMIUM) if CHROMIUM.exists() else None)


@pytest.fixture
def site() -> Iterator[Site]:
    found = Site()
    yield found
    found.shutdown()
    found.server_close()


@pytest.fixture
async def browser(tmp_path: Path) -> AsyncIterator[Browser]:
    async with Browser(tmp_path / "profile", executable_path=PATH, headless=True) as found:
        yield found
