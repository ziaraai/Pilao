"""What the assistant started, told where it was asked once it is over (ADR-077): an analysis, a
comment read again, an e-mail that waited for its file. The worker writes it; the window shows
it without any question."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AssistantConversation, AssistantEntry

LONGEST = timedelta(minutes=30)  # after that, the window stops waiting for the end


def waited(db: Session, work: uuid.UUID) -> list[AssistantEntry]:
    """The tool that waits for this work, in each conversation where its end was not told yet."""
    entries = db.scalars(select(AssistantEntry).where(AssistantEntry.follows.contains([work])))
    last = {e.conversation_id: e for e in sorted(entries, key=lambda e: e.seq)}
    return [e for e in last.values() if e.kind == "tool"]


def told(
    db: Session,
    entry: AssistantEntry,
    work: uuid.UUID,
    text: str,
    cards: list[dict[str, Any]],
    screen: str | None,
) -> None:
    """The end of ``work``, in the conversation of ``entry``. The caller commits."""
    db.add(
        AssistantEntry(
            org_id=entry.org_id,
            conversation_id=entry.conversation_id,
            kind="assistant",
            text=text,
            cards=cards,
            open=screen,
            follows=[work],
        )
    )
    talk = db.get_one(AssistantConversation, entry.conversation_id)
    talk.updated_at = datetime.now(UTC)


def tell(db: Session, work: uuid.UUID, text: str, screen: str | None = None) -> None:
    """The work ``work`` is over: ``text`` in each conversation that started it, once. The
    caller commits."""
    for entry in waited(db, work):
        told(db, entry, work, text, entry.cards, screen or entry.open)


def pending(entries: list[AssistantEntry]) -> bool:
    """Something started here is not over yet."""
    since = datetime.now(UTC) - LONGEST
    last = {work: e for e in sorted(entries, key=lambda e: e.at) for work in e.follows}
    return any(e.kind == "tool" and e.at > since for e in last.values())
