"""The assistant (ADR-069): its tools, in writing and aloud. Everything asked here is written in
the journal of the conversation; nothing is ever sent nor deleted."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.deps import AuthContext, CurrentAuth, ScopedDb, require_module
from app.core.ratelimit import SlidingWindowLimiter
from app.db.models import AssistantConversation
from app.schemas.assistant import (
    ConversationIn,
    ConversationOut,
    HistoryOut,
    ToolDeclarationOut,
    ToolIn,
    ToolOut,
)
from app.services.assistant import journal, tools
from app.services.assistant.asker import Asker
from app.services.documents import today_paris
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(
    prefix="/assistant", tags=["assistant"], dependencies=[Depends(require_module("assistant"))]
)
Queue = Annotated[JobQueue, Depends(get_job_queue)]
_tools_limiter = SlidingWindowLimiter(max_calls=60, window_seconds=60)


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
    talk = journal.get(db, ctx.user, conversation_id)
    return tools.used(_asker(ctx, db, queue, talk), body.name, body.args)
