"""The journal of the assistant: what a person asked, which tools ran, what was answered. Read
only by that person, removed after 90 days (``retention``)."""

import re
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import (
    AssistantConversation,
    AssistantEntry,
    CrmInvoice,
    CrmOrder,
    Quote,
    QuoteImport,
    User,
)
from app.schemas.assistant import CardOut, Channel, EntryOut, HistoryOut, PastOut, ToolOut
from app.services.assistant import follow as follow_up
from app.services.assistant.asker import PRICED

HIDDEN_ANSWER = "Cette réponse parlait de prix : votre compte ne les voit plus."
PAST = 50  # conversations listed: they live 90 days
TITLE = 120
ABOUT_KEPT = 300  # of what was touched on the screen: enough to know which one
_MONEY = re.compile(r"[€%]")


def start(db: Session, user: User, channel: Channel) -> AssistantConversation:
    talk = AssistantConversation(org_id=user.org_id, user_id=user.id, channel=channel)
    db.add(talk)
    db.commit()
    return talk


def get(db: Session, user: User, conversation_id: uuid.UUID) -> AssistantConversation:
    """The person's own conversation: a colleague's does not exist for them."""
    talk = db.get(AssistantConversation, conversation_id)
    if talk is None or talk.user_id != user.id:
        raise ApiError(404, "not_found", "Conversation introuvable.")
    return talk


def _add(db: Session, talk: AssistantConversation, **what: Any) -> AssistantEntry:
    entry = AssistantEntry(org_id=talk.org_id, conversation_id=talk.id, **what)
    talk.updated_at = datetime.now(UTC)  # the 90 days start again
    db.add(entry)
    db.commit()
    return entry


def asked(
    db: Session,
    talk: AssistantConversation,
    text: str,
    files: Sequence[CardOut] = (),
    about: str | None = None,
) -> None:
    kept = [c.model_dump(mode="json") for c in files]
    shown = {"about": " ".join(about.split())[:ABOUT_KEPT]} if about else None
    _add(db, talk, kind="user", text=text, cards=kept, facts=shown)


def about_of(entry: AssistantEntry) -> str | None:
    """What the person had touched on the screen when they asked (ADR-106)."""
    return (entry.facts or {}).get("about") if entry.kind == "user" else None


def answered(
    db: Session,
    talk: AssistantConversation,
    text: str,
    cards: list[CardOut],
    screen: str | None,
) -> AssistantEntry:
    kept = [c.model_dump(mode="json") for c in cards]
    return _add(db, talk, kind="assistant", text=text, cards=kept, open=screen)


def answer_text(db: Session, user: User, entry_id: uuid.UUID) -> str:
    """An answer given to this person, as their screen shows it today: to be read aloud."""
    entry = db.get(AssistantEntry, entry_id)
    talk = db.get(AssistantConversation, entry.conversation_id) if entry is not None else None
    if entry is None or entry.kind != "assistant" or talk is None or talk.user_id != user.id:
        raise ApiError(404, "not_found", "Réponse introuvable.")
    text = entry.text or ""
    return text if readable(user, text) else HIDDEN_ANSWER


def used(
    db: Session, talk: AssistantConversation, name: str, args: dict[str, Any], out: ToolOut
) -> None:
    kept = [c.model_dump(mode="json") for c in out.cards]
    _add(
        db,
        talk,
        kind="tool",
        tool=name,
        args=args,
        ok=out.ok,
        facts=out.facts,
        cards=kept,
        open=out.open,
        follows=out.follows,
    )


def entries(db: Session, talk: AssistantConversation) -> list[AssistantEntry]:
    query = select(AssistantEntry).where(AssistantEntry.conversation_id == talk.id)
    return list(db.scalars(query.order_by(AssistantEntry.seq)))


def words(db: Session, talk: AssistantConversation | None) -> tuple[str, ...]:
    """What the person said so far: the numbers they dictated are checked against it."""
    said = entries(db, talk) if talk is not None else []
    return tuple(e.text or "" for e in said if e.kind == "user")


def unanswered(before: list[AssistantEntry]) -> AssistantEntry | None:
    """The last question, when no answer came: the service failed, or the person went on."""
    last = next((e for e in reversed(before) if e.kind != "tool" and not e.follows), None)
    return last if last is not None and last.kind == "user" else None


def readable(user: User, text: str) -> bool:
    """An account that lost the prices since does not get again what gave some."""
    return user.can_see_prices or not _MONEY.search(text)


def past(db: Session, user: User) -> list[PastOut]:
    """The person's conversations, the last one first, by their first question."""
    first = (
        select(AssistantEntry.text)
        .where(
            AssistantEntry.conversation_id == AssistantConversation.id,
            AssistantEntry.kind == "user",
        )
        .order_by(AssistantEntry.seq)
        .limit(1)
        .scalar_subquery()
    )
    rows = db.execute(
        select(AssistantConversation.id, AssistantConversation.updated_at, first)
        .where(AssistantConversation.user_id == user.id, first.is_not(None))
        .order_by(AssistantConversation.updated_at.desc(), AssistantConversation.id)
        .limit(PAST)
    )
    return [
        PastOut(id=id_, at=at, title=" ".join(text.split())[:TITLE] or "Conversation")
        for id_, at, text in rows
    ]


def remove(db: Session, user: User, conversation_id: uuid.UUID) -> None:
    """With everything asked and answered in it: what was done stays done."""
    db.delete(get(db, user, conversation_id))
    db.commit()


def _as_it_is(db: Session, card: CardOut) -> CardOut | None:
    """A draft as it is today: sent or issued since, it is a record like another; deleted,
    there is nothing left to open."""
    if card.kind == "import":  # a file given with a question, thrown away since
        return card if db.get(QuoteImport, card.id) is not None else None
    if not card.draft:
        return card
    if card.kind == "quote":
        quote = db.get(Quote, card.id)
        state = quote.stage if quote is not None else None
    elif card.kind == "order":
        order = db.get(CrmOrder, card.id)
        state = order.status if order is not None else None
    else:
        invoice = db.get(CrmInvoice, card.id)
        state = invoice.status if invoice is not None else None
    return None if state is None else card.model_copy(update={"draft": state == "draft"})


def history(db: Session, user: User, talk: AssistantConversation) -> HistoryOut:
    """What was said, for the screen."""
    out = []
    found = entries(db, talk)
    for e in found:
        if e.kind == "tool":
            continue
        text = e.text or ""
        kept = (_as_it_is(db, CardOut.model_validate(c)) for c in e.cards)
        cards = [c for c in kept if c is not None]
        if not user.can_see_prices:
            cards = [
                c for c in cards if c.kind not in PRICED and readable(user, f"{c.title} {c.detail}")
            ]
            if e.kind == "assistant" and not readable(user, text):
                text = HIDDEN_ANSWER
        kind: Literal["user", "assistant"] = "user" if e.kind == "user" else "assistant"
        follow = kind == "assistant" and bool(e.follows)
        out.append(
            EntryOut(
                id=e.id,
                kind=kind,
                text=text,
                cards=cards,
                follow=follow,
                open=e.open if follow else None,
                about=about_of(e),
            )
        )
    return HistoryOut(id=talk.id, entries=out, pending=follow_up.pending(found))
