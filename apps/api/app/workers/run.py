"""The workers of one machine, started together (ADR-089):

    python -m app.workers.run default default default background
    python -m app.workers.run dce,dce-library

One word per worker: the queues it listens to, in this order. The code is loaded once, before
they start: each work runs in a copy of the process, and used to spend about three seconds loading
it again; the copies also share its memory. A worker that dies is replaced. The second and the
third worker of a queue start only when the machine has the memory for them.
"""

import importlib
import logging
import signal
import sys
import time
from collections import Counter

from redis import Redis
from rq import Worker
from rq.worker_pool import WorkerPool

from app.core.config import get_settings
from app.core.warm import settle

logger = logging.getLogger("pilao.workers")

# What a work may need at its worst: a scanned DCE, LibreOffice, the robot's browser
ROOM_MB = 1000


def free_mb() -> int:
    with open("/proc/meminfo", encoding="ascii") as info:
        found = dict(line.split(":", 1) for line in info)
    return int(found["MemAvailable"].split()[0]) // 1024


def fit(posts: list[str], free_mb: int) -> list[str]:
    """The workers this machine can hold: one for each queue whatever happens, and those that
    double it while there is room."""
    kept: list[str] = []
    for post in posts:
        if post in kept:
            if free_mb < ROOM_MB:
                continue
            free_mb -= ROOM_MB
        kept.append(post)
    return kept


def load() -> None:
    """Everything the works need, once. No connection is opened: the copies would share it."""
    importlib.import_module("app.workers.jobs")
    settle()  # the copies never write in this memory: it stays shared


class Hand(Worker):
    """A worker that always hears the order to stop. A signal is for the whole process, and the
    kernel may give it to the thread that listens for orders while the worker sleeps, waiting for
    work: it slept on, and the next work was handed to it and lost with it. That thread is now
    born deaf to these signals: only the worker can take them."""

    def subscribe(self) -> None:
        heard = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
        try:
            super().subscribe()  # type: ignore[no-untyped-call]
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, heard)


class Crew:
    def __init__(self, posts: list[str], redis: Redis) -> None:
        self._pools = [
            WorkerPool(post.split(","), redis, n, worker_class=Hand)
            for post, n in Counter(posts).items()
        ]

    def start(self) -> None:
        for pool in self._pools:
            pool._burst = False  # a replaced worker waits for work, as the first one does
            pool.start_workers(burst=False)

    def watch(self) -> None:
        """The dead ones replaced, unless they were told to stop."""
        for pool in self._pools:
            pool.check_workers()

    def stop(self, *_: object) -> None:
        """Each worker finishes what it is doing, then leaves."""
        for pool in self._pools:
            pool.request_stop()  # type: ignore[no-untyped-call]

    def over(self) -> bool:
        return all(pool.number_of_active_workers == 0 for pool in self._pools)


def main(posts: list[str]) -> None:
    load()
    free = free_mb()
    kept = fit(posts, free)
    logger.info("%d workers: %s (%d MB free)", len(kept), " ".join(kept), free)
    crew = Crew(kept, Redis.from_url(get_settings().redis_url))
    crew.start()
    signal.signal(signal.SIGTERM, crew.stop)
    signal.signal(signal.SIGINT, crew.stop)
    while not crew.over():
        time.sleep(1)
        crew.watch()


if __name__ == "__main__":
    main(sys.argv[1:])
