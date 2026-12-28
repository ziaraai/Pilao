"""Temporary: what this PC's Edge does with a PDF."""

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from pilao_dce import browser as B
from tests.fake_sites import Site

PATH = os.environ.get("PILAO_DCE_BROWSER")
if len(sys.argv) > 1:  # as if the preference did nothing
    B._prefer = lambda profile: None


def prefs(profile: Path) -> dict[str, Any]:
    found = {}
    for name in ("Preferences", "Secure Preferences"):
        try:
            found[name] = json.loads((profile / "Default" / name).read_text("utf-8")).get("plugins")
        except (OSError, ValueError) as no:
            found[name] = type(no).__name__
    return found


async def soon(act: Any, seconds: float = 3) -> Any:
    since = time.monotonic()
    try:
        said = await asyncio.wait_for(act, seconds)
    except Exception as no:
        said = f"{type(no).__name__} {str(no)[:90]!r}"
    return said, round(time.monotonic() - since, 2)


async def as_file(context: Any, page: Any, log: list[str]) -> None:
    cdp = await context.new_cdp_session(page)

    async def paused(e: dict[str, Any]) -> None:
        headers = e.get("responseHeaders") or []
        kind = next((h["value"] for h in headers if h["name"].lower() == "content-type"), "")
        log.append(f"{e['request']['url'][-14:]} {e.get('responseStatusCode')} {kind}")
        more = {}
        if kind.startswith("application/pdf"):
            kept = [h for h in headers if h["name"].lower() != "content-disposition"]
            more = {
                "responseCode": e["responseStatusCode"],
                "responseHeaders": [*kept, {"name": "Content-Disposition", "value": "attachment"}],
            }
        try:
            await cdp.send("Fetch.continueResponse", {"requestId": e["requestId"], **more})
        except Exception as no:
            log.append(str(no)[:120])

    cdp.on("Fetch.requestPaused", lambda e: asyncio.ensure_future(paused(e)))
    patterns = [{"resourceType": "Document", "requestStage": "Response"}]
    await cdp.send("Fetch.enable", {"patterns": patterns})


async def one(profile: Path, site: Site, name: str, tab: bool, cdp: bool) -> None:
    async with B.Browser(profile, PATH, headless=True) as b:
        got: list[str] = []
        log: list[str] = []
        b.on_download = lambda d: got.append(d.suggested_filename)
        if cdp:
            await as_file(b.context, b.page, log)
            b.context.on("page", lambda p: asyncio.ensure_future(as_file(b.context, p, log)))
        await b.page.goto(site.url + "/other")
        if tab:
            await b.page.evaluate("document.querySelectorAll('a').forEach(a => a.target='_blank')")
        await b.page.click("text=CCTP", no_wait_after=True)
        await asyncio.sleep(3)
        print(f"\n== {name}: downloads {got}, page {b.page.url}", log)
        print("   page kind", await soon(b.page.evaluate("document.contentType")))
        for p in b.popups:
            print("   beside:", p.url)
            print("      kind", await soon(p.evaluate("document.contentType")))
            print(
                "      text", await soon(p.evaluate("document.body?.innerText.trim().slice(0,60)"))
            )
        if tab and cdp and not got:
            p = b.popups[0]
            print("      reload", await soon(p.reload(), 4))
            print("      then", got, log)
    print("   preferences after", prefs(profile))


async def main() -> None:
    site = Site()
    first = Path(tempfile.mkdtemp())
    print("before", prefs(first))
    await one(first, site, "first start", False, False)
    await one(first, site, "second start", False, False)
    await one(first, site, "in a tab", True, False)
    await one(first, site, "as a file", False, True)
    await one(first, site, "as a file, in a tab", True, True)


asyncio.run(asyncio.wait_for(main(), 100))
