"""What leaves the company, or cannot be undone, waits for a « oui » (ADR-077). The question is
kept in the conversation; the deed runs only when the person has said yes since, to this very
question: the model cannot answer it in their place."""

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select

from app.db.models import AssistantEntry
from app.domain.consent import agrees
from app.schemas.assistant import ToolOut
from app.services.assistant.asker import Asker

_FRESH = timedelta(minutes=15)  # a yes said later is about something else
AGAIN = "La personne dit oui : rappelez cet outil avec les mêmes informations."
_KEY = "accord"  # in the facts of the question: what the yes is for
_DEED = "a_lancer"  # the tool that yes runs, when it is not the one that asked


def _code(key: tuple[object, ...]) -> str:
    return hashlib.sha256("|".join(map(str, key)).encode()).hexdigest()[:12]


def _wording(question: AssistantEntry) -> str:
    return str((question.facts or {}).get("a_demander", ""))


def _said_yes(ask: Asker, code: str) -> list[AssistantEntry]:
    """The questions asked for this deed, when the person's last words are a yes to it."""
    if ask.talk is None:
        return []
    mine = AssistantEntry.conversation_id == ask.talk.id
    questions = ask.db.scalars(
        select(AssistantEntry)
        .where(
            mine,
            AssistantEntry.kind == "tool",
            AssistantEntry.facts[_KEY].astext == code,
            AssistantEntry.at >= datetime.now(UTC) - _FRESH,
        )
        .order_by(AssistantEntry.seq.desc())
        .with_for_update()
    ).all()
    if not questions:
        return []
    last = ask.db.scalars(
        select(AssistantEntry)
        .where(mine, AssistantEntry.kind == "user", AssistantEntry.seq > questions[0].seq)
        .order_by(AssistantEntry.seq.desc())
    ).first()
    if last is None or not agrees(last.text or "", _wording(questions[0])):
        return []
    return list(questions)


def first(ask: Asker, wording: str, *deed: object, **more: object) -> ToolOut | None:
    """None: the person said yes to this question; the deed may run, once. Else the question.
    ``deed``: what is done, to which record, for whom: another recipient is another question."""
    code = _code(deed)
    asked = _said_yes(ask, code)
    if asked:
        # used up with the deed itself: refused, both are undone and the yes still holds
        for question in asked:
            question.facts = {k: v for k, v in (question.facts or {}).items() if k != _KEY}
        ask.db.flush()
        return None
    return ToolOut(ok=False, facts={"a_demander": wording, "si_oui": AGAIN, **more, _KEY: code})


def hand_over(out: ToolOut, tool: str, **args: object) -> ToolOut:
    """A question whose yes runs another tool: an order is written, then it is placed."""
    if question(out) is None:
        return out
    again = f"La personne dit oui : appelez {tool} avec {args}."
    facts = out.facts | {"si_oui": again, _DEED: {"tool": tool, "args": args}}
    return out.model_copy(update={"facts": facts})


def deed(asked: AssistantEntry) -> tuple[str, dict[str, Any]]:
    """What the yes to this question runs."""
    other = (asked.facts or {}).get(_DEED)
    if other:
        return str(other["tool"]), dict(other["args"])
    return asked.tool or "", dict(asked.args or {})


def question(out: ToolOut) -> str | None:
    """The question of a deed, word for word: the person reads exactly what they allow."""
    return str(out.facts["a_demander"]) if not out.ok and _KEY in out.facts else None


def allowed(before: list[AssistantEntry], text: str) -> AssistantEntry | None:
    """« Oui » just after the question of a deed: that deed, done as it was asked, without the
    model having to say it again."""
    last = next((e for e in reversed(before) if e.kind != "assistant"), None)
    if last is None or last.kind != "tool" or _KEY not in (last.facts or {}):
        return None
    fresh = last.at >= datetime.now(UTC) - _FRESH
    return last if fresh and agrees(text, _wording(last)) else None
