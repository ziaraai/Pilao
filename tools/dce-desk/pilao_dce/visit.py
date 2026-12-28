"""One notice, from its page to its files.

The program goes alone as far as the code, waits while the person types it, then takes every file.
It never reads, fills or passes a captcha. Where it is not sure, it says so and lets the person
click: everything they download is kept too.
"""

import asyncio
import contextlib
import hashlib
import logging
import math
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from importlib.resources import files as resources
from pathlib import Path
from typing import Any, Literal, NoReturn
from urllib.parse import urljoin

from playwright.async_api import Download, Error

from pilao_dce.browser import Browser
from pilao_dce.files import free_path, is_web_page, real_name, safe_name, told_name
from pilao_dce.links import Element, choose, file_name, listed, separate
from pilao_dce.outbox import Parcel
from pilao_dce.pace import Pace
from pilao_dce.pieces import NEEDED, absent, described, named, whole
from pilao_dce.pilao import Notice
from pilao_dce.robots import Robots

logger = logging.getLogger("pilao_dce")
SCAN = (resources("pilao_dce") / "scan.js").read_text("utf-8")
BAR = (resources("pilao_dce") / "bar.js").read_text("utf-8")
SHOWN = "document.readyState === 'complete' && !!document.body?.innerText.trim()"

_NUMBER = re.compile(r"[?&]IDM=(\w+)", re.IGNORECASE)  # the consultation, in AWS's addresses
_NO = re.compile(r"/entreprises-comptebloque\b", re.IGNORECASE)  # AWS, to a program it refuses
KNOWN = ("aws", "e_marchespublics")  # the sites whose way to the code we know
TICK = 0.15
HOPS = 8  # pages between the code and the files, and back
ANSWER = 1.0  # a page answers nothing while its site prepares a file: we do not wait for it

Stage = Literal["opening", "guide", "code", "taking", "asks", "leaving"]
LABELS = {
    "complete": "C'est complet",
    "draft": "Garder en brouillon",
    "take": "Prendre les fichiers de cette page",
    "wait": "Attendre",
    "next": "Suivante",
    "later": "Plus tard",
    "skip": "Mettre de côté",
    "stop": "Arrêter",
}
TONES = {"code": "code", "asks": "asks", "guide": "asks"}


class Left(Exception):
    """The person decided: « complete », « draft », « later », « skip », « stop ». Or the site did:
    « closed », it does not want the program any more."""

    def __init__(self, action: str) -> None:
        self.action = action


@dataclass(frozen=True)
class Look:
    doc: str
    url: str
    code: bool
    field: bool
    way: dict[str, bool] | None
    boxes: list[bool]  # the lots, or the files to choose: ticked or not
    go: str | None  # where their button leads
    names: list[str]  # every file the page names
    elements: list[Element]

    @property
    def content(self) -> int:
        """The same page loaded again (back from a dead link) is not a new one."""
        return hash((self.url, *((e.tag, e.text, e.href) for e in self.elements)))


def _clock(seconds: float) -> str:
    minutes, rest = divmod(math.ceil(seconds), 60)
    return f"{minutes} min {rest:02} s" if minutes else f"{rest} s"


class Visit:
    def __init__(
        self,
        browser: Browser,
        robots: Robots,
        notice: Notice,
        parcel: Parcel,
        place: str = "",
        countdown: float = 5,
        patience: float = 3,  # a page that fills in after it opened
        start_patience: float = 60,  # a ZIP the site prepares before it sends it
        changed: Callable[[], None] = lambda: None,
        pace: Pace | None = None,
        call: Callable[[str], None] = lambda text: None,
        away: float = 20,  # the person does something else after so long
    ) -> None:
        self._browser, self._robots = browser, robots
        self.notice, self.parcel = notice, parcel
        self._place, self._countdown, self._patience = place, countdown, patience
        self._start_patience = start_patience
        self._changed = changed
        self._pace = pace or Pace()
        self._call, self._away, self._turn = call, away, time.monotonic()
        self.stage: Stage = "opening"
        self.said: dict[str, Any] = {}
        self.missed: list[str] = []  # files seen that did not come
        self._labels: list[str] = []  # the links of what came
        self._listed: list[str] = []  # the files named by the pages where we took some
        self._docs: list[str] = []  # what came, ZIPs opened
        self._holds = ""
        self._token = secrets.token_hex(16)
        self._action: str | None = None
        self._arrivals: list[asyncio.Task[bool]] = []
        self._hashes: dict[tuple[int, str], str] = {}
        self._clicks = False  # the site lets a program click
        self._went: set[str] = set()  # documents where the way was taken
        self._coded: set[str] = set()  # documents where the code was asked
        self._ticked: set[str] = set()  # documents where the lots were ticked
        self._chosen: set[str] = set()  # and sent
        self._tried: set[int] = set()  # pages where the files were looked for
        self._code_seen = False
        self._handled = 0  # the arrivals already counted
        self._page = ""  # the one shown
        self._clicking = ""  # what the program asked for, as its page names it
        self._number = _number(notice.url or "")
        self._why = ""

    # ---------- the notice ------------------------------------------------------------------

    async def run(self) -> str:
        self._browser.on_download = self._arrived
        self._browser.on_button = self._pressed
        self._browser.popups.clear()
        action = "stop"
        try:
            await self._through()
        except Left as left:
            action = left.action
        finally:
            self._browser.on_download = lambda download: None
            self._browser.on_button = lambda token, action: None
        if action in ("complete", "draft", "closed"):
            await asyncio.gather(*self._arrivals, return_exceptions=True)
        else:
            for task in self._arrivals:
                task.cancel()
            await asyncio.gather(*self._arrivals, return_exceptions=True)
        for rest in self.parcel.folder.glob("_*.part"):
            rest.unlink(missing_ok=True)
        return action

    async def _through(self) -> NoReturn:
        await asyncio.to_thread(self._know_the_folder)
        await self._open()
        alone = self._clicks and self.notice.platform in KNOWN
        while True:  # until the person leaves the notice, or every file came
            if alone and await self._to_the_files() and not self._unseen():
                await self._leave()
            await self._ask(alone)

    async def _open(self) -> None:
        self._say("opening", "Ouverture de la page…")
        if self._browser.page.is_closed():
            await self._browser.new_page()
        page = self._browser.page
        await page.bring_to_front()
        url = self.notice.url
        if url is None:
            self._why = "Cette annonce ne donne aucun lien : cherchez la consultation."
            await page.goto("about:blank")
            return
        self._clicks = await self._robots.allow(url)
        if self._pace.left(url, next_dce=True) > 1:  # no file of the last notice can be clicked
            await page.goto("about:blank")
        while (left := self._pace.left(url, next_dce=True)) > 0:
            self._say(
                "opening", f"Prochain DCE dans {_clock(left)}. Une notification vous préviendra."
            )
            await self._tick()
        self._pace.opened(url)
        try:
            answer = await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            if answer is not None and answer.status in (403, 429):
                raise Left("closed")
        except Error as no:
            if "Download is starting" not in no.message:
                logger.info("no page: %s", no.message.splitlines()[0])
                self._why = "Le site ne répond pas."
                self._clicks = False

    async def _to_the_files(self) -> bool:
        """True: every file came. False: the person has to look."""
        since = time.monotonic()
        while True:
            await self._tick()
            if self._busy():
                self._say_taking()
                continue
            if fresh := self._arrivals[self._handled :]:  # sent as soon as the code was typed
                self._handled = len(self._arrivals)
                return all(task.result() for task in fresh) and not self._missing()
            look = await self._look()
            if look is None:
                continue
            if self._elsewhere(look):
                return False
            if look.way and look.doc not in self._went:
                await self._take_the_way(look)
                since = time.monotonic()
            elif self._to_tick(look):
                await self._tick_all(look)
                since = time.monotonic()
            elif look.code:
                self._code_seen, since = True, time.monotonic()
                asked = look.doc in self._coded
                self._coded.add(look.doc)
                if look.field and not asked:
                    await self._quietly(
                        self._browser.page.focus('[data-pilao="code"]', timeout=1000)
                    )
                self._say("code", "Tapez le code de l'image, puis validez. Pilao prend la suite.")
            elif self._to_send(look):
                await self._send_the_boxes(look)
                since = time.monotonic()
            elif look.content in self._tried or not (self._code_seen or self._went):
                if time.monotonic() - since > self._patience:
                    return False
            else:
                came = await self._take_all(look)
                if came is not None or len(self._tried) > HOPS:
                    return bool(came)
                since = time.monotonic()

    async def _take_the_way(self, look: Look) -> None:
        """« retirer le DCE en mode anonyme », then the page or the box with the code. The first
        page of AWS has a code too, for those who sign in: not the one to type."""
        assert look.way is not None
        self._went.add(look.doc)
        self._number = _number(look.url) or self._number
        page = self._browser.page
        if look.way["away"]:
            await self._rest(look.url)
        try:
            if look.way["tab"]:
                await page.click('[data-pilao="tab"]', timeout=5000)
            await page.click('[data-pilao="way"]', timeout=5000)
        except Error:
            return
        away = look.way["away"]
        until = time.monotonic() + self._patience * (3 if away else 0.5)
        while time.monotonic() < until and not self._arrivals:
            await self._tick()
            now = await self._look()
            if now and (now.doc != look.doc or (now.code and not away)):
                return

    def _to_tick(self, look: Look) -> bool:
        here = self._code_seen or bool(self._went)
        return here and not all(look.boxes) and look.doc not in self._ticked

    async def _tick_all(self, look: Look) -> None:
        """Every lot: the DCE is for all the companies."""
        self._ticked.add(look.doc)
        self._say("opening", "Pilao coche tous les lots…")
        for n in range(len(look.boxes)):
            box = f'[data-pilao-box="{n}"]'
            await self._quietly(self._browser.page.check(box, timeout=2000))

    def _to_send(self, look: Look) -> bool:
        """The page of the lots, before the one of the files."""
        return (
            bool(look.boxes)
            and all(look.boxes)
            and look.go is not None
            and look.doc not in self._chosen
            and not choose(self._ours(look), look.url)
        )

    async def _send_the_boxes(self, look: Look) -> None:
        self._chosen.add(look.doc)
        target = urljoin(look.url, look.go or "")
        if target.startswith("http") and not await self._robots.allow(target):
            return
        await self._rest(look.url)
        await self._quietly(self._browser.page.click("[data-pilao-go]", timeout=5000))
        until = time.monotonic() + self._patience * 3
        while time.monotonic() < until and not self._arrivals:
            await self._tick()
            now = await self._look()
            if now and now.doc != look.doc:
                return

    # ---------- the files -------------------------------------------------------------------

    async def _take_all(self, look: Look) -> bool | None:
        """Every file of this page. None: a click led to another page that has some."""
        self._say("opening", "Pilao cherche les fichiers…")
        self._tried.add(look.content)
        until = time.monotonic() + self._patience
        while not (chosen := choose(self._ours(look), look.url)):
            if time.monotonic() > until:
                await self._keep_the_page()
                return False
            await self._tick()
            look = await self._look() or look
            self._tried.add(look.content)
        self._listed += listed(look.names)
        missed, moved = await self._take_each(chosen, look)
        if len(chosen) == 1 and not moved and (rest := separate(self._ours(look), look.url)):
            if not missed:  # the ZIP of everything came: is everything in it?
                rest = [e for e in rest if (n := file_name(e.text)) and absent([n], self._docs)]
            if rest:
                chosen = [*chosen, *rest]
                missed, moved = await self._take_each(rest, look)
        again = {e.label for e in chosen}
        self.missed = [*(m for m in self.missed if m not in again), *missed]
        self._handled = len(self._arrivals)
        if moved:
            return None
        return not self._missing() and bool(self.parcel.files())

    async def _take_each(self, chosen: list[Element], look: Look) -> tuple[list[str], bool]:
        """What did not come, and whether a click led to another page with files."""
        missed: list[str] = []
        for n, element in enumerate(chosen, 1):
            self._say("taking", f"Pilao télécharge les fichiers : {n} sur {len(chosen)}…")
            before = [e for e in look.elements if e.n < element.n and _same(e, element)]
            came = await self._take(element, len(before))
            self._clicking = ""
            if came is None:
                return missed + [e.label for e in chosen[n:]], True
            if came:
                self._labels.append(element.label)
            else:
                missed.append(element.label)
        return missed, False

    async def _take(self, wanted: Element, nth: int) -> bool | None:
        """One click, as a person would. None: another page with files came instead. ``nth``: a
        page may have the same « Télécharger » on every line."""
        look = await self._look_until_there()
        same = [e for e in look.elements if _same(e, wanted)] if look else []
        if look is None or len(same) <= nth:
            return False
        found = same[nth]
        target = urljoin(look.url, found.href)
        if target.startswith("http") and not await self._robots.allow(target):
            return False
        await self._rest(target if target.startswith("http") else look.url)
        page, before = self._browser.page, len(self._arrivals)
        self._browser.popups.clear()
        self._clicking = file_name(found.label) or found.label
        try:
            await page.click(f'[data-pilao="{found.n}"]', timeout=8000, no_wait_after=True)
        except Error:
            return False
        until = time.monotonic() + self._start_patience
        while time.monotonic() < until:
            await self._tick()
            if len(self._arrivals) > before:
                while not self._arrivals[before].done():
                    await self._tick()
                return self._arrivals[before].result()
            if await self._popup_is_a_page():
                return False
            now = await self._look()
            if now and now.doc != look.doc:
                if now.code or now.way or choose(self._ours(now), now.url):
                    return None
                self._pace.opened(look.url)
                await self._quietly(page.go_back(wait_until="domcontentloaded", timeout=15_000))
                return False
        return False

    async def _look_until_there(self) -> Look | None:
        until = time.monotonic() + self._patience
        while time.monotonic() < until:
            if look := await self._look():
                return look
            await self._tick()
        return None

    async def _popup_is_a_page(self) -> bool:
        """A link opened a tab that shows a page, not a file: closed. Never a page of the browser
        itself: Edge opens its list of downloads at the first file, and does not let us close it."""
        for popup in list(self._browser.popups):
            if popup.is_closed():
                self._browser.popups.remove(popup)
                continue
            if popup.url.startswith("http") and await self._soon(popup.evaluate(SHOWN)):
                self._browser.popups.remove(popup)
                await self._soon(popup.close())
                return True
        return False

    def _arrived(self, download: Download) -> None:
        self._arrivals.append(asyncio.create_task(self._keep(download)))

    async def _keep(self, download: Download) -> bool:
        """Into the notice's folder, under its real name, once."""
        raw = self.parcel.folder / f"_{secrets.token_hex(6)}.part"
        name, ours = safe_name(download.suggested_filename), self._clicking
        try:
            await download.save_as(raw)
            kept = await asyncio.to_thread(self._put_away, raw, told_name(name, ours))
        except Error as no:
            logger.info("download failed: %s", no.message.splitlines()[0])
            kept = False
        for url in (download.url, self._browser.page.url):  # the rest begins once it is there
            self._pace.opened(url)
        if not kept and not ours:  # ours are named after their link
            self.missed.append(name)
        self._changed()
        return kept

    def _put_away(self, raw: Path, name: str) -> bool:
        if not raw.stat().st_size or is_web_page(name, raw) or not whole(raw):
            raw.unlink()
            return False
        same = _fingerprint(raw)
        if same in self._hashes:  # clicked twice, or taken the last time
            raw.unlink()
            return True
        path = free_path(self.parcel.folder, real_name(name, raw))
        raw.replace(path)
        self._hashes[same] = path.name
        self._describe()
        return True

    def _missing(self) -> list[str]:
        """What did not come, less what the person has taken since."""
        there = {path.name.casefold() for path in self.parcel.files()}
        return [m for m in self.missed if m.casefold() not in there]

    def _describe(self) -> None:
        self._docs, self._holds = described(self.parcel.files(), self._labels)

    def _unseen(self) -> list[str]:
        """What the page names and that did not come, and the pieces every DCE has."""
        held = [*self._docs, *self._labels, *(p.name for p in self.parcel.files())]
        there = named(held)
        return [*(p for p in NEEDED if p not in there), *absent(self._listed, held)]

    def close(self, complete: bool) -> None:
        """The notice's folder is ready to leave, with what the panel says of it."""
        self._describe()
        self.parcel.docs, self.parcel.holds = self._docs, self._holds
        self.parcel.unseen = [*self._missing(), *self._unseen()]
        self.parcel.close(complete)

    def _taken(self) -> str:
        docs, _, pieces = self._holds.partition(" : ")
        return f"{docs} ({pieces})" if pieces else docs

    def _elsewhere(self, look: Look) -> bool:
        """The page of another consultation of the site."""
        there = _number(look.url)
        return None not in (there, self._number) and there != self._number

    def _ours(self, look: Look) -> list[Element]:
        """What the page gives, less what belongs to another consultation (a search page)."""
        mine = (None, self._number)
        return [e for e in look.elements if _number(urljoin(look.url, e.href)) in mine]

    def _know_the_folder(self) -> None:
        for path in self.parcel.files():
            self._hashes[_fingerprint(path)] = path.name
        self._describe()

    async def _keep_the_page(self) -> None:
        """Nothing recognised: the page is kept beside the files, to correct the rules."""
        if html := await self._soon(self._browser.page.content()):
            (self.parcel.folder / "_page.html").write_text(html, "utf-8")

    # ---------- the person ------------------------------------------------------------------

    async def _leave(self) -> None:
        """Every file is there: the next notice, unless the person stops it."""
        end, there = time.monotonic() + self._countdown, len(self._arrivals)
        while (left := end - time.monotonic()) > 0:
            if len(self._arrivals) != there or self._busy():
                end, there = time.monotonic() + self._countdown, len(self._arrivals)
            text = f"{self._taken()}. Annonce suivante dans {int(left) + 1} s."
            self._say("leaving", text, "next", "wait")
            await self._tick()
            if self._pick("wait"):
                return
        raise Left("complete")

    async def _more(self) -> bool:
        """The person went on (chose the lots…): this page has the code, or files."""
        look = await self._look()
        if look is None or self._elsewhere(look) or len(self._tried) > HOPS:
            return False
        if look.way and look.doc not in self._went:
            return True
        if self._to_tick(look) or (look.doc in self._ticked and self._to_send(look)):
            return True
        if look.code:
            return look.doc not in self._coded
        if look.content in self._tried or not (self._code_seen or self._went):
            return False
        return bool(choose(self._ours(look), look.url))

    async def _ask(self, alone: bool) -> None:
        """Until the person decides. ``alone``: the program goes on when there is more."""
        while True:
            count = len(self.parcel.files())
            if self._busy():
                self._say_taking()
            elif self._pick("take"):
                look = await self._look_until_there()
                if look is not None:
                    self._why = ""
                    if self.notice.home_only:  # the person says it is this one
                        self._number = _number(look.url) or self._number
                    if look.boxes and not all(look.boxes):
                        await self._tick_all(look)
                        look = await self._look_until_there() or look
                    await self._take_all(look)
                    if not self.parcel.files():
                        self._why = "Aucun fichier pris sur cette page."
            else:
                more = ["take"] if self._clicks else []
                if alone and await self._more():
                    self._handled = len(self._arrivals)
                    return
                if count:
                    doubt = self._missing() or self._unseen()
                    sure = ("draft", "complete") if doubt else ("complete", "draft")
                    self._say("asks", self._summary(), *sure, *more)
                else:
                    known = self._clicks and self.notice.platform in KNOWN
                    self._say("asks" if known else "guide", self._advice(), *more, "skip")
            await self._tick()

    def _summary(self) -> str:
        if missing := self._missing():
            return f"{self._taken()}. Pas venu : {_some(missing)}. Cliquez dessus."
        if unseen := self._unseen():
            return f"{self._taken()}. Pas vu : {_some(unseen)}. Regardez si le site le donne."
        return f"{self._taken()}. Il en manque ? Cliquez dessus, Pilao les garde."

    def _advice(self) -> str:
        if self._why:
            first = self._why
        elif not self._clicks:
            first = "Ce site refuse les programmes : cliquez vous-même."
        elif self.notice.home_only and not self._code_seen:
            first = "Cherchez la consultation et ouvrez-la."
        elif self.notice.platform in KNOWN:
            first = "Rien à prendre sur cette page. Si le site demande les lots, prenez-les tous."
        else:
            first = "Allez jusqu'aux fichiers."
        reference = f" Référence : {self.notice.reference}." if self.notice.reference else ""
        return f"{first}{reference} Pilao garde tout ce que vous téléchargez."

    def press(self, action: str) -> None:
        self._action = action

    def _pressed(self, token: str, action: str) -> None:
        if secrets.compare_digest(token.encode(), self._token.encode()) and action in LABELS:
            self.press(action)

    def _pick(self, action: str) -> bool:
        if self._action != action:
            return False
        self._action = None
        return True

    # ---------- the page --------------------------------------------------------------------

    def _busy(self) -> bool:
        return any(not task.done() for task in self._arrivals)

    def _say_taking(self) -> None:
        self._say("taking", "Pilao télécharge les fichiers…")

    def _say(self, stage: Stage, text: str, *buttons: str) -> None:
        self.stage = stage
        if stage in ("code", "asks", "guide"):  # the person's turn: called if they went away
            now = time.monotonic()
            if now - self._turn > self._away:
                self._call(text)
            self._turn = now
        shown = [*buttons, "later", "stop"]
        who = self.notice.buyer_name or self.notice.site
        self.said = {
            "where": " · ".join(t for t in (self._place, who) if t),
            "text": text,
            "tone": TONES.get(stage, ""),
            "main": bool(buttons),
            "buttons": shown,
            "labels": [[b, LABELS[b]] for b in shown],
            "token": self._token,
        }

    async def _rest(self, url: str) -> None:
        """Before each page or file the program opens by itself."""
        while (left := self._pace.left(url)) > 0:
            wait = f"Pilao attend {math.ceil(left)} s entre deux pages, pour ménager le site."
            self._say(self.stage, wait)
            await self._tick()
        self._pace.opened(url)

    async def _tick(self) -> None:
        """The bar as it stands, a short rest, what the person asked."""
        page = self._browser.page
        if page.is_closed():
            raise Left("stop")
        if _NO.search(page.url):
            raise Left("closed")
        await self._soon(page.evaluate(BAR, self.said))
        await asyncio.sleep(TICK)
        action = self._action
        if action in ("complete", "draft", "later", "skip", "next", "stop"):
            raise Left("complete" if action == "next" else action)

    async def _look(self) -> Look | None:
        """None while the page is changing."""
        seen = await self._soon(self._browser.page.evaluate(SCAN))
        if seen is None:
            return None
        if seen["doc"] != self._page:  # the rest begins once the page is there, not at the click
            self._page = seen["doc"]
            self._pace.opened(seen["url"])
        return Look(**{**seen, "elements": [Element(**e) for e in seen["elements"]]})

    async def _quietly(self, act: Any) -> None:
        with contextlib.suppress(Error):
            await act

    async def _soon(self, act: Any) -> Any:
        """What the page answers, or None: the person's buttons never wait for a site."""
        with contextlib.suppress(Error, TimeoutError):
            return await asyncio.wait_for(act, ANSWER)
        return None


def _number(address: str) -> str | None:
    found = _NUMBER.search(address)
    return found[1] if found else None


def _some(names: list[str]) -> str:
    more = len(names) - 4
    return ", ".join(names[:4]) + (f" et {more} autre{'s' * (more > 1)}" if more > 0 else "")


def _same(a: Element, b: Element) -> bool:
    return (a.tag, a.text, a.href, a.onclick) == (b.tag, b.text, b.href, b.onclick)


def _fingerprint(path: Path) -> tuple[int, str]:
    with path.open("rb") as f:
        return path.stat().st_size, hashlib.file_digest(f, "sha256").hexdigest()
