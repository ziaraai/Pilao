"""The voice service (ADR-094): Pilao waits at LiveKit for the conversations to come.

    python -m app.workers.voice

It reads the administration's settings itself, every few seconds: nothing to set on the server,
nothing to restart. Without a LiveKit project it sleeps, and holds no memory. The API gives a room
only while this service says it is there (``rooms.beat``); otherwise it is ElevenLabs.
"""

import asyncio
import contextlib
import logging
import signal
import time
from typing import TYPE_CHECKING

from app.ai import rooms
from app.core import runtime
from app.platform_settings import LIVE_ANSWERS_KEY, LIVE_KEY

if TYPE_CHECKING:
    from livekit.agents import AgentServer

logger = logging.getLogger("pilao.voice")

EVERY_SECONDS = 4.0  # between two looks at the settings; the word « I am there » lasts 20
AGAIN_SECONDS = 20.0  # after a failure
CLOSING_SECONDS = 15.0
READY = 2  # conversations that can start at once; each one after waits for a second


def wanted() -> rooms.Place | None:
    """Where to be now: at the project of the administration, once ElevenLabs can speak there."""
    runtime.invalidate()
    if not runtime.secret(LIVE_KEY) or not runtime.secret(LIVE_ANSWERS_KEY):
        return None
    return rooms.place()


def open_at(here: rooms.Place) -> "AgentServer":
    from app.ai import room_agent  # LiveKit's whole library: only when it is used

    return room_agent.server(here, READY)


def is_there(server: "AgentServer") -> bool:
    return server._registered.is_set()


class Post:
    """The service at one project, until it is closed or gives up."""

    def __init__(self, here: rooms.Place) -> None:
        self.here = here
        self._server = open_at(here)
        self._run = asyncio.create_task(self._server.run())
        self._told = False

    def over(self) -> bool:
        if not self._run.done():
            return False
        logger.warning("LiveKit was left: %s", self._run.exception() or "closed")
        return True

    async def tell(self) -> None:
        if is_there(self._server):
            await asyncio.to_thread(rooms.beat, self.here)
            if not self._told:
                logger.info("waiting for conversations at %s", self.here.url)
            self._told = True
        elif self._told:
            await self.silent()

    async def silent(self) -> None:
        self._told = False
        await asyncio.to_thread(rooms.gone)

    async def close(self) -> None:
        """The conversations of the moment are cut: the page goes on with ElevenLabs."""
        await self.silent()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(self._server.aclose(), CLOSING_SECONDS)
        self._run.cancel()
        with contextlib.suppress(Exception, asyncio.CancelledError):
            await self._run


async def live(stop: asyncio.Event) -> None:
    post: Post | None = None
    here: rooms.Place | None = None
    not_before = 0.0
    while not stop.is_set():
        try:
            here = await asyncio.to_thread(wanted)
        except Exception:
            logger.exception("the settings could not be read: nothing changes")
        try:
            if post is not None and (post.over() or post.here != here):
                if post.here == here:
                    not_before = time.monotonic() + AGAIN_SECONDS
                await post.close()
                post = None
            if post is None and here is not None and time.monotonic() >= not_before:
                post = Post(here)
            if post is not None:
                await post.tell()
        except Exception:
            logger.exception("the voice service goes on")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), EVERY_SECONDS)
    if post is not None:
        await post.close()


async def _main() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sign in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sign, stop.set)
    await live(stop)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(_main())
