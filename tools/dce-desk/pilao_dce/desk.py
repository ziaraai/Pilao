"""The program: the panel, the notices one after the other, the files on their way to Pilao."""

import asyncio
import contextlib
import logging
import os
import sys
from collections import Counter
from collections.abc import Callable, Coroutine
from importlib.resources import files as resources
from pathlib import Path
from typing import Any

from playwright.async_api import Error

from pilao_dce import VERSION
from pilao_dce.browser import PANEL as ADDRESS
from pilao_dce.browser import Browser
from pilao_dce.outbox import NOTE, Outbox, Parcel
from pilao_dce.pace import BETWEEN, REST, Pace
from pilao_dce.pilao import BadKey, Notice, Pilao, Refused, web_client
from pilao_dce.robots import Robots
from pilao_dce.settings import Settings
from pilao_dce.visit import Visit

logger = logging.getLogger("pilao_dce")
OTHERS, MANY = "Autres sites", 10
CONTACTS = {"aws": "support-entreprises@aws-france.com"}  # given by the site's own page
PANEL = Path(str(resources("pilao_dce") / "panel.html"))


class Desk:
    def __init__(
        self,
        browser: Browser,
        settings: Settings,
        root: Path,
        connect: Callable[[str, str], Pilao] = Pilao,
        robots: Robots | None = None,
        countdown: float = 5,
        patience: float = 3,
        rest: float = REST,
        between: float = BETWEEN,
        away: float = 20,
    ) -> None:
        self.browser, self.settings, self.root = browser, settings, root
        self._connect, self._countdown, self._patience = connect, countdown, patience
        self._robots = robots or Robots(web_client())
        self.pace, self._away = Pace(rest, between), away
        self.notices: list[Notice] = []
        self._trades: list[tuple[str, str]] = []
        self.current: str | None = None
        self.visit: Visit | None = None
        self._work: asyncio.Task[None] | None = None
        self._sending: asyncio.Task[None] | None = None
        self._asks: set[asyncio.Task[None]] = set()
        self._closed = asyncio.Event()
        self._key_problem = ""
        self._again: set[str] = set()
        self._message = ""
        self._offline = self._loading = False
        self._taken = 0
        root.mkdir(parents=True, exist_ok=True)
        self.outbox = Outbox(root, self._pilao(), self.show)

    def _pilao(self) -> Pilao:
        found = self._connect(self.settings.address, self.settings.key)
        found.on_wait = self._waiting
        return found

    @property
    def running(self) -> bool:
        return self._work is not None and not self._work.done()

    # ---------- its life --------------------------------------------------------------------

    async def run(self) -> None:
        """Until the window is closed."""
        self.browser.on_closed = self._closed.set
        panel = self.browser.panel
        await panel.expose_binding("pilaoDesk", self._asked)
        await self.browser.open_panel(PANEL.read_text("utf-8"))
        await panel.bring_to_front()
        self.outbox.recover()
        self._send()
        first = self._watched(self.refresh())
        await self._closed.wait()
        for task in (first, self._work, self._sending, *self._asks):
            if task is not None:
                task.cancel()
        await asyncio.gather(
            *(t for t in (first, self._work, self._sending, *self._asks) if t is not None),
            return_exceptions=True,
        )

    def close(self) -> None:
        self._closed.set()

    def _watched(self, work: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
        """No console here: an error nobody expected is said on the panel, and in journal.txt."""
        task = asyncio.create_task(work)
        task.add_done_callback(self._ended)
        return task

    def _ended(self, task: asyncio.Task[None]) -> None:
        if task.cancelled() or (error := task.exception()) is None:
            return
        logger.error("unexpected", exc_info=error)
        self._message = (
            f"Un problème inattendu ({type(error).__name__}). Rien n'est perdu : "
            "cliquez sur « Actualiser »."
        )
        if not self._closed.is_set():
            self.show()

    def _send(self) -> None:
        """The files leave while the person goes on with the next notice."""
        if self._sending is None or self._sending.done():
            self._sending = self._watched(self._sender())

    async def _sender(self) -> None:
        try:
            await self.outbox.run()
        except BadKey as no:
            self._key_problem = no.message
            self.show()

    async def refresh(self) -> None:
        """The list as it is at Pilao now."""
        if not self.settings.key:
            self.show()
            return
        self._loading = True
        self.show()
        self.outbox.pilao = self._pilao()
        given = {p.id for p in self.outbox.parcels if p.state == "given"}
        try:
            found = await self.outbox.pilao.to_take(self.settings.trade)
        except BadKey as no:
            self._key_problem = no.message
        except Refused as no:
            self._message = no.message
        else:
            self._key_problem = ""
            self._trades, self.notices = found.trades, found.notices
            self._again = given & {n.id for n in found.notices}  # removed from Pilao since
            self._send()
        finally:
            self._loading = False
            self.show()

    # ---------- the notices -----------------------------------------------------------------

    def _chosen(self) -> list[Notice]:
        groups = _groups(self.notices)
        only = self.settings.site if self.settings.site in dict(groups) else ""
        alone = {name for name, _ in groups} - {OTHERS}
        return [
            n
            for n in self.notices
            if not only or n.site == only or (only == OTHERS and n.site not in alone)
        ]

    def _state(self, notice: Notice) -> tuple[str, str]:
        """Where a notice stands on the panel, and why."""
        if notice.id == self.current:
            return "now", ""
        parcel = next((p for p in self.outbox.parcels if p.id == notice.id), None)
        if parcel is None or (parcel.state == "given" and notice.id in self._again):
            return "closed" if notice.site in self.settings.closed else "todo", ""
        return parcel.state, parcel.problem or parcel.holds

    def start(self, first: str = "") -> None:
        if not self.running:
            self._work = self._watched(self._go_through(first))

    async def _go_through(self, first: str) -> None:
        left = [
            n
            for n in self._chosen()
            if self._state(n)[0] == "todo" or (n.id == first and n.site not in self.settings.closed)
        ]
        at = next((i for i, n in enumerate(left) if n.id == first), 0)
        left, self._taken, self._message = left[at:], 0, ""
        try:
            for n, notice in enumerate(left, 1):
                if not await self._one(notice, f"{n} / {len(left)}"):
                    break
            else:
                if self._taken:
                    self._call("Pilao DCE", f"Terminé : {self._taken} DCE pris.")
        except Refused as no:
            self._message = no.message
        except Error as gone:  # the window closed under us
            logger.info("stopped: %s", gone.message.splitlines()[0])
        finally:
            self.current = self.visit = None
        if self._taken:
            self._message = f"{self._taken} DCE pris."
        self.show()
        try:
            if not self.browser.page.is_closed():
                await self.browser.page.goto("about:blank")
            await self.browser.panel.bring_to_front()
        except Error:
            pass

    async def _one(self, notice: Notice, place: str) -> bool:
        """False: the person stops here."""
        parcel = Parcel.open(self.root, notice)
        self.current = notice.id
        self.visit = Visit(
            self.browser,
            self._robots,
            notice,
            parcel,
            place=place,
            countdown=self._countdown,
            patience=self._patience,
            pace=self.pace,
            call=lambda text: self._call(notice.buyer_name or notice.title, text),
            away=self._away,
        )
        self.show()
        action = await self.visit.run()
        logger.info("%s: %s, %d files", notice.id, action, len(parcel.files()))
        if action == "closed":  # until the person says that the site agrees
            self.settings.closed[notice.site] = notice.platform
            self.settings.save()
            self._call(notice.site, "Le site a fermé l'accès au programme.")
        if action in ("complete", "draft", "closed") and parcel.files():
            self.visit.close(complete=action == "complete")
            self._taken += 1
            self.outbox.add(parcel)
            return action != "closed"
        if not parcel.files():
            _remove(parcel)
        if action == "skip":
            await self.outbox.pilao.skip(notice.id)
            self.notices = [n for n in self.notices if n.id != notice.id]
        return action not in ("stop", "closed")

    # ---------- the panel -------------------------------------------------------------------

    def _waiting(self, offline: bool) -> None:
        if offline != self._offline:
            self._offline = offline
            self.show()

    def _asked(self, source: dict[str, Any], action: object, value: object) -> None:
        """A button of the panel, and of nothing else that this tab could show."""
        if source["frame"].url.split("#")[0] != f"{ADDRESS}/":
            return
        task = self._watched(self._do(str(action), str(value)))
        self._asks.add(task)
        task.add_done_callback(self._asks.discard)

    async def _do(self, action: str, value: str) -> None:
        if action == "ready":
            self.show()
        elif action == "key":
            self.settings.key = value.strip()
            self.settings.save()
            await self.refresh()
        elif action == "trade" and value in dict(self._trades) and not self.running:
            self.settings.trade = value
            self.settings.save()
            await self.refresh()
        elif action == "site" and not self.running:
            self.settings.site = value
            self.settings.save()
            self.show()
        elif action == "reopen" and not self.running:
            self.settings.closed.pop(value, None)
            self.settings.save()
            self.show()
        elif action == "start":
            self.start(value)
        elif action == "stop" and self.visit is not None:
            self.visit.press("stop")
        elif action == "refresh" and not self.running:
            self._message = ""
            await self.refresh()
        elif action == "front":
            await self.browser.page.bring_to_front()
        elif action == "folder":
            _open_folder(self.root)

    def _call(self, title: str, text: str) -> None:
        """A notification of Windows: the person works elsewhere until it is their turn."""
        task = asyncio.create_task(self._notify(title, text))
        self._asks.add(task)
        task.add_done_callback(self._asks.discard)

    async def _notify(self, title: str, text: str) -> None:
        with contextlib.suppress(Error):
            await self.browser.panel.evaluate("(a) => window.call?.(...a)", [title, text])

    def _took(self) -> list[dict[str, Any]]:
        """« Pris »: what was taken on this PC, the last first, and whether it is at Pilao."""
        taken = [p for p in self.outbox.parcels if p.state != "taking"]
        return [
            {
                "id": p.id,
                "at": p.at,
                "title": p.title,
                "buyer": p.buyer,
                "site": p.site,
                "holds": p.holds,
                "docs": p.docs,
                "unseen": p.unseen,
                "state": p.state,
                "why": p.problem or "",
                "sent": len(p.sent),
                "files": len(p.files()) if p.state == "to_send" else len(p.sent),
            }
            for p in sorted(taken, key=lambda p: p.at, reverse=True)
        ]

    def show(self) -> None:
        chosen = self._chosen()
        rows = []
        for n in chosen:
            state, why = self._state(n)
            rows.append(
                {
                    "id": n.id,
                    "title": n.title,
                    "buyer": n.buyer_name or "",
                    "site": n.site,
                    "deadline": n.deadline_at,
                    "rank": n.rank,
                    "state": state,
                    "why": why,
                }
            )
        said = {
            "version": VERSION,
            "key": bool(self.settings.key) and not self._key_problem,
            "problem": self._key_problem,
            "message": self._message,
            "offline": self._offline,
            "closed": [
                [site, CONTACTS.get(platform, "")]
                for site, platform in self.settings.closed.items()
            ],
            "loading": self._loading,
            "running": self.running and self.current is not None,
            "sending": len(self.outbox.waiting),
            "trade": self.settings.trade,
            "trades": self._trades,
            "site": self.settings.site,
            "sites": _groups(self.notices),
            "took": self._took(),
            "todo": sum(1 for r in rows if r["state"] == "todo"),
            "rows": rows,
            "folder": str(self.root),
        }
        task = asyncio.create_task(self._draw(said))
        self._asks.add(task)
        task.add_done_callback(self._asks.discard)

    async def _draw(self, said: dict[str, Any]) -> None:
        with contextlib.suppress(Error):  # closed, or being loaded: it asks when it is ready
            await self.browser.panel.evaluate("(said) => window.show?.(said)", said)


def _groups(notices: list[Notice]) -> list[tuple[str, int]]:
    """The sites with many notices, one by one; the small ones together."""
    counts = Counter(n.site for n in notices).most_common()
    if len(counts) <= 3:
        return counts
    big = [(site, n) for site, n in counts if n >= MANY or site == "PLACE"]
    rest = sum(n for _, n in counts) - sum(n for _, n in big)
    return [*big, (OTHERS, rest)] if rest else big


def _remove(parcel: Parcel) -> None:
    """A folder where nothing was taken: only what we put in it, never a file of the person's."""
    for ours in (NOTE, "_page.html"):
        (parcel.folder / ours).unlink(missing_ok=True)
    try:
        parcel.folder.rmdir()
    except OSError:
        parcel.save()


def _open_folder(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)
