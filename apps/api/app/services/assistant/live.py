"""The live conversation (ADR-073): the page opens it, ElevenLabs asks the questions one by one
as they are said, Pilao answers as in writing. At each question the account is read again: its
session, its company, its module, its right to see the prices."""

import hashlib
import hmac
import logging
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import ColumnElement, select, text, update
from sqlalchemy.orm import Session

from app.ai import llm, realtime, rooms
from app.core import runtime
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.tenancy import scope_session, unscope_session
from app.db.models import (
    AssistantCall,
    AssistantConversation,
    AssistantEntry,
    Organization,
    User,
    UserSession,
)
from app.domain.live import OWN_TONGUE, Heard, goodbye, heard, minutes_cost, news, trial_answer
from app.domain.speech import aloud
from app.modules import has_module
from app.platform_settings import LIVE_ANSWERS_KEY
from app.schemas.assistant import LiveAnswerOut, LiveOut, LiveStateOut
from app.services.assistant import journal, talk
from app.services.assistant.asker import Asker, Means, Next
from app.services.documents import today_paris
from app.services.suspension import is_suspended

logger = logging.getLogger("pilao.live")

OVER = "Cette conversation est terminée."
UNAVAILABLE = "La conversation en temps réel est momentanément indisponible."
QUIET = timedelta(minutes=3)  # nothing asked for that long: the page is gone
READING = timedelta(seconds=20)  # added to the last question of a page that is gone
WAIT_SECONDS = 20  # for the question before, which stops at its next step
Sessions = Callable[[], Session]


class Interrupted(Exception):
    """The person went on speaking: this question is answered with what they added."""


@dataclass(frozen=True)
class Reply:
    text: str
    then: Literal["listen", "end"] = "listen"


SILENCE = Reply("")
GOODBYE = Reply("", "end")


# ---------- from the page -----------------------------------------------------------------------


def start(
    db: Session,
    user: User,
    session: UserSession,
    conversation_id: uuid.UUID | None,
    page: str | None,
    about: str | None = None,
    transport: Literal["elevenlabs"] | realtime.Transport | None = None,
) -> LiveOut:
    """By LiveKit when it is chosen and there (ADR-094). ``transport``: the page asks for
    ElevenLabs, or for one of its two ways in, after a failure."""
    if not realtime.available():
        raise ApiError(503, "live_unavailable", UNAVAILABLE)
    try:
        llm.ensure_budget(db, user.org_id)
    except llm.LlmBudgetExceeded as exc:
        raise ApiError(503, "live_unavailable", str(exc)) from exc
    for other in db.scalars(select(AssistantCall).where(_open(), AssistantCall.user_id == user.id)):
        close(db, other)  # one at a time for each person
    try:
        by_livekit = transport is None and rooms.ready()
        way = None if transport == "elevenlabs" else transport
        ticket = rooms.ticket() if by_livekit else realtime.ticket(way)
    except realtime.RealtimeError as exc:
        logger.warning("live conversation refused: %s", exc)
        _paid(db, user.org_id, "", 0, str(exc))  # read by the operator (admin/live.py)
        raise ApiError(503, "live_unavailable", UNAVAILABLE) from exc
    call = AssistantCall(
        org_id=user.org_id,
        user_id=user.id,
        session_id=session.id,
        conversation_id=_talk(db, user, conversation_id).id,
        number=ticket.number,
        page=page,
        about=about,
    )
    db.add(call)
    db.commit()
    return LiveOut(
        id=call.id,
        conversation_id=call.conversation_id,
        transport=ticket.transport,
        ticket=ticket.value,
        address=ticket.address,
    )


def _talk(db: Session, user: User, conversation_id: uuid.UUID | None) -> AssistantConversation:
    if conversation_id is not None:
        try:
            return journal.get(db, user, conversation_id)
        except ApiError:
            pass  # erased since
    return journal.start(db, user, "voice")


def get(db: Session, user: User, call_id: uuid.UUID) -> AssistantCall:
    call = db.get(AssistantCall, call_id)
    if call is None or call.user_id != user.id:
        raise ApiError(404, "not_found", "Conversation introuvable.")
    return call


def state(db: Session, user: User, call: AssistantCall) -> LiveStateOut:
    entry = db.get(AssistantEntry, call.answer_id) if call.answer_id is not None else None
    talked = journal.get(db, user, call.conversation_id)
    answer = None
    if entry is not None:
        wrote = talk.changed(journal.entries(db, talked), entry.id)
        answer = LiveAnswerOut(id=entry.id, open=entry.open, changed=wrote)
    shown = journal.history(db, user, talked)
    return LiveStateOut(
        turn=call.turn,
        entries=shown.entries,
        pending=shown.pending,
        answer=answer,
        problem=call.problem,
        ended=call.ended_at is not None,
    )


def moved(db: Session, call: AssistantCall, page: str | None, about: str | None = None) -> None:
    """Another screen is open: « ce chantier » is the one on it, « ça » what is touched there."""
    call.page, call.about = page, about
    db.commit()


# ---------- the end, and what it cost -------------------------------------------------------------


def _open() -> ColumnElement[bool]:
    return AssistantCall.ended_at.is_(None)


def _paid(db: Session, org_id: uuid.UUID, number: str, seconds: float, problem: str | None) -> None:
    model, usd = rooms.carrier(number)
    cost = minutes_cost(seconds, usd) * get_settings().usd_eur_rate
    began = time.monotonic() - max(0.0, seconds)
    llm.journal(db, org_id, None, realtime.TASK, model, None, 0, 0, cost, began, problem)


def close(
    db: Session, call: AssistantCall, at: datetime | None = None, problem: str | None = None
) -> None:
    """Once: the minutes go to the company's AI costs, the words kept to compare are erased.
    ``problem``: the sound never opened, nothing is owed; or it was cut on the way."""
    at = at or datetime.now(UTC)
    ended = db.scalar(
        update(AssistantCall)
        .where(AssistantCall.id == call.id, AssistantCall.ended_at.is_(None))
        .values(ended_at=at, heard=None)
        .returning(AssistantCall.id)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    if ended is None:
        return
    seconds = min((at - call.created_at).total_seconds(), realtime.LONGEST_SECONDS)
    why = " ".join((problem or "").split()) or None
    if why is not None:
        by_us = rooms.noted(call.number) if rooms.ours(call.number) else None
        why = f"{why}. {by_us}" if by_us else why  # the page only saw Pilao leave
        logger.warning("live conversation that failed: %s", why)
        if call.turn == 0:
            seconds = 0
    _paid(db, call.org_id, call.number, seconds, why)
    db.refresh(call)


def close_quiet(db: Session, now: datetime) -> int:
    """The conversations whose page said nothing of their end (closed, out of battery)."""
    gone = db.scalars(
        select(AssistantCall).where(_open(), AssistantCall.last_at < now - QUIET)
    ).all()
    for call in gone:
        close(db, call, min(now, call.last_at + READING))
    return len(gone)


# ---------- a question from ElevenLabs --------------------------------------------------------------


def tongue() -> str:
    """The language the operator chose for every conversation."""
    return realtime.chosen().language


def known(authorization: str | None, *, fresh: bool = False) -> bool:
    """ElevenLabs, by the key Pilao gave it. ``fresh``: another process may have just changed
    that key, the settings are read again."""
    if fresh:
        runtime.invalidate()
    given = (authorization or "").removeprefix("Bearer ").strip().encode()
    key = runtime.secret(LIVE_ANSWERS_KEY).encode()
    return bool(key) and hmac.compare_digest(key, given)


@contextmanager
def _alone(sessions: Sessions, number: str, still: Callable[[], None]) -> Iterator[None]:
    """One answer at a time for a conversation. The one before stops at its next step."""
    key = int.from_bytes(hashlib.sha256(number.encode()).digest()[:8], "big", signed=True)
    until = time.monotonic() + WAIT_SECONDS
    with sessions() as lock:
        while not lock.scalar(text("select pg_try_advisory_lock(:k)"), {"k": key}):
            still()
            if time.monotonic() > until:
                raise Interrupted
            time.sleep(0.1)
        try:
            yield
        finally:
            lock.execute(text("select pg_advisory_unlock(:k)"), {"k": key})
            lock.commit()


def reply(
    sessions: Sessions,
    means: Means,
    number: str,
    messages: list[object],
    told: Callable[[Next], None],
) -> Reply:
    """The answer to what the person has just said. ``told`` knows each step before it is made,
    and raises ``Interrupted`` when nobody waits for the answer any more."""
    said = heard(messages)
    with sessions() as db:
        call = db.scalar(select(AssistantCall).where(AssistantCall.number == number))
        if call is None:
            trial = trial_answer(runtime.secret(LIVE_ANSWERS_KEY), number, said.text)
            return Reply(trial) if trial else Reply(OVER, "end")
        account = _account(db, call)
        if account is None:
            close(db, call)
            return Reply(OVER, "end")
        if not said.text:
            return SILENCE
        if goodbye(said.text):
            return GOODBYE
        turn = db.scalar(
            update(AssistantCall)
            .where(AssistantCall.id == call.id)
            .values(turn=AssistantCall.turn + 1, last_at=datetime.now(UTC))
            .returning(AssistantCall.turn)
            .execution_options(synchronize_session=False)
        )
        db.commit()
        latest = select(AssistantCall.turn).where(AssistantCall.id == call.id)

        def still(step: Next) -> None:
            told(step)
            with sessions() as other:
                if other.scalar(latest) != turn:
                    raise Interrupted

        with _alone(sessions, number, lambda: still("think")):
            db.refresh(call)
            org, user = account
            ask = Asker(db, org, user, means, None, today_paris(), before=still, tongue=tongue())
            out = _answer(ask, call, said)
            db.commit()  # nothing held once the next question may start
            return out


def _account(db: Session, call: AssistantCall) -> tuple[Organization, User] | None:
    """Whose conversation it is, as their account is now; None when it may not ask any more."""
    unscope_session(db)
    session = db.get(UserSession, call.session_id) if call.session_id is not None else None
    user = db.get(User, call.user_id)
    org = db.get(Organization, call.org_id)
    open_session = (
        session is not None
        and session.revoked_at is None
        and session.expires_at > datetime.now(UTC)
    )
    if (
        call.ended_at is not None
        or not open_session
        or user is None
        or org is None
        or is_suspended(org)
        or not has_module(org, "assistant")
        or not realtime.available()
    ):
        return None
    scope_session(db, org.id)
    return org, user


def _answer(ask: Asker, call: AssistantCall, said: Heard) -> Reply:
    db = ask.db
    last = Heard(call.heard, call.replies) if call.heard is not None else None
    question = news(last, said, answered=call.answer_id is not None)
    if not question and call.answer_id is not None:
        return Reply(_said(ask, journal.answer_text(db, ask.user, call.answer_id)))
    if last is not None and call.answer_id is None and last.replies == said.replies:
        _completed(ask, call, last.text, question)
    call.heard, call.replies = said.text, said.replies
    call.answer_id, call.problem = None, None
    db.commit()
    try:
        out = talk.answer(ask, question, call.conversation_id, call.page, about=call.about)
    except ApiError as exc:
        db.rollback()
        call.problem = exc.message
        db.commit()
        return Reply(exc.message)
    call.answer_id, call.last_at = out.id, datetime.now(UTC)
    db.commit()
    return Reply(_said(ask, out.text))


def _said(ask: Asker, text: str) -> str:
    """« 936,00 € HT » is « 936 euros hors taxes » in French; the voice reads the others."""
    return aloud(text) if ask.tongue == OWN_TONGUE else " ".join(text.split())


def _completed(ask: Asker, call: AssistantCall, before: str, now: str) -> None:
    """The person went on while Pilao was looking: one question in the journal, not two."""
    talked = journal.get(ask.db, ask.user, call.conversation_id)
    pending = journal.unanswered(journal.entries(ask.db, talked))
    if pending is not None and pending.text == before:
        pending.text = now
        ask.db.commit()
