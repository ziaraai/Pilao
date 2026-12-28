"""``Pilao-DCE.exe``: opens the window, goes on until it is closed."""

import asyncio
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

from pilao_dce import VERSION
from pilao_dce.browser import Browser, NoBrowser
from pilao_dce.desk import Desk
from pilao_dce.settings import Settings, config_folder, files_folder


def tell(message: str) -> None:
    """The program has no console: a small Windows box says what stops it."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, message, "Pilao DCE", 0x30)
    else:
        print(message, file=sys.stderr)


async def run() -> None:
    config = config_folder()
    path = os.environ.get("PILAO_DCE_BROWSER")  # the tests' browser
    async with Browser(config / "navigateur", path, headless=bool(path)) as browser:
        desk = Desk(browser, Settings.load(config), files_folder())
        if "--essai" in sys.argv:  # the build's own check: it opens, it shows, it closes
            await _trial(desk)
        else:
            await desk.run()


async def _trial(desk: Desk) -> None:
    running = asyncio.create_task(desk.run())
    await desk.browser.panel.wait_for_selector("#key", state="visible", timeout=30_000)
    (desk.settings.folder / "essai.txt").write_text(f"Pilao DCE {VERSION} : bon", "utf-8")
    desk.close()
    await running


def main() -> int:
    config = config_folder()
    config.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(config / "journal.txt", maxBytes=500_000, backupCount=1)
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    logger = logging.getLogger("pilao_dce")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.info("start %s", VERSION)
    try:
        asyncio.run(run())
    except NoBrowser as no:
        tell(str(no))
        return 1
    except Exception as exc:
        logger.exception("stopped")
        tell(f"Pilao DCE s'est arrêté : {type(exc).__name__}. Relancez-le, rien n'est perdu.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
