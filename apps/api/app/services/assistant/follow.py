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
    last = {e.conversation_id: e for e in sorted(entries, key=lambda e: e.at)}
    for conversation_id, entry in last.items():
        if entry.kind != "tool":  # already told, and not asked again since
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
    since = datetime.now(UTC) - LONGEST
    last = {work: e for e in sorted(entries, key=lambda e: e.at) for work in e.follows}
    return any(e.kind == "tool" and e.at > since for e in last.values())
