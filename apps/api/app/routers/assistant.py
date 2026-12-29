"""The assistant (ADR-069): its tools, in writing and aloud. Everything asked here is written in
the journal of the conversation; what leaves the company waits for a « oui » (ADR-077)."""

import uuid
from dataclasses import replace
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Response, UploadFile

from app.ai import realtime, rooms, speech
from app.core.deps import AuthContext, CurrentAuth, ScopedDb, require_module
from app.core.ratelimit import SlidingWindowLimiter
from app.db.models import AssistantConversation
from app.routers.files import _scanner
from app.schemas.assistant import (
    AnswerOut,
    BriefOut,
    ConversationIn,
    ConversationOut,
    DoingOut,
    GivenFileOut,
    HeardOut,
    HistoryOut,
    LiveEndIn,
    LiveIn,
    LiveOut,
    LivePageIn,
    LiveStateOut,
    MessageIn,
    NoteOut,
    PastOut,
    ReminderOut,
    ToolDeclarationOut,
    ToolIn,
    ToolOut,
    VoiceOut,
)
from app.services.assistant import (
    brief,
    joined,
    journal,
    live,
    notes,
    reminders,
    talk,
    tools,
    voice,
)
from app.services.assistant.asker import Asker, Means, get_means
from app.services.documents import today_paris
from app.storage.antivirus import VirusScanner

router = APIRouter(
    prefix="/assistant", tags=["assistant"], dependencies=[Depends(require_module("assistant"))]
)
With = Annotated[Means, Depends(get_means)]
_tools_limiter = SlidingWindowLimiter(max_calls=60, window_seconds=60)
_questions_limiter = SlidingWindowLimiter(max_calls=20, window_seconds=60)
_files_limiter = SlidingWindowLimiter(max_calls=60, window_seconds=60)
_voice_limiter = SlidingWindowLimiter(max_calls=40, window_seconds=60)  # said, then read
_live_limiter = SlidingWindowLimiter(max_calls=10, window_seconds=60)
Sound = Annotated[bytes, Body(media_type="audio/wav")]


def _asker(
    ctx: AuthContext, db: ScopedDb, means: Means, talk: AssistantConversation | None = None
) -> Asker:
    return Asker(db, ctx.org, ctx.user, means, talk, today_paris())


@router.get("/tools")
def declared_tools(ctx: CurrentAuth, db: ScopedDb, means: With) -> list[ToolDeclarationOut]:
    """What this account may ask for, as the function calls of a model."""
    return tools.declarations(_asker(ctx, db, means))


@router.post("/conversations", status_code=201)
def start(body: ConversationIn, ctx: CurrentAuth, db: ScopedDb) -> ConversationOut:
    return ConversationOut(id=journal.start(db, ctx.user, body.channel).id)


@router.get("/conversations")
def past(ctx: CurrentAuth, db: ScopedDb) -> list[PastOut]:
    """The person's earlier conversations (90 days)."""
    return journal.past(db, ctx.user)


@router.delete("/conversations/{conversation_id}", status_code=204)
def remove_conversation(conversation_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> None:
    journal.remove(db, ctx.user, conversation_id)


@router.get("/brief")
def brief_of_the_day(ctx: CurrentAuth, db: ScopedDb, means: With) -> BriefOut:
    """« Le point du jour » (ADR-086), when the window opens on a new conversation."""
    return brief.of_the_day(_asker(ctx, db, means))


@router.get("/reminders")
def list_reminders(ctx: CurrentAuth, db: ScopedDb) -> list[ReminderOut]:
    """Those not done yet; the window shows a dot when the time of one has come."""
    return reminders.listed(db, ctx.user)


@router.post("/reminders/{reminder_id}/done", status_code=204)
def reminder_done(reminder_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> None:
    reminders.finish(db, ctx.user, reminder_id)


@router.delete("/reminders/{reminder_id}", status_code=204)
def remove_reminder(reminder_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> None:
    reminders.remove(db, ctx.user, reminder_id)


@router.get("/notes")
def list_notes(ctx: CurrentAuth, db: ScopedDb) -> list[NoteOut]:
    """What the person asked the assistant to remember."""
    return notes.listed(db, ctx.user)


@router.delete("/notes/{note_id}", status_code=204)
def remove_note(note_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> None:
    notes.remove(db, ctx.user, note_id)


@router.get("/conversations/{conversation_id}")
def history(conversation_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> HistoryOut:
    return journal.history(db, ctx.user, journal.get(db, ctx.user, conversation_id))


@router.get("/conversations/{conversation_id}/doing")
def doing(conversation_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> DoingOut:
    """What the answer being made waits for: the page says it (ADR-089)."""
    return DoingOut(doing=talk.doing(journal.get(db, ctx.user, conversation_id).id))


@router.post("/conversations/{conversation_id}/tools")
def use_tool(
    conversation_id: uuid.UUID, body: ToolIn, ctx: CurrentAuth, db: ScopedDb, means: With
) -> ToolOut:
    """One tool, for the voice: the model runs in the browser, Pilao decides here."""
    _tools_limiter.check(str(ctx.user.id))
    asker = _asker(ctx, db, means, journal.get(db, ctx.user, conversation_id))
    return tools.used(replace(asker, said=journal.words(db, asker.talk)), body.name, body.args)


@router.post("/messages")
def ask(body: MessageIn, ctx: CurrentAuth, db: ScopedDb, means: With) -> AnswerOut:
    """A written question: the answer, the records found and the screen to open."""
    _questions_limiter.check(str(ctx.user.id))
    asker = _asker(ctx, db, means)
    about = body.about if (body.about or "").strip() else None
    return talk.answer(asker, body.text, body.conversation_id, body.page, body.files, about)


@router.post("/files", status_code=201)
def give_file(
    files: list[UploadFile],
    ctx: CurrentAuth,
    db: ScopedDb,
    means: With,
    scanner: Annotated[VirusScanner, Depends(_scanner)],
) -> GivenFileOut:
    """One paper joined to the next question: a file, or the photos of its pages (ADR-085)."""
    _files_limiter.check(str(ctx.user.id))
    given = [(f.file, f.filename) for f in files]
    return joined.deposit(_asker(ctx, db, means), given, scanner)


@router.get("/voice")
def voice_state(ctx: CurrentAuth) -> VoiceOut:
    """Whether the screen shows a microphone (switched on in the administration)."""
    live = realtime.available()
    return VoiceOut(available=speech.available(), live=live, livekit=live and rooms.ready())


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


@router.post("/live", status_code=201)
def open_live(body: LiveIn, ctx: CurrentAuth, db: ScopedDb) -> LiveOut:
    """A live conversation (ADR-073): what the page needs to open the sound at ElevenLabs."""
    _live_limiter.check(str(ctx.user.id))
    return live.start(
        db, ctx.user, ctx.session, body.conversation_id, body.page, body.about, body.transport
    )


@router.get("/live/{call_id}")
def live_state(call_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> LiveStateOut:
    """What was said and answered, as Pilao wrote it down."""
    return live.state(db, ctx.user, live.get(db, ctx.user, call_id))


@router.put("/live/{call_id}/page", status_code=204)
def live_page(call_id: uuid.UUID, body: LivePageIn, ctx: CurrentAuth, db: ScopedDb) -> None:
    live.moved(db, live.get(db, ctx.user, call_id), body.page, body.about)


@router.post("/live/{call_id}/end", status_code=204)
def end_live(
    call_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, body: LiveEndIn | None = None
) -> None:
    live.close(db, live.get(db, ctx.user, call_id), problem=body.problem if body else None)
