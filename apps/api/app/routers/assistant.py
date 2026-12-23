"""The assistant (ADR-069): its tools, in writing and aloud. Everything asked here is written in
the journal of the conversation; nothing is ever sent nor deleted."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Response

from app.ai import speech
from app.core.deps import AuthContext, CurrentAuth, ScopedDb, require_module
from app.core.ratelimit import SlidingWindowLimiter
from app.db.models import AssistantConversation
from app.schemas.assistant import (
    AnswerOut,
    ConversationIn,
    ConversationOut,
    HeardOut,
    HistoryOut,
    MessageIn,
    ToolDeclarationOut,
    ToolIn,
    ToolOut,
    VoiceOut,
)
from app.services.assistant import journal, talk, tools, voice
from app.services.assistant.asker import Asker
from app.services.documents import today_paris
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(
    prefix="/assistant", tags=["assistant"], dependencies=[Depends(require_module("assistant"))]
)
Queue = Annotated[JobQueue, Depends(get_job_queue)]
_tools_limiter = SlidingWindowLimiter(max_calls=60, window_seconds=60)
_questions_limiter = SlidingWindowLimiter(max_calls=20, window_seconds=60)
_voice_limiter = SlidingWindowLimiter(max_calls=40, window_seconds=60)  # said, then read
Sound = Annotated[bytes, Body(media_type="audio/wav")]


def _asker(
    ctx: AuthContext, db: ScopedDb, queue: JobQueue, talk: AssistantConversation | None = None
) -> Asker:
    return Asker(db, ctx.org, ctx.user, queue, talk, today_paris())


@router.get("/tools")
def declared_tools(ctx: CurrentAuth, db: ScopedDb, queue: Queue) -> list[ToolDeclarationOut]:
    """What this account may ask for, as the function calls of a model."""
    return tools.declarations(_asker(ctx, db, queue))


@router.post("/conversations", status_code=201)
def start(body: ConversationIn, ctx: CurrentAuth, db: ScopedDb) -> ConversationOut:
    return ConversationOut(id=journal.start(db, ctx.user, body.channel).id)


@router.get("/conversations/{conversation_id}")
def history(conversation_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> HistoryOut:
    return journal.history(db, ctx.user, journal.get(db, ctx.user, conversation_id))


@router.post("/conversations/{conversation_id}/tools")
def use_tool(
    conversation_id: uuid.UUID, body: ToolIn, ctx: CurrentAuth, db: ScopedDb, queue: Queue
) -> ToolOut:
    """One tool, for the voice: the model runs in the browser, Pilao decides here."""
    _tools_limiter.check(str(ctx.user.id))
    asker = _asker(ctx, db, queue, journal.get(db, ctx.user, conversation_id))
    return tools.used(asker, body.name, body.args)


@router.post("/messages")
def ask(body: MessageIn, ctx: CurrentAuth, db: ScopedDb, queue: Queue) -> AnswerOut:
    """A written question: the answer, the records found and the screen to open."""
    _questions_limiter.check(str(ctx.user.id))
    return talk.answer(
        _asker(ctx, db, queue), body.text, body.conversation_id, body.page, body.spoken
    )


@router.get("/voice")
def voice_state(ctx: CurrentAuth) -> VoiceOut:
    """Whether the screen shows a microphone (switched on in the administration)."""
    return VoiceOut(available=speech.available())


@router.post("/listen")
def listen(sound: Sound, ctx: CurrentAuth, db: ScopedDb) -> HeardOut:
    """A question said to the microphone, written down. The sound is kept nowhere: the page
    shows the words, then asks them like a written question."""
    _voice_limiter.check(str(ctx.user.id))
    return HeardOut(text=voice.heard(db, ctx.org, sound))


@router.post("/entries/{entry_id}/speech", response_class=Response)
def read_aloud(entry_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> Response:
    """An answer of the person's own conversation, read by the French voice."""
    text = journal.answer_text(db, ctx.user, entry_id)
    _voice_limiter.check(str(ctx.user.id))
    return Response(
        voice.read(db, ctx.org, text),
        media_type="audio/mpeg",
        headers={"Cache-Control": "private, no-store"},
    )
