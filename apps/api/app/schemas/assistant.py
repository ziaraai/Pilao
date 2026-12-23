"""The assistant (ADR-069): what a tool gives, the written conversation."""

import uuid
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


class MessageIn(BaseModel):
    text: Said
    conversation_id: uuid.UUID | None = None  # None: a new conversation
    page: Annotated[str, StringConstraints(max_length=500)] | None = None  # the open screen
    spoken: bool = False  # said aloud, then written down (ADR-071)


class AnswerOut(BaseModel):
    conversation_id: uuid.UUID
    id: uuid.UUID  # of the answer: to have it read aloud
    text: str
    open: str | None
    cards: list[CardOut]


class EntryOut(BaseModel):
    id: uuid.UUID
    kind: Literal["user", "assistant"]
    text: str
    cards: list[CardOut] = []


class HistoryOut(BaseModel):
    id: uuid.UUID
    entries: list[EntryOut]


class VoiceOut(BaseModel):
    available: bool  # False: no microphone on the screen


class HeardOut(BaseModel):
    text: str
