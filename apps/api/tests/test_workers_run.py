"""The workers started together (ADR-089): enough of them for the machine, never fewer than one
per queue, each replaced when it dies, and the code loaded once before any work."""

import signal
import subprocess
import sys
import threading
from typing import Any

import fakeredis
import pytest

from app.workers import run

POSTS = ["default", "default", "default", "background"]


def test_there_are_as_many_workers_as_the_memory_allows() -> None:
    assert run.fit(POSTS, free_mb=8000) == POSTS
    assert run.fit(POSTS, free_mb=run.ROOM_MB) == ["default", "default", "background"]
    # short of memory: one at a time as before, and no queue without its worker
    assert run.fit(POSTS, free_mb=100) == ["default", "background"]
    assert run.fit(["dce,dce-library"], free_mb=0) == ["dce,dce-library"]


def test_the_free_memory_is_read_from_the_machine() -> None:
    assert 0 < run.free_mb() < 10_000_000


class Started:
    """Instead of a real process: which queues it was given, and whether it still lives."""

    def __init__(self, queues: list[str], pid: int) -> None:
        self.queues, self.pid, self.alive = queues, pid, True

    def start(self) -> None: ...

    def join(self, timeout: float | None = None) -> None: ...

    def is_alive(self) -> bool:
        return self.alive


def test_a_worker_that_dies_is_replaced_on_its_own_queues(monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[Started] = []

    def process(pool: Any, name: str, burst: bool, *_: Any, **__: Any) -> Started:
        assert burst is False, "a worker that stops when its queue is empty"
        made.append(Started([q.name for q in pool.queues], 4_000_000 + len(made)))
        return made[-1]

    monkeypatch.setattr(run.WorkerPool, "get_worker_process", process)
    crew = run.Crew(["default", "default", "dce,dce-library"], fakeredis.FakeRedis())
    crew.start()
    assert [w.queues for w in made] == [["default"], ["default"], ["dce", "dce-library"]]
    crew.watch()
    assert len(made) == 3  # all alive: nothing to do
    made[2].alive = False  # killed: out of memory, Redis restarted
    crew.watch()
    assert [w.queues for w in made[3:]] == [["dce", "dce-library"]]


def test_a_stop_reaches_every_worker_and_none_is_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[Started] = []
    told: list[int] = []

    def process(pool: Any, name: str, burst: bool, *_: Any, **__: Any) -> Started:
        made.append(Started([], 4_000_000 + len(made)))
        return made[-1]

    monkeypatch.setattr(run.WorkerPool, "get_worker_process", process)
    monkeypatch.setattr("os.kill", lambda pid, _: told.append(pid))
    crew = run.Crew(["default", "default", "background"], fakeredis.FakeRedis())
    crew.start()
    crew.stop()
    assert sorted(told) == [w.pid for w in made]
    assert not crew.over()  # a work under way is finished first
    for worker in made:
        worker.alive = False
    crew.watch()
    assert crew.over() and len(made) == 3


def test_the_code_is_loaded_once_and_nothing_is_open_when_the_workers_start() -> None:
    """Each work runs in a copy of the process: what is loaded before is not loaded again
    (about 3 seconds each time), and a connection opened before would be shared."""
    check = (
        "import sys, threading\n"
        "from app.workers import run\n"
        "run.load()\n"
        "from app.db.session import get_engine\n"
        "from app.workers.queue import get_job_queue\n"
        "print('app.workers.jobs' in sys.modules, 'litellm' in sys.modules,\n"
        "      get_engine.cache_info().currsize, get_job_queue.cache_info().currsize,\n"
        "      threading.active_count())"
    )
    out = subprocess.run(
        [sys.executable, "-c", check], check=False, capture_output=True, text=True, timeout=90
    )
    assert out.stdout.split() == ["True", "True", "0", "0", "1"], out.stderr[-2000:]


def test_the_order_to_stop_reaches_the_worker_never_its_listening_thread() -> None:
    """The kernel may give the signal to any thread of the process. Taken by the one that listens
    for orders, it left the worker asleep: the next work was handed to it, and lost with it."""
    mine = signal.pthread_sigmask(signal.SIG_BLOCK, [])
    before = set(threading.enumerate())
    worker = run.Hand(["default"], connection=fakeredis.FakeRedis())
    worker.subscribe()
    [listening] = [t for t in threading.enumerate() if t not in before]
    with open(f"/proc/self/task/{listening.native_id}/status", encoding="ascii") as status:
        [blocked] = [int(line.split()[1], 16) for line in status if line.startswith("SigBlk")]
    worker.unsubscribe()
    for order in (signal.SIGTERM, signal.SIGINT):
        assert blocked & (1 << (order - 1)), order
    assert signal.pthread_sigmask(signal.SIG_BLOCK, []) == mine  # the worker itself hears them
    assert run.Crew(["default"], fakeredis.FakeRedis())._pools[0].worker_class is run.Hand
