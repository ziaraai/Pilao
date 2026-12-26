"""The administration's trial of LiveKit (ADR-094): Pilao calls itself. The server enters a room
as a person would, writes one question, hears the answer, then says it back to check the ear."""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from livekit import rtc

from app.ai import realtime, rooms
from app.domain.speech import same_words

logger = logging.getLogger("pilao.live")

RATE = 24_000
# together, less than the minute the web server waits for an answer
TO_ENTER_SECONDS = 10
TO_ANSWER_SECONDS = 20
TO_HEAR_SECONDS = 15
SAID, WRITTEN, STATE = "lk.transcription", "lk.chat", "lk.agent.state"


@dataclass(frozen=True)
class RoomTrial:
    said: str
    sound: bytes | None  # WAV
    heard: str  # what the ear made of it
    seconds: float


class _Room:
    """What happens in the room, written down as it comes."""

    def __init__(self, number: str) -> None:
        self.number = number
        self.room = rtc.Room()
        self.sound = bytearray()
        self.said: dict[str, str] = {}  # each sentence, by its number
        self.heard: dict[str, str] = {}
        self.spoke = self.left = False
        self._tasks: set[asyncio.Task[None]] = set()
        self.room.on("track_subscribed", self._listen)
        self.room.on("participant_attributes_changed", self._changed)
        self.room.on("participant_disconnected", self._gone)
        self.room.on("disconnected", self._gone)
        self.room.register_text_stream_handler(SAID, self._written)

    def state(self) -> str:
        them = self.room.remote_participants.values()
        return next((p.attributes[STATE] for p in them if STATE in p.attributes), "")

    def _changed(self, *_: object) -> None:
        self.spoke = self.spoke or self.state() == "speaking"

    def _gone(self, *_: object) -> None:
        self.left = True

    def _keep(self, task: asyncio.Task[None]) -> None:
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _listen(self, track: rtc.Track, *_: object) -> None:
        async def take() -> None:
            async for event in rtc.AudioStream(track, sample_rate=RATE, num_channels=1):
                if self.state() == "speaking":
                    self.sound += event.frame.data.tobytes()

        self._keep(asyncio.create_task(take()))

    def _written(self, reader: rtc.TextStreamReader, who: str) -> None:
        async def read() -> None:
            text = await reader.read_all()
            about = reader.info.attributes or {}
            ours = who == self.room.local_participant.identity
            kept = self.heard if ours else self.said
            kept[about.get("lk.segment_id") or reader.info.stream_id] = text

        self._keep(asyncio.create_task(read()))

    async def until(self, ready: Callable[[], bool], seconds: float, problem: str) -> None:
        end = time.monotonic() + seconds
        while not ready():
            if self.left or time.monotonic() > end:
                raise rooms.RoomsError(rooms.noted(self.number) or problem)
            await asyncio.sleep(0.05)

    async def say(self, sound: bytes) -> None:
        source = rtc.AudioSource(RATE, 1)
        track = rtc.LocalAudioTrack.create_audio_track("micro", source)
        options = rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
        await self.room.local_participant.publish_track(track, options)
        step = RATE // 50 * 2  # 20 ms
        quiet = bytes(RATE * 2 * 3)  # the end of a sentence is a silence
        whole = sound + quiet
        for at in range(0, len(whole) - step + 1, step):
            await source.capture_frame(rtc.AudioFrame(whole[at : at + step], RATE, 1, step // 2))

    async def close(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        await self.room.disconnect()


def _joined(sentences: dict[str, str]) -> str:
    return " ".join(" ".join(sentences.values()).split())


async def _hold(ticket: realtime.Ticket, words: str, expected: str) -> RoomTrial:
    began = time.monotonic()
    talk = _Room(ticket.number)
    try:
        try:
            await asyncio.wait_for(talk.room.connect(ticket.address, ticket.value), 10)
        except (rtc.ConnectError, TimeoutError):
            raise rooms.RoomsError("LiveKit n'a pas ouvert la salle.") from None
        nobody = "Le service de voix de Pilao n'est pas entré dans la salle."
        await talk.until(lambda: talk.state() == "listening", TO_ENTER_SECONDS, nobody)
        await talk.room.local_participant.send_text(words, topic=WRITTEN)
        silent = "Pilao n'a rien dit dans la salle."
        await talk.until(
            lambda: talk.spoke and talk.state() == "listening" and bool(talk.said),
            TO_ANSWER_SECONDS,
            silent,
        )
        said, sound = _joined(talk.said), bytes(talk.sound)
        speaking = asyncio.create_task(talk.say(sound))
        try:
            deaf = "Pilao a parlé dans la salle, mais son oreille n'a rien entendu."
            await talk.until(
                lambda: same_words(expected, _joined(talk.heard)), TO_HEAR_SECONDS, deaf
            )
        except rooms.RoomsError:
            if not talk.heard or rooms.noted(talk.number):
                raise
        finally:
            speaking.cancel()
        wav = realtime.to_wav(sound, RATE) if sound else None
        return RoomTrial(said, wav, _joined(talk.heard), time.monotonic() - began)
    finally:
        await talk.close()


def hold(ticket: realtime.Ticket, words: str, expected: str) -> RoomTrial:
    """``words``: written in the room; ``expected``: what Pilao must say, and hear itself say.
    Raises ``RoomsError``, with the reason the service gave when it gave one."""
    return asyncio.run(_hold(ticket, words, expected))
