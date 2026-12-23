"""What the assistant started, told where it was asked once it is over (ADR-077): an analysis, a
comment read again, an e-mail that waited for its file. The worker writes it; the window shows
it without any question."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AssistantConversation, AssistantEntry

LONGEST = timedelta(minutes=30)  # after that, the window stops waiting for the end


def tell(db: Session, work: uuid.UUID, text: str, screen: str | None = None) -> None:
    """The work ``work`` is over: ``text`` in each conversation that started it, once. The
    caller commits."""
    entries = db.scalars(select(AssistantEntry).where(AssistantEntry.follows.contains([work])))
    asked: dict[uuid.UUID, AssistantEntry] = {}
    told: set[uuid.UUID] = set()
    for entry in entries:
        if entry.kind == "tool":
            asked[entry.conversation_id] = entry
        else:
            told.add(entry.conversation_id)
    for conversation_id, entry in asked.items():
        if conversation_id in told:
            continue
        db.add(
            AssistantEntry(
                org_id=entry.org_id,
                conversation_id=conversation_id,
                kind="assistant",
                text=text,
                cards=entry.cards,
                open=screen or entry.open,
                follows=[work],
            )
        )
        talk = db.get_one(AssistantConversation, conversation_id)
        talk.updated_at = datetime.now(UTC)


def pending(entries: list[AssistantEntry]) -> bool:
    """Something started here is not over yet."""
    told = {work for e in entries if e.kind == "assistant" for work in e.follows}
    since = datetime.now(UTC) - LONGEST
    return any(
        work not in told for e in entries if e.kind == "tool" and e.at > since for work in e.follows
    )
