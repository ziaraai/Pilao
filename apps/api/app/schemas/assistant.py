"""The assistant (ADR-069): what a tool gives, the written conversation."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field, StringConstraints

from app.domain.assistant import storable

Said = Annotated[
    str,
    BeforeValidator(storable),
    StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
]
Channel = Literal["text", "voice"]


class CardOut(BaseModel):
    """A record shown under an answer: a click opens it."""

    kind: str
    id: uuid.UUID
    title: str
    detail: str
    href: str
    draft: bool = False  # just made by the assistant: « Brouillon créé par l'assistant »


class ToolOut(BaseModel):
    ok: bool  # False: something to ask, or refused (the facts say what)
    facts: dict[str, Any]  # for the model: French, ready to say
    open: str | None = None  # the screen to open
    cards: list[CardOut] = []
    # the works it started: their end is told in the conversation (never given to the model)
    follows: list[uuid.UUID] = []


class BriefLineOut(BaseModel):
    kind: str
    title: str
    detail: str
    href: str | None
    id: uuid.UUID | None  # of a reminder: « C'est fait »


class BriefOut(BaseModel):
    """« Le point du jour » (ADR-086), shown when the window opens on a new conversation."""

    day: str  # « jeudi 24 décembre 2026 »
    lines: list[BriefLineOut]
    more: int  # not shown
    more_href: str


class ReminderOut(BaseModel):
    id: uuid.UUID
    text: str
    when: str  # « lundi 4 janvier à 8 h 30 »
    due: bool  # its time has come
    href: str | None


class NoteOut(BaseModel):
    id: uuid.UUID
    text: str


class PastOut(BaseModel):
    """A conversation of the last 90 days, by its first question."""

    id: uuid.UUID
    title: str
    at: datetime


class ToolIn(BaseModel):
    name: Annotated[str, BeforeValidator(storable), StringConstraints(max_length=50)]
    args: Annotated[dict[str, Any], BeforeValidator(storable)] = Field(default_factory=dict)


class ToolDeclarationOut(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema


class ConversationIn(BaseModel):
    channel: Channel


class ConversationOut(BaseModel):
    id: uuid.UUID


# « Je cherche sur Internet… », « Je lis ce que j'ai trouvé… »: what the person waits for
Doing = Literal["web", "reading"]


class DoingOut(BaseModel):
    doing: Doing | None


# Word for word: a passage of the memoir is found again by its words
About = Annotated[str, BeforeValidator(storable), StringConstraints(max_length=20_000)]


class MessageIn(BaseModel):
    text: Said
    conversation_id: uuid.UUID | None = None  # None: a new conversation
    page: Annotated[str, StringConstraints(max_length=500)] | None = None  # the open screen
    # what is given with it (ADR-085), sent before by ``POST /assistant/files``
    files: list[uuid.UUID] = Field(default=[], max_length=10)
    about: About | None = None  # what they touched on the screen: a passage, a line (ADR-106)


class GivenFileOut(BaseModel):
    """A file sent with a question: kept, not read nor paid."""

    id: uuid.UUID
    filename: str
    seen: str  # what it looks like; empty: Pilao does not know
    href: str


class AnswerOut(BaseModel):
    conversation_id: uuid.UUID
    id: uuid.UUID  # of the answer: to have it read aloud
    text: str
    open: str | None
    cards: list[CardOut]
    pending: bool = False  # something it started is not over: its end will be told here
    changed: bool = False  # something was written: the open page reads itself again


class EntryOut(BaseModel):
    id: uuid.UUID
    kind: Literal["user", "assistant"]
    text: str
    cards: list[CardOut] = []
    follow: bool = False  # the end of a work, told by itself: the answer to no question
    open: str | None = None  # the screen of a follow-up: opened when the person waits for it
    about: str | None = None  # what the person had touched on the screen (ADR-106)


class HistoryOut(BaseModel):
    id: uuid.UUID
    entries: list[EntryOut]
    pending: bool = False


class VoiceOut(BaseModel):
    available: bool  # a question said, then an answer read, turn after turn (ADR-072)
    live: bool  # a live conversation (ADR-073); neither: no microphone on the screen
    # it goes by LiveKit (ADR-094): ElevenLabs may keep what is said, and the screen says so
    livekit: bool


Page = Annotated[str, StringConstraints(max_length=500)]


class LiveIn(BaseModel):
    conversation_id: uuid.UUID | None = None  # None, or erased since: a new conversation
    page: Page | None = None
    about: About | None = None
    # after a failure: ElevenLabs rather than LiveKit, or one of its two ways in
    transport: Literal["elevenlabs", "webrtc", "websocket"] | None = None


class LiveOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    transport: Literal["room", "webrtc", "websocket"]  # a room: LiveKit (ADR-094)
    ticket: str  # opens this conversation at ElevenLabs, or this room, once
    address: str = ""  # of LiveKit


class LiveEndIn(BaseModel):
    """``problem``: why the sound never opened, for the operator's screen."""

    problem: Annotated[str, StringConstraints(max_length=300)] | None = None


class LivePageIn(BaseModel):
    page: Page | None
    about: About | None = None  # what is touched on it (ADR-106)


class LiveAnswerOut(BaseModel):
    id: uuid.UUID  # of the entry
    open: str | None  # the screen to open
    changed: bool = False  # something was written: the open page reads itself again


class LiveStateOut(BaseModel):
    """A live conversation as Pilao knows it: what the page shows is this, never what the voice
    provider sends."""

    turn: int  # how many times something was asked
    entries: list[EntryOut]
    answer: LiveAnswerOut | None  # to the last question
    pending: bool = False  # something started is not over: its end will be told here
    problem: str | None  # why there is none
    ended: bool


class HeardOut(BaseModel):
    text: str
