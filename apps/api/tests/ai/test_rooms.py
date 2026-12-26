# ruff: noqa: F811 - the fixture of the first choice, imported
"""LiveKit, the second choice for the live conversation (ADR-094): the operator's project, the
ticket of a page, and when it is used rather than ElevenLabs."""

import json
from typing import Any

import httpx
import jwt
import pytest
from fakeredis import FakeRedis
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.ai import realtime, rooms
from app.core import crypto
from app.db.models import PlatformSetting
from tests.ai.test_realtime import labs, prepared, switched_on  # noqa: F401 - the fixture
from tests.core.test_runtime import put
from tests.fake_elevenlabs import ElevenLabs

SECRET = "le-secret-de-livekit-qui-est-assez-long"
PLACE = rooms.Place("wss://pilao-test.livekit.cloud", "APIpilao", SECRET)


@pytest.fixture
def redis(monkeypatch: pytest.MonkeyPatch) -> FakeRedis:
    fake = FakeRedis()
    monkeypatch.setattr(rooms, "_redis", lambda: fake)
    return fake


def installed(db: Session, place: rooms.Place = PLACE, *, tried: bool = True) -> None:
    """What a trial that works keeps."""
    server = {"url": place.url, "key": place.key}
    if tried:
        server["tried"] = place.mark
    forget(db)
    put(db, "livekit.server", value=server)
    put(db, "livekit.secret", secret=crypto.encrypt(place.secret, "livekit.secret"))
    put(db, "livekit.enabled", value=True)


def forget(db: Session, *names: str) -> None:
    kept = names or ("livekit.server", "livekit.secret", "livekit.enabled")
    db.execute(delete(PlatformSetting).where(PlatformSetting.key.in_(kept)))
    db.expire_all()


def server(monkeypatch: pytest.MonkeyPatch, answer: httpx.Response | Exception) -> list[Any]:
    asked: list[Any] = []

    def reply(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = httpx.Client(transport=httpx.MockTransport(reply))
    monkeypatch.setattr(rooms, "_http", lambda: client)
    return asked


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("wss://pilao.livekit.cloud", "wss://pilao.livekit.cloud"),
        (" https://Pilao.livekit.cloud/ ", "wss://pilao.livekit.cloud"),
        ("pilao.livekit.cloud", "wss://pilao.livekit.cloud"),
        ("wss://voix.pilao.pro:7443", "wss://voix.pilao.pro:7443"),
        ("ws://127.0.0.1:7880", "ws://127.0.0.1:7880"),  # LiveKit on this very machine
        ("ws://voix.pilao.pro", None),  # never in clear over a network
        ("wss://moi:secret@pilao.livekit.cloud", None),
        ("wss://pilao.livekit.cloud/projet", None),
        ("wss://pilao livekit", None),
        ("ftp://pilao.livekit.cloud", None),
        ("wss://pilao.livekit.cloud:port", None),
        ("", None),
    ],
)
def test_the_address_of_the_project(typed: str, kept: str | None) -> None:
    assert rooms.address(typed) == kept


def test_the_keys_are_checked_with_livekit(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = server(monkeypatch, httpx.Response(200, json={"rooms": []}))
    rooms.check(PLACE)
    [request] = asked
    assert str(request.url) == (
        "https://pilao-test.livekit.cloud/twirp/livekit.RoomService/ListRooms"
    )
    token = request.headers["authorization"].removeprefix("Bearer ")
    claims = jwt.decode(token, SECRET, algorithms=["HS256"])
    assert (claims["iss"], claims["video"]["roomList"]) == ("APIpilao", True)


@pytest.mark.parametrize(
    ("answer", "kind", "said"),
    [
        (httpx.Response(401, text="invalid API key"), rooms.PlaceRefused, "refuse la clé"),
        (httpx.Response(404, text="nothing"), rooms.RoomsError, "erreur 404"),
        (httpx.Response(200, text="<html>"), rooms.RoomsError, "n'est pas celle d'un projet"),
        (httpx.ConnectError("no"), rooms.RoomsError, "ne répond pas"),
    ],
)
def test_what_the_operator_reads_when_it_fails(
    monkeypatch: pytest.MonkeyPatch,
    answer: httpx.Response | Exception,
    kind: type[Exception],
    said: str,
) -> None:
    server(monkeypatch, answer)
    with pytest.raises(rooms.RoomsError, match=said) as raised:
        rooms.check(PLACE)
    assert type(raised.value) is kind
    assert SECRET not in str(raised.value)


def test_a_page_gets_one_room_its_microphone_and_nothing_else(
    db: Session, labs: ElevenLabs, redis: FakeRedis
) -> None:
    labs.shared[0]["language"] = "ar"
    switched_on(db, prepared(realtime.Choice(language="ar", speed=1.1, eagerness="patient")))
    installed(db)
    ticket = rooms.ticket()
    assert (ticket.transport, ticket.address) == ("room", PLACE.url)
    assert rooms.ours(ticket.number) and not rooms.ours("conv_12")
    claims = jwt.decode(ticket.value, SECRET, algorithms=["HS256"])
    grants = claims["video"]
    assert (grants["room"], grants["roomJoin"]) == (ticket.number, True)
    assert (grants["canPublishSources"], grants["canPublishData"]) == (["microphone"], False)
    assert not {"roomCreate", "roomList", "roomAdmin", "roomRecord"} & grants.keys()
    assert 0 < claims["exp"] - claims["nbf"] <= 120
    assert "name" not in claims and "@" not in json.dumps(claims)  # nobody is named to LiveKit
    [agent] = claims["roomConfig"]["agents"]
    assert agent["agentName"] == rooms.AGENT
    voice = realtime.chosen().voice
    assert voice is not None
    assert json.loads(agent["metadata"]) == {
        "voice": voice.id,
        "language": "ar",
        "speed": 1.1,
        "eagerness": "patient",
    }
    assert rooms.ticket().number != ticket.number


def test_it_is_used_only_once_tried_and_while_its_service_is_there(
    db: Session, labs: ElevenLabs, redis: FakeRedis
) -> None:
    switched_on(db, prepared())
    assert not rooms.ready()  # ElevenLabs alone
    installed(db)
    assert not rooms.ready()  # nobody would come into the room
    rooms.beat(PLACE)
    assert rooms.ready()
    installed(db, tried=False)
    assert not rooms.ready()
    other = rooms.Place(PLACE.url, "APIautre", SECRET)
    installed(db, other)  # the service is still at the former project
    assert not rooms.ready()
    installed(db)
    forget(db, "livekit.enabled")
    put(db, "livekit.enabled", value=False)
    assert not rooms.ready()


def test_a_service_that_stopped_is_soon_forgotten(redis: FakeRedis) -> None:
    rooms.beat(PLACE)
    assert 0 < redis.ttl(rooms.BEAT) <= 20
    rooms.gone()
    assert not rooms.alive(PLACE)


def test_without_redis_it_is_elevenlabs(monkeypatch: pytest.MonkeyPatch) -> None:
    from redis.exceptions import ConnectionError

    class Down:
        def get(self, _: str) -> None:
            raise ConnectionError

    monkeypatch.setattr(rooms, "_redis", Down)
    assert rooms.alive(PLACE) is False


def test_each_carrier_has_its_price() -> None:
    assert rooms.carrier("conv_1") == (realtime.MODEL, 0.08)
    assert rooms.carrier(f"{rooms.PREFIX}1") == ("livekit/room", 0.03)
