"""The voice service (ADR-094): it stays with the LiveKit project set in the administration, says
that it is there, and sleeps when there is none."""

import asyncio
from collections.abc import Callable

import pytest
from fakeredis import FakeRedis

from app.ai import rooms
from app.workers import voice
from tests.ai.test_rooms import PLACE, redis  # noqa: F401 - the fixture

OTHER = rooms.Place("wss://autre.livekit.cloud", "APIautre", "un-autre-secret-assez-long")


class Server:
    """LiveKit's own, as the service sees it."""

    def __init__(self, here: rooms.Place, *, broken: bool = False) -> None:
        self.here, self.broken = here, broken
        self.there = False
        self.over = asyncio.Event()

    async def run(self) -> None:
        if self.broken:
            raise RuntimeError("failed to connect to livekit after 16 attempts")
        self.there = True
        await self.over.wait()

    async def aclose(self) -> None:
        self.there = False
        self.over.set()


class Town:
    """The settings of the moment, and the servers started so far."""

    def __init__(self) -> None:
        self.place: rooms.Place | None = None
        self.servers: list[Server] = []
        self.broken = False

    def start(self, here: rooms.Place) -> Server:
        self.servers.append(Server(here, broken=self.broken))
        return self.servers[-1]

    @property
    def up(self) -> list[rooms.Place]:
        return [s.here for s in self.servers if s.there]


@pytest.fixture
def town(monkeypatch: pytest.MonkeyPatch, redis: FakeRedis) -> Town:  # noqa: F811
    made = Town()
    monkeypatch.setattr(voice, "wanted", lambda: made.place)
    monkeypatch.setattr(voice, "open_at", made.start)
    monkeypatch.setattr(voice, "is_there", lambda server: server.there)
    monkeypatch.setattr(voice, "EVERY_SECONDS", 0.01)
    monkeypatch.setattr(voice, "AGAIN_SECONDS", 0.03)
    return made


def lived(town: Town, *steps: Callable[[], None]) -> None:
    """The service at work; each step is looked at once it had the time to do its part."""

    async def life() -> None:
        stop = asyncio.Event()
        service = asyncio.create_task(voice.live(stop))
        for step in steps:
            await asyncio.sleep(0.1)
            step()
        stop.set()
        await asyncio.wait_for(service, 1)

    asyncio.run(life())


def test_it_sleeps_until_livekit_is_set(town: Town) -> None:
    def set_up() -> None:
        assert town.servers == [] and not rooms.alive(PLACE)
        town.place = PLACE

    def there() -> None:
        assert town.up == [PLACE] and rooms.alive(PLACE)

    lived(town, set_up, there)
    assert town.up == [] and not rooms.alive(PLACE)  # stopped: ElevenLabs from the next one on
    assert len(town.servers) == 1


def test_it_follows_the_settings(town: Town) -> None:
    town.place = PLACE

    def change() -> None:
        town.place = OTHER

    def moved() -> None:
        assert town.up == [OTHER] and rooms.alive(OTHER) and not rooms.alive(PLACE)
        town.place = None

    def nowhere() -> None:
        assert town.up == [] and not rooms.alive(OTHER)

    lived(town, change, moved, nowhere)


def test_it_tries_again_when_livekit_is_down(town: Town) -> None:
    town.place, town.broken = PLACE, True

    def down() -> None:
        assert 2 <= len(town.servers) <= 5 and not rooms.alive(PLACE)
        town.broken = False

    def back() -> None:
        assert town.up == [PLACE] and rooms.alive(PLACE)

    lived(town, down, back)


def test_a_line_that_is_cut_is_told_at_once(town: Town) -> None:
    town.place = PLACE

    def cut() -> None:
        assert rooms.alive(PLACE)
        town.servers[-1].there = False  # the library is calling LiveKit again

    def gone() -> None:
        assert not rooms.alive(PLACE)
        town.servers[-1].there = True

    def back() -> None:
        assert rooms.alive(PLACE) and len(town.servers) == 1

    lived(town, cut, gone, back)


def test_the_database_away_for_a_moment_stops_nothing(
    town: Town, monkeypatch: pytest.MonkeyPatch
) -> None:
    town.place = PLACE

    def away() -> None:
        def fail() -> None:
            raise OSError("no database")

        monkeypatch.setattr(voice, "wanted", fail)

    def still_there() -> None:
        assert town.up == [PLACE] and rooms.alive(PLACE)

    lived(town, away, still_there)
