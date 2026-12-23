"""What leaves the company, or cannot be undone, waits for a « oui » (ADR-077). The question is
kept in the conversation; the deed runs only when the person has said yes since, to this very
question: the model cannot answer it in their place."""

import hashlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.db.models import AssistantEntry
from app.domain.consent import agrees
from app.schemas.assistant import ToolOut
from app.services.assistant.asker import Asker

_FRESH = timedelta(minutes=15)  # a yes said later is about something else
AGAIN = "La personne dit oui : rappelez cet outil avec les mêmes informations."
_KEY = "accord"  # in the facts of the question: what the yes is for


def _code(key: tuple[object, ...]) -> str:
    return hashlib.sha256("|".join(map(str, key)).encode()).hexdigest()[:12]


def _said_yes(ask: Asker, code: str) -> AssistantEntry | None:
    """The question asked for this deed, when the person's last words are a yes to it."""
    if ask.talk is None:
        return None
    mine = AssistantEntry.conversation_id == ask.talk.id
    question = ask.db.scalars(
        select(AssistantEntry)
        .where(
            mine,
            AssistantEntry.kind == "tool",
            AssistantEntry.facts[_KEY].astext == code,
            AssistantEntry.at >= datetime.now(UTC) - _FRESH,
        )
        .order_by(AssistantEntry.seq.desc())
        .with_for_update()
    ).first()
    if question is None:
        return None
    last = ask.db.scalars(
        select(AssistantEntry)
        .where(mine, AssistantEntry.kind == "user", AssistantEntry.seq > question.seq)
        .order_by(AssistantEntry.seq.desc())
    ).first()
    return question if last is not None and agrees(last.text or "") else None


def first(ask: Asker, question: str, *deed: object, **more: object) -> ToolOut | None:
    """None: the person said yes to this question; the deed may run, once. Else the question.
    ``deed``: what is done, to which record, for whom: another recipient is another question."""
    code = _code(deed)
    asked = _said_yes(ask, code)
    if asked is not None:
        # used up with the deed itself: refused, both are undone and the yes still holds
        asked.facts = {k: v for k, v in (asked.facts or {}).items() if k != _KEY}
        ask.db.flush()
        return None
    return ToolOut(ok=False, facts={"a_demander": question, "si_oui": AGAIN, **more, _KEY: code})
